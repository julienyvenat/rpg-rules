"""Traduction déterministe des blocs de stats SRD 5.2.1 en profils et recettes de monstres (lot 5, RM-17 à RM-20).

Aucune IA : une grammaire stricte reconnaît les lignes mécaniques des blocs de stats (jet d'attaque, jet de
sauvegarde, dégâts, zone). Une action entièrement couverte par la grammaire est une transcription exacte et
devient une recette `validated`. Si un reste de texte n'est pas couvert (état posé, condition…), la recette
est `proposed` avec ce reste dans `unparsed` : elle n'est pas exécutée et passe par le renvoi au MJ (RM-27).
Le reste des entrées (traits, attaques multiples…) est `text_only`.
"""
from __future__ import annotations

import re

from rpg_rules.core.slug import slugify

SECTIONS = ("traits", "actions", "bonus_actions", "reactions", "legendary_actions")
ABILITIES = {"Strength": "str", "Dexterity": "dex", "Constitution": "con", "Intelligence": "int", "Wisdom": "wis", "Charisma": "cha"}
DAMAGE_TYPES = ("acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing", "poison",
                "psychic", "radiant", "slashing", "thunder")
SIZE_CELLS = {"tiny": 1, "small": 1, "medium": 1, "large": 2, "huge": 3, "gargantuan": 4}
LANGUAGES = {
    "abyssal": ("Abyssal", "Abyssal"), "aquan": ("Aquan", "Aquatique"), "auran": ("Auran", "Aérien"),
    "blink_dog": ("Blink Dog", "Chien esquiveur"), "celestial": ("Celestial", "Céleste"), "common": ("Common", "Commun"),
    "common_sign_language": ("Common Sign Language", "Langue des signes commune"), "deep_speech": ("Deep Speech", "Profond"),
    "draconic": ("Draconic", "Draconique"), "druidic": ("Druidic", "Druidique"), "dwarvish": ("Dwarvish", "Nain"),
    "elvish": ("Elvish", "Elfique"), "giant": ("Giant", "Gigant"), "gnoll": ("Gnoll", "Gnoll"), "gnomish": ("Gnomish", "Gnome"),
    "goblin": ("Goblin", "Gobelin"), "halfling": ("Halfling", "Halfelin"), "ignan": ("Ignan", "Igné"), "infernal": ("Infernal", "Infernal"),
    "orc": ("Orc", "Orc"), "otyugh": ("Otyugh", "Otyugh"), "primordial": ("Primordial", "Primordial"), "sahuagin": ("Sahuagin", "Sahuagin"),
    "sylvan": ("Sylvan", "Sylvestre"), "terran": ("Terran", "Terreux"), "thieves_cant": ("Thieves’ Cant", "Argot des voleurs"),
    "undercommon": ("Undercommon", "Commun des profondeurs"), "worg": ("Worg", "Worg"),
}
LANGUAGE_IDS = {en.lower(): key for key, (en, _) in LANGUAGES.items()}
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}

DIE = r"(\d+)d(\d+)(?: ([+–−-]) (\d+))?"
DAMAGE = re.compile(rf"(?:(\d+) \({DIE}\)|(\d+)) ({'|'.join(t.capitalize() for t in DAMAGE_TYPES)}) damage")
ATTACK = re.compile(r"\*(Melee|Ranged|Melee or Ranged) Attack Roll:\* ([+–−-]\d+), "
                    r"(?:reach (\d+) ft\.(?: or range (\d+)(?:/(\d+))? ft\.)?|range (\d+)(?:/(\d+))? ft\.) \*Hit:\* ")
