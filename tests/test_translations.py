"""Moteur de règles, lots 7 et 8 : chaîne de traduction (l'IA propose, le gardien valide) et règles maison par univers.

Acceptation : une règle proposée par l'IA ne s'exécute pas tant qu'elle n'est pas validée ; après validation par
le gardien elle s'exécute ; une règle maison d'un univers remplace la recette de base pour cet univers seulement.
"""
import asyncio
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from rpg_rules.api.app import create_app
from rpg_rules.core.identity import SecuritySettings
from .test_core_api import EDITION, service_db
from .test_resolution import creature, request

BASE = f"/api/v1/editions/{EDITION}"
# Dernier paquet scellé : les traductions se posent en surcouche de celui-ci (version <paquet>+tr.N).
V = max((p.stem for p in (Path(__file__).parents[1] / "data/dnd5e/srd-5.2.1/resolution_versions").glob("*.json")),
        key=lambda v: tuple(map(int, v.split("."))))
UI = "http://localhost:8765"
HUB = "http://localhost:9000"
SEARCH = {"kind": "estimate_duration", "activity": {"type": "search"}}
POISONED_CHECK = {"kind": "ability_check", "ability": "str", "dc": 10, "rollers": ["pc-1"]}
FROST = {"brick": "damage.roll", "dice": {"count": 1, "faces": 8}, "damage_type": "cold"}
LIGHTER_POISON = {"stacking": {"mode": "longest_duration"},
                  "effects": [{"brick": "effect.roll_mode", "mode": "disadvantage", "scope": "self", "applies_to": ["attack_roll"]}]}


@pytest.fixture
def keys(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update(kid="rules-key", alg="RS256", use="sig")
    path = tmp_path / "jwks.json"
    path.write_text(json.dumps({"keys": [public]}))

    def token(sub="user/julien", scopes=("rules:write",), aud="rpg-rules"):
        service = sub.startswith("service/")
        now = int(time.time())
        claims = {"iss": "urn:rpg:dev:local", "aud": aud, "sub": sub, "iat": now, "nbf": now, "exp": now + 120, "jti": str(uuid4()),
                  "token_use": "service" if service else "user", "scope": list(scopes), "campaigns": {},
                  "roles": ["service"] if service else ["user"]}
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "rules-key", "typ": "at+jwt"})
    token.jwks = path
    return token


@pytest.fixture
def hub():
    """Faux hub pour l'échange de code du SSO : rend le jeton préparé par le test."""
    state = {"token": None, "calls": []}

    def handler(req):
        state["calls"].append(json.loads(req.content))
        return httpx.Response(200, json={"access_token": state["token"], "token_type": "Bearer"})
    state["transport"] = httpx.MockTransport(handler)
    return state


@pytest.fixture
def app_client(service_db, tmp_path, keys, hub):
    settings = SecuritySettings(issuer="urn:rpg:dev:local", jwks_file=keys.jwks, development=True,
                                guardians=frozenset({"user/julien"}), translators=frozenset({"service/gm-agents"}),
                                ui_origin=UI, hub_origin=HUB, state_dir=tmp_path / "state")
    with TestClient(create_app(db_path=service_db, rebuild=False, security=settings, sso_transport=hub["transport"])) as client:
        yield client


def auth(token):
    return {"Authorization": "Bearer " + token}


def resolve(client, body, status=200):
    response = client.post(BASE + "/resolve", json=body)
    assert response.status_code == status, response.text
    return response.json()["data"] if status == 200 else response.json()


def propose(client, keys, target, recipe, status=201, sub="service/gm-agents"):
    response = client.post(BASE + "/translations", headers=auth(keys(sub)),
                           json={"target": target, "recipe": recipe, "rationale": "Traduction du texte SRD en briques.",
                                 "agent": "translator", "model": "fake"})
    assert response.status_code == status, response.text
    return response.json()


def decide(client, keys, translation_id, decision, status=200, sub="user/julien", **extra):
    response = client.post(f"{BASE}/translations/{translation_id}/decision", headers=auth(keys(sub)),
                           json={"decision": decision, **extra})
    assert response.status_code == status, response.text
    return response.json()


