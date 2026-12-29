"""Création de personnage Starfinder 2e au niveau 1 (YVE-505, CDC Systèmes de règles multiples, SR-1 et SR-3).

Appelé par scripts/build_sf2e.py. Lit, dans la transcription Foundry VTT, les entrées ORC de Starfinder Player Core :
ascendances, héritages, historiques, classes, leurs aptitudes et options du niveau 1, dons du niveau 1, armures et
armes de base. Renvoie les entités de référence (texte anglais, filtré) et les données de la facette
`character_creation` du module : uniquement des identifiants, des nombres et des libellés.

Relecture du Reserved Material entrée par entrée : en plus de la liste `RESERVED` (phrases retirées, noms écartés),
`EXCLUDED` écarte les entrées dont le nom vient d'un nom propre de l'univers ou dont la règle exige une divinité, et
`ANCESTRIES` ne garde que les ascendances au nom commun. Chaque écart est écrit dans le rapport avec sa raison.

Effets des options (héritages, options de classe, dons, aptitudes) : rpg-rules ne reprend pas les « rule elements »
de Foundry. Il en tire seulement les maîtrises de compétence fixes (`effects`), les entrées accordées (`grants`) et,
pour le reste, les statistiques que l'option peut changer sans que le module les calcule (`affects`) : un service
ne présente alors pas la valeur touchée comme calculée.
"""
import hashlib
import json
import re

from rpg_rules.core.slug import slugify
from rpg_rules.ingest.foundry import drop_reserved, reserved_terms, to_markdown

BOOK = "Starfinder Player Core"
REPRINTED_FROM = "Pathfinder Player Core"
CLASSES = ("envoy", "mystic", "operative", "solarian", "soldier", "witchwarper")
# Noms de peuples de l'univers (vesk, ysoki, lashunta…) : noms propres possibles, donc Reserved Material par prudence.
ANCESTRIES = ("human", "android")
# Ascendances du paquet au nom commun ; toutes les autres sont des peuples de l'univers, cherchés comme termes réservés
# dans les noms, les textes et les traits de la référence de création (`setting_terms`).
COMMON_ANCESTRIES = ("human", "android", "dwarf", "elf", "gnome", "goblin", "halfling", "orc")
OPTION_TAGS = {"envoy-leadership-style": "envoy", "mystic-connection": "mystic", "operative-specialization": "operative",
               "soldier-fighting-style": "soldier", "witchwarper-paradox": "witchwarper",
               "witchwarper-anchor": "witchwarper"}
EXCLUDED = {
    "background/brutaris-player": "name of a sport of the setting",
    "background/disciple": "needs a deity (Reserved Material)",
    "background/raised-by-belief": "needs a deity (Reserved Material)",
    "feature/gap-influenced": "named after an event of the setting (the Gap)",
    "feat/divine-bond": "needs a deity (Reserved Material)",
    "feat/religious-talisman": "needs a deity (Reserved Material)",
    "armor/abadarcorp-travel-suit": "named after a deity of the setting",
    "armor/defrex-hide": "named after a creature of the setting",
    "armor/hidden-soldier-armor": "named after an organization of the setting",
    "armor/kyokor-plating": "named after a creature of the setting",
    "armor/shotalashu-armor": "named after a creature of the setting",
    "armor/skyfire-armor": "named after an organization of the setting (Skyfire Legion)",
    "armor/vesk-scales": "named after a people of the setting",
    "armor/veskarium-imperial-plate": "named after a nation of the setting",
    "weapon/aucturnite-chakram": "named after a planet of the setting",
    "weapon/doshko": "weapon of a people of the setting",
    "weapon/plasma-doshko": "weapon of a people of the setting",
    "weapon/skyfire-sword": "named after an organization of the setting (Skyfire Legion)",
}
ATTRIBUTES = ("str", "dex", "con", "int", "wis", "cha")
SKILLS = ("acrobatics", "arcana", "athletics", "computers", "crafting", "deception", "diplomacy", "intimidation",
          "medicine", "nature", "occultism", "performance", "piloting", "religion", "society", "stealth", "survival",
          "thievery")
