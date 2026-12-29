# rpg-rules — spec v1

Plateforme de référence des règles de jeux de rôle. Premier projet issu du découpage d'AIGM. Elle sert les mêmes données à trois publics :
- les humains via une web UI ;
- les logiciels via une API REST ;
- les IA via un serveur MCP.

## Décisions (Julien, 2026-10-10)
- Contenu v1 : **D&D SRD 5.2.1** (WotC, CC-BY-4.0), **en lecture seule**, en **anglais et en français**, à partir des deux PDF officiels. L'édition et le homebrew viennent en v2.
- Le modèle est **générique** : un autre système doit pouvoir entrer sans changer le code, seulement avec des données et des schémas.
- Web UI : pages rendues par le serveur (FastAPI + Jinja2) et **htmx** vendorisé. Aucune ressource externe (ni CDN, ni police distante).
- Stack : Python 3.10, FastAPI, SQLModel/SQLAlchemy, pytest. Dépôt local uniquement, sans remote.
- Stockage v1 : **les JSON versionnés dans `data/` sont la source de vérité**. Une base SQLite avec FTS5 est reconstruite à partir d'eux (au démarrage, ou par `rpg-rules build-db`). Postgres viendra en v2, quand il y aura des écritures. La couche d'accès passe par SQLAlchemy pour que ce changement ne touche pas les façades.

## Sources
| Langue | URL | sha256 |
|---|---|---|
| en | https://media.dndbeyond.com/compendium-images/srd/5.2/SRD_CC_v5.2.1.pdf (364 p., sommaire PDF de 520 entrées) | `8974902d109d6e63672d7c490bde9ccf052410503d9cfa768237154fbc5e3d87` |
| fr | https://media.dndbeyond.com/compendium-images/srd/5.2/FR_SRD_CC_v5.2.1.pdf (380 p., **sans sommaire PDF**) | `480604d949a3bb77f639cf31c1e9e1e7ebb04ae481d943db662ba546828d94bf` |

- Les PDF ne sont pas commités : `sources/*.pdf` est dans `.gitignore`. Le script `scripts/fetch_sources.py` les télécharge et vérifie leur sha256.
- Les deux PDF ont la même mise en page et les mêmes polices : corps en Cambria 9,5-10, titres en GillSans-SemiBold 12/14, mots-clés de stat block en GillSans. On ne parse aucun contenu hors SRD et on ne complète rien depuis le PHB ou le MM.
- **Attribution** : le texte légal exact de chaque PDF (page « Legal Information » / « Informations légales ») est repris mot pour mot. On y ajoute une mention de modification, par exemple « Restructuré en données (JSON) par rpg-rules », comme l'exige CC-BY 4.0 (indiquer les changements).

## Modèle de données
```
GameSystem   id (slug: "dnd5e")  name  publisher
Edition      id ("dnd5e-srd-5.2.1")  system_id  version  license ("CC-BY-4.0")
             languages ["en","fr"]  sources {lang: {url, sha256, attribution}}
Section      id (slug stable dérivé de l'EN, ex. "spells/casting-spells")  edition_id  parent_id  order  depth
             title {en, fr}  body_md {en, fr}  page {en, fr}
EntityType   key ("spell", "monster", "magic_item", "condition", "glossary_term", "class", "subclass",
             "species", "background", "feat", "equipment", ...)  edition_id  label {en, fr}
             schema (JSON Schema du champ `data`)
Entity       id ("spell/fireball", slug dérivé du nom EN)  type  edition_id  section_id
             name {en, fr}  data {champs structurés, neutres en langue : level, school, classes, cr, ac, hp,
             abilities, ...}  localized {lang: {champs textuels propres à la langue : range "150 feet"/"45 m",
             components, ...}}  text_md {en, fr}  page {en, fr}  refs [ids d'entités citées dans le texte]
```
- Arborescence de `data/` : `data/dnd5e/srd-5.2.1/edition.json`, `sections.json`, `entity_types/<type>.schema.json`, `entities/<type>.json` (une liste triée par id, avec les deux langues dans le même enregistrement).
- **L'import est déterministe** : relancer l'import sur les mêmes PDF produit des JSON identiques à l'octet près.
- `refs` sert aux liens croisés. Dans le texte, chaque mention d'un état (Prone/À terre), d'un terme du glossaire, d'un sort ou d'une créature devient un lien. La détection se fait par correspondance des noms connus, dans la langue du texte.