SAVE = re.compile(r"\*(\w+) Saving Throw:\* DC (\d+), ")
TARGETS = [
    (re.compile(r"each creature in a (\d+)-foot Cone\. "), lambda m: {"area": {"shape": "cone", "size_feet": int(m[1])}, "range": {"kind": "self"}}),
    (re.compile(r"each creature in a (\d+)-foot Cube\. "), lambda m: {"area": {"shape": "cube", "size_feet": int(m[1])}, "range": {"kind": "self"}}),
    (re.compile(r"each creature in a (\d+)-foot-long, (\d+)-foot-wide Line\. "),
     lambda m: {"area": {"shape": "line", "size_feet": int(m[1]), "width_feet": int(m[2])}, "range": {"kind": "self"}}),
    (re.compile(r"each creature in a (\d+)-foot Emanation originating from the [\w’' -]+?\. "),
     lambda m: {"area": {"shape": "emanation", "size_feet": int(m[1])}, "range": {"kind": "self"}}),
    (re.compile(r"each creature in a (\d+)-foot-radius Sphere centered on a point the [\w’' -]+? can see within (\d+) feet\. "),
     lambda m: {"area": {"shape": "sphere", "size_feet": int(m[1])}, "range": {"kind": "feet", "feet": int(m[2])}}),
    (re.compile(r"one creature (?:the [\w’' -]+? can see )?within (\d+) feet\. "),
     lambda m: {"targets": {"count": 1}, "range": {"kind": "feet", "feet": int(m[1])}}),
]


def signed(text):
    return int(text.replace("–", "-").replace("−", "-"))