SIZES = {"tiny": "tiny", "sm": "small", "med": "medium", "lg": "large"}
STATISTICS = ("perception", "speed", "hp", "ac", "saves", "skills")
# Rule elements sans effet sur les statistiques de la fiche (sens, notes, résistances, frappes, dégâts…).
NO_STATISTIC = {"Sense", "RollOption", "Note", "Strike", "Resistance", "Weakness", "Immunity", "SpecialResource",
                "ActorTraits", "Aura", "EphemeralEffect", "AdjustDegreeOfSuccess", "MartialProficiency", "CraftingAbility",
                "DamageDice", "CriticalSpecialization", "SubstituteRoll", "TokenLight", "TokenImage", "DamageAlteration",
                "AdjustStrike", "RollTwice"}

SCHEMAS = {
    "ancestry": {"properties": {"hp": {"type": "integer"}, "size": {"type": "string"}, "speed": {"type": "integer"},
                                "boosts": {"type": "array"}, "flaws": {"type": "array"}, "vision": {"type": ["string", "null"]},
                                "traits": {"items": {"type": "string"}, "type": "array"}},
                 "required": ["hp", "size", "speed", "boosts", "flaws", "vision", "traits"],
                 "x-filters": [], "x-label": {"en": "Ancestry", "fr": "Ascendance"}},
    "heritage": {"properties": {"ancestry": {"type": "string"}, "traits": {"items": {"type": "string"}, "type": "array"}},
                 "required": ["ancestry", "traits"],
                 "x-filters": [{"field": "ancestry", "name": "ancestry", "op": "eq", "type": "string"}],
                 "x-label": {"en": "Heritage", "fr": "Héritage"}},
    "background": {"properties": {"boosts": {"type": "array"}, "skills": {"type": "array"}, "lore": {"type": "array"},
                                  "traits": {"items": {"type": "string"}, "type": "array"}},
                   "required": ["boosts", "skills", "lore", "traits"], "x-filters": [],
                   "x-label": {"en": "Background", "fr": "Historique"}},
    "class": {"properties": {"hp": {"type": "integer"}, "key_attributes": {"type": "array"}, "traits": {"type": "array"}},
              "required": ["hp", "key_attributes", "traits"], "x-filters": [], "x-label": {"en": "Class", "fr": "Classe"}},
    "feature": {"properties": {"class": {"type": ["string", "null"]}, "option_of": {"type": ["string", "null"]},
                               "traits": {"items": {"type": "string"}, "type": "array"}},
                "required": ["class", "option_of", "traits"],
                "x-filters": [{"field": "class", "name": "class", "op": "eq", "type": "string"}],
                "x-label": {"en": "Class feature", "fr": "Aptitude de classe"}},
    "feat": {"properties": {"level": {"type": "integer"}, "category": {"type": "string"},
                            "prerequisites": {"items": {"type": "string"}, "type": "array"},
                            "traits": {"items": {"type": "string"}, "type": "array"}},
             "required": ["level", "category", "prerequisites", "traits"],
             "x-filters": [{"field": "category", "name": "category", "op": "eq", "type": "string"}],
             "x-label": {"en": "Feat", "fr": "Don"}},
    "armor": {"properties": {"category": {"type": "string"}, "ac_bonus": {"type": "integer"},
                             "dex_cap": {"type": ["integer", "null"]}, "strength": {"type": ["integer", "null"]},
                             "speed_penalty": {"type": "integer"}, "check_penalty": {"type": "integer"},
                             "price": {"type": ["integer", "null"]}, "traits": {"items": {"type": "string"}, "type": "array"}},
              "required": ["category", "ac_bonus", "dex_cap", "strength", "speed_penalty", "check_penalty", "price", "traits"],
              "x-filters": [{"field": "category", "name": "category", "op": "eq", "type": "string"}],
              "x-label": {"en": "Armor", "fr": "Armure"}},
    "weapon": {"properties": {"category": {"type": "string"}, "group": {"type": ["string", "null"]},
                              "damage": {"type": ["string", "null"]}, "range": {"type": ["integer", "null"]},
                              "price": {"type": ["integer", "null"]}, "traits": {"items": {"type": "string"}, "type": "array"}},
               "required": ["category", "group", "damage", "range", "price", "traits"],
               "x-filters": [{"field": "category", "name": "category", "op": "eq", "type": "string"}],
               "x-label": {"en": "Weapon", "fr": "Arme"}},
}
SECTION_OF = {"ancestry": "ancestries", "heritage": "heritages", "background": "backgrounds", "class": "classes",
              "feature": "features", "feat": "feats", "armor": "armor", "weapon": "weapons"}
