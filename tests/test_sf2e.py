"""Module Starfinder 2e (CDC Systèmes de règles multiples, lot 4, SR-10 à SR-15) : licence ORC, import en anglais,
trois actions, quatre degrés de réussite, aucun avantage."""
import json
import re
from pathlib import Path

import pytest

from rpg_rules.ingest.foundry import drop_reserved, reserved_terms, to_markdown

from .test_core_api import client, service_db  # noqa: F401

SF = "sf2e-player-core"


def resolve(client, action, rolls=(), creatures=None, lang="en"):
    body = {"context": {"phase": "combat", "round": 1, "creatures": creatures or [{"id": "pc-1"}, {"id": "foe", "armor_class": 18}]},
            "action": action, "rolls": list(rolls)}
    return client.post(f"/api/v1/editions/{SF}/resolve", params={"lang": lang}, json=body)


def check(client, die, dc=20, modifier=5, **extra):
    action = {"kind": "ability_check", "ability": "dex", "skill": "acrobatics", "dc": dc,
              "rollers": [{"creature": "pc-1", "modifier": modifier}], **extra}
    response = resolve(client, action, [{"id": "ability_check:pc-1", "dice": [die]}])
    assert response.status_code == 200, response.text
    return response.json()["data"]["effects"][0]


def test_module_identity_license_and_english_only(client):
    body = client.get(f"/api/v1/editions/{SF}/module", params={"lang": "fr"}).json()
    module = body["data"]
    assert module["system_id"] == "sf2e" and module["kernel"] == "d20_degrees" and module["languages"] == ["en"]
    assert module["name"] == "Starfinder seconde édition (Player Core)"
    provided = {facet["id"] for facet in module["facets"] if facet["provided"]}
    assert provided == {"resolution", "action_economy", "abilities_skills", "conditions", "currency", "character_creation",
                        "reference", "grid", "zones"}
    # Licence et attribution ORC dans l'enveloppe, même en français (texte anglais seulement, SR-11, SR-15).
    assert body["license"] == "ORC"
    assert "TX 9-307-067" in body["attribution"] and "Starfinder Player Core © 2025 Paizo Inc." in body["attribution"]
    assert "not published, endorsed, or specifically approved by Paizo" in body["attribution"]
    system = {row["id"]: row for row in client.get("/api/v1/systems", params={"lang": "en"}).json()["data"]}["sf2e"]
    assert system["name"] == "Starfinder"  # nom attendu par le rattachement des univers en texte seul (codex)


def test_three_actions_four_degrees_and_no_advantage(client):
    """Test du CDC (§13) : une campagne Starfinder affiche trois actions, quatre degrés de réussite et aucun avantage."""
    economy = client.get(f"/api/v1/editions/{SF}/module/action_economy", params={"lang": "fr"}).json()["data"]["data"]
    assert [(pip["id"], pip["count"], pip["label"]) for pip in economy["per_turn"]] == [("action", 3, "Action"), ("reaction", 1, "Réaction")]
    assert economy["movement"]["costs_action"] is True and economy["time"]["units"]["round"]["seconds"] == 6
    resolution = client.get(f"/api/v1/editions/{SF}/module/resolution", params={"lang": "fr"}).json()["data"]["data"]
    kernel = resolution["kernel"]
    assert kernel["degrees"] == ["critical_failure", "failure", "success", "critical_success"]
    assert kernel["critical_margin"] == 10 and list(kernel["modes"]) == ["normal"]
    assert kernel["natural_results"]["attack_roll"] == {"20": "degree_up", "1": "degree_down"}
    labels = resolution["labels"]
    assert [labels[d] for d in kernel["degrees"]] == ["Échec critique", "Échec", "Succès", "Succès critique"]
    assert "advantage" not in labels and "disadvantage" not in labels
    five = client.get("/api/v1/editions/dnd5e-srd-5.2.1/module/resolution").json()["data"]["data"]["kernel"]
    assert five["degrees"] == ["failure", "success"] and "advantage" in five["modes"]  # la 5e ne change pas


