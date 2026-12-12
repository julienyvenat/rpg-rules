"""Événements de combat (CDC Effets visuels de combat, EV-5, EV-6) : ce qui s'est passé, lu dans les briques d'une
résolution terminée. Ils ne sont produits qu'avec `outcome: effects`, donc jamais avant les dés. Chaque événement porte
l'élément qui l'a causé (sort, action de monstre, état, action décrite par la table) avec ce qui sert à lui associer un
effet visuel : école de magie, types de dégâts, forme de zone, mode d'attaque."""

DELIVERY = {"attack_roll": "attack", "saving_throw": "save"}


def damage_types(node, found=None):
    """Types de dégâts d'une recette, dans l'ordre où elle les cite, sans doublon."""
    found = [] if found is None else found
    if isinstance(node, dict):
        if node.get("brick") == "damage.roll" and node.get("damage_type") and node["damage_type"] not in found:
            found.append(node["damage_type"])
        for value in node.values():
            damage_types(value, found)
    elif isinstance(node, list):
        for value in node:
            damage_types(value, found)
    return found


def recipe_element(kind, ref, recipe):
    check = recipe.get("check") or {}
    delivery = check.get("kind") or DELIVERY.get(check.get("test"))
    range_kind = (recipe.get("range") or {}).get("kind")
    if check.get("test") == "attack_roll" and not check.get("kind"):
        delivery = "melee" if range_kind in ("reach", "touch") else "ranged" if range_kind == "feet" else "attack"
    return {"kind": kind, "ref": ref, "label": None, "school": (recipe.get("spell") or {}).get("school"),
            "damage_types": damage_types(recipe), "shape": (recipe.get("area") or {}).get("shape"),
            "delivery": delivery, "range": range_kind, "healing": bool(recipe.get("healing"))}


def action_element(action):
    """Action décrite par la table (arme, piège, décision du MJ) : son libellé tient lieu de référence."""
    check = action.check.test if action.check else "attack_roll" if action.kind == "attack_roll" else None
    return {"kind": "action", "ref": None, "label": action.label, "school": None,
            "damage_types": list(dict.fromkeys(part.damage_type for part in action.damage)),
            "shape": action.area.shape if action.area else None, "delivery": DELIVERY.get(check), "range": None,
            "healing": bool(action.healing) or action.kind == "healing"}


def condition_element(condition):
    return {"kind": "condition", "ref": condition, "label": None, "school": None, "damage_types": [], "shape": None,
            "delivery": None, "range": None, "healing": False}


def element_of(package, action):
    recipes = package.get("recipes", {})
    if action.kind in ("cast_spell", "zone_trigger") and action.spell:
        ref = action.spell if action.spell.startswith("spell/") else "spell/" + action.spell
        if ref in recipes:
            return recipe_element("spell", ref, recipes[ref])
    if action.kind == "recipe" and action.recipe in recipes:
        recipe = recipes[action.recipe]
        return recipe_element("spell" if action.recipe.startswith("spell/") else "monster_action", action.recipe, recipe)
    if action.kind in ("apply_condition", "remove_condition", "condition_event", "expire_conditions"):
        return None
    return action_element(action)


def point(value):
    return {"x": value.x, "y": value.y} if value is not None else None


def combat_events(package, action, effects):
    """Événements d'une résolution terminée, dans l'ordre des briques. `None` pour la surbrillance d'une zone."""
    if action.kind == "area_of_effect":
        return None
    element = element_of(package, action)
    events, touched = [], []
    for brick in effects:
        name = brick["brick"]
        if name == "outcome.zone":
            touched = [hit["creature"] for hit in brick["touched"]]
            area = action.area
            events.append({"type": "zone_placed", "source": action.user, "shape": brick["shape"], "size_feet": brick["size_feet"],
                           "width_feet": brick["width_feet"],
                           "origin": point(area.origin if area else None), "direction": point(area.direction if area else None),
                           "feet_per_cell": brick["feet_per_cell"], "targets": touched,
                           "lingering": any(e["brick"] == "spell.cast" and "lingering" in e for e in effects), "element": element})
        elif name == "spell.cast":
            targets = action.targets if action.targets is not None else None
            events.append({"type": "spell_cast", "source": brick["creature"], "targets": targets, "element": element})
        elif name == "outcome.d20_test" and brick["test"] == "attack_roll":
            target = (brick.get("target") or {}).get("creature") or action.target
            events.append({"type": "attack_resolved", "source": brick["creature"], "target": target, "hit": brick["success"],
                           "critical": brick["critical"], "natural": brick["natural"], "element": element})
        elif name == "outcome.damage":
            hit_points = brick.get("hit_points")
            events.append({"type": "damage", "source": brick["source"], "target": brick["creature"],
                           "damage_types": list(dict.fromkeys(c["damage_type"] for c in brick["components"])),
                           "total": brick["total"], "result": brick["result"], "critical": brick["critical"],
                           "dropped_to_zero": hit_points["dropped_to_zero"] if hit_points else None, "element": element})
        elif name == "outcome.healing":
            events.append({"type": "healing", "source": brick["source"], "target": brick["creature"], "total": brick["total"],
                           "element": element})
        elif name == "effect.apply_condition":
            events.append({"type": "condition_applied", "source": brick.get("source"), "target": brick["creature"],
                           "condition": brick["condition"], "element": element or condition_element(brick["condition"])})
        elif name == "effect.remove_condition":
            events.append({"type": "condition_removed", "target": brick["creature"], "condition": brick["condition"],
                           "reason": brick["reason"], "element": element or condition_element(brick["condition"])})
    for event in events:
        if event["type"] == "spell_cast" and event["targets"] is None:
            event["targets"] = touched
    return events