SECTIONS = [
    ("ancestries", "Ancestries", "Ancestries from Starfinder Player Core whose name is not a proper noun of the setting."),
    ("heritages", "Heritages", "Heritages of the imported ancestries."),
    ("backgrounds", "Backgrounds", "Backgrounds from Starfinder Player Core."),
    ("classes", "Classes", "Classes from Starfinder Player Core."),
    ("features", "Class features", "Class features and class options gained at 1st level."),
    ("feats", "Feats", "Ancestry, class, general and skill feats of 1st level."),
    ("armor", "Armor", "Common armor of item level 0."),
    ("weapons", "Weapons", "Common weapons of item level 0."),
]
LABEL = lambda en, fr: {"en": en, "fr": fr}  # noqa: E731
STEPS = [("ancestry", LABEL("Ancestry", "Ascendance")), ("heritage", LABEL("Heritage", "Héritage")),
         ("background", LABEL("Background", "Historique")), ("class", LABEL("Class", "Classe")),
         ("attributes", LABEL("Attribute boosts", "Primes de caractéristique")),
         ("skills", LABEL("Skills", "Compétences")), ("feats", LABEL("Feats", "Dons")),
         ("equipment", LABEL("Equipment", "Équipement"))]
RANKS = [("untrained", 0, False, LABEL("Untrained", "Inexpérimenté")), ("trained", 2, True, LABEL("Trained", "Qualifié")),
         ("expert", 4, True, LABEL("Expert", "Expert")), ("master", 6, True, LABEL("Master", "Maître")),
         ("legendary", 8, True, LABEL("Legendary", "Légendaire"))]


def publication(doc):
    return (doc.get("system") or {}).get("publication") or {}


def boosts(value):
    """Foundry `{"0": {"value": [...]}, …}` -> listes d'attributs (les six : prime libre) ; une liste vide n'en donne pas."""
    return [options for key in sorted((value or {}), key=int)
            if (options := [a for a in ATTRIBUTES if a in (value[key].get("value") or [])])]


def price(system):
    value = ((system.get("price") or {}).get("value") or {})
    return value.get("sp") if set(value) <= {"sp"} and isinstance(value.get("sp"), int) else None


class Source:
    """Entrées de `packs/sf2e`, plus celles de Pathfinder Player Core que Starfinder Player Core réimprime
    (`build/duplicates.json` : dons, historiques), rangées sous le paquet sf2e qui les cite."""

    def __init__(self, root):
        self.root = root / "packs" / "sf2e"
        self.by_name = {}
        self.docs = []
        self.reprints = set()
        duplicates = json.loads((root / "build" / "duplicates.json").read_text(encoding="utf-8"))
        reprinted = next(group["entries"] for group in duplicates if group["publication"] == BOOK)
        files = [(path.relative_to(self.root).parts[0], path, False) for path in sorted(self.root.rglob("*.json"))]
        for pack in ("feats", "backgrounds"):
            names = set(reprinted.get(pack) or [])
            files += [(pack, path, True) for path in sorted((root / "packs" / "pf2e" / pack).rglob("*.json"))
                      if path.name != "_folders.json" and json.loads(path.read_bytes()).get("name") in names]
        for pack, path, reprint in files:
            if path.name == "_folders.json":
                continue
            raw = path.read_bytes()
            doc = json.loads(raw)
            if not isinstance(doc, dict) or "system" not in doc:
                continue
            self.docs.append((pack, path, raw, doc))
            self.by_name[(pack, doc["name"])] = doc
            if reprint:
                self.reprints.add(id(doc))

    def resolve(self, uuid):
        match = re.fullmatch(r"Compendium\.(?:sf2e\.([a-z-]+)|pf2e\.(feats|backgrounds)-srd)\.Item\.(.+)", uuid or "")
        return self.by_name.get((match.group(1) or match.group(2), match.group(3))) if match else None

    def tagged(self, tag):
        return [doc for (pack, _), doc in self.by_name.items()
                if pack == "class-features" and tag in ((doc["system"].get("traits") or {}).get("otherTags") or [])]


