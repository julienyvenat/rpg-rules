"""Traduction déterministe des sorts SRD 5.2.1 en recettes (lot 4, RM-12, RM-15, RM-27).

Aucune IA : le texte EN de chaque sort est découpé en phrases, et chaque phrase doit être reconnue par la grammaire
(zone, cible, jet de sauvegarde ou d'attaque, dégâts, soins, état posé, montée en niveau, amélioration des sorts
mineurs), ou bien être purement narrative (aucun terme de règle). Les dés reconnus doivent correspondre aux
données structurées du sort. Un sort entièrement couvert devient une recette `validated` ; s'il reste une phrase
non couverte, la recette est `proposed` avec ce reste dans `unparsed` ; sans mécanique reconnue, `text_only`.
Seules les recettes validées s'exécutent ; les autres passent par le renvoi au MJ.

Le DD et le bonus d'attaque ne sont pas dans la recette : `spell_save_dc` et `spell_attack` sont calculés au
lancement depuis la fiche du lanceur. De même, `spellcasting_modifier` dans un bonus de soins.
"""
from __future__ import annotations

import re

from .monster_rules import ABILITIES, DAMAGE_TYPES

TYPE = "|".join(t.capitalize() for t in DAMAGE_TYPES)
ABILITY = "|".join(ABILITIES)
DICE = r"(\d+)d(\d+)"
DAMAGE = rf"{DICE}(?: \+ (\d+))? ({TYPE}) damage"
DAMAGES = rf"{DAMAGE}(?: and {DAMAGE})*"
HALF = "on a failed save or half as much damage on a successful one"
AREA = (r"(?:(?P<radius>\d+)-foot-radius Sphere(?: centered on (?:that|a) point(?: within range| you choose within range)?)?"
        r"|(?P<cone>\d+)-foot Cone(?: originating from you)?|(?P<cube>\d+)-foot Cube(?: originating from you)?"
        r"|(?P<emanation>\d+)-foot Emanation originating from you"
        r"|(?P<long>\d+)-foot-long, (?P<wide>\d+)-foot-wide Line"
        r"|(?P<cyl>\d+)-foot-radius, (?P<high>\d+)-foot-high Cylinder(?: centered on a point(?: you choose)? within range)?)")
SHAPE_REF = r"(?:(?:that|the) (?P<ref>Sphere|Cone|Cube|Emanation|Line|Cylinder)|that area)"
SINGLE = r"(?:A creature (?:you touch|(?:that )?you can see within range)|The target)"
CONDITIONS = ("blinded", "charmed", "deafened", "frightened", "grappled", "incapacitated", "invisible", "paralyzed",
              "petrified", "poisoned", "prone", "restrained", "stunned", "unconscious")
CONDITION = "|".join(c.capitalize() for c in CONDITIONS)
CREATURE_TYPES = ("creature", "Humanoid", "Beast", "Undead", "Fiend", "Celestial", "Construct", "Dragon", "Elemental",
                  "Fey", "Giant", "Monstrosity", "Ooze", "Plant", "Aberration")
KIND = "|".join(CREATURE_TYPES)
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
TURNS = {"end": "turn_end", "start": "turn_start"}
# Zones durables (paquet 1.4.0) : la zone reste et frappe à nouveau une créature qui y entre ou y commence ou finit son tour.
AREA_NOUN = r"(?:the (?:Sphere|Cylinder|Cube|Emanation|Line|area|cloud|swarm)|the spell’s area)"
APPEARS = r"When the (?:swarm|cloud|Cylinder|Sphere) appears, each creature in it"

