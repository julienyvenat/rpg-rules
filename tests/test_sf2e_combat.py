"""Combat Starfinder 2e (CDC Systèmes de règles multiples, SR-1 et SR-3, YVE-506) : créatures d'Alien Core utilisables
comme stat block, états posés et appliqués par le noyau `d20_degrees`, facettes grille et zones."""
from .test_core_api import client, service_db  # noqa: F401

SF = "sf2e-player-core"
ZOMBIE = {"id": "zombie", "kind": "npc", "stat_block": "monster/void-zombie"}  # CA 13, Vigueur +7, Athlétisme +6


def resolve(client, action, rolls=(), creatures=None, lang="en"):
    body = {"context": {"phase": "combat", "round": 1, "turn": "pc-1", "creatures": creatures or [{"id": "pc-1"}, ZOMBIE]},
            "action": action, "rolls": list(rolls)}
    response = client.post(f"/api/v1/editions/{SF}/resolve", params={"lang": lang}, json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def attack(client, die, modifier=7, creatures=None):
    action = {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": modifier}], "target": "zombie"}
    return resolve(client, action, [{"id": "attack_roll:pc-1", "dice": [die]}], creatures)["effects"][0]


def test_creatures_are_stat_blocks_with_initiative_and_speed(client):
    """Ce que le codex et la table lisent d'un `stat_block.base` : initiative (Perception), vitesse en pieds, actions."""
    body = client.get(f"/api/v1/editions/{SF}/entities/monster/void-zombie", params={"lang": "fr"}).json()
    data = body["data"]["data"]
    assert data["initiative"] == {"mod": 3, "statistic": "perception"} and data["speed"]["walk"] == 25
    assert data["ac"] == 13 and data["hp"] == {"average": 26} and data["saves"] == {"fortitude": 7, "reflex": 3, "will": 5}
    assert data["action_counts"]["actions"] == len(body["data"]["localized"]["actions"]) > 0
    assert body["license"] == "ORC" and "Starfinder Alien Core © 2025 Paizo Inc." in body["attribution"]
    items = client.get(f"/api/v1/editions/{SF}/entities", params={"type": "monster", "limit": 200}).json()["items"]
    assert len(items) == 38 and not any("Corpse Fleet" in item["name"] or "Hellknight" in item["name"] for item in items)
    types = {row["key"]: row for row in client.get(f"/api/v1/editions/{SF}/entity-types").json()["data"]}
    assert {"initiative", "speed", "action_counts"} <= set(types["monster"]["schema"]["required"])
    profile = client.get(f"/api/v1/editions/{SF}/resolution/monsters/void-zombie").json()["data"]
    assert profile["armor_class"] == 13 and profile["hit_points"]["average"] == 26 and profile["recipes"] == []


def test_attack_against_a_stat_block_has_four_degrees(client):
    assert attack(client, 6)["degree"] == "success"             # 13 contre CA 13
    assert attack(client, 5)["degree"] == "failure"
    assert attack(client, 16)["degree"] == "critical_success"   # 23 : CA + 10
    assert attack(client, 16)["target"] == {"kind": "ac", "value": 13, "creature": "zombie"}


def test_off_guard_and_frightened_change_the_defense_and_the_roll(client):
    off_guard = {**ZOMBIE, "conditions": [{"id": "off-guard"}]}
    effect = attack(client, 4, creatures=[{"id": "pc-1"}, off_guard])  # 11 contre CA 13 - 2
    assert effect["degree"] == "success" and effect["target"]["value"] == 11 and effect["target"]["base"] == 13
    assert effect["target"]["modifiers"] == [{"source": "condition/off-guard", "value": -2, "type": "circumstance", "applied": True}]
    # Malus de statut (frightened 2) et de circonstance (off-guard) se cumulent ; deux malus de circonstance, non.
    both = {**ZOMBIE, "conditions": [{"id": "off-guard"}, {"id": "frightened", "level": 2}, {"id": "prone"}]}
    effect = attack(client, 2, creatures=[{"id": "pc-1"}, both])
    assert effect["target"]["value"] == 13 - 2 - 2 and effect["degree"] == "success"
    # L'attaquant effrayé subit le malus sur son jet.
    scared = [{"id": "pc-1", "conditions": [{"id": "frightened", "level": 1}]}, ZOMBIE]
    effect = attack(client, 6, creatures=scared)
    assert effect["modifier"] == 6 and effect["degree"] == "failure"
    assert {"source": "condition/frightened", "value": -1, "type": "status", "applied": True} in effect["modifier_breakdown"]
    assert "condition/frightened" in effect["rules"]


def test_saves_and_skills_come_from_the_stat_block(client):
    save = {"kind": "saving_throw", "ability": "fortitude", "dc": 20, "rollers": ["zombie"]}
    effect = resolve(client, save, [{"id": "saving_throw:zombie", "dice": [13]}])["effects"][0]
    assert effect["modifier"] == 7 and effect["degree"] == "success"
    sick = [{"id": "pc-1"}, {**ZOMBIE, "conditions": [{"id": "sickened", "level": 2}]}]
    effect = resolve(client, save, [{"id": "saving_throw:zombie", "dice": [13]}], sick)["effects"][0]
    assert effect["modifier"] == 5 and effect["degree"] == "failure"
    clumsy = [{"id": "pc-1"}, {**ZOMBIE, "conditions": [{"id": "clumsy", "level": 1}]}]
    assert resolve(client, save, [{"id": "saving_throw:zombie", "dice": [11]}], clumsy)["effects"][0]["modifier"] == 7
    stealth = {"kind": "ability_check", "ability": "dex", "skill": "athletics", "dc": 15, "rollers": ["zombie"]}
    effect = resolve(client, stealth, [{"id": "ability_check:zombie", "dice": [10]}])["effects"][0]
    assert effect["modifier_breakdown"][0] == {"source": "skill:athletics", "value": 6}


def test_the_engine_poses_valued_conditions(client):
    """Critère du CDC : l'état est posé par le moteur, avec sa valeur ; la plus forte l'emporte, puis elle baisse."""
    pose = {"kind": "apply_condition", "target": "zombie", "condition": "frightened", "level": 2, "source": "pc-1"}
    data = resolve(client, pose)
    assert data["outcome"] == "effects"
    assert data["effects"][0]["brick"] == "effect.apply_condition" and data["effects"][0]["level"] == 2
    instances = data["conditions"]["zombie"]
    assert [(c["id"], c["level"]) for c in instances] == [("condition/frightened", 2)]
    held = [{"id": "pc-1"}, {**ZOMBIE, "conditions": instances}]
    weaker = resolve(client, {**pose, "level": 1}, creatures=held)
    assert weaker["notes"][0]["code"] == "kept_existing" and weaker["effects"] == []
    lowered = resolve(client, {"kind": "remove_condition", "target": "zombie", "condition": "frightened", "level": 1}, creatures=held)
    assert [(c["id"], c["level"]) for c in lowered["conditions"]["zombie"]] == [("condition/frightened", 1)]


def test_included_conditions_and_immunities(client):
    grabbed = resolve(client, {"kind": "apply_condition", "target": "zombie", "condition": "grabbed", "source": "pc-1"})
    assert sorted(c["id"] for c in grabbed["conditions"]["zombie"]) == [
        "condition/grabbed", "condition/immobilized", "condition/off-guard"]
    robot = {"id": "robot", "kind": "npc", "stat_block": "monster/line-class-soldier-robot"}
    immune = resolve(client, {"kind": "apply_condition", "target": "robot", "condition": "sickened", "level": 1},
                     creatures=[{"id": "pc-1"}, robot])
    assert immune["effects"] == [{"brick": "effect.condition_immunity", "creature": "robot",
                                  "conditions": ["condition/sickened"], "from": "creature"}]
    # Un état sans recette (texte seul) reste au MJ, posé ou porté.
    blinded = resolve(client, {"kind": "apply_condition", "target": "zombie", "condition": "blinded"})
    assert blinded["outcome"] == "gm_referral" and blinded["referral"]["reason"] == "condition_not_encoded"
    carried = [{"id": "pc-1"}, {**ZOMBIE, "conditions": [{"id": "blinded"}]}]
    referral = resolve(client, {"kind": "attack_roll", "rollers": [{"creature": "pc-1", "modifier": 7}], "target": "zombie"},
                       creatures=carried)
    assert referral["outcome"] == "gm_referral" and referral["referral"]["conditions"] == ["condition/blinded"]


def test_grid_and_zone_facets(client):
    module = client.get(f"/api/v1/editions/{SF}/module").json()["data"]
    assert {f["id"] for f in module["facets"] if f["provided"]} >= {"grid", "zones"}
    grid = client.get(f"/api/v1/editions/{SF}/module/grid").json()["data"]["data"]
    assert grid["zones"] == {"default_cell_feet": 5, "meters_per_foot": 0.3}
    zones = client.get(f"/api/v1/editions/{SF}/module/zones", params={"lang": "fr"}).json()["data"]["data"]
    assert set(zones["zones"]["shapes"]) == {"burst", "cone", "emanation", "line"}
    assert zones["labels"]["shape/burst"] == "Explosion"