# --- acceptation du lot 7 -------------------------------------------------------------------------------------

def test_ai_proposal_runs_only_after_guardian_validation(app_client, keys):
    before = resolve(app_client, request(SEARCH))
    assert before["outcome"] == "gm_referral" and before["referral"]["reason"] == "rule_not_validated"
    assert before["catalog"]["version"] == V

    proposal = propose(app_client, keys, "activity/search", {"seconds": 600, "rules": ["rule:estimate_search"]})["data"]
    assert proposal["status"] == "proposed" and proposal["author"] == "service/gm-agents" and proposal["revision"] is None
    still = resolve(app_client, request(SEARCH))
    assert still == before  # proposée : aucune exécution, réponse identique (même catalogue, même digest)

    decided = decide(app_client, keys, proposal["id"], "validate", note="Relu : 10 minutes par fouille.")["data"]
    assert decided["status"] == "validated" and decided["reviewer"] == "user/julien" and decided["revision"] == 1
    assert decided["catalog"]["version"] == V + "+tr.1"
    after = resolve(app_client, request(SEARCH))
    assert after["outcome"] == "effects" and after["effects"][0]["seconds"] == 600
    assert after["catalog"]["version"] == V + "+tr.1" and after["catalog"]["sha256"] != before["catalog"]["sha256"]

    # RM-4 : épingler le paquet scellé seul, ou la révision de surcouche, rejoue exactement la même réponse.
    assert resolve(app_client, {**request(SEARCH), "catalog_version": V})["outcome"] == "gm_referral"
    pinned = resolve(app_client, {**request(SEARCH), "catalog_version": V + "+tr.1"})
    assert pinned["effects"] == after["effects"] and pinned["catalog"] == after["catalog"]
    resolve(app_client, {**request(SEARCH), "catalog_version": V + "+tr.2"}, status=404)

    # RM-29 : historique de la traduction (auteur, validateur, date, version).
    entry = app_client.get(BASE + "/resolution", params={"lang": "fr"}).json()["data"]["time"]["activities"]["search"]
    assert entry["status"] == "validated" and entry["author"] == "service/gm-agents" and entry["validator"] == "user/julien"
    assert entry["history"][-1]["version"] == V + "+tr.1"
    history = app_client.get(f"{BASE}/translations/{proposal['id']}").json()["data"]["history"]
    assert [(e["action"], e["actor"], e["revision"]) for e in history] == [
        ("proposed", "service/gm-agents", None), ("validated", "user/julien", 1)]


def test_spell_translation_runs_after_validation(app_client, keys):
    """Lot 4 + lot 7 : un sort « proposé » par la grammaire se traduit comme une action de monstre ; le niveau,
    les composantes et la durée du sort restent ceux du paquet."""
    from .test_spells import GOBLINS, WIZARD, cast
    ray = cast("ray-of-frost", "wiz", WIZARD, GOBLINS[0], targets=["gob-0"])
    assert resolve(app_client, ray)["referral"]["reason"] == "recipe_not_validated"
    recipe = {"check": {"test": "attack_roll", "kind": "ranged", "bonus": "spell_attack"}, "targets": {"count": 1},
              "range": {"kind": "feet", "feet": 60}, "on_hit": [FROST],
              "cantrip_upgrade": {"applies_to": "on_hit", "part": 0, "dice_by_level": {"1": 1, "5": 2, "11": 3, "17": 4}},
              "spell": {"level": 9}}  # descriptif : ignoré, repris du paquet
    proposal = propose(app_client, keys, "spell/ray-of-frost", recipe)["data"]
    assert "spell" not in proposal["recipe"]
    decide(app_client, keys, proposal["id"], "validate")
    [attack] = resolve(app_client, ray)["rolls"]
    assert attack["test"] == "attack_roll" and attack["modifier"] == 7
    hit = [{"id": attack["id"], "dice": [15]}]
    [damage] = resolve(app_client, {**ray, "rolls": hit})["rolls"]
    assert damage["dice"] == {"count": 2, "faces": 8, "keep": "sum"}  # sort mineur au niveau 9 : 2d8
    done = resolve(app_client, {**ray, "rolls": [*hit, {"id": damage["id"], "dice": [3, 5]}]})
    assert done["catalog"]["version"] == V + "+tr.1"
    cast_brick = next(e for e in done["effects"] if e["brick"] == "spell.cast")
    assert cast_brick["slot_level"] == 0 and not [e for e in done["effects"] if e["brick"] == "resource.spend"]