# Une phrase sans aucun de ces termes ne porte pas de règle : elle est narrative.
RULE_TERMS = re.compile(r"\d|[Dd]amage|saving throw|Hit Point|condition|Advantage|Disadvantage|Speed|attack|\bAC\b|Armor Class"
                        r"|Reaction|Bonus Action|\b[Aa]ction\b|\bturns?\b|spell ends|Concentration|Cover|Bright Light|Dim Light|Darkness"
                        r"|Terrain|Obscured|Invisible|\brounds?\b|minute|hour|Sphere|Cone|Cube|Line|Cylinder|Emanation|teleport|regain"
                        r"|[Ii]mmun|Resistance|Vulnerab|ability check|\bmoves?\b|push|pull|D20 Test|Heroic|Temporary|\bdie\b|dice"
                        r"|Blinded|Charmed|Deafened|Exhaustion|Frightened|Grappled|Incapacitated|Paralyzed|Petrified|Poisoned|Prone"
                        r"|Restrained|Stunned|Unconscious|\bsaves?\b|\bfails?\b|succeed|\bdies\b|killed|revive")


def area_of(match):
    """Zone d'effet à partir des groupes nommés d'`AREA`."""
    if match["radius"]:
        return {"shape": "sphere", "size_feet": int(match["radius"])}
    if match["cone"]:
        return {"shape": "cone", "size_feet": int(match["cone"])}
    if match["cube"]:
        return {"shape": "cube", "size_feet": int(match["cube"])}
    if match["emanation"]:
        return {"shape": "emanation", "size_feet": int(match["emanation"])}
    if match["long"]:
        return {"shape": "line", "size_feet": int(match["long"]), "width_feet": int(match["wide"])}
    return {"shape": "cylinder", "size_feet": int(match["cyl"]), "height_feet": int(match["high"])}


def damage(match, offset=0):
    """Composante `damage.roll` à partir des groupes (dés, faces, bonus, type) commençant à `offset`."""
    g = match.groups()[offset:offset + 4]
    return {"brick": "damage.roll", "dice": {"count": int(g[0]), "faces": int(g[1])}, "bonus": int(g[2] or 0),
            "damage_type": g[3].lower()}


def damages(text):
    """« 5d6 Fire damage and 5d6 Radiant damage » → composantes."""
    return [damage(m) for m in re.finditer(DAMAGE, text)]


def sentences(paragraph):
    """Phrases d'un paragraphe, sans couper « 1d4 + 1 » ni les abréviations absentes du SRD."""
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z*])", paragraph.strip()) if s.strip()]