@pytest.mark.parametrize("die, modifier, degree", [
    (15, 5, "success"),             # 20 contre DD 20
    (14, 5, "failure"),             # 19
    (6, 5, "failure"),              # 11 : DD - 9
    (5, 5, "critical_failure"),     # 10 : raté de 10
    (20, 10, "critical_success"),   # 30 : DD + 10
    (19, 10, "success"),            # 29
    (20, -10, "failure"),           # 10, critique raté, mais le 20 naturel remonte d'un cran
    (1, 30, "success"),             # 31 : succès critique, le 1 naturel le ramène à un succès
    (1, 0, "critical_failure"),     # 1 : déjà au plus bas
])
def test_four_degrees_of_success(client, die, modifier, degree):
    effect = check(client, die, modifier=modifier)
    assert effect["degree"] == degree and effect["mode"] == "normal" and effect["dice"] == [die]
    assert effect["success"] is (degree in ("success", "critical_success"))
    assert effect["critical"] is (degree == "critical_success")


def test_typed_bonuses_keep_the_best_of_each_type(client):
    effect = check(client, 10, modifier=0, bonuses=[
        {"source": "aid", "value": 1, "type": "circumstance"}, {"source": "cover", "value": 2, "type": "circumstance"},
        {"source": "heroism", "value": 1, "type": "status"}, {"source": "frightened", "value": -2, "type": "status"},
        {"source": "sickened", "value": -1, "type": "status"}, {"source": "untyped", "value": -1}])
    applied = {(b["source"], b.get("applied")) for b in effect["modifier_breakdown"]}
    assert ("aid", False) in applied and ("cover", True) in applied and ("sickened", False) in applied
    assert effect["modifier"] == 0 + 2 + 1 - 2 - 1 and effect["total"] == 10


def test_advantage_is_refused(client):
    for extra in ({"advantage": ["flanking"]}, {"roll_mode": "advantage"}, {"disadvantage": ["prone"]}):
        action = {"kind": "ability_check", "ability": "dex", "dc": 15, "rollers": [{"creature": "pc-1", "modifier": 3}], **extra}
        response = resolve(client, action)
        assert response.status_code == 422, response.text


def test_attack_saving_throw_and_referrals(client):
    attack = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 9}], "target": "foe", "label": "Tir de laser"}
    pending = resolve(client, attack).json()["data"]
    assert pending["outcome"] == "roll_required" and pending["rolls"][0]["dice"] == {"count": 1, "faces": 20, "keep": "single"}
    hit = resolve(client, attack, [{"id": "attack_roll:pc-1", "dice": [19]}]).json()["data"]
    assert hit["effects"][0]["degree"] == "critical_success" and hit["events"][0]["critical"] is True
    save = {"kind": "saving_throw", "ability": "reflex", "dc": "trained", "rollers": ["pc-1"]}
    creatures = [{"id": "pc-1", "saving_throws": {"reflex": 7}}]
    data = resolve(client, save, [{"id": "saving_throw:pc-1", "dice": [8]}], creatures=creatures).json()["data"]
    assert data["effects"][0]["target"] == {"kind": "dc", "value": 15, "label": "trained"} and data["effects"][0]["degree"] == "success"
    # Une caractéristique de la 5e n'est pas une sauvegarde de Starfinder ; un état sans recette renvoie au MJ.
    assert resolve(client, {**save, "ability": "dex"}, creatures=creatures).status_code == 422
    frightened = [{"id": "pc-1", "saving_throws": {"reflex": 7}, "conditions": [{"id": "blinded"}]}]
    referral = resolve(client, save, creatures=frightened).json()["data"]
    assert referral["outcome"] == "gm_referral" and referral["referral"]["reason"] == "condition_not_encoded"
    skill = {"kind": "ability_check", "ability": "int", "skill": "computers", "dc": 20, "rollers": ["pc-1"]}
    missing = resolve(client, skill).json()["data"]
    assert missing["outcome"] == "gm_referral" and missing["referral"]["missing"] == ["action.rollers[pc-1].modifier"]
    unsupported = resolve(client, {"kind": "group_check", "ability": "dex", "dc": 10, "rollers": ["pc-1", "foe"]}).json()["data"]
    assert unsupported["outcome"] == "gm_referral" and unsupported["referral"]["reason"] == "unsupported_action"