def test_condition_translation_correction_revocation_and_pinning(app_client, keys):
    base = resolve(app_client, request(POISONED_CHECK, creature("pc-1", conditions=[{"id": "poisoned"}])))
    assert base["rolls"][0]["mode"] == "disadvantage"

    first = propose(app_client, keys, "condition/poisoned", LIGHTER_POISON)["data"]
    # Le gardien corrige avant de valider : la recette corrigée est celle qui s'exécute ; l'originale reste tracée.
    corrected = {**LIGHTER_POISON, "gm_notes": {"en": "House reading.", "fr": "Lecture du gardien."}}
    validated = decide(app_client, keys, first["id"], "validate", recipe=corrected)["data"]
    assert validated["corrected"] is True and validated["recipe"]["gm_notes"]["fr"] == "Lecture du gardien."
    assert validated["proposed_recipe"]["effects"] == LIGHTER_POISON["effects"] and "gm_notes" not in validated["proposed_recipe"]
    lighter = resolve(app_client, request(POISONED_CHECK, creature("pc-1", conditions=[{"id": "poisoned"}])))
    assert lighter["rolls"][0]["mode"] == "normal" and lighter["catalog"]["version"] == V + "+tr.1"

    # Une nouvelle validation remplace la précédente ; un retrait revient à la base, en créant une révision.
    second = propose(app_client, keys, "condition/poisoned", LIGHTER_POISON)["data"]
    assert decide(app_client, keys, second["id"], "validate")["data"]["revision"] == 2
    assert app_client.get(f"{BASE}/translations/{first['id']}").json()["data"]["status"] == "superseded"
    revoked = decide(app_client, keys, second["id"], "revoke", note="Retour au SRD")["data"]
    assert revoked["status"] == "revoked" and revoked["catalog"]["version"] == V + "+tr.3"
    back = resolve(app_client, request(POISONED_CHECK, creature("pc-1", conditions=[{"id": "poisoned"}])))
    assert back["rolls"][0]["mode"] == "disadvantage"
    replay = resolve(app_client, {**request(POISONED_CHECK, creature("pc-1", conditions=[{"id": "poisoned"}])), "catalog_version": V + "+tr.1"})
    assert replay["rolls"] == lighter["rolls"] and replay["request_digest"] != lighter["request_digest"]
    decide(app_client, keys, second["id"], "revoke", status=422)  # déjà retirée