## Import (`rpg_rules/ingest/`)
1. **Extraction** : spans PyMuPDF (texte, police, taille, position, page), en tenant compte des deux colonnes. Le PDF EN donne son sommaire, que le PDF FR n'a pas ; en FR, on détecte les titres par la police et la taille.
2. **Analyseurs par type** : un module par type, qui transforme les spans en entités. Le même code sert aux deux langues ; seuls des dictionnaires de mots-clés changent (« Casting Time » / « Temps d'incantation », « Level 3 Evocation » / « Évocation du 3e niveau », « CR » / « FP »...).
3. **Appariement FR↔EN** : sur des champs neutres (niveau, école, classes, dés de dégâts ; pour les créatures, FP, CA, PV, six caractéristiques ; pour les objets, rareté et type), jamais sur le texte. Les unités diffèrent (pieds vs mètres). Toute entité FR non appariée ou appariée deux fois est une erreur bloquante, listée dans `data/.../ingest_report.json`.
4. **Contrôles** : le nombre d'entités EN par type est égal au nombre d'entrées du sommaire EN pour ce type (spells, Monsters A–Z + Animals, Magic Items...) ; nombre FR = nombre EN ; chaque `data` valide son JSON Schema ; aucun champ vide là où le schéma l'exige.

## API REST (`/api/v1`, OpenAPI sur `/api/docs`)
- `GET /systems`, `GET /editions`, `GET /editions/{edition}`
- `GET /editions/{edition}/sections` (arbre) ; `GET /editions/{edition}/sections/{section_id}`
- `GET /editions/{edition}/entity-types`
- `GET /editions/{edition}/entities?type=&q=&lang=&limit=&offset=&<filtre>=` : filtres déclarés par type (spell : level, school, class, ritual, concentration ; monster : cr_min, cr_max, size, creature_type ; magic_item : rarity, attunement...).
- `GET /editions/{edition}/entities/{type}/{slug}`
- `GET /editions/{edition}/module`, `GET /editions/{edition}/module/{facet}` : module de règles de l'édition et ses facettes (voir `docs/systemes-de-regles.md`).
- `GET /search?q=&lang=&edition=&types=&limit=` : plein texte FTS5 sur titres et textes, dans les deux langues. Le nom FR et le nom EN trouvent tous deux l'entité.
- `lang` vaut `en` ou `fr` (défaut `en`). Il choisit la langue des champs texte ; une valeur invalide est refusée. Les projections bilingues restent disponibles dans les données et ressources MCP explicitement décrites comme bilingues.
- Les réponses portent `lang`. Les listes paginées utilisent `items`, `total`, `limit`, `offset` ; les réponses unitaires et collections bornées non paginées conservent `data`.
- `/healthz`, logs JSON UTC, `X-Request-ID` et erreurs `{error: {code, message, details}, request_id}` suivent les conventions plateforme. Les filtres dynamiques sont déclarés dans OpenAPI avec leurs éditions et types applicables.
- **Chaque réponse contient `license` et `attribution`** (dans la langue demandée).

## Serveur MCP (`/mcp`, transport streamable HTTP, plus `rpg-rules mcp` en stdio)
SDK officiel `mcp` (Python). Outils :
- `list_editions()`
- `search_rules(query, lang?, edition?, types?, limit?)` : extraits courts avec ids.
- `get_section(section_id, lang?)`
- `get_entity(type, slug_or_name, lang?)` : accepte le nom EN ou FR, insensible à la casse et aux accents.
- `query_entities(type, filters, lang?, limit?)` : mêmes filtres que l'API.
- `list_entity_types(edition?)` : renvoie les types et les filtres disponibles.
- `get_rules_module(edition?, facet?, lang?)` : module de règles de l'édition, ou une de ses facettes.

Ressources : `rules://{edition}/sections/{id}` et `rules://{edition}/{type}/{slug}`. Chaque résultat porte l'attribution. Les descriptions des outils sont rédigées pour un agent MJ (quand appeler quel outil).

## Web UI
- `/` : liste des éditions.
- `/{edition}` : sommaire en arbre.
- `/{edition}/s/{section_id}` : page de section.
- `/{edition}/{type}/{slug}` : fiche d'entité, rendue selon son type (carte de sort, stat block de créature, fiche d'objet).
- `/{edition}/{type}` : liste filtrable, avec filtres htmx sans rechargement.
- `/search` : recherche plein texte, résultats en direct via htmx.
- **Bascule FR/EN** sur chaque page (paramètre `?lang=` et cookie) ; on conserve la page courante en changeant de langue.
- Les liens croisés viennent de `refs`. L'attribution CC-BY figure en pied de chaque page. Le site est lisible sur téléphone (390 px), sans défilement horizontal.
- Aucun appel externe, aucune erreur console.

## Cohérence entre façades
Les trois façades passent par la même couche `rpg_rules/core/` (repository + recherche). Un test vérifie, pour un échantillon d'entités, que l'API, le MCP et la page web renvoient les mêmes valeurs.

## Hors v1
Édition et homebrew, comptes et authentification, Postgres, recherche sémantique, autres systèmes de jeu, déploiement (phase séparée, avec les décisions de Julien sur le DNS et l'accès Docker).

## Phases
1. Squelette : packaging, modèles, `fetch_sources.py`, extraction des spans avec cache, CLI `rpg-rules`, tests, `.gitignore`.
2. Import EN : sections et tous les types d'entités, avec contrôles de décompte par rapport au sommaire.
3. Import FR et appariement : rapport d'import sans erreur.
4. Core, base SQLite FTS5 et API REST.
5. Serveur MCP.
6. Web UI.
7. Docker (image prête pour Traefik, sans mise en ligne).
8. Intégration AIGM : branche locale, l'Arbitre interroge le MCP à la place de `srd52.py`.
