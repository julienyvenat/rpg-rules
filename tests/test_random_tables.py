"""Tables aléatoires (CDC Tables aléatoires, lot 0) : paquet 1.10.0, tables de base, action `roll_table`."""
import asyncio
import json
import time
from collections import Counter

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.engine.package import load_packages
from rpg_rules.ingest.random_tables_package import build_random_tables_package
from .test_core_api import EDITION, client, repo, service_db  # noqa: F401
from .test_resolution import PACKAGE_1_9_0, PACKAGE_1_10_0, PACKAGE_1_12_0, request, resolve
from .test_spells import SRD

BASE = f"/api/v1/editions/{EDITION}/resolution/random-tables"


def load(name):
    return json.loads((SRD / name).read_text(encoding="utf-8"))


def roll(client, status=200, lang="en", rolls=None, **action):
    data = resolve(client, request({"kind": "roll_table", **action}, rolls=rolls), lang=lang, status=status)
    return data["data"] if status == 200 else data


def drawn(data):
    assert data["outcome"] == "effects", data
    [effect] = data["effects"]
    assert effect["brick"] == "outcome.table_roll"
    return effect


def table(tid, rows, **extra):
    return {"id": tid, "name": {"en": tid, "fr": tid}, "rows": rows, **extra}


WEIGHTED = table("codex:random_table/rumors", [{"id": "a", "label": {"en": "A", "fr": "A"}, "weight": 1},
                                               {"id": "b", "label": {"en": "B", "fr": "B"}, "weight": 3},
                                               {"id": "c", "label": {"en": "C", "fr": "C"}, "weight": 6}],
                 category="rumor")


# Paquet --------------------------------------------------------------------------------------------------------------

def test_package_1_10_0_is_reproducible_and_sealed():
    published = load("resolution_versions/1.10.0.json")
    package = load_packages(DEFAULT_DATA)[EDITION]["1.10.0"]
    assert package["sha256"] == published["sha256"] == PACKAGE_1_10_0
    base = load("resolution_versions/1.9.0.json")
    assert base["sha256"] == PACKAGE_1_9_0
    sections = {s["id"]: s for s in load("sections.json")}
    rebuilt = build_random_tables_package(base, sections, load("entities/monster.json"), load("entities/magic_item.json"))
    assert {k: v for k, v in published.items() if k != "sha256"} == rebuilt
    assert published["recipes"] == base["recipes"] and published["heights"] == base["heights"]
    spec = package["random_tables"]
    # SRD « XP Budget per Character » : niveau 1 et 20, difficulté faible, modérée, élevée.
    assert spec["xp_budget"]["1"] == [50, 75, 100] and spec["xp_budget"]["20"] == [6400, 13200, 22000]
    trinkets = spec["tables"]["random_table/trinkets"]
    assert trinkets["dice"] == {"count": 1, "faces": 100} and len(trinkets["rows"]) == 100
    assert trinkets["rows"][-1]["label"]["fr"] == "Urne métallique renfermant les cendres d’un héros"
    assert trinkets["status"] == "validated" and spec["tables"]["random_table/encounters-forest"]["status"] == "proposed"
    # Tables de base : uniquement des monstres et objets du SRD.
    monsters = {m["id"] for m in load("entities/monster.json")}
    items = {i["id"]: i["data"]["rarity"] for i in load("entities/magic_item.json")}
    for found in spec["tables"].values():
        assert found["origin"] == "rules"
        for row in found["rows"]:
            assert "ref" not in row or row["ref"] in monsters or row["ref"] in items
            assert set(row["label"]) == {"en", "fr"}
    assert {items[r["ref"]] for r in spec["tables"]["random_table/magic-items-rare"]["rows"]} == {"rare"}


# Tirage pondéré, plages de dés, renvois (TA-4, TA-8) -----------------------------------------------------------------

def test_weighted_roll_follows_the_weights_with_a_fixed_seed(client):
    counts = Counter(drawn(roll(client, table=WEIGHTED, seed=seed))["result"]["row"] for seed in range(600))
    # Poids 1, 3, 6 sur 10 : 60, 180, 360 attendus sur 600 tirages (graine fixe, résultat reproductible).
    assert 35 <= counts["a"] <= 85 and 145 <= counts["b"] <= 215 and 320 <= counts["c"] <= 400
    first = drawn(roll(client, table=WEIGHTED, seed=7))
    assert drawn(roll(client, table=WEIGHTED, seed=7)) == first and first["context"]["seed"] == 7


