from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from rpg_rules.core.repository import NotFound, language
from .render import render_markdown, rule_url

ROOT = Path(__file__).parent
TEXT = {
    "en": {"home": "Rule library", "search": "Search rules", "contents": "Contents", "browse": "Browse", "results": "results", "empty": "No matching rules.", "previous": "Previous", "next": "Next", "related": "Related rules", "source": "Source", "all": "All", "loading": "Searching…", "level": "Level", "school": "School", "class": "Class", "ritual": "Ritual", "concentration": "Concentration", "cr_min": "Minimum challenge rating", "cr_max": "Maximum challenge rating", "size": "Size", "creature_type": "Creature type", "rarity": "Rarity", "attunement": "Attunement", "item_type": "Item type", "category": "Category", "weapon_category": "Weapon category", "armor_category": "Armor category", "tag": "Tag", "primary_ability": "Primary ability", "repeatable": "Repeatable", "yes": "Yes", "no": "No", "range": "Range", "casting_time": "Casting time", "duration": "Duration", "components": "Components", "ac": "Armor Class", "hp": "Hit Points", "cr": "Challenge rating"},
    "fr": {"home": "Bibliothèque des règles", "search": "Rechercher une règle", "contents": "Sommaire", "browse": "Parcourir", "results": "résultats", "empty": "Aucune règle correspondante.", "previous": "Précédent", "next": "Suivant", "related": "Règles associées", "source": "Source", "all": "Tous", "loading": "Recherche…", "level": "Niveau", "school": "École", "class": "Classe", "ritual": "Rituel", "concentration": "Concentration", "cr_min": "FP minimum", "cr_max": "FP maximum", "size": "Taille", "creature_type": "Type de créature", "rarity": "Rareté", "attunement": "Harmonisation", "item_type": "Type d’objet", "category": "Catégorie", "weapon_category": "Catégorie d’arme", "armor_category": "Catégorie d’armure", "tag": "Catégorie", "primary_ability": "Caractéristique principale", "repeatable": "Répétable", "yes": "Oui", "no": "Non", "range": "Portée", "casting_time": "Temps d’incantation", "duration": "Durée", "components": "Composantes", "ac": "Classe d’armure", "hp": "Points de vie", "cr": "Facteur de puissance"},
}


def register_web(app, repo):
    templates = Jinja2Templates(directory=ROOT / "templates")
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    def chosen_language(request):
        return language(request.query_params.get("lang")) if "lang" in request.query_params else (request.cookies.get("lang") if request.cookies.get("lang") in ("fr", "en") else "en")

    def context(request, edition=None, **values):
        lang = chosen_language(request)
        other = "en" if lang == "fr" else "fr"
        params = dict(request.query_params)
        params["lang"] = other
        metadata = repo.metadata(edition, lang)
        citation = metadata["attribution"]
        if isinstance(citation, dict):
            citation = "\n\n".join(citation.values())
        # Édition sans la langue demandée (Starfinder 2e en anglais seulement) : signalé sur chaque page (CDC SR-10).
        try:
            english_only = bool(edition) and lang not in repo.edition(edition).languages
        except NotFound:
            english_only = False
        return {"request": request, "lang": lang, "t": TEXT[lang], "edition": edition, "english_only": english_only,
                "switch_url": request.url.path + "?" + urlencode(params), "citation": citation,
                "license": ", ".join(metadata["license"]) if isinstance(metadata["license"], list) else metadata["license"],
                "rule_url": rule_url, **values}

    def render(request, template, edition=None, **values):
        ctx = context(request, edition, **values)
        response = templates.TemplateResponse(request=request, name=template, context=ctx)
        response.set_cookie("lang", ctx["lang"], max_age=31536000, httponly=True, samesite="lax")
        response.headers["Vary"] = "HX-Request, Cookie"
        return response

    @app.get("/", include_in_schema=False)
    def home(request: Request):
        lang = chosen_language(request)
        return render(request, "home.html", editions=repo.editions(lang)["data"])

    @app.get("/search", include_in_schema=False)
    def search(request: Request, q: str = "", edition: str | None = None, types: str | None = None, offset: int = 0):
        lang = chosen_language(request)
        results = repo.search(q, lang, edition, types.split(",") if types else None, 20, offset)
        template = "results.html" if request.headers.get("HX-Request") == "true" else "search.html"
        return render(request, template, edition, title=TEXT[lang]["search"], results=results, q=q,
                      search_mode=True, type=None, filters=[], fields={}, links=page_links(request, results))

    @app.get("/{edition}", include_in_schema=False)
    def edition_page(request: Request, edition: str):
        lang = chosen_language(request)
        item = repo.get_edition(edition, lang)["data"]
        return render(request, "edition.html", edition, title=item["title"], types=repo.entity_types(edition, lang)["data"], tree=repo.sections(edition, lang)["data"])

    def references(edition, ids, lang):
        return [repo.get_entity(edition, *ident.split("/", 1), lang)["data"] for ident in ids]

    @app.get("/{edition}/s/{section_id:path}", include_in_schema=False)
    def section_page(request: Request, edition: str, section_id: str):
        lang = chosen_language(request)
        item = repo.get_section(edition, section_id, lang)["data"]
        # Le corps d'une section peut citer tout type connu : noms issus du repository commun.
        all_refs = []
        for typ in repo.entity_types(edition, lang)["data"]:
            offset = 0
            while True:
                page = repo.query_entities(edition, typ["key"], lang=lang, limit=200, offset=offset)
                all_refs.extend(page["items"])
                offset += 200
                if offset >= page["total"]:
                    break
        return render(request, "section.html", edition, title=item["title"], item=item,
                      body=render_markdown(item["body_md"], all_refs, edition, lang))

    @app.get("/{edition}/{type}", include_in_schema=False)
    def entity_list(request: Request, edition: str, type: str, q: str = "", offset: int = 0):
        lang = chosen_language(request)
        typ = next((t for t in repo.entity_types(edition, lang)["data"] if t["key"] == type), None)
        if typ is None:
            raise NotFound("Type d'entité inconnu")
        fields = {k: v for k, v in request.query_params.items() if k not in {"q", "offset", "lang"} and v != ""}
        result = repo.query_entities(edition, type, q or None, lang, 50, offset, fields)
        template = "results.html" if request.headers.get("HX-Request") == "true" else "search.html"
        return render(request, template, edition, title=typ["label"], type=type, filters=typ["filters"], fields=fields,
                      results=result, q=q, search_mode=False, links=page_links(request, result))

    @app.get("/{edition}/{type}/{slug}", include_in_schema=False)
    def entity_page(request: Request, edition: str, type: str, slug: str):
        lang = chosen_language(request)
        item = repo.get_entity(edition, type, slug, lang)["data"]
        refs = references(edition, item["refs"], lang)
        return render(request, "entity.html", edition, title=item["name"], item=item, references=refs,
                      body=render_markdown(item["text_md"], refs, edition, lang))


def page_links(request, results):
    params = dict(request.query_params)
    links = {}
    for name, offset in (("previous", results["offset"] - results["limit"]), ("next", results["offset"] + results["limit"])):
        if 0 <= offset < results["total"]:
            links[name] = request.url.path + "?" + urlencode(params | {"offset": offset})
    return links