def selector_statistic(selector):
    selector = str(selector)
    if any(word in selector for word in ("damage", "attack", "strike", "spell", "class-dc", "-dc")):
        return None
    if selector in ("perception", "initiative", "wis-based", "all", "check", "wis-based-checks"):
        return "perception"
    if "speed" in selector:
        return "speed"
    if selector in ("hp", "hp-per-level"):
        return "hp"
    if selector == "ac":
        return "ac"
    if selector in ("saving-throw", "fortitude", "reflex", "will"):
        return "saves"
    if selector in SKILLS or selector in ("skill-check", "lore-skill-check"):
        return "skills"
    return "*"


def option_flags(doc):
    """Drapeaux des ChoiceSet d'un document qui choisissent une option de classe (`options` de la facette)."""
    return {rule.get("flag") for rule in doc["system"].get("rules") or [] if rule.get("key") == "ChoiceSet"
            and isinstance(rule.get("choices"), dict) and any(
                str(f).startswith("item:tag:") and str(f)[9:] in OPTION_TAGS for f in rule["choices"].get("filter") or [])}


def chosen_flags(doc):
    """Drapeaux de tous les ChoiceSet d'un document (le GrantItem qui suit accorde l'entrée choisie)."""
    return {rule.get("flag") for rule in doc["system"].get("rules") or [] if rule.get("key") == "ChoiceSet"}


def analyse(source, doc, seen=()):
    """(effets calculés, entrées accordées, statistiques touchées sans calcul) d'une option, aptitudes accordées comprises."""
    effects, grants, affects = [], [], set()
    if doc["name"] in seen:
        return effects, grants, affects
    seen = seen + (doc["name"],)
    for rule in doc["system"].get("rules") or []:
        key = rule.get("key")
        if key in NO_STATISTIC:
            continue
        if key in ("FlatModifier", "AdjustModifier"):
            if rule.get("predicate"):
                continue  # bonus de situation : il ne change pas une valeur affichée sur la fiche
            selectors = rule.get("selector") or rule.get("selectors") or []
            for selector in selectors if isinstance(selectors, list) else [selectors]:
                if selector_statistic(selector):
                    affects.add(selector_statistic(selector))
        elif key == "BaseSpeed":
            affects.add("speed")
        elif key == "ItemAlteration":
            if rule.get("itemType") not in ("weapon", "spell", "action", "feat"):  # coût d'une action, texte d'un don…
                affects.add("*")
        elif key == "ActiveEffectLike":
            path, value = str(rule.get("path", "")), rule.get("value")
            fixed = re.fullmatch(r"system\.skills\.([a-z]+)\.rank", path)
            if fixed and fixed.group(1) in SKILLS and type(value) is int and not rule.get("predicate") \
                    and rule.get("mode") == "upgrade":
                effects.append({"skill": fixed.group(1), "rank": value})
            elif path.startswith(("flags.", "system.build.languages", "inventory.", "system.resources",
                                  "system.proficiencies.attacks", "system.custom")):
                continue
            elif path.startswith("system.skills"):
                affects.add("skills")
            else:
                affects.add(next((s for s in ("speed", "perception", "hp", "saves") if s in path),
                                 "ac" if "defenses" in path or ".ac" in path else "*"))
        elif key == "GrantItem":
            if str(rule.get("uuid")).split("rulesSelections.")[-1].rstrip("}") in option_flags(doc):
                continue  # l'option de classe choisie : analysée à part (`options`)
            granted = source.resolve(rule.get("uuid")) if "{" not in str(rule.get("uuid")) else None
            if granted is None and str(rule.get("uuid")).split("rulesSelections.")[-1].rstrip("}") in chosen_flags(doc):
                continue  # entrée choisie par un ChoiceSet du même document, déjà compté par lui
            if granted is None:
                affects.add("*")
                continue
            grants.append(granted)
            more_effects, more_grants, more_affects = analyse(source, granted, seen)
            effects += more_effects
            grants += more_grants
            affects |= more_affects
        elif key == "ChoiceSet":
            choices = rule.get("choices")
            if isinstance(choices, dict) and choices.get("config") in ("skills", "specificLore"):
                affects.add("skills")
            elif isinstance(choices, dict) and choices.get("itemType") == "feat" and "item:category:skill" in (
                    choices.get("filter") or []):
                affects.add("skills")  # un don de compétence au choix : il ne change que des compétences
            elif isinstance(choices, list) and choices and all(
                    isinstance(c, dict) and str(c.get("value", "")).startswith("Compendium") for c in choices):
                for choice in choices:  # une entrée au choix dans une liste fermée : les effets possibles de chacune
                    candidate = source.resolve(choice["value"])
                    if candidate is None:
                        affects.add("*")
                        continue
                    more_effects, more_grants, more_affects = analyse(source, candidate, seen)
                    affects |= more_affects | {e["skill"] and "skills" for e in more_effects}
            elif isinstance(choices, dict) and isinstance(choices.get("filter"), list) and any(
                    str(f).startswith("item:tag:") and str(f)[9:] in OPTION_TAGS for f in choices["filter"]):
                continue  # option de classe : choix à part de la création (`options`)
            elif isinstance(choices, list) and all(
                    isinstance(c, dict) and isinstance(c.get("value"), str) and not c["value"].startswith("Compendium")
                    for c in choices):
                continue  # choix d'une valeur lue par une autre règle, déjà comptée par celle-ci
            else:
                affects.add("*")
        else:
            affects.add("*")
    return effects, grants, affects