def test_weighted_roll_maps_each_face_of_the_die(client):
    """Sans graine, la table lance le dé (d10 = somme des poids) ; chaque face donne la ligne de son poids."""
    pending = roll(client, table=WEIGHTED)
    assert pending["outcome"] == "roll_required"
    assert pending["rolls"] == [{"id": "table_roll:0", "table": WEIGHTED["id"],
                                 "dice": {"count": 1, "faces": 10, "keep": "single"}, "rules": []}]
    rows = [drawn(roll(client, table=WEIGHTED, rolls=[{"id": "table_roll:0", "dice": [v]}]))["result"]["row"]
            for v in range(1, 11)]
    assert rows == ["a"] + ["b"] * 3 + ["c"] * 6
    roll(client, table=WEIGHTED, rolls=[{"id": "table_roll:0", "dice": [11]}], status=422)
    roll(client, table=WEIGHTED, rolls=[{"id": "table_roll:1", "dice": [1]}], status=422)
    roll(client, table=WEIGHTED, seed=1, rolls=[{"id": "table_roll:0", "dice": [1]}], status=422)


def test_trinkets_use_the_d100_ranges_of_the_srd(client):
    pending = roll(client, table="random_table/trinkets")
    assert pending["rolls"][0]["dice"]["faces"] == 100
    effect = drawn(roll(client, lang="fr", table="random_table/trinkets", rolls=[{"id": "table_roll:0", "dice": [1]}]))
    assert effect["result"] == {"table": "random_table/trinkets", "row": "1", "label": "Main momifiée de gobelin"}
    assert effect["steps"][0]["die"] == {"faces": 100, "value": 1} and effect["name"] == "Babioles"
    last = drawn(roll(client, table="random_table/trinkets", rolls=[{"id": "table_roll:0", "dice": [100]}]))
    assert last["result"]["label"] == "A metal urn containing the ashes of a hero"
    dice = table("d6", [{"id": "low", "label": {"en": "low"}, "range": [1, 2]}, {"id": "high", "label": {"en": "high"}, "range": [3, 6]}],
                 dice={"count": 1, "faces": 6})
    assert [drawn(roll(client, table=dice, rolls=[{"id": "table_roll:0", "dice": [v]}]))["result"]["row"]
            for v in range(1, 7)] == ["low"] * 2 + ["high"] * 4
    for rows in ([{"id": "a", "label": {"en": "a"}, "range": [1, 2]}, {"id": "b", "label": {"en": "b"}, "range": [4, 6]}],
                 [{"id": "a", "label": {"en": "a"}, "range": [1, 3]}, {"id": "b", "label": {"en": "b"}, "range": [3, 6]}],
                 [{"id": "a", "label": {"en": "a"}, "range": [1, 6]}, {"id": "b", "label": {"en": "b"}, "weight": 2}]):
        roll(client, table=table("bad", rows, dice={"count": 1, "faces": 6}), seed=1, status=422)
    roll(client, table=table("bad", [{"id": "a", "label": {"en": "a"}, "range": [1, 6]}]), seed=1, status=422)


def test_linked_table_is_drawn_in_turn(client):
    treasure = table("treasure", [{"id": "gems", "label": {"en": "Gems"}, "table": "gems", "weight": 1}], category="loot")
    gems = table("gems", [{"id": "ruby", "label": {"en": "Ruby"}, "weight": 1}, {"id": "jade", "label": {"en": "Jade"}, "weight": 1}])
    first = roll(client, table=treasure, tables=[gems])
    assert [r["id"] for r in first["rolls"]] == ["table_roll:0"]
    second = roll(client, table=treasure, tables=[gems], rolls=[{"id": "table_roll:0", "dice": [1]}])
    assert second["outcome"] == "roll_required" and second["rolls"][0]["id"] == "table_roll:1"
    assert second["rolls"][0]["dice"]["faces"] == 2 and second["rolls"][0]["table"] == "gems"
    effect = drawn(roll(client, table=treasure, tables=[gems], rolls=[{"id": "table_roll:0", "dice": [1]},
                                                                       {"id": "table_roll:1", "dice": [2]}]))
    assert [s["table"] for s in effect["steps"]] == ["treasure", "gems"] and effect["result"]["row"] == "jade"
    # Renvoi vers une table de base : une table du MJ peut tirer dans les babioles.
    linked = table("pockets", [{"id": "t", "label": {"en": "Trinket"}, "table": "rules:random_table/trinkets"}])
    assert drawn(roll(client, table=linked, seed=3))["steps"][1]["table"] == "random_table/trinkets"


