"""Tables aléatoires (CDC Tables aléatoires, lot 0, paquet 1.10.0) : tirage pondéré ou par plage de dés, renvois entre
tables, filtre par le niveau du groupe, ligne choisie par le MJ. Sans hasard propre (RM-3, RM-4) : le dé vient de la
table (`rolls`) ou d'une graine (`seed`), comme le stock d'un marchand."""
from __future__ import annotations

import hashlib

ROLL_ID = "table_roll:{}"


def table_ref(ref):
    return ref.removeprefix("rules:")


class RandomTables:
    def __init__(self, package, referral, monster_xp):
        self.spec = package["random_tables"]
        self.referral = referral
        self.monster_xp = monster_xp  # ref `monster/<slug>` -> XP du bloc de stats, None si inconnu

    # ---- tables connues : celles du paquet (lecture seule) et celles envoyées par l'appelant ----
    def tables(self, action):
        given = {}
        sent = list(action.tables) + ([action.table] if action.table is not None and not isinstance(action.table, str) else [])
        if len(sent) > self.spec["max_tables"]:
            raise ValueError("Too many tables")
        for table in sent:
            data = table.model_dump(exclude_none=True)
            if data["id"] in given or table_ref(data["id"]) in self.spec["tables"]:
                raise ValueError("Duplicate table id")
            given[data["id"]] = {**data, "origin": data.get("origin", "caller")}
        return given

    def lookup(self, given, ref):
        table = self.spec["tables"].get(table_ref(ref)) or given.get(ref)
        if table is None:
            raise ValueError("Unknown table")
        return table

    def check(self, given, start):
        """Refuse avant tout tirage une table mal formée, un renvoi inconnu, un cycle ou une chaîne trop longue. Chaque
        table n'est vérifiée qu'une fois : sa hauteur (renvois enchaînés au plus sous elle) est retenue."""
        heights, visiting = {}, set()

        def height(table):
            if table["id"] in heights:
                return heights[table["id"]]
            if table["id"] in visiting:
                raise ValueError("Linked tables form a cycle")
            visiting.add(table["id"])
            rows = table["rows"]
            ids = [row["id"] for row in rows]
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate row id")
            ranged = [row for row in rows if "range" in row]
            if table.get("dice"):
                faces = table["dice"]["faces"]
                spans = sorted(tuple(row["range"]) for row in ranged)
                if len(ranged) != len(rows) or (rows and (spans[0][0] != 1 or spans[-1][1] != faces
                                                          or any(lo > hi for lo, hi in spans)
                                                          or any(b[0] != a[1] + 1 for a, b in zip(spans, spans[1:])))):
                    raise ValueError("Ranges must cover the die without gap or overlap")
            elif ranged:
                raise ValueError("A table with ranges needs its die")
            elif sum(row.get("weight", 1) for row in rows) > self.spec["max_faces"]:
                raise ValueError("Total weight is too high")
            below = max((1 + height(self.lookup(given, row["table"])) for row in rows if "table" in row), default=0)
            if below > self.spec["max_depth"]:
                raise ValueError("Linked tables are nested too deeply")
            visiting.discard(table["id"])
            heights[table["id"]] = below
            return below
        height(start)

    # ---- filtre par les lignes des joueurs et par le niveau du groupe (TA-9), avant le tirage ----
    def eligible(self, table, lines, party, budget, size):
        kept, filtered = [], []
        for row in table["rows"]:
            if lines.intersection(row.get("themes", ())):
                filtered.append({"row": row["id"], "reason": "player_line"})
                continue
            if party is None:
                kept.append(row)
                continue
            levels = row.get("levels")
            if levels and not levels["min"] <= party.level <= levels["max"]:
                filtered.append({"row": row["id"], "reason": "party_level"})
                continue
            ref = table_ref(row.get("ref") or "")
            if table["category"] == "encounter" and ref.startswith("monster/"):
                xp = self.monster_xp(ref)
                if xp is None:
                    raise ValueError("Unknown monster")
                count = min(budget // xp, self.spec["max_creatures_per_character"] * size) if xp else 0
                if not count or xp * count < self.spec["min_budget_share"] * budget:
                    filtered.append({"row": row["id"], "reason": "party_level"})
                    continue
                row = {**row, "count": count, "xp": xp * count}
            kept.append(row)
        return kept, filtered

    def needs_party(self, given, start):
        seen, todo = set(), [start]
        while todo:
            table = todo.pop()
            if table["id"] in seen:
                continue
            seen.add(table["id"])
            for row in table["rows"]:
                if "levels" in row or (table["category"] == "encounter" and table_ref(row.get("ref") or "").startswith("monster/")):
                    return True
                if "table" in row:
                    todo.append(self.lookup(given, row["table"]))
        return False

    @staticmethod
    def die(table, rows, filtered):
        """Faces du dé et ligne de chaque valeur : le dé de la table si rien n'est filtré, sinon un dé de la somme des
        largeurs (poids ou plages) des lignes restantes."""
        if table.get("dice") and not filtered:
            return table["dice"]["faces"], lambda value: next(r for r in rows if r["range"][0] <= value <= r["range"][1])
        widths = [row["range"][1] - row["range"][0] + 1 if "range" in row else row.get("weight", 1) for row in rows]

        def pick(value):
            for row, width in zip(rows, widths):
                value -= width
                if value <= 0:
                    return row
        return sum(widths), pick

    @staticmethod
    def text(texts, lang, default=None):
        return texts.get(lang) or next(iter(texts.values()), default) if texts else default

    def roll(self, request, lang):
        action = request.action
        if action.table is None:
            raise ValueError("A table roll needs a table")
        if action.seed is not None and request.rolls:
            raise ValueError("Give either a seed or dice")
        given = self.tables(action)
        start = self.lookup(given, action.table if isinstance(action.table, str) else action.table.id)
        self.check(given, start)
        if action.party is None and self.needs_party(given, start):
            return self.referral("insufficient_context", missing=["action.party"])
        size = (action.party.size if action.party and action.party.size else self.spec["default_party_size"])
        difficulty = action.difficulty or self.spec["default_difficulty"]
        budget = (self.spec["xp_budget"][str(action.party.level)][self.spec["difficulties"].index(difficulty)] * size
                  if action.party else None)
        supplied = {roll.id: roll for roll in request.rolls}
        used, steps, rules = set(), [], []
        table, step = start, 0
        while True:
            rules += [f"rule:{table['rule']}"] if "rule" in table else []
            if not table["rows"]:
                return self.leftover(supplied, used, self.referral("table_empty", rules, table=table["id"]))
            rows, filtered = self.eligible(table, set(action.lines), action.party, budget, size)
            if not rows:
                return self.leftover(supplied, used, self.referral("table_filtered", rules, table=table["id"],
                                                                     filtered=filtered))
            die = None
            if step == 0 and action.choose is not None:
                row = next((r for r in rows if r["id"] == action.choose), None)
                if row is None:
                    raise ValueError("Chosen row is unknown or filtered out")
            else:
                faces, pick = self.die(table, rows, filtered)
                roll_id = ROLL_ID.format(step)
                if roll_id in supplied:
                    dice = supplied[roll_id].dice
                    if dice is None or len(dice) != 1 or not 1 <= dice[0] <= faces:
                        raise ValueError("Invalid die for the table")
                    value = dice[0]
                    used.add(roll_id)
                elif action.seed is not None:
                    # Une relance mêle le tirage relancé à la graine : même graine, autre dé (toujours reproductible).
                    salt = f":{action.reroll_of}" if action.reroll_of else ""
                    digest = hashlib.sha256(f"{action.seed}:{step}:{table['id']}{salt}".encode()).hexdigest()
                    value = int(digest, 16) % faces + 1
                else:
                    pending = {"id": roll_id, "table": table["id"], "dice": {"count": 1, "faces": faces, "keep": "single"},
                               "rules": rules}
                    return self.leftover(supplied, used | {roll_id}, {"outcome": "roll_required", "rolls": [pending]})
                die = {"faces": faces, "value": value}
                row = pick(value)
            result = {"table": table["id"], "row": row["id"], "label": self.text(row.get("label", {}), lang),
                      **{key: row[key] for key in ("ref", "count", "xp") if key in row}}
            steps.append({"table": table["id"], "name": self.text(table.get("name", {}), lang, table["id"]),
                          "category": table["category"], "origin": table.get("origin"), "status": table.get("status"),
                          "die": die, "chosen": die is None, "eligible": len(rows), "filtered": filtered, "row": result})
            if "table" not in row:
                break
            table, step = self.lookup(given, row["table"]), step + 1
        context = {"party": ({"level": action.party.level, "size": size} if action.party else None),
                   "difficulty": difficulty if budget is not None else None, "budget_xp": budget, "seed": action.seed}
        outcome = {"brick": "outcome.table_roll", "table": start["id"], "name": steps[0]["name"],
                   "category": start["category"], "mode": "choice" if action.choose else "reroll" if action.reroll_of else "roll",
                   "reroll_of": action.reroll_of, "steps": steps, "result": steps[-1]["row"], "context": context,
                   "used": False, "shown": False}
        result = {"outcome": "effects", "effects": [outcome]}
        proposed = sorted({f"rule:{t['rule']}" for t in self.spec["tables"].values()
                           if t["status"] == "proposed" and t["id"] in {s["table"] for s in steps}})
        if proposed:
            result["notes"] = [{"code": "rule_not_validated", "status": "proposed", "rules": proposed}]
        return self.leftover(supplied, used, result)

    @staticmethod
    def leftover(supplied, used, result):
        if set(supplied) - used:
            raise ValueError("Unexpected roll id")
        return result

    # ---- lecture des tables de base (TA-1) ----
    def describe(self, table, lang):
        return {"id": table["id"], "name": self.text(table["name"], lang), "category": table["category"],
                "origin": table["origin"], "status": table["status"],
                **{key: table[key] for key in ("environment", "rarity", "dice") if key in table},
                "rows": [{**{k: v for k, v in row.items() if k != "label"}, "label": self.text(row.get("label", {}), lang)}
                         for row in table["rows"]]}
