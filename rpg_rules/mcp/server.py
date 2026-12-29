"""Outils MJ et ressources MCP utilisant le repository commun."""
from __future__ import annotations

import json
from typing import Any
from time import perf_counter
from uuid import uuid4

from mcp.server.mcpserver import Context, MCPServer
from mcp.types import CallToolResult, TextContent

from rpg_rules.core.database import DEFAULT_DATA
from rpg_rules.core.identity import Forbidden, Unauthorized
from rpg_rules.core.repository import NotFound, Repository
from rpg_rules.engine import Engine
from rpg_rules.core.observability import CONTEXT, LOGGER, begin, current_request_id


def create_mcp(repo: Repository, data_dir=DEFAULT_DATA, engine: Engine | None = None, translations=None, identity=None) -> MCPServer:
    engine = engine or Engine(repo, data_dir, translations=getattr(translations, "store", None))
    server = MCPServer("rpg-rules", instructions="Référence SRD bilingue en lecture seule et moteur de résolution sans mémoire. Cherchez d'abord une règle, puis lisez sa fiche ou sa section. Pour appliquer une règle, appelez resolve_action avec tout le contexte ; il ne lance jamais de dés. Chaque résultat inclut l'attribution CC-BY. Les outils de traduction (file du gardien des règles) servent à préparer les règles avant de jouer, jamais pendant une partie.")

    def invoke(fn, *args, **kwargs):
        request_id = current_request_id()
        # stdio : chaque invocation d'outil ouvre son propre contexte d'action.
        context_token = None if request_id else begin(request_id := str(uuid4()))
        started = perf_counter()
        status = "ok"
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            code = ("not_found" if isinstance(exc, NotFound) else "validation_error" if isinstance(exc, ValueError)
                    else "unauthorized" if isinstance(exc, Unauthorized) else "forbidden" if isinstance(exc, Forbidden) else "internal_error")
            status = code
            try:
                metadata = repo.metadata(lang="en")
            except Exception:
                metadata = {}
            payload = {"error": {"code": code, "message": "Rule request failed", "details": list(getattr(exc, "details", []))},
                       **metadata}
            return CallToolResult(content=[TextContent(text=json.dumps(payload))], structuredContent=payload, isError=True)
        finally:
            LOGGER.info("MCP invocation completed", extra={"event":"mcp_tool", "request_id":request_id,
                        "tool":fn.__name__, "status":status, "duration_ms":round((perf_counter()-started)*1000,3)})
            if context_token is not None:
                CONTEXT.reset(context_token)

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

    @server.tool(description="Lire le barème d'XP par facteur de puissance et les seuils d'XP de chaque niveau (Character Advancement). Un personnage atteint un niveau quand son XP égale ou dépasse le seuil.")
    def get_progression_rules(edition: str | None = None, lang: str = 'en') -> dict[str, Any]:
        from rpg_rules.core.experience import progression_rules
        return invoke(progression_rules, repo, edition or repo.default_edition(), lang)

    @server.tool(description="Calculer l'XP d'une rencontre : creatures = [{monster: 'monster/<slug>' ou cr: '1/4', count, in_lair}], bonus_xp = XP accordée à la main (quête, découverte), recipients = nombre de personnages qui se partagent l'XP. Renvoie le total et la part de chacun (arrondie à l'inférieur).")
    def compute_encounter_xp(creatures: list[dict[str, Any]] | None = None, recipients: int = 1, bonus_xp: int = 0,
                             edition: str | None = None, lang: str = 'en') -> dict[str, Any]:
        from rpg_rules.core.experience import encounter_xp
        return invoke(encounter_xp, repo, edition or repo.default_edition(),
                      {'creatures': creatures or [], 'recipients': recipients, 'bonus_xp': bonus_xp}, lang)

    @server.tool(description="Montée de niveau guidée : ce qu'apporte le niveau suivant de class_ref (aptitudes, PV fixe ou plage du lancer, bonus de maîtrise) et les choix disponibles champ par champ, à partir de l'état de progression validé de la fiche (state). selections = choix déjà faits {nom du champ: valeur}.")
    def get_level_up_options(state: dict[str, Any], class_ref: str, selections: dict[str, Any] | None = None,
                             edition: str | None = None, lang: str = 'en', version: str | None = None) -> dict[str, Any]:
        from rpg_rules.core.level_up import options_endpoint
        return invoke(options_endpoint, repo, edition or repo.default_edition(),
                      {'state': state, 'class_ref': class_ref, 'selections': selections or {}}, lang, version)

    @server.tool(description="Vérifier des choix de montée de niveau : une étape (complete=false) ou la montée entière (complete=true, avec hit_points {method: average} ou {method: roll, roll}). Renvoie valid, errors par champ et, si tout est valide, la demande de transition à appliquer.")
    def check_level_up(state: dict[str, Any], class_ref: str, selections: dict[str, Any], complete: bool = False,
                       hit_points: dict[str, Any] | None = None, edition: str | None = None, lang: str = 'en',
                       version: str | None = None) -> dict[str, Any]:
        from rpg_rules.core.level_up import check_endpoint
        payload = {'state': state, 'class_ref': class_ref, 'selections': selections, 'complete': complete}
        if hit_points is not None:
            payload['hit_points'] = hit_points
        return invoke(check_endpoint, repo, edition or repo.default_edition(), payload, lang, version)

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

    @server.tool(description="Lire le module de règles d'une édition (systèmes de règles multiples) : sans facet, son identité, sa licence et les facettes fournies ; avec facet (resolution, action_economy, abilities_skills, conditions, zones, grid, progression, currency, character_creation, reference), ses données et les outils à appeler ensuite. Tout ce qui dépend du système se lit ici, jamais en dur.")
    def get_rules_module(edition: str | None = None, facet: str | None = None, lang: str = "en") -> dict[str, Any]:
        edition = edition or repo.default_edition()
        return invoke(engine.modules.facet, edition, facet, lang) if facet else invoke(engine.modules.describe, edition, lang)

    @server.tool(description="Lire le paquet de résolution versionné d'une édition : noyau, actions résolues, échelle des DD, règle du jet de groupe, vocabulaire de briques. À lire avant resolve_action.")
    def get_resolution_catalog(edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.catalog, edition or repo.default_edition(), lang, version)

    @server.tool(description="Lister les états du système de règles (à terre, empoisonné…) : nom et texte dans la langue, statut (seuls les états exécutables sont appliqués par resolve_action), briques d'effet et de fin décrites, cumul et états inclus. À lire pour proposer un état à poser ou afficher son détail.")
    def list_conditions(edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.conditions, edition or repo.default_edition(), lang, version)

    @server.tool(description="Lire le profil de règles d'un monstre (slug ou monster/slug) : immunités, résistances et vulnérabilités, langues parlées ou comprises, télépathie, usages limités (recharge, x/jour) et recettes de ses actions avec leur statut.")
    def get_monster_rules(monster: str, edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.monster, edition or repo.default_edition(), monster, lang, version)

    @server.tool(description="Lister les tables aléatoires de base du système (rencontres par environnement, objets magiques par rareté, babioles, trésor selon le niveau), en lecture seule. Filtre facultatif par catégorie (encounter, loot…). Tirage : resolve_action avec kind=roll_table.")
    def list_random_tables(edition: str | None = None, lang: str = "en", version: str | None = None,
                           category: str | None = None) -> dict[str, Any]:
        return invoke(engine.random_tables, edition or repo.default_edition(), lang, version, category)

    @server.tool(description="Lire une table aléatoire de base (random_table/<slug> ou slug) avec ses lignes : texte ou référence, poids ou plage de dés, renvoi vers une autre table, niveaux du groupe.")
    def get_random_table(table: str, edition: str | None = None, lang: str = "en", version: str | None = None) -> dict[str, Any]:
        return invoke(engine.random_table, edition or repo.default_edition(), table, lang, version)

    @server.tool(description="Résoudre une action sans mémoire : tests d20 (ability_check, saving_throw, attack_roll, group_check), zones, dégâts et soins (area_of_effect, damage, healing), actions de monstres (recipe, recharge), états (apply_condition, remove_condition, condition_event, describe_conditions, expire_conditions), temps (convert_duration, estimate_duration), distances (measure_path, check_range, altitude comprise), hauteur (jump, fall) et tables aléatoires (roll_table : dé de la table ou graine, lines = thèmes des lignes des joueurs, jamais tirés). Envoyer tout le contexte (créatures, positions, états actifs, phase, round, horloge) et, aux appels suivants, les dés obtenus ; `roll_mode` (lanceur ou action) remplace l'avantage proposé par le choix du joueur ou du MJ. Réponse : roll_required, effects ou gm_referral. Aucun dé n'est lancé par rpg-rules ; mêmes entrées, même réponse.")
    def resolve_action(request: dict, edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(engine.resolve, edition or repo.default_edition(), request, lang)

    if translations is not None:
        register_translation_tools(server, repo, translations, identity, invoke)

    @server.resource("rules://{edition}/sections/{+section_id}", mime_type="application/json", description="Section bilingue avec attribution.")
    def section_resource(edition: str, section_id: str):
        result = invoke(repo.get_section, edition, section_id)
        return json.dumps(result.structured_content if isinstance(result, CallToolResult) else result, ensure_ascii=False)

    @server.resource("rules://{edition}/{type}/{slug}", mime_type="application/json", description="Fiche bilingue d'entité avec attribution.")
    def entity_resource(edition: str, type: str, slug: str):
        result = invoke(repo.get_entity, edition, type, slug)
        return json.dumps(result.structured_content if isinstance(result, CallToolResult) else result, ensure_ascii=False)

    return server


def register_translation_tools(server, repo, translations, identity, invoke):
    """Chaîne de traduction (lot 7). Lecture publique ; écritures réservées par jeton `rules:write` (Bearer en HTTP,
    `RPG_TOKEN_FILE` en stdio) : traducteur pour proposer, gardien des règles pour décider."""

    def principal(ctx: Context):
        if identity is None:
            raise Unauthorized("Identity is not configured")
        try:
            request = ctx.request_context.request
        except ValueError:
            request = None  # appel direct (stdio, tests) : pas de requête HTTP
        return identity.bearer(request.headers.get("authorization")) if request is not None else identity.stdio()

    def guarded(fn, ctx, *args):
        def call():
            return fn(*args[:-1], principal(ctx), args[-1])
        call.__name__ = fn.__name__
        return invoke(call)

    @server.tool(description="Read the translation status of rules (text_only, proposed, validated, rejected), pending proposals and open requests. Targets: condition/<slug>, activity/<type>, spell/<slug>, monster/<slug>/<action>.")
    def get_rule_translation_status(targets: list[str], edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(translations.statuses, edition or repo.default_edition(), targets, lang)

    @server.tool(description="Read everything needed to translate one rule into bricks: EN/FR rule text, current recipe, executable bricks with their parameters, situational facts, stacking modes and validated example recipes of the same kind.")
    def get_rule_for_translation(target: str, edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(translations.rule, edition or repo.default_edition(), target, lang)

    @server.tool(description="List the translation queue: proposals by status (proposed, validated, rejected, superseded, revoked) or open requests (status=requested).")
    def list_rule_translations(status: str = "proposed", target: str | None = None, edition: str | None = None,
                               lang: str = "en", limit: int = 50, offset: int = 0) -> dict[str, Any]:
        return invoke(translations.queue, edition or repo.default_edition(), status, target, lang, limit, offset)

    @server.tool(description="Dry-run check of a brick recipe for a rule target, with the same checks as a proposal. Nothing is stored.")
    def check_rule_recipe(target: str, recipe: dict, edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        return invoke(translations.check, edition or repo.default_edition(), target, recipe, lang)

    @server.tool(description="Before play only (universe or scenario preparation): queue the rules used that are not validated yet. Requires a rules:write token. Never call this during a game.")
    def request_rule_translations(targets: list[str], ctx: Context, origin: str | None = None, edition: str | None = None,
                                  lang: str = "en") -> dict[str, Any]:
        return guarded(translations.request, ctx, edition or repo.default_edition(), {"targets": targets, "origin": origin}, lang)

    @server.tool(description="Propose a translation of a rule text into bricks. It is stored as proposed and is NOT executed until a rules guardian validates it. Requires a translator token (rules:write).")
    def propose_rule_translation(target: str, recipe: dict, rationale: str, ctx: Context, agent: str | None = None,
                                 model: str | None = None, base_version: str | None = None, edition: str | None = None,
                                 lang: str = "en") -> dict[str, Any]:
        payload = {"target": target, "recipe": recipe, "rationale": rationale, "agent": agent, "model": model, "base_version": base_version}
        return guarded(translations.propose, ctx, edition or repo.default_edition(), payload, lang)

    @server.tool(description="Rules guardian only: validate (optionally with a corrected recipe), reject or revoke a translation. A validated recipe is executed from the next resolution on.")
    def review_rule_translation(translation_id: int, decision: str, ctx: Context, note: str | None = None, recipe: dict | None = None,
                                edition: str | None = None, lang: str = "en") -> dict[str, Any]:
        payload = {"decision": decision, "note": note, **({"recipe": recipe} if recipe is not None else {})}
        edition = edition or repo.default_edition()

        def decide(edition_, payload_, who, lang_):
            return translations.decide(edition_, translation_id, payload_, who, lang_)
        return guarded(decide, ctx, edition, payload, lang)