def test_link_cycle_unknown_table_and_depth_are_refused(client):
    a = table("a", [{"id": "to-b", "table": "b"}])
    b = table("b", [{"id": "to-a", "table": "a"}])
    roll(client, table=a, tables=[b], seed=1, status=422)
    roll(client, table=table("self", [{"id": "x", "table": "self"}]), seed=1, status=422)
    roll(client, table=table("lost", [{"id": "x", "table": "nowhere"}]), seed=1, status=422)
    chain = [table(f"t{i}", [{"id": "next", "table": f"t{i + 1}"}]) for i in range(6)] + [table("t6", [{"id": "end", "label": {"en": "end"}}])]
    roll(client, table=chain[0], tables=chain[1:], seed=1, status=422)
    assert len(drawn(roll(client, table=chain[1], tables=chain[2:], seed=1))["steps"]) == 6
    roll(client, table=WEIGHTED, tables=[WEIGHTED], seed=1, status=422)
    # Chaque table liée n'est vérifiée qu'une fois, même renvoyée par toutes les lignes de la précédente.
    wide = [table(f"w{i}", [{"id": f"r{j}", "table": f"w{i + 1}"} for j in range(1000)]) for i in range(5)]
    started = time.perf_counter()
    drawn(roll(client, table=wide[0], tables=wide[1:] + [table("w5", [{"id": "end", "label": {"en": "end"}}])], seed=1))
    assert time.perf_counter() - started < 1
    roll(client, table=table("t", [{"id": "x", "label": {"en": "x"}}, {"id": "x", "label": {"en": "y"}}]), seed=1, status=422)


# Niveau du groupe (TA-9) ---------------------------------------------------------------------------------------------

def test_encounter_respects_the_party_level(client):
    """Budget du SRD : chaque rencontre tient dans le budget du groupe et en dépense au moins la moitié."""
    spec = load("resolution_versions/1.10.0.json")["random_tables"]
    xp = {m["id"]: m["data"]["xp"] for m in load("entities/monster.json")}
    for level, size, difficulty in ((1, 4, "moderate"), (5, 4, "high"), (12, 5, "low"), (20, 4, "moderate")):
        budget = spec["xp_budget"][str(level)][["low", "moderate", "high"].index(difficulty)] * size
        for seed in range(40):
            effect = drawn(roll(client, table="random_table/encounters-forest", seed=seed,
                                party={"level": level, "size": size}, difficulty=difficulty))
            result = effect["result"]
            assert result["xp"] == xp[result["ref"]] * result["count"] and budget / 2 <= result["xp"] <= budget
            assert 1 <= result["count"] <= 2 * size
            assert effect["context"] == {"party": {"level": level, "size": size}, "difficulty": difficulty,
                                         "budget_xp": budget, "seed": seed}
    low = drawn(roll(client, table="random_table/encounters-forest", seed=1, party={"level": 1}))
    assert low["context"]["party"] == {"level": 1, "size": 4} and low["context"]["difficulty"] == "moderate"
    filtered = {f["row"] for f in low["steps"][0]["filtered"]}
    assert {"ancient-green-dragon", "badger"} <= filtered and low["result"]["row"] not in filtered
    assert low["steps"][0]["eligible"] + len(filtered) == 42


def test_encounter_and_treasure_need_the_party(client):
    data = roll(client, table="random_table/encounters-forest", seed=1)
    assert data["outcome"] == "gm_referral" and data["referral"]["reason"] == "insufficient_context"
    assert data["referral"]["missing"] == ["action.party"]
    assert roll(client, table="random_table/treasure", seed=1)["referral"]["reason"] == "insufficient_context"
    proposed = roll(client, table="random_table/encounters-forest", seed=1, party={"level": 3})
    assert proposed["notes"][0]["code"] == "rule_not_validated"
    assert {r["ref"] for r in proposed["notes"][0]["rules"]} == {"rule:random_encounters"}


