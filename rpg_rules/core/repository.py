"""Couche commune API, MCP et web : lecture, filtres déclarés et FTS5."""
from __future__ import annotations

import math
import re
import operator
from pathlib import Path

from sqlalchemy import exists, func, or_, text
from sqlmodel import Session, select

from .database import database_engine, normalize_name
from .models import Edition, Entity, EntityType, GameSystem, Section


class NotFound(LookupError):
    pass


def language(lang):
    if lang not in (None, "en", "fr"):
        raise ValueError("lang doit être en ou fr")
    return lang


def pagination(limit, offset=0):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit doit être entre 1 et 200")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset doit être positif ou nul")


def serialize(record, lang=None):
    out = record.model_dump()
    if lang:
        for key in ("name", "title", "label", "text_md", "body_md", "page", "localized"):
            if isinstance(out.get(key), dict) and lang in out[key]:
                out[key] = out[key][lang]
            elif isinstance(out.get(key), dict) and set(out[key]) == {"en"}:
                out[key] = out[key]["en"]  # édition en anglais seulement (languages de l'édition) : le texte anglais
    if isinstance(record, EntityType):
        out["schema"] = out.pop("data_schema")
    return out


class Repository:
    def __init__(self, db_path: Path):
        self.engine = database_engine(Path(db_path))

    def close(self):
        self.engine.dispose()

    def _records(self, model):
        with Session(self.engine) as session:
            return session.exec(select(model)).all()

    def edition(self, edition):
        with Session(self.engine) as session:
            result = session.get(Edition, edition)
        if result is None:
            raise NotFound("Édition inconnue")
        return result

    def default_edition(self):
        editions = sorted(self._records(Edition), key=lambda e: e.id)
        if not editions:
            raise NotFound("Aucune édition disponible")
        return editions[0].id

    def metadata(self, edition=None, lang=None):
        language(lang)
        editions = [self.edition(edition)] if edition else sorted(self._records(Edition), key=lambda e: e.id)
        licenses = sorted({e.license for e in editions})
        attributions = {e.id: ({code: source["attribution"] for code, source in e.sources.items()} if lang is None
                               else e.sources.get(lang, e.sources["en"])["attribution"]) for e in editions}
        return {"license": licenses[0] if len(licenses) == 1 else licenses,
                "attribution": attributions[editions[0].id] if edition else attributions}

    def bundle(self, data, edition=None, lang=None, **extra):
        key = "items" if "total" in extra else "data"
        return {key: data, "lang": lang, **extra, **self.metadata(edition, lang)}

    def systems(self, lang=None):
        language(lang)
        return self.bundle([serialize(s, lang) for s in sorted(self._records(GameSystem), key=lambda s: s.id)], lang=lang)

    def editions(self, lang=None):
        language(lang)
        return self.bundle([serialize(e, lang) | self.metadata(e.id, lang) for e in sorted(self._records(Edition), key=lambda e: e.id)], lang=lang)

    def get_edition(self, edition, lang=None):
        return self.bundle(serialize(self.edition(edition), language(lang)), edition, lang)

    def character_mechanics(self, edition, lang='en', version=None):
        from .mechanics import MechanicsSnapshot, validate_catalog
        lang=language(lang)
        self.edition(edition)
        with Session(self.engine) as session:
            if version is not None:
                record=session.get(MechanicsSnapshot,(edition,version))
            else:
                records=session.exec(select(MechanicsSnapshot).where(MechanicsSnapshot.edition_id==edition)).all()
                record=max(records,key=lambda r:tuple(map(int,r.version.split('.'))),default=None)
        if record is None:
            raise NotFound('No reviewed mechanics catalogue for this edition')
        data=validate_catalog(record.payload,edition)
        data['labels']={ref:texts.get(lang) for ref,texts in data['labels'].items()}
        data['pages']={ref:pages.get(lang) for ref,pages in data['pages'].items()}
        return self.bundle(data,edition,lang)

    def sections(self, edition, lang=None):
        language(lang)
        self.edition(edition)
        with Session(self.engine) as session:
            records = session.exec(select(Section).where(Section.edition_id == edition).order_by(Section.order, Section.id)).all()
        nodes = {s.id: serialize(s, lang) | {"children": []} for s in records}
        roots = []
        for s in records:
            (nodes[s.parent_id]["children"] if s.parent_id else roots).append(nodes[s.id])
        return self.bundle(roots, edition, lang)

    def get_section(self, edition, section_id, lang=None):
        language(lang)
        self.edition(edition)
        with Session(self.engine) as session:
            result = session.get(Section, (edition, section_id))
        if result is None:
            raise NotFound("Section inconnue")
        return self.bundle(serialize(result, lang), edition, lang)

    def entity_types(self, edition, lang=None):
        language(lang)
        self.edition(edition)
        with Session(self.engine) as session:
            records = session.exec(select(EntityType).where(EntityType.edition_id == edition).order_by(EntityType.key)).all()
        return self.bundle([serialize(t, lang) for t in records], edition, lang)

    def _entity_type(self, edition, typ):
        with Session(self.engine) as session:
            result = session.get(EntityType, (edition, typ))
        if result is None:
            raise NotFound("Type d'entité inconnu")
        return result

    def get_entity(self, edition, typ, slug_or_name, lang=None):
        language(lang)
        self.edition(edition)
        self._entity_type(edition, typ)
        normalized = normalize_name(slug_or_name)
        ident = slug_or_name if slug_or_name.startswith(typ + "/") else typ + "/" + slug_or_name
        with Session(self.engine) as session:
            result = session.exec(select(Entity).where(Entity.edition_id == edition, Entity.type == typ,
                or_(Entity.id == ident, func.normalize_name(Entity.name["en"].as_string()) == normalized,
                    func.normalize_name(Entity.name["fr"].as_string()) == normalized)).order_by(Entity.id)).first()
        if result is None:
            raise NotFound("Entité inconnue")
        return self.bundle(serialize(result, lang), edition, lang)

    @staticmethod
    def _filter_value(value, kind):
        if kind == "boolean":
            if isinstance(value, bool):
                return value
            if str(value).lower() in ("true", "1"):
                return True
            if str(value).lower() in ("false", "0"):
                return False
            raise ValueError("Filtre booléen invalide")
        if kind in ("integer", "number"):
            try:
                number = float(value)
                if isinstance(value, bool) or not math.isfinite(number) or (kind == "integer" and not number.is_integer()):
                    raise ValueError()
                return int(number) if kind == "integer" else number
            except (ValueError, TypeError, OverflowError):
                raise ValueError("Filtre numérique invalide") from None
        if not isinstance(value, str):
            raise ValueError("Filtre texte invalide")
        return value

    def query_entities(self, edition, typ=None, q=None, lang=None, limit=50, offset=0, filters=None):
        language(lang)
        pagination(limit, offset)
        self.edition(edition)
        statement = select(Entity).where(Entity.edition_id == edition)
        filters = filters or {}
        if typ:
            declared = {f["name"]: f for f in self._entity_type(edition, typ).filters}
            statement = statement.where(Entity.type == typ)
        else:
            declared = {}
        for name, value in filters.items():
            if name not in declared:
                raise ValueError(f"Filtre non déclaré pour ce type : {name}")
            definition = declared[name]
            value = self._filter_value(value, definition["type"])
            column = Entity.data
            for part in definition["field"].split("."):
                column = column[part]
            op = definition["op"]
            if op == "contains":
                elements = func.json_each(column).table_valued("value")
                statement = statement.where(exists(select(1).select_from(elements).where(elements.c.value == value)))
            else:
                column = {"integer": column.as_integer, "number": column.as_float, "boolean": column.as_boolean}.get(definition["type"], column.as_string)()
                statement = statement.where({"eq": operator.eq, "gte": operator.ge, "lte": operator.le}[op](column, value))
        if q:
            ids = self._search_ids(q, edition, types=[typ] if typ else None, kind="entity")
            statement = statement.where(Entity.id.in_([i[2] for i in ids]))
        with Session(self.engine) as session:
            total = session.exec(select(func.count()).select_from(statement.subquery())).one()
            records = session.exec(statement.order_by(Entity.id).offset(offset).limit(limit)).all()
        return self.bundle([serialize(e, lang) for e in records], edition, lang, total=total, limit=limit, offset=offset)

    def _search_ids(self, query, edition=None, types=None, kind=None):
        if not isinstance(query, str) or len(query) > 500:
            raise ValueError("Recherche limitée à 500 caractères")
        terms = re.findall(r"[^\W_]+", query, re.UNICODE)
        if not terms:
            return []
        expression = " AND ".join('"' + term + '"*' for term in terms)
        params = {"query": expression}
        # bm25 est calculé par document puis dédupliqué en Python (les deux langues peuvent correspondre).
        sql = "SELECT edition,kind,ident,bm25(search_document,0,0,0,0,8,1) AS score FROM search_document WHERE search_document MATCH :query"
        if edition:
            sql += " AND edition=:edition"
            params["edition"] = edition
        if kind:
            sql += " AND kind=:kind"
            params["kind"] = kind
        sql += " ORDER BY score,edition,kind,ident,lang"
        with Session(self.engine) as session:
            rows = session.execute(text(sql), params).all()
        seen, result = set(), []
        for row in rows:
            key = tuple(row[:3])
            if types and (row.kind != "entity" or row.ident.split("/", 1)[0] not in types):
                continue
            if key not in seen:
                result.append(key)
                seen.add(key)
        return result

    def search(self, query, lang=None, edition=None, types=None, limit=20, offset=0):
        language(lang)
        pagination(limit, offset)
        if edition:
            self.edition(edition)
        if types:
            known = {t.key for t in self._records(EntityType)}
            if set(types) - known:
                raise ValueError("Type de recherche inconnu")
        hits = self._search_ids(query, edition, types)
        result = []
        for ed, kind, ident in hits[offset:offset+limit]:
            if kind == "entity":
                typ, slug = ident.split("/", 1)
                item = self.get_entity(ed, typ, slug, lang)["data"]
                name, body = item["name"], item["text_md"]
            else:
                item = self.get_section(ed, ident, lang)["data"]
                name, body = item["title"], item["body_md"]
            excerpt = {k: v[:280] for k, v in body.items()} if isinstance(body, dict) else body[:280]
            result.append({"id": ident, "edition_id": ed, "kind": kind, "type": item.get("type"), "name": name, "excerpt": excerpt, **self.metadata(ed, lang)})
        return self.bundle(result, edition, lang, total=len(hits), limit=limit, offset=offset)