class Recipe:
    """Recette en construction : chaque phrase reconnue la complète, les autres restent dans `unparsed`."""

    def __init__(self, data, lingering=False):
        self.data = data
        self.lingering = lingering
        self.recipe = {}
        self.unparsed = []
        self.gm_notes = []
        self.mechanics = False
        self.area = None

    def target(self, count=1, kind="creature"):
        targets = {"count": count}
        if kind != "creature":
            targets["creature_type"] = kind.lower()
        self.recipe.setdefault("targets", targets)

    def save(self, ability, on_success):
        self.recipe["check"] = {"test": "saving_throw", "ability": ABILITIES[ability], "dc": "spell_save_dc", "on_success": on_success}

    def sentence(self, text):
        """Reconnaît une phrase ; True si elle est couverte (mécanique, note au MJ ou narration)."""
        s = text.rstrip(".")
        handlers = (self.linger_turn, self.linger_also, self.linger_once, self.linger_moves, self.linger_note,
                    self.appears_save) if self.lingering else ()
        handlers += (self.area_save, self.follow_up, self.half_only, self.single_save, self.target_save, self.attack, self.hit, self.healing, self.condition, self.repeat,
                    self.choose, self.area_intro, self.cover, self.objects)
        for handler in handlers:
            if handler(s):
                return True
        return not RULE_TERMS.search(s)

    # Phrases mécaniques ----------------------------------------------------------------------------------

    def place(self, m):
        """Zone citée par la phrase : définie ici, ou reprise d'une phrase précédente (« that Sphere »)."""
        if m["ref"] or "that area" in m[0]:
            if not self.area or (m["ref"] and self.area["shape"] != m["ref"].lower()):
                return False
        else:
            self.area = area_of(m)
        self.recipe["area"] = self.area
        return True

    def area_save(self, s):
        m = re.fullmatch(rf"Each creature in (?:a |an )?(?:{AREA}|{SHAPE_REF})(?: centered there)? (?:makes a (?P<a1>{ABILITY}) saving throw"
                         rf"(?:, taking (?P<d1>{DAMAGES}) {HALF})?|must succeed on a (?P<a2>{ABILITY}) saving throw or take (?P<d2>{DAMAGES}))", s)
        if not m or not self.place(m):
            return False
        self.save(m["a1"] or m["a2"], "none" if m["a2"] else "half" if m["d1"] else "pending")
        if m["d1"] or m["d2"]:
            self.recipe["on_failure"] = damages(m["d1"] or m["d2"])
        self.mechanics = True
        return True

    def follow_up(self, s):
        """Dégâts annoncés après la phrase de sauvegarde (« A creature takes … on a failed save or half … »)."""
        check = self.recipe.get("check", {})
        if check.get("on_success") != "pending":
            return False
        if m := re.fullmatch(rf"(?:A creature|On a failed save, (?:a creature|it)) takes ({DAMAGES})(?: {HALF})?", s):
            self.recipe["on_failure"] = damages(m[1])
            check["on_success"] = "half" if s.endswith(HALF) else "none"
            return True
        return False

    def half_only(self, s):
        check = self.recipe.get("check", {})
        if s not in ("On a successful save, a creature takes half as much damage only", "On a successful save, it takes half as much damage only",
                     "On a successful save, the target takes half as much damage only") or "on_failure" not in self.recipe:
            return False
        check["on_success"] = "half"
        return True

    def single_save(self, s):
        m = re.fullmatch(rf"{SINGLE} makes a ({ABILITY}) saving throw(?:, taking ({DAMAGES}) {HALF})?", s)
        if not m:
            return False
        self.save(m[1], "half" if m[2] else "pending")
        if m[2]:
            self.recipe["on_failure"] = damages(m[2])
        self.target()
        self.mechanics = True
        return True

    def target_save(self, s):
        m = re.fullmatch(rf"(?:The target|It) must succeed on a ({ABILITY}) saving throw or take {DAMAGE}", s)
        if not m:
            return False
        self.save(m[1], "none")
        self.recipe["on_failure"] = [damage(m, 1)]
        self.target()
        self.mechanics = True
        return True

    def attack(self, s):
        m = re.fullmatch(r"(?:.+, )?[Mm]ake a (ranged|melee) spell attack(?: against (?:the target|one creature or object in range"
                         r"|a target within reach|a creature or an object within range|one creature within range))?", s)
        if not m:
            return False
        self.recipe["check"] = {"test": "attack_roll", "kind": m[1], "bonus": "spell_attack"}
        self.target()
        self.mechanics = True
        return True

    def hit(self, s):
        m = re.fullmatch(rf"On a hit, (?:the target|it) takes {DAMAGE}", s)
        if not m or self.recipe.get("check", {}).get("test") != "attack_roll":
            return False
        self.recipe["on_hit"] = [damage(m)]
        return True

    def healing(self, s):
        m = re.fullmatch(rf"(?:A|One) creature (?:you touch|of your choice that you can see within range) regains (?:a number of )?Hit Points"
                         rf" equal to {DICE} plus your spellcasting ability modifier", s)
        if not m:
            return False
        self.recipe["healing"] = [{"brick": "healing.roll", "dice": {"count": int(m[1]), "faces": int(m[2])}, "bonus": "spellcasting_modifier"}]
        self.target()
        self.mechanics = True
        return True

    def condition(self, s):
        m = re.fullmatch(rf"(?:The|Each) target must succeed on a ({ABILITY}) saving throw or have the ({CONDITION}) condition for the duration", s)
        if not m:
            return False
        self.save(m[1], "none")
        self.recipe["on_failure_conditions"] = [{"brick": "effect.apply_condition", "condition": "condition/" + m[2].lower()}]
        self.target()
        self.mechanics = True
        return True

    def repeat(self, s):
        m = re.fullmatch(r"At the (end|start) of each of its turns, the target repeats the save, ending the spell on itself on a success", s)
        if not m or "on_failure_conditions" not in self.recipe:
            return False
        for brick in self.recipe["on_failure_conditions"]:
            brick.setdefault("end_triggers", []).append(
                {"brick": "end.repeat_save", "ability": self.recipe["check"]["ability"], "dc": "spell_save_dc", "when": TURNS[m[1]]})
        return True

    def choose(self, s):
        m = re.fullmatch(rf"(?:Choose (?:a|an|one) ({KIND}) (?:that )?you can see within range"
                         rf"|(?:A|One) ({KIND}) (?:of your choice )?(?:that )?you can see within range)", s)
        if not m:
            return False
        self.target(1, m[1] or m[2])
        return True

    def area_intro(self, s):
        """Phrase narrative qui définit la zone (« … explodes in a 5-foot-radius Sphere ») et rien d'autre."""
        found = list(re.finditer(AREA, s))
        if len(found) != 1 or RULE_TERMS.search(s[:found[0].start()] + s[found[0].end():]):
            return False
        self.area = area_of(found[0])
        return True

    def cover(self, s):
        if s != "The target gains no benefit from Half Cover or Three-Quarters Cover for this save":
            return False
        self.recipe["ignores_cover"] = True
        return True

    def objects(self, s):
        """Effets sur les objets (s'enflammer…) : hors du moteur de créatures, signalés au MJ."""
        if not re.fullmatch(r"(?:A flammable object|Flammable objects)[^.]* starts? burning[^.]*", s):
            return False
        self.gm_notes.append(s + ".")
        return True

    # Zones durables (paquet 1.4.0, CDC Zones d'effet ZE-13 à ZE-15) ----------------------------------------------

    def linger(self, **values):
        lingering = self.recipe.setdefault("lingering", {})
        for key, value in values.items():
            if key == "triggers":
                lingering["triggers"] = list(dict.fromkeys([*lingering.get("triggers", []), *value]))
            else:
                lingering[key] = value
        return lingering

    def linger_turn(self, s):
        """« Each creature that starts its turn in the Sphere must succeed on a Constitution saving throw or have the
        Poisoned condition until the end of the current turn » : effet propre à la zone, pas au lancement."""
        m = re.fullmatch(rf"Each creature that (start|end)s its turn in {SHAPE_REF} must succeed on a ({ABILITY}) saving throw"
                         rf" or have the ({CONDITION}) condition until the end of the current turn", s)
        if not m or not self.area or (m["ref"] and self.area["shape"] != m["ref"].lower()):
            return False
        self.recipe["area"] = self.area
        self.linger(triggers=[TURNS[m[1]]], effect="own",
                    check={"test": "saving_throw", "ability": ABILITIES[m[3]], "dc": "spell_save_dc", "on_success": "none"},
                    on_failure_conditions=[{"brick": "effect.apply_condition", "condition": "condition/" + m[4].lower(),
                                            "end_triggers": [{"brick": "end.turn_end", "creature": "self"}]}])
        self.mechanics = True
        return True

    def linger_also(self, s):
        """« A creature also makes this save when it enters the Sphere or ends its turn there » : l'effet du lancement
        se répète (entrée, fin de tour, zone qui se déplace sur la créature)."""
        m = re.fullmatch(rf"A creature (?:must also make|also makes) (?:this|that) save (?P<moved>when {AREA_NOUN} moves into its space and )?"
                         rf"(?:when|if) it enters {AREA_NOUN}(?: for the first time on a turn)? or ends its turn there", s)
        if not m or "check" not in self.recipe or "lingering" in self.recipe and self.recipe["lingering"].get("effect") == "own":
            return False
        self.linger(triggers=["enter", "turn_end"] + (["moved_into"] if m["moved"] else []), effect="cast")
        return True

    def linger_once(self, s):
        if s not in ("A creature makes this save only once per turn", "A creature makes that save only once per turn") \
                or "lingering" not in self.recipe:
            return False
        self.linger(once_per_turn=True)
        return True

    def linger_moves(self, s):
        """« The Sphere moves 10 feet away from you at the start of each of your turns » : le lanceur la déplace."""
        m = re.fullmatch(r"The (?:Sphere|cloud) moves (\d+) feet away from you( in a direction you choose)? at the start of each of your turns", s)
        if not m or not self.area:
            return False
        self.linger(moves={"feet": int(m[1]), "when": "user_turn_start", "direction": "choice" if m[2] else "away_from_user"})
        return True

    def linger_note(self, s):
        """Vision et terrain (hors v1 de la table) et précision d'un état posé par la zone : signalés au MJ."""
        if re.fullmatch(r"(?:The (?:cloud|cloud’s area|fog)|Its area|(?:The Sphere remains for the duration, and )?its area)"
                        r" is (?:Heavily|Lightly) Obscured(?: and Difficult Terrain)?", s) \
                or re.fullmatch(rf"While ({CONDITION}) in this way, the creature can’t take an action or a Bonus Action", s):
            self.gm_notes.append(s + ".")
            return True
        return False

    def appears_save(self, s):
        """« When the cloud appears, each creature in it makes a Dexterity saving throw, taking … » (zone déjà décrite)."""
        m = re.fullmatch(rf"{APPEARS} makes a ({ABILITY}) saving throw(?:, taking ({DAMAGES}) {HALF})?", s)
        if not m or not self.area:
            return False
        self.recipe["area"] = self.area
        self.save(m[1], "half" if m[2] else "pending")
        if m[2]:
            self.recipe["on_failure"] = damages(m[2])
        self.mechanics = True
        return True

    # Paragraphes spéciaux --------------------------------------------------------------------------------

    def higher(self, s):
        level = self.data["level"]
        m = re.fullmatch(rf"The (?:(?P<types>(?:{TYPE}) damage(?: and the (?:{TYPE}) damage)?)|(?P<kind>damage|healing)) increases?"
                         rf" by {DICE} for each spell slot level above (\d+)", s)
        if m:
            healing = m["kind"] == "healing"
            key = "healing" if healing else "on_failure" if "on_failure" in self.recipe else "on_hit"
            parts = self.recipe.get(key) or []
            wanted = [t.lower() for t in re.findall(TYPE, m["types"])] if m["types"] else None
            indexes = [i for i, p in enumerate(parts) if wanted is None or p.get("damage_type") in wanted]
            if int(m[5]) != level or not indexes or (wanted is None and len(parts) != 1) or (wanted and len(indexes) != len(wanted)):
                return False
            per = {"count": int(m[3]), "faces": int(m[4])}
            if any(parts[i]["dice"]["faces"] != per["faces"] for i in indexes):
                return False
            self.recipe["higher_levels"] = {"base_level": level, "applies_to": key,
                                            "dice_per_level": [{"part": i, **per} for i in indexes]}
            return True
        if m := re.fullmatch(rf"You can target one additional ({KIND}) for each spell slot level above (\d+)", s):
            if int(m[2]) != level or "targets" not in self.recipe:
                return False
            self.recipe["higher_levels"] = {"base_level": level, "targets_per_level": 1}
            return True
        return False

    def cantrip(self, s):
        m = re.fullmatch(rf"The damage increases by 1d(\d+) when you reach levels 5 \(2d\1\), 11 \(3d\1\), and 17 \(4d\1\)", s)
        key = "on_failure" if "on_failure" in self.recipe else "on_hit"
        if not m or self.data["level"] != 0 or not self.recipe.get(key) or self.recipe[key][0]["dice"] != {"count": 1, "faces": int(m[1])}:
            return False
        self.recipe["cantrip_upgrade"] = {"applies_to": key, "part": 0, "dice_by_level": {"1": 1, "5": 2, "11": 3, "17": 4}}
        return True