def test_invalid_recipes_are_refused_and_never_stored(app_client, keys):
    for recipe in ({"stacking": {"mode": "levels"}},  # cumul par niveaux sans maximum
                   {"stacking": {"mode": "longest_duration"}, "effects": [{"brick": "effect.teleport"}]},
                   {"stacking": {"mode": "longest_duration"}, "effects": [{"brick": "damage.roll"}]},  # pas un effet d'état
                   {"stacking": {"mode": "longest_duration"}, "includes": [{"condition": "condition/doomed", "ends_with_parent": True}]},
                   {"stacking": {"mode": "longest_duration"}, "end_triggers": [{"brick": "end.rounds", "count": 0}]},
                   {"stacking": {"mode": "longest_duration"}, "unknown": 1}):
        propose(app_client, keys, "condition/poisoned", recipe, status=422)
    propose(app_client, keys, "activity/search", {"seconds": 60, "variants": {"a": 1}}, status=422)
    propose(app_client, keys, "spell/fireball", {"area": {"brick": "zone.shape"}}, status=422)
    for recipe in ({"check": {"test": "saving_throw", "ability": "dex", "dc": "spell_save_dc", "on_success": "pending"}},  # ébauche
                   {"check": {"test": "attack_roll", "bonus": 7}, "on_hit": [FROST]},  # bonus figé au lieu de la fiche du lanceur
                   {"check": {"test": "attack_roll", "bonus": "spell_attack"}, "on_failure": [FROST]},  # dégâts hors du jet
                   {"targets": {"count": 1}},  # aucun effet
                   {"check": {"test": "attack_roll", "bonus": "spell_attack"}, "on_hit": [FROST],
                    "cantrip_upgrade": {"applies_to": "on_hit", "part": 1, "dice_by_level": {"1": 1}}}):
        propose(app_client, keys, "spell/ray-of-frost", recipe, status=422)
    propose(app_client, keys, "condition/doomed", {"stacking": {"mode": "longest_duration"}}, status=404)
    propose(app_client, keys, "Condition/Poisoned", {"stacking": {"mode": "longest_duration"}}, status=422)
    assert app_client.get(BASE + "/translations").json()["total"] == 0
    check = app_client.post(BASE + "/translations/check", json={"target": "condition/poisoned", "recipe": LIGHTER_POISON})
    assert check.status_code == 200 and check.json()["data"]["valid"] is True
    assert app_client.post(BASE + "/translations/check", json={"target": "condition/poisoned", "recipe": {}}).status_code == 422