def test_treasure_follows_the_party_level(client):
    for level, rarities in ((2, {"common", "uncommon"}), (8, {"uncommon", "rare"}), (18, {"very_rare", "legendary"})):
        found = set()
        for seed in range(60):
            effect = drawn(roll(client, table="random_table/treasure", seed=seed, party={"level": level}))
            assert len(effect["steps"]) == 2
            target = effect["steps"][1]["table"]
            if target != "random_table/trinkets":
                found.add(target.removeprefix("random_table/magic-items-").replace("-", "_"))
        assert found == rarities


# Table vide ou filtrée : rien n'est tiré --------------------------------------------------------------------------------

def test_empty_or_filtered_table_warns_the_gm_and_draws_nothing(client):
    empty = roll(client, table=table("empty", []), seed=1)
    assert empty["outcome"] == "gm_referral" and empty["referral"]["reason"] == "table_empty"
    assert empty["referral"]["table"] == "empty" and "effects" not in empty
    elite = table("elite", [{"id": "x", "label": {"en": "x"}, "levels": {"min": 15, "max": 20}}])
    filtered = roll(client, table=elite, seed=1, party={"level": 3})
    assert filtered["referral"]["reason"] == "table_filtered"
    assert filtered["referral"]["filtered"] == [{"row": "x", "reason": "party_level"}]
    # Groupe trop puissant pour toute la table : aucune rencontre n'est forcée.
    weak = table("weak", [{"id": "rat", "ref": "rules:monster/rat", "weight": 1}], category="encounter")
    assert roll(client, table=weak, seed=1, party={"level": 20})["referral"]["reason"] == "table_filtered"
    # Renvoi vers une table vide : le MJ est prévenu, rien n'est tiré.
    linked = table("linked", [{"id": "x", "table": "empty"}])
    data = roll(client, table=linked, tables=[table("empty", [])], seed=1)
    assert data["referral"] == {**data["referral"], "reason": "table_empty", "table": "empty"}


# Choix du MJ et relance (TA-10) ----------------------------------------------------------------------------------------

def test_gm_choice_and_reroll_are_marked(client):
    chosen = drawn(roll(client, table=WEIGHTED, choose="a"))
    assert chosen["mode"] == "choice" and chosen["steps"][0]["chosen"] is True and chosen["steps"][0]["die"] is None
    assert chosen["result"]["row"] == "a" and chosen["used"] is False and chosen["shown"] is False
    roll(client, table=WEIGHTED, choose="zzz", status=422)
    elite = table("elite", [{"id": "x", "label": {"en": "x"}, "levels": {"min": 15, "max": 20}},
                            {"id": "y", "label": {"en": "y"}}])
    roll(client, table=elite, choose="x", party={"level": 3}, status=422)
    first = roll(client, table=WEIGHTED, seed=5)
    again = drawn(roll(client, table=WEIGHTED, seed=6, reroll_of=first["request_digest"]))
    assert again["mode"] == "reroll" and again["reroll_of"] == first["request_digest"]
    assert drawn(first)["mode"] == "roll" and drawn(first)["reroll_of"] is None


def test_journal_entry_fields_and_speed(client):
    started = time.perf_counter()
    effect = drawn(roll(client, table="random_table/treasure", seed=11, party={"level": 6, "size": 5}))
    assert time.perf_counter() - started < 1
    assert set(effect) == {"brick", "table", "name", "category", "mode", "reroll_of", "steps", "result", "context",
                           "used", "shown"}
    assert effect["category"] == "loot" and effect["result"] == effect["steps"][-1]["row"]


# Lecture des tables de base (TA-1) et versions ------------------------------------------------------------------------

def test_base_tables_are_listed_and_read_in_both_languages(client):
    listed = client.get(BASE, params={"lang": "fr"}).json()["data"]
    ids = {t["id"] for t in listed["tables"]}
    assert {"random_table/trinkets", "random_table/treasure", "random_table/encounters-swamp",
            "random_table/magic-items-legendary"} <= ids and len(ids) == 17
    forest = next(t for t in listed["tables"] if t["id"] == "random_table/encounters-forest")
    assert forest == {"id": "random_table/encounters-forest", "name": "Rencontres en forêt", "category": "encounter",
                      "origin": "rules", "status": "proposed", "environment": "forest", "rows": 42}
    loot = client.get(BASE, params={"category": "loot"}).json()["data"]["tables"]
    assert {t["category"] for t in loot} == {"loot"} and len(loot) == 7
    one = client.get(f"{BASE}/trinkets", params={"lang": "fr"}).json()["data"]
    assert one["rows"][0] == {"id": "1", "range": [1, 1], "label": "Main momifiée de gobelin"}
    assert one["rule"]["title"] == "Babioles"
    assert client.get(f"{BASE}/random_table/treasure").json()["data"]["rule"]["source"].startswith("rpg-rules")
    assert client.get(f"{BASE}/nowhere").status_code == 404
    assert client.get(BASE, params={"version": "1.9.0"}).status_code == 404