def parse_spell(entity, lingering=False):
    """(recette, statut) d'un sort à partir de son texte EN et de ses données structurées.

    `lingering` (paquet 1.4.0) reconnaît en plus les zones durables : déclencheurs, une fois par tour, déplacement."""
    data = entity["data"]
    builder = Recipe(data, lingering)
    for paragraph in entity["text_md"]["en"].split("\n\n"):
        special = re.match(r"\*\*\*(Using a Higher-Level Spell Slot|Cantrip Upgrade)\.\*\*\* ", paragraph)
        body = paragraph[special.end():] if special else paragraph
        for s in sentences(body):
            if special:
                handled = (builder.higher if special[1].startswith("Using") else builder.cantrip)(s.rstrip("."))
            else:
                handled = builder.sentence(s)
            if not handled:
                builder.unparsed.append(s)
    recipe = builder.recipe
    if not builder.mechanics:
        return {}, "text_only"
    rolled = [f"{p['dice']['count']}d{p['dice']['faces']}" for key in ("on_failure", "on_hit", "healing") for p in recipe.get(key, [])]
    if "lingering" in recipe:
        if data["duration"]["kind"] != "timed" or "triggers" not in recipe["lingering"] or "area" not in recipe:
            builder.unparsed.append("[lingering] zone durable sans durée, sans zone ou sans déclencheur")
    if set(rolled) != set(data["damage_dice"]):
        builder.unparsed.append(f"[dice] {', '.join(rolled)} ≠ {', '.join(data['damage_dice'])}")
    if "area" in recipe:
        recipe.pop("targets", None)
    recipe["range"] = spell_range(data["range"])
    if builder.gm_notes:
        recipe["gm_notes"] = builder.gm_notes
    if builder.unparsed:
        recipe["unparsed"] = " ".join(builder.unparsed)
        return recipe, "proposed"
    return recipe, "validated"


