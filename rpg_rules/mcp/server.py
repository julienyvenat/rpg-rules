"""Outils MJ et ressources MCP utilisant le repository commun."""
from __future__ import annotations

import json
from typing import Any
from time import perf_counter
from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.repository import NotFound, Repository
from rpg_rules.engine import Engine
from rpg_rules.core.observability import LOGGER, REQUEST_ID


def create_mcp(repo: Repository, data_dir=DEFAULT_DATA, engine: Engine | None = None) -> MCPServer:
    engine = engine or Engine(repo, data_dir)
    server = MCPServer("rpg-rules", instructions="Référence SRD bilingue en lecture seule et moteur de résolution sans mémoire. Cherchez d'abord une règle, puis lisez sa fiche ou sa section. Pour appliquer une règle, appelez resolve_action avec tout le contexte ; il ne lance jamais de dés. Chaque résultat inclut l'attribution CC-BY.")

    def invoke(fn, *args, **kwargs):
        request_id = REQUEST_ID.get() or str(uuid4())
        started = perf_counter()
        status = "ok"
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            code = "not_found" if isinstance(exc, NotFound) else "validation_error" if isinstance(exc, ValueError) else "internal_error"
            status = code
            try:
                metadata = repo.metadata(lang="en")
            except Exception:
                metadata = {}
            payload = {"error": {"code": code, "message": "Rule request failed", "details": []}, **metadata}
            return CallToolResult(content=[TextContent(text=json.dumps(payload))], structuredContent=payload, isError=True)
        finally:
            LOGGER.info("MCP invocation completed", extra={"event":"mcp_tool", "request_id":request_id,
                        "tool":fn.__name__, "status":status, "duration_ms":round((perf_counter()-started)*1000,3)})

    @server.tool(description="Lister les éditions et leur attribution avant de choisir le corpus de règles du MJ.")
    def list_editions(lang: str = "en") -> dict[str, Any]:
        return invoke(repo.editions, lang)

    @server.tool(description="Lire le catalogue mécanique immuable d’une édition explicite pour calculer une fiche PJ. Vérifier capabilities avant tout calcul ; aucun effet absent ne peut être supposé valide.")
    def get_character_mechanics(edition:str,lang:str='en',version:str|None=None)->dict[str,Any]:
        return invoke(repo.character_mechanics,edition,lang,version)

    @server.tool(description="Lire la table revue compétence → caractéristique (tests de caractéristique) et son empreinte sha256. Le modificateur d'une compétence = modificateur de la caractéristique + maîtrise éventuelle ; le total d'un d20 = face + modificateur.")
    def get_check_rules(edition: str | None = None, lang: str = 'en') -> dict[str, Any]:
        from rpg_rules.core.checks import check_rules
        return invoke(check_rules, repo, edition or repo.default_edition(), lang)

    @server.tool(description="Retrouver une règle par mots-clés FR ou EN. Renvoie des extraits courts et des identifiants ; utilisez ensuite get_entity ou get_section.")
    def search_rules(query: str, lang: str = "en", edition: str | None = None,
                     types: list[str] | None = None, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return invoke(repo.search, query, lang, edition, types, limit, offset)

    @server.tool(description="Lire une section complète par son identifiant (ex. spells/casting-spells), pour arbitrer une règle de jeu générale.")
    def get_section(section_id: str, lang: str = "en", edition: str | None = None) -> dict[str, Any]:
        return invoke(repo.get_section, edition or repo.default_edition(), section_id, lang)

    @server.tool(description="Lire la fiche complète d'un sort, monstre, objet ou autre entité. Accepte un slug ou un nom FR/EN, sans distinction de casse ni d'accents.")
    def get_entity(type: str, slug_or_name: str, lang: str = "en", edition: str | None = None) -> dict[str, Any]:
        return invoke(repo.get_entity, edition or repo.default_edition(), type, slug_or_name, lang)

    @server.tool(description="Lister les entités pour préparer une rencontre ou choisir des sorts/objets. Utilisez uniquement les filtres déclarés par list_entity_types (ex. level, class, cr_min, rarity).")
    def query_entities(type: str, filters: dict | None = None, lang: str = "en",
                       limit: int = 50, edition: str | None = None, offset: int = 0) -> dict[str, Any]:
        return invoke(repo.query_entities, edition or repo.default_edition(), type, None, lang, limit, offset, filters)

    @server.tool(description="Lister les types d'entités et leurs filtres déclarés avant d'appeler query_entities. Les filtres sont identiques à ceux de l'API REST.")
    def list_entity_types(edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(repo.entity_types, edition or repo.default_edition(), lang)

    @server.tool(description="Lire le paquet de résolution versionné d'une édition : noyau, actions résolues, échelle des DD, règle du jet de groupe, vocabulaire de briques. À lire avant resolve_action.")
    def get_resolution_catalog(edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.catalog, edition or repo.default_edition(), lang, version)

    @server.tool(description="Lire le profil de règles d'un monstre (slug ou monster/slug) : immunités, résistances et vulnérabilités, langues parlées ou comprises, télépathie, usages limités (recharge, x/jour) et recettes de ses actions avec leur statut.")
    def get_monster_rules(monster: str, edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.monster, edition or repo.default_edition(), monster, lang, version)

    @server.tool(description="Résoudre une action sans mémoire : tests d20 (ability_check, saving_throw, attack_roll, group_check), zones, dégâts et soins (area_of_effect, damage, healing), actions de monstres (recipe, recharge), états (apply_condition, remove_condition, condition_event, describe_conditions, expire_conditions) et temps (convert_duration, estimate_duration). Envoyer tout le contexte (créatures, positions, états actifs, phase, round, horloge) et, aux appels suivants, les dés obtenus. Réponse : roll_required, effects ou gm_referral. Aucun dé n'est lancé par rpg-rules ; mêmes entrées, même réponse.")
    def resolve_action(request: dict, edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(engine.resolve, edition or repo.default_edition(), request, lang)

    @server.resource("rules://{edition}/sections/{+section_id}", mime_type="application/json", description="Section bilingue avec attribution.")
    def section_resource(edition: str, section_id: str):
        result = invoke(repo.get_section, edition, section_id)
        return json.dumps(result.structured_content if isinstance(result, CallToolResult) else result, ensure_ascii=False)

    @server.resource("rules://{edition}/{type}/{slug}", mime_type="application/json", description="Fiche bilingue d'entité avec attribution.")
    def entity_resource(edition: str, type: str, slug: str):
        result = invoke(repo.get_entity, edition, type, slug)
        return json.dumps(result.structured_content if isinstance(result, CallToolResult) else result, ensure_ascii=False)

    return server