def test_imported_conditions_actions_and_skills(client):
    conditions = client.get(f"/api/v1/editions/{SF}/resolution/conditions", params={"lang": "fr"}).json()["data"]
    by_id = {c["id"]: c for c in conditions["conditions"]}
    assert len(by_id) == 45 and {"condition/off-guard", "condition/glitching", "condition/untethered"} <= set(by_id)
    assert by_id["condition/blinded"]["status"] == "text_only" and by_id["condition/blinded"]["executable"] is False
    assert by_id["condition/frightened"]["status"] == "validated" and by_id["condition/frightened"]["executable"] is True
    assert by_id["condition/frightened"]["name"] == "Frightened"  # texte anglais seulement, aussi en français
    assert "status penalty" in by_id["condition/frightened"]["text_md"]
    assert [a["name"] for a in conditions["abilities"]][0] == "Force"
    strike = client.get(f"/api/v1/editions/{SF}/entities/action/strike", params={"lang": "fr"}).json()["data"]
    assert strike["data"] == {"category": "basic", "cost": "1", "traits": ["attack"]}
    assert "**Critical Success**" in strike["text_md"] and "@UUID" not in strike["text_md"]
    skills = client.get(f"/api/v1/editions/{SF}/module/abilities_skills", params={"lang": "fr"}).json()["data"]["data"]
    assert {"computers", "piloting"} <= {s["id"] for s in skills["skills"]} and len(skills["skills"]) == 18
    assert skills["saves"] == ["fortitude", "reflex", "will"] and skills["labels"]["will"] == "Volonté"


def test_no_foundry_markup_left_in_imported_data(client):
    for typ in ("condition", "action"):
        items = client.get(f"/api/v1/editions/{SF}/entities", params={"type": typ, "limit": 200}).json()["items"]
        assert len(items) == {"condition": 45, "action": 104}[typ]
        for item in items:
            entity = client.get(f"/api/v1/editions/{SF}/entities/{item['id']}").json()["data"]
            leftover = re.search(r"\[\[/|@[A-Za-z]+\[|\]\]\{|</?[a-z]+[ >/]", entity["text_md"])
            assert leftover is None, (item["id"], leftover and leftover.group(0))
    stunt = client.get(f"/api/v1/editions/{SF}/entities/action/stunt").json()["data"]["text_md"]
    assert "| Stunt | Penalty | Benefit |\n|---|---|---|\n| Back Off | –1 |" in stunt


def test_foundry_markup_and_reserved_material():
    html = ("<p>You become @UUID[Compendium.sf2e.conditions.Item.Stunned]{Stunned 1} and attempt a "
            "@Check[fortitude|dc:20]. Deal @Damage[2d6[fire]] damage.</p><hr /><p><strong>Success</strong> Fine.</p>"
            "<ul><li>One</li><li>Two</li></ul>")
    assert to_markdown(html) == ("You become Stunned 1 and attempt a DC 20 fortitude. Deal 2d6 fire damage.\n\n---\n\n"
                                 "**Success** Fine.\n\n- One\n- Two")
    assert to_markdown("<p>Attempt an [[/act climb]]{Athletics} check, or [[/act trip]]. Regain [[/r 4d8[healing] #Treat Wounds]] "
                       "or [[/r (2d6+1)[fire]]]{2d6+1 fire}.</p>") == (
        "Attempt an Athletics check, or Trip. Regain 4d8 or 2d6+1 fire.")
    assert to_markdown("<table><tr><th><p>Task</p></th><th>DC</th></tr><tr><td>Climb</td><td>15</td></tr></table>"
                       "<ul><li><p><strong>Trained</strong> rope</p></li></ul>") == (
        "| Task | DC |\n|---|---|\n| Climb | 15 |\n\n- **Trained** rope")
    text, removed = drop_reserved("Rules stay. Visit the Pact Worlds today. Drift is a stunt name.\n\nOther block.")
    assert text == "Rules stay. Drift is a stunt name.\n\nOther block." and removed == ["Visit the Pact Worlds today."]
    assert reserved_terms("The diaspora worm attempts a Shirren-eye shot.") == ["Shirren", "diaspora"]
    assert reserved_terms("Akitonian revelers and kasathans; the vast majority.") == ["Akitonian", "kasathans"]