def test_write_permissions(app_client, keys):
    recipe = {"target": "activity/search", "recipe": {"seconds": 600}, "rationale": "x"}
    assert app_client.post(BASE + "/translations", json=recipe).status_code == 401
    assert app_client.post(BASE + "/translations", json=recipe, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert app_client.post(BASE + "/translations", json=recipe, headers=auth(keys(aud="rpg-codex"))).status_code == 401
    assert app_client.post(BASE + "/translations", json=recipe, headers=auth(keys("service/gm-agents", scopes=("rules:read",)))).status_code == 403
    assert app_client.post(BASE + "/translations", json=recipe, headers=auth(keys("service/codex"))).status_code == 403
    assert app_client.post(BASE + "/translations", json=recipe, headers=auth(keys("user/alice"))).status_code == 403
    proposal = propose(app_client, keys, "activity/search", {"seconds": 600})["data"]
    # Seul le gardien décide : ni l'agent, ni un autre utilisateur, ni un jeton de service portant le sub du gardien.
    decide(app_client, keys, proposal["id"], "validate", status=403, sub="service/gm-agents")
    decide(app_client, keys, proposal["id"], "validate", status=403, sub="user/alice")
    response = app_client.post(f"{BASE}/translations/{proposal['id']}/decision", json={"decision": "validate"},
                               headers=auth(keys("user/julien", scopes=("rules:read",))))
    assert response.status_code == 403
    decide(app_client, keys, proposal["id"], "reject", note="Durée à revoir")
    decide(app_client, keys, proposal["id"], "validate", status=422)  # une proposition refusée n'est plus validable
    assert resolve(app_client, request(SEARCH))["outcome"] == "gm_referral"
    # Le gardien peut aussi proposer lui-même.
    assert propose(app_client, keys, "activity/search", {"seconds": 600}, sub="user/julien")["data"]["author"] == "user/julien"
    decide(app_client, keys, 999, "validate", status=404)


def test_preparation_queue_before_play(app_client, keys):
    """RM-30 : la préparation d'un univers met dans la file ce qui n'est pas validé ; la résolution ne le fait jamais."""
    targets = ["condition/poisoned", "activity/search", "activity/conversation", "condition/doomed", "spell/fireball", "spell/ray-of-frost"]
    resolve(app_client, request(SEARCH))
    assert app_client.get(BASE + "/translations", params={"status": "requested"}).json()["total"] == 0
    assert app_client.post(BASE + "/translations/requests", json={"targets": targets}).status_code == 401
    queued = app_client.post(BASE + "/translations/requests", headers=auth(keys("service/codex")),
                             json={"targets": targets, "origin": "universe/demo"})
    assert queued.status_code == 200, queued.text
    assert queued.json()["data"] == {"queued": ["activity/conversation", "activity/search", "spell/ray-of-frost"], "already_requested": [],
                                     "validated": ["condition/poisoned", "spell/fireball"], "pending": [], "unknown": ["condition/doomed"],
                                     "untranslatable": []}
    again = app_client.post(BASE + "/translations/requests", headers=auth(keys("service/codex")), json={"targets": ["activity/search"]})
    assert again.json()["data"]["already_requested"] == ["activity/search"]
    requested = app_client.get(BASE + "/translations", params={"status": "requested"}).json()
    assert [r["target"] for r in requested["items"]] == ["activity/conversation", "activity/search", "spell/ray-of-frost"]
    assert requested["items"][0]["requested_by"] == "service/codex" and requested["items"][0]["origin"] == "universe/demo"
    propose(app_client, keys, "activity/search", {"seconds": 600})
    status = app_client.get(BASE + "/translations/status", params={"targets": "activity/search,activity/conversation,condition/doomed"}).json()["data"]
    assert [(r["target"], r["status"], r["pending_proposals"], r["requested"]) for r in status["rules"]] == [
        ("activity/search", "proposed", 1, False), ("activity/conversation", "proposed", 0, True), ("condition/doomed", None, 0, False)]
    assert app_client.get(BASE + "/translations/status", params={"targets": "../etc"}).status_code == 422


def test_rule_material_for_the_agent(app_client):
    data = app_client.get(BASE + "/translations/rules/condition/poisoned", params={"lang": "fr"}).json()["data"]
    assert data["status"] == "validated" and data["translatable"] is True
    assert data["texts"]["en"][0]["title"] == "Poisoned" and data["texts"]["fr"][0]["title"] == "Empoisonné"
    assert data["current_recipe"]["effects"][0]["brick"] == "effect.roll_mode" and "status" not in data["current_recipe"]
    assert "effect.roll_mode" in data["bricks"] and "damage.roll" not in data["bricks"]
    assert len(data["examples"]) == 3 and all(e["target"] != "condition/poisoned" for e in data["examples"])
    search = app_client.get(BASE + "/translations/rules/activity/search").json()["data"]
    assert search["status"] == "proposed" and search["texts"]["en"][0]["ref"] == "rule:estimate_search"
    assert app_client.get(BASE + "/translations/rules/condition/doomed").status_code == 404


def test_rest_and_mcp_translation_tools_agree(app_client, keys):
    proposal = propose(app_client, keys, "activity/search", {"seconds": 600})["data"]

    async def check():
        server = app_client.app.state.mcp
        listed = await server.call_tool("list_rule_translations", {"edition": EDITION})
        assert listed.structured_content == app_client.get(BASE + "/translations").json()
        status = await server.call_tool("get_rule_translation_status", {"targets": ["activity/search"]})
        assert status.structured_content == app_client.get(BASE + "/translations/status", params={"targets": "activity/search"}).json()
        rule = await server.call_tool("get_rule_for_translation", {"target": "condition/blinded", "lang": "fr"})
        assert rule.structured_content == app_client.get(BASE + "/translations/rules/condition/blinded", params={"lang": "fr"}).json()
        # En stdio (sans requête HTTP) et sans RPG_TOKEN_FILE, l'écriture est refusée.
        denied = await server.call_tool("review_rule_translation", {"translation_id": proposal["id"], "decision": "validate"})
        assert denied.is_error and denied.structured_content["error"]["code"] == "unauthorized"
    asyncio.run(check())


def mcp_call(client, token, name, arguments):
    headers = {"Accept": "application/json, text/event-stream", "Host": "localhost", **({"Authorization": "Bearer " + token} if token else {})}
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}}})
    response = client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                          "params": {"name": name, "arguments": arguments}})
    assert response.status_code == 200, response.text
    return response.json()["result"]