def material(entity):
    """Texte de la composante matérielle et, si elle a un coût, le nom de l'objet à trouver dans l'inventaire (EN/FR)."""
    texts = {lang: entity["localized"][lang].get("material") for lang in ("en", "fr")}
    out = {"text": texts}
    en = re.match(r"(?:an? |some )?(.+?) worth (?:at least )?\d+\+? GP", texts["en"] or "")
    fr = re.match(r"(?:une? |de la |du |des )?(.+?) d[’']une valeur", texts["fr"] or "")
    if en:
        out["keywords"] = {"en": en[1], **({"fr": fr[1]} if fr else {})}
    return out


def spell_range(value):
    if value["kind"] == "distance" and value["feet"] is not None:
        return {"kind": "feet", "feet": value["feet"]}
    return {"kind": value["kind"]}


def spell_recipes(entities, author, date, version, lingering=False):
    """Recettes de tous les sorts, au même format que celles des monstres (lot 5), avec statut et historique."""
    recipes = {}
    for entity in sorted(entities, key=lambda e: e["id"]):
        data = entity["data"]
        recipe, status = parse_spell(entity, lingering)
        validated = status == "validated"
        recipes[entity["id"]] = {
            "source": entity["id"], "name": entity["name"], "status": status, "activation": "spell",
            "spell": {"level": data["level"], "school": data["school"], "classes": data["classes"],
                      "components": data["components"], "material_cost_gp": data["material_cost_gp"],
                      "material_consumed": data["material_consumed"], "concentration": data["concentration"],
                      "material": material(entity) if data["components"]["m"] else None,
                      "ritual": data["ritual"], "duration": data["duration"], "casting_time": data["casting_time"]},
            **recipe, "text_ref": {"entity": entity["id"]},
            "author": author, "validator": author + " — grammaire stricte, dés vérifiés" if validated else None,
            "history": [{"status": status, "by": author, "date": date, "version": version}]}
    return recipes