def test_no_reserved_material_in_published_data():
    """Aucun terme réservé, quelle que soit sa casse, dans les données publiées : noms, frappes et textes compris."""
    data = Path(__file__).resolve().parent.parent / "data" / "sf2e" / "player-core"
    for path in [*data.glob("entities/*.json"), *data.glob("resolution_versions/*.json")]:
        assert reserved_terms(path.read_text(encoding="utf-8")) == [], path.name


def test_web_pages_show_the_orc_notice(client):
    home = client.get("/", params={"lang": "fr"})
    assert home.status_code == 200 and "Starfinder seconde édition" in home.text and "CC-BY-4.0, ORC" in home.text
    for path in (f"/{SF}", f"/{SF}/condition", f"/{SF}/action/strike", f"/{SF}/s/conditions"):
        for lang in ("fr", "en"):
            page = client.get(path, params={"lang": lang})
            assert page.status_code == 200, (path, lang)
            assert "TX 9-307-067" in page.text and "ORC" in page.text, (path, lang)
            assert ("Texte des règles en anglais seulement" in page.text) is (lang == "fr"), (path, lang)
    assert "anglais seulement" not in client.get("/dnd5e-srd-5.2.1", params={"lang": "fr"}).text


ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
CREATION_TYPES = {"ancestry": 2, "heritage": 7, "background": 35, "class": 6, "feature": 68, "feat": 77, "armor": 13,
                  "weapon": 71}


def test_character_creation_facet_refers_to_imported_entries(client):
    """YVE-505 : la facette de création ne cite que des entrées importées, chacune avec son nom anglais."""
    facet = client.get(f"/api/v1/editions/{SF}/module/character_creation", params={"lang": "fr"}).json()["data"]["data"]
    assert facet["level"] == 1 and [s["id"] for s in facet["steps"]][:4] == ["ancestry", "heritage", "background", "class"]
    assert [r["bonus"] for r in facet["ranks"]] == [0, 2, 4, 6, 8] and facet["statistics"]["initiative"]["statistic"] == "perception"
    assert set(facet["ancestries"]) == {"ancestry/android", "ancestry/human"}
    assert set(facet["classes"]) == {f"class/{c}" for c in ("envoy", "mystic", "operative", "solarian", "soldier", "witchwarper")}
    soldier = facet["classes"]["class/soldier"]
    assert soldier["hp"] == 10 and soldier["key_attributes"] == ["con"] and soldier["perception"] == 1
    assert soldier["saves"] == {"fortitude": 2, "reflex": 1, "will": 2} and soldier["options"]["fightingStyle"]["options"]
    human = facet["ancestries"]["ancestry/human"]
    assert (human["hp"], human["speed"], human["flaws"]) == (8, 25, []) and human["boosts"] == [list(ABILITIES)] * 2
    refs = set()
    for group in ("ancestries", "heritages", "backgrounds", "classes", "features", "feats", "armor", "weapons"):
        for ref, value in facet[group].items():
            refs |= {ref, *value.get("grants", []), *value.get("feats", []), *value.get("heritages", []),
                     *value.get("features", [])}
            refs |= {o for option in value.get("options", {}).values() for o in option["options"]}
            assert set(value.get("affects", [])) <= {"perception", "speed", "hp", "ac", "saves", "skills", "*"}, ref
    assert refs <= set(facet["names"])
    for ref in sorted(refs):
        entity = client.get(f"/api/v1/editions/{SF}/entities/{ref}").json()["data"]
        assert entity["name"] == facet["names"][ref], ref


