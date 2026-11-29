"""Lancement de sorts (lot 4, RM-12 à RM-16) pour le noyau d20.

`cast_spell` déduit le coût réel du contexte de la fiche (sort mineur, rituel, lancement sans emplacement,
emplacement de pacte ou de sort), vérifie les composantes V, S, M avec les états et l'inventaire, calcule le DD et
le bonus d'attaque depuis la fiche, applique la montée en niveau et renvoie un aperçu. Une fois la zone ou les
cibles placées, la recette validée du sort s'exécute comme une recette de monstre (lot 3), puis les ressources à
dépenser sont émises. Rien n'est décompté ici : la fiche retire l'emplacement et l'objet consommé (RM-2).
"""
from __future__ import annotations

import copy
import unicodedata
from types import SimpleNamespace

from ..conditions import ConditionEngine
from ..contract import Action
from .effects import normalize


def plain(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).lower()


def dice_text(part):
    dice = part.get("dice")
    text = f"{dice['count']}d{dice['faces']}" if dice else ""
    bonus = part.get("bonus") or 0
    return (text + (f" + {bonus}" if bonus > 0 else f" − {-bonus}" if bonus < 0 else "")) or str(bonus)


class SpellsMixin:
    """Mixin du noyau : nécessite `execute`, `rules_for`, `book` et `ability_modifier`."""

    # Lanceur --------------------------------------------------------------------------------------------

    def caster_classes(self, caster):
        return {c.class_.removeprefix("class/"): c.level for c in caster.classes}

    def character_level(self, caster):
        return caster.level or (sum(self.caster_classes(caster).values()) or None)

    def casting_class(self, caster, recipe, action):
        """Classe qui lance le sort : celle demandée, sinon la classe du lanceur de plus haut niveau qui a ce sort."""
        classes = self.caster_classes(caster)
        if action.casting_class:
            wanted = action.casting_class.removeprefix("class/")
            if wanted not in classes:
                raise ValueError("Casting class not in the creature's classes")
            return wanted
        eligible = [c for c in classes if c in recipe["spell"]["classes"]]
        return max(eligible, key=lambda c: (classes[c], c)) if eligible else None

    def spell_numbers(self, caster, cls, missing, needs_modifier=False):
        """DD, bonus d'attaque et modificateur d'incantation (SRD : 8 + maîtrise + modificateur).

        Le DD et le bonus fournis par la fiche priment ; il ne manque que ce qu'il faut pour calculer le reste.
        """
        params = self.package["spellcasting"]
        ability = caster.spellcasting_ability or params["class_ability"].get(cls or "")
        ability = {"strength": "str", "dexterity": "dex", "constitution": "con", "intelligence": "int",
                   "wisdom": "wis", "charisma": "cha"}.get(ability, ability)
        score = (caster.abilities or {}).get(ability) if ability else None
        modifier = self.ability_modifier(score) if score is not None else None
        prof = caster.proficiency_bonus
        dc = caster.spell_save_dc
        attack = caster.spell_attack_bonus
        if dc is None or attack is None or needs_modifier:
            if ability is None:
                missing.append(f"context.creatures[{caster.id}].spellcasting_ability")
            elif score is None:
                missing.append(f"context.creatures[{caster.id}].abilities.{ability}")
        if (dc is None or attack is None) and prof is None:
            missing.append(f"context.creatures[{caster.id}].proficiency_bonus")
        if modifier is not None and prof is not None:
            dc = dc if dc is not None else params["save_dc_base"] + prof + modifier
            attack = attack if attack is not None else params["attack_base"] + prof + modifier
        return {"ability": ability, "modifier": modifier, "dc": dc, "attack": attack}

    # Coût réel (RM-14) -----------------------------------------------------------------------------------

    def cast_options(self, caster, spell_id, level, action):
        """Toutes les façons de payer ce sort avec le contexte de la fiche, de la moins coûteuse à la plus coûteuse."""
        params = self.package["spellcasting"]
        classes = self.caster_classes(caster)
        if level == 0:
            return [{"kind": "cantrip", "slot_level": 0}]
        options = []
        for source, grant in sorted(params["free_casts"].items()):
            if spell_id != grant["spell"] or not {source, source.removeprefix("invocation/")} & set(caster.invocations):
                continue
            if classes.get(grant["class"], 0) < grant["minimum_class_level"]:
                continue
            tracked = next((f for f in caster.free_casts if f.source == source), None)
            remaining = tracked.remaining if tracked else None
            if grant["uses"] != "at_will" and remaining == 0:
                continue
            option = {"kind": "free", "source": source, "slot_level": level, "uses": grant["uses"],
                      "remaining": remaining if grant["uses"] != "at_will" else None}
            option.update({k: grant[k] for k in ("self_only", "precondition") if k in grant})
            options.append(option)
        for grant in caster.free_casts:
            if grant.spell == spell_id and grant.source not in params["free_casts"] and grant.remaining != 0:
                options.append({"kind": "free", "source": grant.source, "slot_level": level,
                                "uses": "at_will" if grant.remaining is None else "limited", "remaining": grant.remaining})
        options.sort(key=lambda o: (o["uses"] != "at_will", o["source"]))
        pact = caster.pact_slots
        if pact is not None and pact.remaining > 0:
            pact_level = pact.level or params["pact_magic"]["slot_level_by_class_level"].get(str(classes.get(params["pact_magic"]["class"], 0)))
            if pact_level and pact_level >= level:
                options.append({"kind": "pact_slot", "slot_level": pact_level, "remaining": pact.remaining})
        for slot in range(level, params["max_slot_level"] + 1):
            remaining = (caster.spell_slots or {}).get(str(slot), 0)
            if remaining > 0:
                options.append({"kind": "spell_slot", "slot_level": slot, "remaining": remaining})
        return options

    def choose_cost(self, options, action, level, spell):
        """Option retenue, ou (None, raison) : rituel, niveau demandé, puis gratuit, pacte, emplacement le plus bas."""
        if action.ritual:
            if not spell["ritual"]:
                return None, "not_a_ritual"
            return {"kind": "ritual", "slot_level": level, "extra_casting_seconds": 600}, None
        if level == 0:
            return options[0], None
        if action.slot_level is not None and action.slot_level < level:
            return None, "slot_below_spell_level"
        kinds = {"free": ("free",), "pact_slot": ("pact_slot",), "spell_slot": ("spell_slot",)}.get(action.resource, ("free", "pact_slot", "spell_slot"))
        candidates = [o for o in options if o["kind"] in kinds and (action.slot_level is None or o["slot_level"] == action.slot_level)]
        if not candidates:
            return None, "no_free_cast" if action.resource == "free" else "no_spell_slot"
        free = [o for o in candidates if o["kind"] == "free"]
        return (free or sorted(candidates, key=lambda o: (o["slot_level"], o["kind"] != "pact_slot")))[0], None

    # Composantes (RM-16) ---------------------------------------------------------------------------------

    def components(self, caster, recipe, cls, cost):
        """{"refusal": …} | {"doubt": …} | vérification : composantes satisfaites, objet à consommer, points non vérifiés."""
        spell = recipe["spell"]
        needs = spell["components"]
        checked, unverified, consume = {}, [], []
        records = self.book.effective([self.book.record(c) for c in caster.conditions])
        silenced = [r["id"] for r, _ in self.book.bricks(records, {"effect.cannot_speak"})]
        if needs["v"]:
            if silenced:
                return {"refusal": "verbal_component", "conditions": silenced}
            checked["v"] = True
        inventory = caster.inventory
        params = self.package["spellcasting"]
        allowed = params["focus"].get(cls or "", []) + [params["component_pouch"]]
        tools = [i for i in inventory or [] if i.quantity > 0 and (i.ref in allowed or spell_id_in(i, recipe["source"]))]
        if needs["m"]:
            cost_gp, consumed = spell["material_cost_gp"], spell["material_consumed"]
            if cost_gp is None and not consumed:
                if inventory is None:
                    unverified.append("m")
                elif tools:
                    checked["m"] = {"item": tools[0].id, "by": "component_for" if spell_id_in(tools[0], recipe["source"]) else "focus"}
                elif any(i.focus for i in inventory):
                    return {"doubt": "focus_unidentified", "items": [i.id for i in inventory if i.focus], "allowed": allowed}
                else:
                    return {"refusal": "material_component", "allowed": allowed}
            else:
                found = self.material_item(inventory, recipe, cost_gp)
                if found is None:
                    unverified.append("m")
                elif "refusal" in found or "doubt" in found:
                    return found
                else:
                    checked["m"] = found
                    if consumed:
                        consume.append({"brick": "item.consume", "creature": caster.id, "item": found["item"], "quantity": 1,
                                        "spell": recipe["source"]})
        if needs["s"]:
            # Une main libre ; celle qui tient le focaliseur ou la composante suffit quand le sort a une composante M.
            holds = needs["m"] and any(i.held for i in tools)
            if caster.free_hands is None:
                unverified.append("s")
            elif caster.free_hands == 0 and not holds:
                return {"refusal": "somatic_component"}
            else:
                checked["s"] = True
        return {"checked": checked, "unverified": unverified, "consume": consume}

    def material_item(self, inventory, recipe, cost_gp):
        """Objet précis d'une composante coûteuse ou consommée : désigné par la fiche, sinon reconnu par son nom."""
        if inventory is None:
            return None
        spell = recipe["spell"]
        explicit = [i for i in inventory if i.quantity > 0 and spell_id_in(i, recipe["source"])]
        if explicit:
            return {"item": explicit[0].id, "by": "component_for"}
        keywords = [plain(k) for k in ((spell["material"] or {}).get("keywords") or {}).values()]
        named = [i for i in inventory if i.quantity > 0 and keywords and any(k in plain(i.name) for k in keywords)]
        worthy = [i for i in named if cost_gp is None or (i.value_gp is not None and i.value_gp >= cost_gp)]
        if len(worthy) == 1:
            return {"item": worthy[0].id, "by": "name"}
        if worthy or any(i.value_gp is None for i in named):
            return {"doubt": "material_unidentified", "items": [i.id for i in named]}
        return {"refusal": "material_component", "material": spell["material"]["text"], "cost_gp": cost_gp}

    # Recette au niveau de lancement (RM-15) ------------------------------------------------------------------

    def scaled(self, recipe, slot_level, char_level, numbers):
        """Recette prête à exécuter : dés et cibles augmentés, DD, bonus d'attaque et modificateur substitués."""
        out = copy.deepcopy(recipe)
        higher = out.get("higher_levels")
        steps = max(0, slot_level - higher["base_level"]) if higher and slot_level else 0
        if steps and "dice_per_level" in higher:
            for extra in higher["dice_per_level"]:
                out[higher["applies_to"]][extra["part"]]["dice"]["count"] += extra["count"]*steps
        if steps and "targets_per_level" in higher:
            out["targets"]["count"] += higher["targets_per_level"]*steps
        upgrade = out.get("cantrip_upgrade")
        if upgrade and char_level:
            tier = max(int(level) for level in upgrade["dice_by_level"] if int(level) <= char_level)
            out[upgrade["applies_to"]][upgrade["part"]]["dice"]["count"] = upgrade["dice_by_level"][str(tier)]
        check = out.get("check")
        if check and check.get("dc") == "spell_save_dc":
            check["dc"] = numbers["dc"]
        if check and check.get("bonus") == "spell_attack":
            check["bonus"] = numbers["attack"]
        for part in out.get("healing", []):
            if part.get("bonus") == "spellcasting_modifier":
                part["bonus"] = numbers["modifier"]
        lingering = out.get("lingering") or {}
        if lingering.get("check", {}).get("dc") == "spell_save_dc":
            lingering["check"]["dc"] = numbers["dc"]
        for brick in [*out.get("on_failure_conditions", []), *lingering.get("on_failure_conditions", [])]:
            for trigger in brick.get("end_triggers", []):
                if trigger.get("dc") == "spell_save_dc":
                    trigger["dc"] = numbers["dc"]
        return out

    @staticmethod
    def lingering_of(recipe):
        """Ce que la table garde d'une zone durable (ZE-12 à ZE-15) : déclencheurs, une fois par tour, déplacement."""
        lingering = recipe.get("lingering") if recipe.get("status") == "validated" else None
        if not lingering:
            return None
        return {"triggers": lingering["triggers"], "once_per_turn": bool(lingering.get("once_per_turn")),
                **({"moves": lingering["moves"]} if lingering.get("moves") else {})}

    def duration_seconds(self, duration):
        units = self.package.get("time", {}).get("units", {})
        if duration["kind"] != "timed" or duration["unit"] not in units:
            return None
        return duration["amount"]*units[duration["unit"]]["seconds"]

    def preview(self, caster, spell_id, recipe, scaled, cost, options, components, numbers, slot_level):
        spell = recipe["spell"]
        out = {"brick": "spell.preview", "creature": caster.id, "spell": spell_id, "status": recipe["status"],
               "level": spell["level"], "slot_level": slot_level, "cost": cost, "options": options,
               "components": {**{k: v for k, v in spell["components"].items()}, **components},
               "concentration": spell["concentration"],
               "duration": {**spell["duration"], "seconds": self.duration_seconds(spell["duration"])},
               "range": recipe.get("range"), "dc": numbers["dc"], "attack_bonus": numbers["attack"]}
        if recipe["status"] != "validated":
            return out
        for key in ("check", "area", "targets"):
            if key in scaled:
                out[key] = scaled[key]
        for key in ("on_failure", "on_hit", "healing"):
            if scaled.get(key):
                out[key] = [{**p, "text": dice_text(p)} for p in scaled[key]]
        if scaled.get("on_failure_conditions"):
            out["conditions"] = [b["condition"] for b in scaled["on_failure_conditions"]]
        if self.lingering_of(recipe):
            out["lingering"] = self.lingering_of(recipe)
        base = self.scaled(recipe, recipe.get("higher_levels", {}).get("base_level", spell["level"]), 1, numbers)
        key = (recipe.get("higher_levels") or recipe.get("cantrip_upgrade") or {}).get("applies_to")
        if key and base.get(key) != scaled.get(key):
            out["upgrade"] = {"from": [dice_text(p) for p in base[key]], "to": [dice_text(p) for p in scaled[key]]}
        if "targets_per_level" in (recipe.get("higher_levels") or {}) and base["targets"] != scaled["targets"]:
            out["upgrade"] = {"targets_from": base["targets"]["count"], "targets_to": scaled["targets"]["count"]}
        if recipe.get("gm_notes"):
            out["gm_notes"] = recipe["gm_notes"]
        return out

    # Résolution ----------------------------------------------------------------------------------------------

    def resolve_cast(self, request, creatures, gate):
        action, context = request.action, request.context
        if action.user not in creatures:
            raise ValueError("Spell needs a known caster")
        spell_id = action.spell if (action.spell or "").startswith("spell/") else "spell/" + (action.spell or "")
        recipe = self.package.get("recipes", {}).get(spell_id)
        if recipe is None or recipe.get("activation") != "spell":
            raise ValueError("Unknown spell")
        caster, spell = creatures[action.user], recipe["spell"]
        rules = self.rules_for("casting_spells")
        referral = gate([action.user])
        if referral:
            return referral

        def refuse(reason, **extra):
            return {"outcome": "effects", "effects": [{"brick": "spell.refusal", "creature": caster.id, "spell": spell_id,
                                                       "reason": reason, **extra, "rules": rules}]}

        if spell["level"] == 0 and action.slot_level not in (None, 0):
            raise ValueError("Cantrips use no spell slot")
        cls = self.casting_class(caster, recipe, action)
        options = self.cast_options(caster, spell_id, spell["level"], action)
        free_sources = {o["source"] for o in options if o["kind"] == "free"}
        if caster.prepared_spells is not None and spell_id not in caster.prepared_spells and not free_sources:
            return refuse("not_prepared")
        cost, reason = self.choose_cost(options, action, spell["level"], spell)
        if cost is None:
            return refuse(reason, options=options, slot_level=action.slot_level)
        grant = self.package["spellcasting"]["free_casts"].get(cost.get("source", ""))
        if grant and not action.casting_class:
            # Un sort accordé par une manifestation est un sort de cette classe (caractéristique et focaliseur).
            cls = grant["class"]
        if cost.get("self_only") and (action.targets not in (None, [caster.id]) or action.area is not None):
            return refuse("self_only", cost=cost)
        components = self.components(caster, recipe, cls, cost)
        if "refusal" in components:
            return refuse(components.pop("refusal"), components=components)
        if "doubt" in components:
            return {"outcome": "gm_referral", "referral": {"reason": components.pop("doubt"), "spell": spell_id, **components,
                                                           "rules": [f"recipe:{spell_id}", *self.rules_for("spellcasting_focus", "component_pouch")]}}
        missing = []
        healing_modifier = any(p.get("bonus") == "spellcasting_modifier" for p in recipe.get("healing", []))
        numbers = self.spell_numbers(caster, cls, missing, healing_modifier)
        char_level = self.character_level(caster)
        if spell["level"] == 0 and recipe.get("cantrip_upgrade") and char_level is None:
            missing.append(f"context.creatures[{caster.id}].level")
        needs_numbers = recipe["status"] == "validated" and (recipe.get("check") or healing_modifier or recipe.get("cantrip_upgrade"))
        if missing and needs_numbers:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": missing, "rules": rules}}
        slot_level = cost["slot_level"] if spell["level"] else 0
        scaled = self.scaled(recipe, slot_level, char_level, numbers) if recipe["status"] == "validated" else recipe
        plan = self.preview(caster, spell_id, recipe, scaled, cost, options, components, numbers, slot_level)
        plan["rules"] = rules + self.rules_for(*(["concentration"] if spell["concentration"] else []),
                                               *(["ritual"] if cost["kind"] == "ritual" else []), *(["cantrip"] if not spell["level"] else []))
        placed = action.targets is not None or action.area is not None
        if action.preview or not placed and recipe["status"] == "validated" and ("targets" in scaled or "area" in scaled):
            return {"outcome": "effects", "effects": [plan]}
        if components["consume"] and not action.confirm_consumption:
            return {"outcome": "effects", "effects": [plan, {"brick": "spell.confirmation", "creature": caster.id, "spell": spell_id,
                                                             "consume": components["consume"], "confirm_with": "action.confirm_consumption",
                                                             "rules": rules}]}
        spend = self.spending(caster, spell_id, cost, components, spell, self.lingering_of(recipe))
        if recipe["status"] != "validated":
            extra = {"proposal": {k: v for k, v in recipe.items() if k not in ("name", "text_ref", "spell")}} if recipe["status"] == "proposed" else {}
            return {"outcome": "gm_referral", "referral": {"reason": "recipe_not_validated", "recipe": spell_id, "status": recipe["status"],
                                                           **extra, "cast": {"preview": plan, "effects": spend},
                                                           "rules": [f"recipe:{spell_id}"]}}
        if not placed:
            return {"outcome": "effects", "effects": [plan, *spend]}
        result = self.execute(normalize(scaled), spell_id, request, creatures, gate)
        if result["outcome"] != "effects":
            return result
        result["effects"] = [*spend, *result["effects"]]
        if scaled.get("on_failure_conditions"):
            self.apply_spell_conditions(scaled, spell, request, creatures, result)
        return result

    def spending(self, caster, spell_id, cost, components, spell, lingering=None):
        """Briques à appliquer par la fiche (RM-14, RM-16) et fin de la concentration précédente."""
        effects = [{"brick": "spell.cast", "creature": caster.id, "spell": spell_id, "slot_level": cost["slot_level"],
                    "concentration": spell["concentration"],
                    "duration": {**spell["duration"], "seconds": self.duration_seconds(spell["duration"])},
                    **({"lingering": lingering} if lingering else {})}]
        if spell["concentration"] and caster.concentrating_on:
            effects.append({"brick": "effect.breaks_concentration", "creature": caster.id, "ended": caster.concentrating_on,
                            "rules": self.rules_for("concentration")})
        if cost["kind"] in ("spell_slot", "pact_slot") or cost["kind"] == "free" and cost["uses"] != "at_will":
            effects.append({"brick": "resource.spend", "creature": caster.id, "resource": cost["kind"],
                            "slot_level": cost["slot_level"], **({"source": cost["source"]} if "source" in cost else {})})
        return effects + components["consume"]

    def resolve_zone_trigger(self, request, creatures, gate):
        """Effet d'une zone durable sur une créature (ZE-13) : elle y entre, y commence ou y finit son tour, ou la zone se
        déplace sur elle. Le sort n'est pas relancé : ni coût, ni concentration ; le DD reste celui du lanceur.
        La table signale l'événement ; rpg-rules dit s'il déclenche la zone selon la recette."""
        action = request.action
        spell_id = action.spell if (action.spell or "").startswith("spell/") else "spell/" + (action.spell or "")
        recipe = self.package.get("recipes", {}).get(spell_id)
        if recipe is None or recipe.get("activation") != "spell":
            raise ValueError("Unknown spell")
        if action.user not in creatures:
            raise ValueError("Zone trigger needs its caster")
        if action.event is None or action.event.type not in self.package["zones"]["lingering_triggers"]:
            raise ValueError("Unknown zone trigger")
        targets = action.targets if action.targets is not None else [action.event.creature]
        if not targets or any(t not in creatures for t in targets):
            raise ValueError("Unknown target")
        rules = [f"recipe:{spell_id}", *self.rules_for("area_of_effect")]
        if recipe["status"] != "validated":
            return {"outcome": "gm_referral", "referral": {"reason": "recipe_not_validated", "recipe": spell_id,
                                                           "status": recipe["status"], "trigger": action.event.type, "rules": rules}}
        lingering = recipe.get("lingering") or {}
        header = {"brick": "outcome.zone_trigger", "spell": spell_id, "user": action.user, "trigger": action.event.type,
                  "creatures": targets, "once_per_turn": bool(lingering.get("once_per_turn")), "rules": rules}
        if action.event.type not in lingering.get("triggers", []):
            return {"outcome": "effects", "effects": [{**header, "triggered": False}]}
        # Only the creatures the zone acts on: the caster rolls nothing here, its conditions do not stop the zone.
        caster_id = action.user
        gate = (lambda involved, inner=gate: inner([c for c in involved if c != caster_id or c in targets]))
        referral = gate(targets)
        if referral:
            return referral
        caster, spell = creatures[action.user], recipe["spell"]
        level = spell["level"] if action.slot_level is None else action.slot_level
        if level < spell["level"]:
            raise ValueError("Slot below the spell level")
        missing = []
        numbers = self.spell_numbers(caster, self.casting_class(caster, recipe, action), missing)
        if missing:
            return {"outcome": "gm_referral", "referral": {"reason": "insufficient_context", "missing": missing, "rules": rules}}
        scaled = self.scaled(recipe, level, self.character_level(caster), numbers)
        part = scaled if lingering["effect"] == "cast" else scaled["lingering"]
        effect = {k: part[k] for k in ("check", "on_failure", "on_failure_conditions") if k in part}
        placed = request.model_copy(update={"action": action.model_copy(update={"targets": targets, "area": None})})
        result = self.execute(normalize(effect), spell_id, placed, creatures, gate)
        if result["outcome"] != "effects":
            return result
        result["effects"] = [{**header, "triggered": True}, *result["effects"]]
        if effect.get("on_failure_conditions"):
            self.apply_spell_conditions(effect, spell, placed, creatures, result)
        return result

    def apply_spell_conditions(self, recipe, spell, request, creatures, result):
        """États posés sur un jet raté (RM-12) : le moteur d'états du lot 2 les applique, avec la durée et la concentration du sort."""
        failed = [e["creature"] for e in result["effects"] if e["brick"] == "outcome.d20_test" and e["test"] == "saving_throw"
                  and not e["success"]]
        engine = ConditionEngine(self.package, None)
        seconds = self.duration_seconds(spell["duration"])
        caster = request.action.user
        # Immunités aux états du stat block comprises (RM-18).
        creatures = {cid: c.model_copy(update={"condition_immunities": self.view(c).condition_immunities}) for cid, c in creatures.items()}
        for cid in failed:
            for brick in recipe["on_failure_conditions"]:
                triggers = list(brick.get("end_triggers", []))
                if spell["concentration"]:
                    triggers.append({"brick": "end.concentration", "creature": "source"})
                if seconds:
                    triggers.append({"brick": "end.duration", "seconds": seconds})
                applied = engine.apply(SimpleNamespace(
                    action=Action(kind="apply_condition", target=cid, condition=brick["condition"], source=caster, end_triggers=triggers),
                    context=request.context, rolls=[]), creatures)
                if applied["outcome"] == "gm_referral":
                    result.setdefault("notes", []).append({"code": "condition_not_encoded", "creature": cid, **applied["referral"]})
                    continue
                result["effects"].extend(applied.get("effects", []))
                result.setdefault("conditions", {}).update(applied.get("conditions", {}))
                if applied.get("notes"):
                    result.setdefault("notes", []).extend(applied["notes"])


def spell_id_in(item, spell_id):
    return spell_id in item.component_for