def prerequisites(texts):
    """« trained in Athletics », « trained in Arcana, Nature, or Religion » -> une compétence au choix ; None sinon."""
    needs = []
    for text in texts:
        match = re.fullmatch(r"trained in ((?:[A-Z][a-z]+(?:, )?)+(?:,? or [A-Z][a-z]+)?)", text.strip())
        if not match:
            return None
        names = [slugify(n) for n in re.split(r",? or |, ", match.group(1))]
        if not all(name in SKILLS for name in names):
            return None
        needs.append({"any_trained": names})
    return needs


def setting_terms(source):
    """Noms des peuples de l'univers (ascendances du paquet hors `COMMON_ANCESTRIES`) et des entrées écartées par
    `EXCLUDED` : une phrase qui les cite est retirée, une entrée ou un trait qui les porte est écarté."""
    excluded = {ref.split("/", 1)[1] for ref in EXCLUDED}
    names = {doc["name"] for pack, _, _, doc in source.docs
             if (pack == "ancestries" and slugify(doc["name"]) not in COMMON_ANCESTRIES) or slugify(doc["name"]) in excluded}
    return re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?:s|n|ns|an|ans)?\b", re.I), \
        {slugify(name) for name in names}


def build(root, edition, report):
    """-> (entités par type, schémas, sections, données de la facette character_creation)."""
    source = Source(root)
    setting, setting_slugs = setting_terms(source)
    entities = {typ: {} for typ in SCHEMAS}
    creation = {"ancestries": {}, "heritages": {}, "backgrounds": {}, "classes": {}, "features": {}, "feats": {},
                "armor": {}, "weapons": {}}
    names = {}

    def keep(typ, doc, path, raw, data):
        """Entité de référence ou None quand l'entrée est écartée (licence, livre, nom réservé, relecture)."""
        relative = str(path.relative_to(root))
        report["files"].append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest()})
        ref = f"{typ}/{slugify(doc['name'])}"
        reason = None
        if not from_book(doc):
            reason = f"not ORC {BOOK}"
        elif ref in EXCLUDED:  # avant le filtre des noms : la raison écrite à la main reste dans le rapport
            reason = EXCLUDED[ref]
        elif reserved_terms(doc["name"]) or setting.search(doc["name"]):
            reason = "reserved name"
        elif typ in ("armor", "weapon") and setting.search((doc["system"].get("description") or {}).get("value") or ""):
            reason = "item of a people of the setting"
        elif ref in entities[typ]:
            reason = f"duplicate {ref}"
        if reason:
            report["skipped"].append({"path": relative, "reason": reason})
            return None
        text, removed = drop_reserved(to_markdown(((doc["system"].get("description") or {}).get("value")) or ""))
        text, more = drop_setting(text)
        report["removed_sentences"] += [{"path": relative, "sentence": sentence} for sentence in removed + more]
        if "traits" in data:
            data["traits"] = [trait for trait in data["traits"] if trait not in setting_slugs]
        entities[typ][ref] = {"edition_id": edition, "id": ref, "type": typ, "section_id": SECTION_OF[typ],
                              "name": {"en": doc["name"]}, "data": data, "localized": {"en": {}},
                              "text_md": {"en": text}, "page": {"en": None}, "refs": []}
        names[ref] = doc["name"]
        return ref

    def drop_setting(text):
        """Retire chaque phrase (ou élément de liste) qui cite un peuple ou une entrée écartée de l'univers."""
        kept_blocks, removed = [], []
        for block in text.split("\n"):
            sentences = re.split(r"(?<=[.!?])\s+", block)
            removed += [s for s in sentences if setting.search(s)]
            line = " ".join(s for s in sentences if not setting.search(s))
            if line.strip() or not block.strip():
                kept_blocks.append(line)
        return re.sub(r"\n{3,}", "\n\n", "\n".join(kept_blocks)).strip(), removed

    paths = {id(doc): (path, raw) for _, path, raw, doc in source.docs}

    def from_book(doc):
        title = REPRINTED_FROM if id(doc) in source.reprints else BOOK
        return publication(doc).get("license") == "ORC" and publication(doc).get("title") == title

    def ref_of(doc, typ):
        """Référence d'une entrée accordée, importée au passage (dons d'historique, aptitudes accordées)."""
        ref = f"{typ}/{slugify(doc['name'])}"
        if ref in entities[typ]:
            return ref
        system = doc["system"]
        traits = sorted((system.get("traits") or {}).get("value") or [])
        if typ == "feat":
            data = {"level": (system.get("level") or {}).get("value") or 0, "category": system.get("category") or "",
                    "prerequisites": [p.get("value", "") for p in (system.get("prerequisites") or {}).get("value") or []],
                    "traits": traits}
        else:
            data = {"class": None, "option_of": None, "traits": traits}
        if keep(typ, doc, *paths[id(doc)], data) is None:
            return None
        return ref

    def option(doc, typ):
        """Effets d'une option (héritage, aptitude, don) ; None si une entrée accordée est écartée."""
        effects, granted, affects = analyse(source, doc)
        grants = []
        for item in granted:
            pack = next(p for (p, name), d in source.by_name.items() if d is item)
            ref = ref_of(item, "feat" if pack == "feats" else "feature")
            if ref is None:
                return None
            grants.append(ref)
        value = {"effects": effects, "grants": sorted(set(grants))}
        if affects:
            value["affects"] = sorted(affects)
        return value

    def own_rules(doc):
        """Statistiques touchées par les règles portées par la classe ou l'ascendance elle-même (l'Envoy : une
        compétence au choix). Aucune n'est calculée : un rang de compétence fixe ou une entrée accordée y est compté
        comme touché, sans cas dans le paquet aujourd'hui."""
        effects, granted, affects = analyse(source, doc)
        affects |= {"skills"} if effects else set()
        affects |= {"*"} if granted else set()
        return {"affects": sorted(affects)} if affects else {}

    for pack, path, raw, doc in source.docs:
        system = doc["system"]
        traits = sorted((system.get("traits") or {}).get("value") or [])
        if pack == "ancestries" and slugify(doc["name"]) in ANCESTRIES:
            data = {"hp": system["hp"], "size": SIZES[system["size"]], "speed": system["speed"],
                    "boosts": boosts(system.get("boosts")), "flaws": boosts(system.get("flaws")),
                    "vision": None if system.get("vision") == "normal" else system.get("vision"), "traits": traits}
            ref = keep("ancestry", doc, path, raw, data)
            if ref:
                creation["ancestries"][ref] = {k: data[k] for k in ("hp", "size", "speed", "boosts", "flaws", "vision")} \
                    | {"heritages": [], "feats": []} | own_rules(doc)
        elif pack == "ancestries" and publication(doc).get("title") == BOOK:
            report["skipped"].append({"path": str(path.relative_to(root)),
                                      "reason": "ancestry named after a people of the setting (possible proper noun)"})
    for pack, path, raw, doc in source.docs:
        system = doc["system"]
        traits = sorted((system.get("traits") or {}).get("value") or [])
        if pack == "heritages" and f"ancestry/{(system.get('ancestry') or {}).get('slug')}" in creation["ancestries"]:
            ancestry = f"ancestry/{system['ancestry']['slug']}"
            value = option(doc, "heritage")
            if value is not None and (ref := keep("heritage", doc, path, raw, {"ancestry": ancestry, "traits": traits})):
                creation["heritages"][ref] = {"ancestry": ancestry} | value
                creation["ancestries"][ancestry]["heritages"].append(ref)
        elif pack == "classes" and slugify(doc["name"]) in CLASSES:
            data = {"hp": system["hp"], "key_attributes": list(system["keyAbility"]["value"]), "traits": traits}
            ref = keep("class", doc, path, raw, data)
            if ref is None:
                continue
            skills = system["trainedSkills"]
            creation["classes"][ref] = {
                "hp": system["hp"], "key_attributes": data["key_attributes"], "perception": system["perception"],
                "saves": dict(system["savingThrows"]),
                "skills": {"trained": [s for s in skills["value"] if s in SKILLS], "additional": skills["additional"]},
                "defenses": {k: system["defenses"][k] for k in ("unarmored", "light", "medium", "heavy")},
                "attacks": {k: system["attacks"][k] for k in ("unarmed", "simple", "martial", "advanced")},
                "features": [], "options": {}, "feats": []} | own_rules(doc)
            for item in system["items"].values():
                feature = source.resolve(item["uuid"])
                if item["level"] != 1 or feature is None:
                    continue
                choice = next((r for r in feature["system"].get("rules") or [] if r.get("key") == "ChoiceSet"
                               and isinstance(r.get("choices"), dict) and any(
                                   str(f)[9:] in OPTION_TAGS for f in r["choices"].get("filter") or [])), None)
                fref = f"feature/{slugify(feature['name'])}"
                if fref not in creation["features"]:  # une aptitude commune à deux classes (Spell Repertoire) : une entrée
                    value = option(feature, "feature")
                    if value is None or keep("feature", feature, *paths[id(feature)], {
                            "class": ref, "option_of": None, "traits": sorted(feature["system"]["traits"]["value"])}) is None:
                        continue
                    creation["features"][fref] = value
                creation["classes"][ref]["features"].append(fref)
                if choice:
                    tag = next(str(f)[9:] for f in choice["choices"]["filter"] if str(f)[9:] in OPTION_TAGS)
                    group = choice["flag"]
                    creation["classes"][ref]["options"][group] = {"feature": fref, "options": []}
                    for chosen in sorted(source.tagged(tag), key=lambda d: d["name"]):
                        value = option(chosen, "feature")
                        oref = keep("feature", chosen, *paths[id(chosen)],
                                    {"class": ref, "option_of": fref, "traits": sorted(chosen["system"]["traits"]["value"])})
                        if value is not None and oref is not None:
                            creation["features"][oref] = value
                            creation["classes"][ref]["options"][group]["options"].append(oref)
        elif pack == "backgrounds":
            if not from_book(doc):
                report["skipped"].append({"path": str(path.relative_to(root)), "reason": f"not ORC {BOOK}"})
                continue
            skills = system.get("trainedSkills") or {}
            data = {"boosts": boosts(system.get("boosts")), "skills": [s for s in skills.get("value") or [] if s in SKILLS],
                    "lore": list(skills.get("lore") or []), "traits": traits}
            if reserved_terms(" ".join(data["lore"])):
                report["skipped"].append({"path": str(path.relative_to(root)), "reason": "reserved Lore skill"})
                continue
            granted = [source.resolve(i["uuid"]) for i in (system.get("items") or {}).values()]
            if None in granted:
                report["skipped"].append({"path": str(path.relative_to(root)), "reason": "granted item not found"})
                continue
            ref = keep("background", doc, path, raw, data) if len(data["boosts"]) == 2 else None
            if ref is None:
                continue
            feats = [ref_of(feat, "feat") for feat in granted]
            if None in feats:
                del entities["background"][ref]
                report["skipped"].append({"path": str(path.relative_to(root)), "reason": "granted feat excluded"})
                continue
            creation["backgrounds"][ref] = {"boosts": data["boosts"], "skills": data["skills"], "lore": data["lore"],
                                            "feats": feats}
        elif pack == "equipment" and doc["type"] in ("armor", "weapon") and (system.get("level") or {}).get("value") == 0 \
                and (system.get("traits") or {}).get("rarity") == "common":
            if doc["type"] == "armor":
                data = {"category": system["category"], "ac_bonus": system["acBonus"], "dex_cap": system.get("dexCap"),
                        "strength": system.get("strength"), "speed_penalty": system.get("speedPenalty") or 0,
                        "check_penalty": system.get("checkPenalty") or 0, "price": price(system), "traits": traits}
                if (ref := keep("armor", doc, path, raw, data)):
                    creation["armor"][ref] = {k: data[k] for k in ("category", "ac_bonus", "dex_cap", "strength",
                                                                   "speed_penalty", "check_penalty", "price")}
                    creation["armor"][ref]["flexible"] = "flexible" in traits
            else:
                damage = system.get("damage") or {}
                data = {"category": system["category"], "group": system.get("group"),
                        "damage": f"{damage['dice']}{damage['die']} {damage.get('damageType', '')}".strip()
                        if damage.get("dice") and damage.get("die") else None,
                        "range": system.get("range"), "price": price(system), "traits": traits}
                if (ref := keep("weapon", doc, path, raw, data)):
                    creation["weapons"][ref] = {"category": data["category"], "price": data["price"]}
    for pack, path, raw, doc in source.docs:
        system = doc["system"]
        if pack != "feats" or (system.get("level") or {}).get("value") != 1 or system.get("category") not in ("ancestry", "class"):
            continue
        traits = sorted((system.get("traits") or {}).get("value") or [])
        owners = [f"ancestry/{t}" for t in traits if f"ancestry/{t}" in creation["ancestries"]] + \
                 [f"class/{t}" for t in traits if f"class/{t}" in creation["classes"]]
        if not owners or not from_book(doc):
            continue
        texts = [p.get("value", "") for p in (system.get("prerequisites") or {}).get("value") or []]
        needs = prerequisites(texts)
        if needs is None:
            report["skipped"].append({"path": str(path.relative_to(root)), "reason": "prerequisite not structured"})
            continue
        value = option(doc, "feat")
        ref = ref_of(doc, "feat") if value is not None else None
        if ref is None:
            continue
        creation["feats"][ref] = {"category": system["category"], "prerequisites": needs} | value
        for owner in owners:
            creation["ancestries" if owner.startswith("ancestry/") else "classes"][owner]["feats"].append(ref)
    for feat in {f for b in creation["backgrounds"].values() for f in b["feats"]} - set(creation["feats"]):
        doc = source.by_name[("feats", names[feat])]
        value = option(doc, "feat")
        creation["feats"][feat] = {"category": doc["system"]["category"], "prerequisites": []} | (value or {"affects": ["*"]})
    for group in ("ancestries", "classes"):
        for value in creation[group].values():
            for key in ("heritages", "feats", "features"):
                if key in value:
                    value[key] = sorted(value[key])
    data = {
        "level": 1,
        "steps": [{"id": key, "label": label} for key, label in STEPS],
        "attributes": {"start": 0, "boost": 1, "flaw": -1, "max": 4, "free_boosts": 4},
        "ranks": [{"id": key, "rank": rank, "bonus": bonus, "adds_level": adds, "label": label}
                  for rank, (key, bonus, adds, label) in enumerate(RANKS)],
        "statistics": {
            "perception": {"attribute": "wis", "label": LABEL("Perception", "Perception")},
            "saves": {"fortitude": "con", "reflex": "dex", "will": "wis"},
            "armor_class": {"base": 10, "attribute": "dex", "label": LABEL("Armor Class", "Classe d'armure")},
            "hit_points": {"attribute": "con", "label": LABEL("Hit Points", "Points de vie")},
            "initiative": {"statistic": "perception", "label": LABEL("Initiative", "Initiative")},
            "speed": {"label": LABEL("Speed", "Vitesse")},
        },
        "skills": {"additional_attribute": "int", "lore_label": LABEL("Lore", "Connaissance")},
        # Malus d'armure aux tests : sur les compétences de FOR et de DEX, sauf si la FOR atteint celle de l'armure ;
        # une armure « flexible » n'en donne pas en Acrobaties ni en Athlétisme.
        "armor_rules": {"strength_reduces_speed_penalty_ft": 5, "check_penalty_attributes": ["str", "dex"],
                        "flexible_exempt_skills": ["acrobatics", "athletics"]},
        "scope": {"level": 1, "spells": False, "languages": False, "starting_credits": False,
                  "effects": "skill ranks granted by options; other effects are listed in `affects`, not computed"},
        **{key: {ref: creation[key][ref] for ref in sorted(creation[key])} for key in creation},
        "names": {ref: names[ref] for ref in sorted(names)},
    }
    sections = [(sid, title, body) for sid, title, body in SECTIONS]
    return entities, SCHEMAS, sections, data