def test_mcp_http_write_tools_need_the_right_bearer(app_client, keys):
    arguments = {"target": "activity/search", "recipe": {"seconds": 600}, "rationale": "SRD : fouille d'une pièce.", "agent": "translator"}
    assert mcp_call(app_client, None, "propose_rule_translation", arguments)["structuredContent"]["error"]["code"] == "unauthorized"
    proposed = mcp_call(app_client, keys("service/gm-agents"), "propose_rule_translation", arguments)["structuredContent"]["data"]
    assert proposed["status"] == "proposed"
    refused = mcp_call(app_client, keys("service/gm-agents"), "review_rule_translation", {"translation_id": proposed["id"], "decision": "validate"})
    assert refused["isError"] and refused["structuredContent"]["error"]["code"] == "forbidden"
    validated = mcp_call(app_client, keys("user/julien"), "review_rule_translation", {"translation_id": proposed["id"], "decision": "validate"})
    assert validated["structuredContent"]["data"]["catalog"]["version"] == V + "+tr.1"
    assert resolve(app_client, request(SEARCH))["outcome"] == "effects"


def test_stdio_token_file(app_client, keys, tmp_path, monkeypatch):
    folder = tmp_path / "identity"
    folder.mkdir(mode=0o700)
    path = folder / "rules.token"
    path.write_text(keys("service/gm-agents"))
    path.chmod(0o600)
    monkeypatch.setenv("RPG_TOKEN_FILE", str(path))

    async def check():
        result = await app_client.app.state.mcp.call_tool("propose_rule_translation", {
            "target": "activity/search", "recipe": {"seconds": 600}, "rationale": "SRD"})
        assert not result.is_error and result.structured_content["data"]["author"] == "service/gm-agents"
    asyncio.run(check())


TENTACLE = "monster/aboleth/tentacle"
TENTACLE_RECIPE = {"check": {"test": "attack_roll", "bonus": 9}, "targets": {"count": 1}, "range": {"kind": "reach", "reach_feet": 15},
                   "on_hit": [{"brick": "damage.roll", "dice": {"count": 2, "faces": 6}, "bonus": 5, "damage_type": "bludgeoning"}],
                   "gm_notes": {"en": "Grapple (escape DC 14) handled by the GM.", "fr": "Agrippé (évasion DD 14) géré par le MJ."}}


def test_monster_action_proposed_by_the_grammar_runs_after_validation(app_client, keys):
    """Lot 5 : la grammaire laisse 250 actions « proposées ». Le gardien les valide par la même file (RM-27)."""
    body = {"context": {"phase": "combat", "round": 1, "creatures": [
                {"id": "abo", "stat_block": "monster/aboleth", "position": {"x": 0, "y": 0}},
                {**creature("pc-1"), "armor_class": 15, "position": {"x": 2, "y": 0}}]},
            "action": {"kind": "recipe", "recipe": TENTACLE, "user": "abo", "targets": ["pc-1"]}}
    before = resolve(app_client, body)
    assert before["outcome"] == "gm_referral" and before["referral"]["reason"] == "recipe_not_validated"
    material = app_client.get(BASE + "/translations/rules/" + TENTACLE).json()["data"]
    assert material["status"] == "proposed" and "Grappled" in material["unparsed"] and "name" not in material["current_recipe"]
    assert set(material["bricks"]) == {"damage.roll", "healing.roll", "usage.limit", "usage.consume", "usage.recharge"}
    for wrong in ({**TENTACLE_RECIPE, "check": {"test": "attack_roll"}},  # attaque sans bonus
                  {**TENTACLE_RECIPE, "on_hit": [{"brick": "damage.roll", "dice": {"count": 2, "faces": 6}, "damage_type": "psychic-ish"}]},
                  {**TENTACLE_RECIPE, "on_failure": TENTACLE_RECIPE["on_hit"]},
                  {**TENTACLE_RECIPE, "unparsed": "x"}):
        propose(app_client, keys, TENTACLE, wrong, status=422)
    proposal = propose(app_client, keys, TENTACLE, TENTACLE_RECIPE)["data"]
    assert resolve(app_client, body) == before
    decide(app_client, keys, proposal["id"], "validate")
    [attack] = resolve(app_client, body)["rolls"]
    assert attack["id"] == "attack_roll:pc-1" and attack["modifier"] == 9
    # Nom, source et texte restent ceux du paquet ; la provenance porte le validateur et la version de surcouche.
    profile = app_client.get(BASE + "/resolution/monsters/aboleth", params={"lang": "fr"}).json()["data"]
    [entry] = [r for r in profile["recipes"] if r["id"] == TENTACLE]
    assert entry["name"] == "Tentacule" and entry["source"] == "monster/aboleth" and entry["status"] == "validated"
    assert entry["validator"] == "user/julien" and entry["history"][-1]["version"] == V + "+tr.1" and "unparsed" not in entry