def test_older_package_does_not_roll_tables(client):
    data = resolve(client, {**request({"kind": "roll_table", "table": WEIGHTED, "seed": 1}), "catalog_version": "1.9.0"})["data"]
    assert data["outcome"] == "gm_referral" and data["referral"]["reason"] == "unsupported_action"
    assert drawn(roll(client, table=WEIGHTED, seed=1))["table"] == WEIGHTED["id"]
    assert roll(client, table=WEIGHTED, seed=1)["catalog"] == {"version": "1.12.0", "sha256": PACKAGE_1_12_0}


def test_rest_and_mcp_give_the_same_draw_and_tables(client):
    body = request({"kind": "roll_table", "table": "random_table/encounters-swamp", "seed": 4, "party": {"level": 4}})

    async def check():
        server = client.app.state.mcp
        answer = await server.call_tool("resolve_action", {"request": body, "lang": "fr"})
        assert not answer.is_error and answer.structured_content == resolve(client, body, lang="fr")
        one = await server.call_tool("get_random_table", {"table": "trinkets", "lang": "fr"})
        assert one.structured_content == client.get(f"{BASE}/trinkets", params={"lang": "fr"}).json()
        listed = await server.call_tool("list_random_tables", {"category": "encounter"})
        assert listed.structured_content == client.get(BASE, params={"category": "encounter"}).json()
        missing = await server.call_tool("get_random_table", {"table": "nowhere"})
        assert missing.is_error and missing.structured_content["error"]["code"] == "not_found"
    asyncio.run(check())


def test_reroll_with_the_same_seed_draws_again_and_codex_origin_reaches_the_log(client):
    """Retours de revue : une relance avec la même graine retire le dé ; origine et statut d'une table d'univers suivent."""
    changed = 0
    for seed in range(20):
        first = drawn(roll(client, table=WEIGHTED, seed=seed))
        again = drawn(roll(client, table=WEIGHTED, seed=seed, reroll_of="sha256:x"))
        assert again == drawn(roll(client, table=WEIGHTED, seed=seed, reroll_of="sha256:x"))  # toujours reproductible
        changed += first["steps"][0]["die"]["value"] != again["steps"][0]["die"]["value"]
    assert changed >= 15
    ai = drawn(roll(client, table={**WEIGHTED, "origin": "ai", "status": "proposed"}, seed=1))
    assert (ai["steps"][0]["origin"], ai["steps"][0]["status"]) == ("ai", "proposed")
    assert drawn(roll(client, table=WEIGHTED, seed=1))["steps"][0]["origin"] == "caller"
    roll(client, table={**WEIGHTED, "origin": "rules"}, seed=1, status=422)
    roll(client, table={**WEIGHTED, "name": {"fr": "x" * 201}}, seed=1, status=422)


# Lignes des joueurs (TA-9, lot 4) : une ligne d'un thème interdit n'est jamais tirée --------------------------------------

THEMED = table("codex:random-table/cellar", [
    {"id": "rats", "label": {"en": "Rats", "fr": "Des rats"}, "weight": 3},
    {"id": "spiders", "label": {"en": "Spiders", "fr": "Des araignées"}, "weight": 5, "themes": ["spiders-insects"]},
    {"id": "jailer", "label": {"en": "A jailer", "fr": "Un geôlier"}, "weight": 2, "themes": ["torture", "confinement"]},
    {"id": "dust", "label": {"en": "Dust", "fr": "De la poussière"}, "weight": 1}], category="encounter")