def test_creation_reference_is_filtered_and_clean(client):
    """Référence de création : anglais seul, sans balisage Foundry ni terme réservé (relecture entrée par entrée)."""
    from rpg_rules.ingest.foundry import reserved_terms

    for typ, count in CREATION_TYPES.items():
        items = client.get(f"/api/v1/editions/{SF}/entities", params={"type": typ, "limit": 200}).json()["items"]
        assert len(items) == count, typ
        for item in items:
            entity = client.get(f"/api/v1/editions/{SF}/entities/{item['id']}").json()["data"]
            leftover = re.search(r"\[\[/|@[A-Za-z]+\[|\]\]\{|</?[a-z]+[ >/]", entity["text_md"])
            assert leftover is None, (item["id"], leftover and leftover.group(0))
            assert not reserved_terms(entity["name"] + "\n" + entity["text_md"]), item["id"]
    for ref in ("ancestry/vesk", "ancestry/ysoki", "background/disciple", "armor/skyfire-armor", "weapon/doshko",
                "weapon/shirren-eye-rifle", "weapon/puzzleblade", "feature/gap-influenced"):
        assert client.get(f"/api/v1/editions/{SF}/entities/{ref}").status_code == 404, ref


# Peuples de l'univers : ascendances du paquet `packs/sf2e/ancestries` hors noms communs (liste tenue ici, à part du
# filtre de l'import, pour qu'une erreur du filtre ne se cache pas derrière elle-même).
SETTING_PEOPLES = (
    "Astrazoan", "Atraxid", "Bantrid", "Barathu", "Binnaquid", "Brenneri", "Contemplative", "Copaxi", "Dragonkin",
    "Elebrian", "Entu Colony", "Fonqugon", "Formian", "G'folian", "Gnarefuroid", "Hardor", "Ijtikri", "Ikeshti",
    "Izalguun", "Kalo", "Kasatha", "Khizar", "Lashunta", "Leshy", "Living Hologram", "Madrosarai", "Maraquoi", "Mecenaic",
    "Moyishuu", "Novian", "Nuar", "Ord", "Orocoran", "Osharu", "Pahtra", "Phasorq", "Raxilite", "Ryphorian", "SRO",
    "Sarcesian", "Shirren", "Shobhad", "Skittermander", "Talphi", "Trox", "Urog", "Verthani", "Vesk", "Vlaka",
    "Vulkarisu", "Worlanisi", "Ysoki")


def test_creation_reference_names_no_people_of_the_setting(client):
    """Revue YVE-505 : ni nom, ni texte, ni trait de la référence de création ne cite un peuple de l'univers, une
    entrée écartée ou AbadarCorp (filtre insensible à la casse, adjectifs compris : kasathan)."""
    terms = [re.escape(t) for t in SETTING_PEOPLES] + [re.escape(t.replace(" ", "-").replace("'", "").lower())
                                                       for t in SETTING_PEOPLES] + ["AbadarCorp", "Gap Influenced", "doshko"]
    pattern = re.compile(r"\b(" + "|".join(terms) + r")(s|n|ns|an|ans)?\b", re.I)
    for typ in CREATION_TYPES:
        items = client.get(f"/api/v1/editions/{SF}/entities", params={"type": typ, "limit": 200}).json()["items"]
        for item in items:
            entity = client.get(f"/api/v1/editions/{SF}/entities/{item['id']}").json()["data"]
            found = pattern.search(json.dumps([entity["name"], entity["text_md"], entity["data"]], ensure_ascii=False))
            assert found is None, (item["id"], found and found.group(0))
    facet = client.get(f"/api/v1/editions/{SF}/module/character_creation").json()["data"]["data"]
    assert facet["armor"]["armor/aegis-series"].items() >= {"check_penalty": -3, "strength": 3, "flexible": False}.items()


def test_rules_on_the_class_itself_are_not_dropped(client):
    """Revue YVE-505 : la classe Envoy porte elle-même un choix de compétence (Deception, Diplomacy ou Intimidation) ;
    la facette le dit, pour que la fiche ne montre pas ses compétences comme calculées."""
    facet = client.get(f"/api/v1/editions/{SF}/module/character_creation").json()["data"]["data"]
    assert "skills" in facet["classes"]["class/envoy"]["affects"]
    assert "affects" not in facet["classes"]["class/soldier"]