# --- page d'administration du gardien ------------------------------------------------------------------------

def login(client, hub, token, return_to="/admin/translations"):
    start = client.get("/auth/login", params={"return_to": return_to}, follow_redirects=False)
    assert start.status_code == 303
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert start.headers["location"].startswith(HUB + "/oauth/authorize?") and query["client_id"] == ["rules"]
    assert query["redirect_uri"] == [UI + "/auth/callback"] and query["code_challenge_method"] == ["S256"]
    hub["token"] = token
    done = client.get("/auth/callback", params={"state": query["state"][0], "code": "c" * 40}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"] == return_to
    assert hub["calls"][-1]["client_id"] == "rules" and hub["calls"][-1]["code_verifier"]


def test_admin_page_guardian_validates_from_the_queue(app_client, keys, hub):
    proposal = propose(app_client, keys, "condition/poisoned", LIGHTER_POISON)["data"]
    anonymous = app_client.get("/admin/translations", follow_redirects=False)
    assert anonymous.status_code == 303 and anonymous.headers["location"].startswith("/auth/login?return_to=")

    login(app_client, hub, keys("user/julien"))
    page = app_client.get("/admin/translations", params={"lang": "fr"})
    assert page.status_code == 200 and "condition/poisoned" in page.text and "File de traduction" in page.text
    assert page.headers["Cache-Control"] == "no-store" and "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    detail = app_client.get(f"/admin/translations/{proposal['id']}", params={"lang": "fr"})
    assert detail.status_code == 200 and "Empoisonné" in detail.text and "Recette proposée" in detail.text
    token = detail.text.split('name="csrf_token" value="')[1].split('"')[0]

    url = f"/admin/translations/{proposal['id']}/decision"
    form = {"csrf_token": token, "decision": "validate", "note": "OK", "recipe": json.dumps(LIGHTER_POISON)}
    assert app_client.post(url, data=form, headers={"Origin": "http://evil.test"}).status_code == 403
    assert app_client.post(url, data={**form, "csrf_token": "x" * 64}, headers={"Origin": UI}).status_code == 403
    bad = app_client.post(url, data={**form, "recipe": "{not json"}, headers={"Origin": UI})
    assert bad.status_code == 422 and "Recette ou décision refusée" in bad.text
    done = app_client.post(url, data=form, headers={"Origin": UI}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"].endswith("done=validate")
    assert app_client.get(BASE + f"/translations/{proposal['id']}").json()["data"]["reviewer"] == "user/julien"
    assert resolve(app_client, request(POISONED_CHECK, creature("pc-1", conditions=[{"id": "poisoned"}])))["rolls"][0]["mode"] == "normal"

    logout = app_client.post("/auth/logout", data={"csrf_token": token}, headers={"Origin": UI}, follow_redirects=False)
    assert logout.status_code == 303
    assert app_client.get("/admin/translations", follow_redirects=False).status_code == 303


def test_admin_page_is_reserved_to_guardians(app_client, keys, hub):
    login(app_client, hub, keys("user/alice"))
    page = app_client.get("/admin/translations", params={"lang": "fr"})
    assert page.status_code == 403 and "réservé au gardien" in page.text
    assert app_client.get("/auth/login", params={"return_to": "/api/v1/editions"}, follow_redirects=False).status_code == 422
    assert app_client.get("/auth/login", params={"return_to": "https://evil.test/admin/translations"}, follow_redirects=False).status_code == 422


# --- lot 8 : règles maison par univers -----------------------------------------------------------------------

def house(rule_id="hr-poison", universe="universe/grim", target="condition/poisoned", mode="replace", recipe=LIGHTER_POISON, status="validated"):
    return {"id": rule_id, "universe": universe, "target": target, "mode": mode, "recipe": recipe, "status": status,
            "validator": "user/gm-grim", "validated_at": "2026-11-25T20:00:00Z", "revision": 3,
            "title": {"en": "Mild poison", "fr": "Poison léger"}}


def test_house_rule_replaces_the_base_recipe_for_its_universe_only(app_client):
    poisoned = creature("pc-1", conditions=[{"id": "poisoned"}])
    grim = resolve(app_client, request(POISONED_CHECK, poisoned, house_rules=[house()]))
    assert grim["rolls"][0]["mode"] == "normal"
    [applied] = grim["catalog"]["house_rules"]
    assert applied["id"] == "hr-poison" and applied["universe"] == "universe/grim" and applied["mode"] == "replace"
    assert grim["catalog"]["version"] == V
    # Une autre partie (autre univers, sans cette règle) garde la recette de base : rien n'a été conservé (RM-2).
    other = resolve(app_client, request(POISONED_CHECK, poisoned))
    assert other["rolls"][0]["mode"] == "disadvantage" and "house_rules" not in other["catalog"]
    assert resolve(app_client, request(POISONED_CHECK, poisoned, house_rules=[house()])) == grim  # déterministe


def test_house_rule_modes_and_checks(app_client):
    # extend : complète la recette de base (ici, le poison ralentit aussi).
    slow = {"effects": [{"brick": "effect.speed", "delta": -10}]}
    extended = resolve(app_client, request({"kind": "describe_conditions", "target": "pc-1"},
                                           creature("pc-1", conditions=[{"id": "poisoned"}]),
                                           house_rules=[house(mode="extend", recipe=slow)]))
    bricks = [b["brick"] for b in extended["effects"][0]["bricks"]] if "bricks" in extended["effects"][0] else json.dumps(extended)
    assert "effect.speed" in json.dumps(extended) and "effect.roll_mode" in json.dumps(extended), bricks
    # add : un nouvel état propre à l'univers, posé puis appliqué comme un état du SRD.
    marked = house(rule_id="hr-marked", target="condition/marked", mode="add",
                   recipe={"stacking": {"mode": "longest_duration"},
                           "effects": [{"brick": "effect.roll_mode", "mode": "advantage", "scope": "against", "applies_to": ["attack_roll"]}]})
    applied = resolve(app_client, request({"kind": "apply_condition", "target": "pc-1", "condition": "marked", "source": "gm"},
                                          creature("pc-1"), house_rules=[marked]))
    assert applied["outcome"] == "effects" and applied["effects"][0]["condition"] == "condition/marked"
    without = resolve(app_client, request({"kind": "apply_condition", "target": "pc-1", "condition": "marked", "source": "gm"}, creature("pc-1")))
    assert without["outcome"] == "gm_referral" and without["referral"]["reason"] == "condition_not_encoded"
    # Contrôles : mêmes briques que le gardien, une règle par cible, un seul univers, mode cohérent avec la base.
    for rules in ([house(recipe={"stacking": {"mode": "longest_duration"}, "effects": [{"brick": "effect.teleport"}]})],
                  [house(), house(rule_id="hr-2")],
                  [house(), house(rule_id="hr-2", universe="universe/other", target="activity/search", recipe={"seconds": 60})],
                  [house(mode="add")], [house(target="condition/marked")],
                  [house(target="spell/fireball", recipe={})]):
        resolve(app_client, request(POISONED_CHECK, creature("pc-1"), house_rules=rules), status=422)