def test_a_row_on_a_player_line_is_never_drawn(client):
    seen = Counter()
    for seed in range(300):
        effect = drawn(roll(client, table=THEMED, seed=seed, lines=["spiders-insects", "torture"]))
        seen[effect["result"]["row"]] += 1
        step = effect["steps"][0]
        assert step["die"]["faces"] == 4 and step["eligible"] == 2
        assert step["filtered"] == [{"row": "spiders", "reason": "player_line"}, {"row": "jailer", "reason": "player_line"}]
    assert set(seen) == {"rats", "dust"} and seen["rats"] > seen["dust"]
    # Le dé donné par la table de jeu ne couvre que les lignes restantes ; sans ligne, toute la table reste en jeu.
    pending = roll(client, table=THEMED, lines=["spiders-insects"])
    assert pending["rolls"][0]["dice"]["faces"] == 6
    assert drawn(roll(client, table=THEMED, lines=["spiders-insects"], rolls=[{"id": "table_roll:0", "dice": [5]}]))["result"]["row"] == "jailer"
    assert {drawn(roll(client, table=THEMED, seed=s))["result"]["row"] for s in range(60)} == {"rats", "spiders", "jailer", "dust"}
    # Un thème des lignes absent de la table ne change rien ; les thèmes des lignes ne sont pas recopiés au journal.
    free = drawn(roll(client, table=THEMED, seed=7, lines=["gore"]))
    assert free["steps"][0]["filtered"] == [] and free["steps"][0]["die"]["faces"] == 11
    assert "gore" not in json.dumps(free)


def test_ranged_table_and_gm_choice_respect_the_lines(client):
    ranged = table("codex:random-table/night", [
        {"id": "owl", "label": {"en": "An owl"}, "range": [1, 3]},
        {"id": "body", "label": {"en": "A body"}, "range": [4, 6], "themes": ["gore"]}], dice={"count": 1, "faces": 6})
    for seed in range(40):
        effect = drawn(roll(client, table=ranged, seed=seed, lines=["gore"]))
        assert effect["result"]["row"] == "owl" and effect["steps"][0]["die"]["faces"] == 3
    roll(client, table=ranged, choose="body", lines=["gore"], status=422)
    assert drawn(roll(client, table=ranged, choose="owl", lines=["gore"]))["result"]["row"] == "owl"


def test_fully_filtered_table_or_link_warns_the_gm_and_draws_nothing(client):
    spiders = table("codex:random-table/vermin", [
        {"id": "a", "label": {"en": "Spiders"}, "themes": ["spiders-insects"]},
        {"id": "b", "label": {"en": "Ants"}, "themes": ["spiders-insects"]}])
    data = roll(client, table=spiders, seed=1, lines=["spiders-insects"])
    assert data["outcome"] == "gm_referral" and "effects" not in data
    assert data["referral"]["reason"] == "table_filtered" and data["referral"]["table"] == spiders["id"]
    assert data["referral"]["filtered"] == [{"row": "a", "reason": "player_line"}, {"row": "b", "reason": "player_line"}]
    # Le renvoi vers une table filtrée suit la même règle : rien n'est tiré, même au bout du renvoi.
    cave = table("codex:random-table/cave", [{"id": "vermin", "table": spiders["id"], "weight": 1}])
    for seed in range(20):
        linked = roll(client, table=cave, tables=[spiders], seed=seed, lines=["spiders-insects"])
        assert linked["referral"]["reason"] == "table_filtered" and linked["referral"]["table"] == spiders["id"]
    # Lignes et niveau ensemble : chaque ligne écartée garde sa raison.
    mixed = table("mixed", [{"id": "x", "label": {"en": "x"}, "levels": {"min": 15, "max": 20}},
                            {"id": "y", "label": {"en": "y"}, "themes": ["gore"]}])
    both = roll(client, table=mixed, seed=1, party={"level": 3}, lines=["gore"])
    assert both["referral"]["filtered"] == [{"row": "x", "reason": "party_level"}, {"row": "y", "reason": "player_line"}]


def test_themes_and_lines_are_checked(client):
    bad = table("t", [{"id": "x", "label": {"en": "x"}, "themes": ["Not A Theme"]}])
    roll(client, table=bad, seed=1, status=422)
    roll(client, table=WEIGHTED, seed=1, lines=["x" * 65], status=422)
    roll(client, table=WEIGHTED, seed=1, lines=[f"t{i}" for i in range(31)], status=422)
    drawn(roll(client, table=WEIGHTED, seed=1, lines=[f"t{i}" for i in range(30)]))