def damage_part(match):
    """Une composante de dégâts ; None si la moyenne imprimée ne correspond pas aux dés (relecture automatique)."""
    if match[6] is not None:
        return {"brick": "damage.roll", "dice": None, "bonus": int(match[6]), "damage_type": match[7].lower()}
    count, faces = int(match[2]), int(match[3])
    bonus = 0 if match[4] is None else int(match[5]) * (1 if match[4] == "+" else -1)
    if int(match[1]) != max(1, (count*(faces+1) + 2*bonus) // 2):
        return None
    return {"brick": "damage.roll", "dice": {"count": count, "faces": faces}, "bonus": bonus, "damage_type": match[7].lower()}


def damages(text):
    """Liste stricte « X (NdM + B) Type damage[ plus …]. » ; renvoie (parts, reste non couvert)."""
    parts, pos = [], 0
    while True:
        match = DAMAGE.match(text, pos)
        part = damage_part(match) if match else None
        if part is None:
            return parts, text[pos:]
        parts.append(part)
        pos = match.end()
        if text.startswith(" plus ", pos):
            pos += 6
            continue
        if text.startswith(".", pos):
            pos += 1
        return parts, text[pos:].strip()


def parse_usage(name):
    """(nom, usage limité, restriction) : (Recharge 5–6), (Recharge 6), (3/Day), (3/Day, or 4/Day in Lair)…

    Une autre parenthèse finale (ex. « Bear or Hybrid Form Only ») est une restriction laissée au MJ.
    """
    match = re.search(r"\s*\(([^()]*)\)\s*$", name)
    if not match:
        return name.strip(), None, None
    tag, base = match[1], name[:match.start()].strip()
    if m := re.fullmatch(r"Recharge (\d)(?:–(\d))?", tag):
        return base, {"brick": "usage.limit", "kind": "recharge", "die": {"count": 1, "faces": 6}, "min": int(m[1])}, None
    if m := re.fullmatch(r"(\d+)/Day(?:, or (\d+)/Day in Lair)?(?:; .*)?", tag):
        usage = {"brick": "usage.limit", "kind": "per_day", "uses": int(m[1])}
        if m[2]:
            usage["uses_in_lair"] = int(m[2])
        return base, usage, tag.partition("; ")[2] or None
    if tag == "Recharge after a Short or Long Rest":
        return base, {"brick": "usage.limit", "kind": "per_rest", "uses": 1, "rest": ["short", "long"]}, None
    return base, None, tag


def parse_action(text):
    """Recette d'une action à partir de son texte EN ; None si aucune ligne mécanique n'est reconnue."""
    text = re.sub(r"^\*\*\.\*\* ", "", text.strip())
    if match := ATTACK.match(text):
        melee = match[1] != "Ranged"
        recipe = {"check": {"test": "attack_roll", "bonus": signed(match[2])}, "targets": {"count": 1},
                  "range": {"kind": "reach" if melee else "feet"}}
        if match[3]:
            recipe["range"]["reach_feet"] = int(match[3])
        normal, long = (match[4], match[5]) if match[3] else (match[6], match[7])
        if normal:
            recipe["range"].update({"feet": int(normal), **({"long_feet": int(long)} if long else {})})
        recipe["on_hit"], rest = damages(text[match.end():])
        if not recipe["on_hit"]:
            return {**recipe, "unparsed": text[match.end():]}
        return {**recipe, "unparsed": rest} if rest else recipe
    if match := SAVE.match(text):
        if match[1] not in ABILITIES:
            return None
        recipe = {"check": {"test": "saving_throw", "ability": ABILITIES[match[1]], "dc": int(match[2]), "on_success": "none"}}
        rest = text[match.end():]
        for pattern, build in TARGETS:
            if target := pattern.match(rest):
                recipe.update(build(target))
                rest = rest[target.end():]
                break
        else:
            return {**recipe, "unparsed": rest}
        if not rest.startswith("*Failure:* "):
            return {**recipe, "unparsed": rest}
        recipe["on_failure"], rest = damages(rest[len("*Failure:* "):])
        if rest.startswith("*Success:* Half damage."):
            recipe["check"]["on_success"] = "half"
            rest = rest[len("*Success:* Half damage."):].strip()
        if not recipe["on_failure"]:
            rest = text[match.end():]
        return {**recipe, "unparsed": rest} if rest else recipe
    return None


def split_list(text):
    """« A, B, and C » ou « A and B » → [A, B, C], sans couper les parenthèses."""
    items, depth, current = [], 0, ""
    for char in text:
        depth += char == "("
        depth -= char == ")"
        if char == "," and depth == 0:
            items.append(current)
            current = ""
        else:
            current += char
    items.append(current)
    out = []
    for item in items:
        item = re.sub(r"^\s*and\s+", "", item.strip())
        out.extend(part.strip() for part in re.split(r"\s+and\s+(?![^()]*\))", item) if part.strip())
    return out


def language_ids(names, notes):
    ids = []
    for name in names:
        dialects = re.fullmatch(r"Primordial \(([^)]*)\)", name)
        if dialects:
            ids.append("primordial")
            ids.extend(LANGUAGE_IDS[d.strip().lower()] for d in dialects[1].split(","))
        elif name.lower() in LANGUAGE_IDS:
            ids.append(LANGUAGE_IDS[name.lower()])
        else:
            notes.append(name)
    return ids


def parse_languages(text):
    """Langues d'un bloc de stats (RM-20) : parlées, comprises sans les parler, télépathie, choix en plus."""
    result = {"speaks": [], "understands": [], "all": False, "additional": 0, "telepathy_feet": None, "notes": []}
    if not text or text == "None":
        return result
    for part in (p.strip() for p in text.split(";")):
        if m := re.fullmatch(r"telepathy (\d+) ft\.(?: \((.*)\))?", part):
            result["telepathy_feet"] = int(m[1])
            if m[2]:
                result["notes"].append("telepathy: " + m[2])
        elif m := re.fullmatch(r"[Uu]nderstands (.*?) but can’t speak(?: them)?", part):
            names = m[1]
            if extra := re.search(r" plus (\w+) other languages?$", names):
                result["additional"] = NUMBERS[extra[1]]
                result["additional_understood_only"] = True
                names = names[:extra.start()]
            if names == "commands given in any language":
                result["notes"].append("understands commands given in any language")
            else:
                result["understands"] += language_ids(split_list(names), result["notes"])
        elif m := re.fullmatch(r"understands (.*)", part):
            result["understands"] += language_ids(split_list(m[1]), result["notes"])
        elif part == "All":
            result["all"] = True
        else:
            if extra := re.search(r" plus (\w+) other languages?$", part):
                result["additional"] = NUMBERS[extra[1]]
                part = part[:extra.start()]
            for name in split_list(part):
                if m := re.fullmatch(r"(.*?) \((can’t speak .*)\)", name):
                    result["notes"].append(m[2])
                    name = m[1]
                result["speaks"] += language_ids([name], result["notes"])
    return result


SIGNATURE = re.compile(r"\d+d\d+|\bD[CD] \d+|\+\d+|\d+")


def signature(text):
    return set(SIGNATURE.findall(text.replace("DD ", "DC ")))


def pair_fr(en_entries, fr_entries):
    """Associe chaque entrée EN à son entrée FR (l'ordre peut différer) par les nombres et dés du texte."""
    pairs, free = {}, set(range(len(fr_entries)))
    if len(en_entries) == len(fr_entries):
        scored = sorted(((len(signature(e["text_md"]) ^ signature(f["text_md"])), i, j)
                         for i, e in enumerate(en_entries) for j, f in enumerate(fr_entries)))
        for _, i, j in scored:
            if i not in pairs and j in free:
                pairs[i] = j
                free.discard(j)
    return pairs


def monster_rules(entity):
    """(profil, recettes) d'un monstre du SRD, tirés de son bloc de stats."""
    data, en, fr = entity["data"], entity["localized"]["en"], entity["localized"]["fr"]
    slug = entity["id"].split("/", 1)[1]
    profile = {
        "name": entity["name"], "size": data["size"], "size_cells": max(SIZE_CELLS[s] for s in data["size"]),
        "armor_class": data["ac"], "hit_points": {"average": data["hp"]["average"], "formula": data["hp"]["formula"]},
        "abilities": {k: v["score"] for k, v in data["abilities"].items()},
        "saving_throws": {k: v["save"] for k, v in data["abilities"].items()},
        "proficiency_bonus": data["proficiency_bonus"],
        "damage_immunities": data["damage_immunities"], "damage_resistances": data["damage_resistances"],
        "damage_vulnerabilities": data["damage_vulnerabilities"], "condition_immunities": data["condition_immunities"],
        "languages": {**parse_languages(en["languages"]), "text": {"en": en["languages"], "fr": fr["languages"]}},
        "usages": [], "recipes": [],
    }
    recipes = {}
    for section in SECTIONS:
        en_entries, fr_entries = en.get(section) or [], fr.get(section) or []
        pairs = pair_fr(en_entries, fr_entries)
        for index, entry in enumerate(en_entries):
            name_en, usage, restriction = parse_usage(entry["name"])
            fr_entry = fr_entries[pairs[index]] if index in pairs else None
            name_fr = re.sub(r"\s*\([^()]*\)\s*$", "", fr_entry["name"]).strip() if fr_entry else name_en
            recipe_id = f"{entity['id']}/{slugify(name_en)}"
            while recipe_id in recipes:
                recipe_id += "-2"
            parsed = parse_action(entry["text_md"]) if section != "traits" else None
            status = "text_only" if parsed is None else "proposed" if "unparsed" in parsed else "validated"
            recipe = {"source": entity["id"], "name": {"en": name_en, "fr": name_fr}, "status": status,
                      "activation": section, "text_ref": {"entity": entity["id"], "section": section,
                                                          "index": {"en": index, "fr": pairs.get(index)}}}
            if restriction:
                recipe["restriction"] = restriction
            if usage:
                recipe["usage"] = usage
                profile["usages"].append({"recipe": recipe_id, **usage})
            if parsed:
                recipe.update(parsed)
            recipes[recipe_id] = recipe
            profile["recipes"].append(recipe_id)
    return slug, profile, recipes


def build(entities):
    """{monster_id: profil}, {recipe_id: recette} pour toutes les fiches de monstres, triés."""
    monsters, recipes = {}, {}
    for entity in sorted(entities, key=lambda e: e["id"]):
        _, profile, own = monster_rules(entity)
        monsters[entity["id"]] = profile
        recipes.update(own)
    return monsters, recipes
