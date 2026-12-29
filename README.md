# rpg-rules

[![tests](https://github.com/julienyvenat/rpg-rules/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/julienyvenat/rpg-rules/actions/workflows/tests.yml) [![verifications](https://github.com/julienyvenat/rpg-rules/actions/workflows/verifications.yml/badge.svg?branch=main)](https://github.com/julienyvenat/rpg-rules/actions/workflows/verifications.yml)

Plateforme de référence des règles de jeux de rôle, servie à la fois aux humains (web UI), aux logiciels (API REST) et aux IA (serveur MCP). Contenu v1 : le **SRD 5.2.1** en anglais et en français, en lecture seule. La spécification complète est dans [`docs/spec-v1.md`](docs/spec-v1.md).

## État

SRD 5.2.1 bilingue : 1 324 entités, 519 sections par langue et 11 types. Import, repository SQLAlchemy, recherche FTS5, API REST, MCP HTTP/stdio et pages Jinja2/htmx. Le contenu est en lecture seule.

## Installation

```sh
python3.10 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pip install --no-deps vendor/rpg_kit-0.1.1-py3-none-any.whl  # rpg-kit (identité du hub), sha256 dans le Dockerfile
.venv/bin/python scripts/fetch_sources.py   # télécharge les PDF manquants et vérifie leur sha256
```

## Utilisation

```sh
.venv/bin/rpg-rules ingest --lang en   # régénère data/dnd5e/srd-5.2.1/ à partir du PDF anglais
.venv/bin/rpg-rules ingest --lang fr   # apparie et écrit les enregistrements bilingues
.venv/bin/rpg-rules build-db          # reconstruit .cache/rules.sqlite
.venv/bin/rpg-rules serve             # http://127.0.0.1:8000 ; base reconstruite au démarrage
.venv/bin/rpg-rules mcp               # transport MCP stdio ; stdout réservé au protocole
.venv/bin/pytest
```

L'extraction PyMuPDF est mise en cache dans `.cache/` (non versionné). Les JSON de `data/` sont la source de vérité et sont versionnés ; l'import est déterministe (deux exécutions produisent des fichiers identiques à l'octet près).

## Données

```
data/dnd5e/system.json
data/dnd5e/srd-5.2.1/edition.json            licence, sources, texte légal, mention de modification
data/dnd5e/srd-5.2.1/sections.json           arbre des sections (sommaire du PDF), corps en Markdown
data/dnd5e/srd-5.2.1/entity_types/spell.schema.json
data/dnd5e/srd-5.2.1/entities/<type>.json    11 types d'entités, triés par id
data/dnd5e/srd-5.2.1/ingest_report.json      décomptes et contrôles de l'import
```

## API, MCP et web

API : `/api/v1/systems`, `/api/v1/editions`, `/api/v1/editions/{edition}/sections`, `/api/v1/editions/{edition}/entity-types`, `/api/v1/editions/{edition}/entities`, `/api/v1/search`, et pour le moteur de résolution `GET /api/v1/editions/{edition}/resolution`, `GET /api/v1/editions/{edition}/resolution/monsters/{slug}` (profil de règles d'un monstre : défenses, langues, usages limités, recettes), `GET /api/v1/editions/{edition}/resolution/conditions` (états du système : nom, texte, briques d'effet et de fin, cumul) et `POST /api/v1/editions/{edition}/resolve` (tests d20, états, temps, zones d'effet, dégâts, soins, actions de monstres, recharges ; voir `docs/resolution-contract.md`). Documentation : `/api/docs`, schéma : `/api/openapi.json`.

Les réponses portent `lang`, `license` et `attribution`. `lang=en` (défaut) ou `lang=fr` sélectionne la langue. Les réponses unitaires et collections bornées utilisent `data` ; les listes paginées et recherches utilisent `items`, `total`, `limit` (1–200) et `offset`. Les filtres sont décrits par `entity-types[].filters` et OpenAPI. Exemple : `/api/v1/editions/dnd5e-srd-5.2.1/entities?type=spell&level=3&class=wizard&lang=fr`.

`/healthz` répond toujours 200 avec `status` (`ok` ou `degraded`), `version` (`RPG_VERSION`, argument de construction de l'image, `null` sinon), `started_at` et `dependencies.database` (`SELECT 1` sur le catalogue SQLite, gardé 10 s). Avec l'en-tête `X-Sante-Token` égal à `RPG_SANTE_TOKEN`, la réponse ajoute `metrics` (`{}` pour ce service) et `GET /healthz/journaux?after=&limit=` rend les 5 000 dernières lignes de log déjà filtrées (sans les accès à `/healthz`) pour le collecteur de la page santé ; sans le bon jeton, 404. Les erreurs utilisent `{error: {code, message, details}, request_id}`. Les logs sont en JSON UTC sur stderr, sans valeurs d'entrée ; `X-Request-ID` permet la corrélation. Les erreurs métier MCP sont signalées avec `isError=true` et conservent l'attribution.

MCP streamable HTTP : `/mcp`. Quatorze outils : `list_editions`, `search_rules`, `get_section`, `get_entity`, `query_entities`, `list_entity_types`, `get_character_mechanics`, `get_resolution_catalog`, `resolve_action`, `get_monster_rules`, `get_check_rules`, `list_conditions`, `get_progression_rules`, `compute_encounter_xp`. Sept outils pour la chaîne de traduction (lot 7) : `get_rule_translation_status`, `get_rule_for_translation`, `list_rule_translations`, `check_rule_recipe`, `request_rule_translations`, `propose_rule_translation`, `review_rule_translation` ; voir [docs/translations.md](docs/translations.md). Ressources : `rules://{edition}/sections/{section_id}` et `rules://{edition}/{type}/{slug}`. Le nom EN ou FR, la casse et les accents sont acceptés par `get_entity`. `RULES_ALLOWED_HOSTS` permet d'ajouter les noms d'hôtes du proxy à la protection du transport MCP.

Traductions (lot 7) : l'IA propose une recette en briques, le gardien des règles la valide sur `/admin/translations` (SSO du hub) ; rien ne s'exécute avant validation. Règles maison (lot 8) : `context.house_rules` dans la requête de résolution, voir [docs/resolution-contract.md](docs/resolution-contract.md).

Web : `/`, `/{edition}`, `/{edition}/s/{section_id}`, `/{edition}/{type}`, `/{edition}/{type}/{slug}` et `/search`. La bascule de langue conserve la page et les filtres. Les assets sont servis depuis `/static/`, notamment htmx 2.0.8 avec sa licence ; aucun CDN n'est requis par les pages.

## Vérification navigateur

```sh
PLAYWRIGHT_BROWSERS_PATH=/tmp/rpg-browsers .venv/bin/python -m playwright install chromium
.venv/bin/rpg-rules serve --port 8765 --db /tmp/rpg-browser.sqlite
# Dans un autre terminal :
PLAYWRIGHT_BROWSERS_PATH=/tmp/rpg-browsers RPG_BROWSER_URL=http://127.0.0.1:8765 .venv/bin/pytest tests/test_browser.py
```

Ce test contrôle les pages à 390 px, les filtres htmx, la langue, les valeurs communes à l'API et au web, les appels externes et les erreurs console. Les tests de protocole MCP vérifient aussi HTTP et stdio.

## Image locale et Traefik

```sh
docker build -t rpg-rules:local .
docker run --rm -p 127.0.0.1:8000:8000 --read-only --tmpfs /tmp:mode=1777,size=256m rpg-rules:local
docker compose config
```

L'image construit un wheel puis l'installe dans une étape runtime sans copie du
code source. Elle utilise un utilisateur non privilégié ; la base est
reconstruite dans `/tmp` depuis les JSON embarqués dans `/app/data`. Le compose utilise un réseau Traefik externe et publie l'accès local sur
`127.0.0.1:8765` par défaut. Copier `.env.example` vers `.env` puis adapter le
nom de domaine, le réseau, les entrypoints et le resolver TLS du Traefik existant.

```sh
docker compose -p rpg-rules config --quiet
docker compose -p rpg-rules up -d --build --wait
curl http://127.0.0.1:8765/healthz
```

`RULES_BIND_ADDRESS` et `RULES_LOCAL_PORT` contrôlent l'écoute directe locale.
Les routes Traefik utilisent le domaine `RULES_HOST` : HTTP redirige vers HTTPS,
et `TRAEFIK_CERTRESOLVER` demande le certificat au resolver déjà configuré.
`TRAEFIK_HTTP_ENTRYPOINT` / `TRAEFIK_HTTPS_ENTRYPOINT` doivent correspondre aux
noms du proxy (par exemple `web` / `web-secure`). Le réseau Docker doit déjà exister.
L'origine HTTPS du domaine est autorisée explicitement pour MCP ; les autres
origines restent refusées. Hors Compose, `RULES_ALLOWED_ORIGINS` configure cette
liste, comme `RULES_ALLOWED_HOSTS` pour les hôtes.

Déploiement actuel de la plateforme : domaine `rules.jdr.yvenat.eu`, réseau
dédié `proxy-rpg` (test : réseau propre au projet), noms Traefik préfixés par
projet via le Compose racine. L'ancien déploiement autonome utilisait
`net-multimedia` ; ne pas réutiliser cette configuration pour la plateforme.
Entrypoints `web` / `web-secure`, resolver `default`. L'accès local est
`http://127.0.0.1:8765`, l'interface publique `https://rules.jdr.yvenat.eu` et MCP
`https://rules.jdr.yvenat.eu/mcp`. Le DNS public doit pointer vers l'entrée du
Traefik existant ; DNS et authentification en amont sont gérés par l'administrateur.
Les variables de production de la plateforme restent dans `.env.production`
du dépôt racine, non versionné. Le Compose autonome utilise son propre `.env`.

Si l'appartenance au groupe Docker vient d'être ajoutée, ouvrir une nouvelle
session ou exécuter les commandes Docker via `sg docker -c 'docker compose ...'`.
Aucune modification des permissions du socket n'est nécessaire.

Hors checkout, le wheel contient le code et les assets web ; les JSON restent
un dossier séparé. Indiquer leurs chemins et celui d'une base accessible en
écriture : `rpg-rules serve --data /chemin/data --db /tmp/rules.sqlite` (mêmes
options pour `build-db` et `mcp`).

Sans moteur Docker, un smoke test installe le wheel et ses dépendances dans un
environnement temporaire isolé, puis lance les mêmes arguments CLI que l'image
depuis un répertoire contenant uniquement les données en lecture seule :

```sh
.venv/bin/python scripts/smoke_delivery.py
```

Il vérifie SQLite/FTS dans un répertoire temporaire, REST, MCP HTTP, les assets
web et les catalogues 1.0.0/1.1.0/1.2.0/1.3.0/1.3.1. Il nécessite l'accès aux dépendances pip
(cache ou index). Ce contrôle ne valide pas la construction de l'image, les
permissions du conteneur, son HEALTHCHECK Docker ou Traefik ; ces vérifications
restent à exécuter avec un moteur Docker autorisé.

L'intégration dans AIGM (ticket 09) est abandonnée : AIGM est remplacé par les services de la plateforme, et rpg-gm-agents consommera le MCP.

## Licence du contenu et attribution

Le contenu de `data/` provient du System Reference Document 5.2.1, publié sous licence [Creative Commons Attribution 4.0 International (CC-BY-4.0)](https://creativecommons.org/licenses/by/4.0/legalcode). Déclaration d'attribution exigée par la source :

> This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Modifications : le texte a été restructuré en données (JSON) par rpg-rules, c'est-à-dire réorganisé en sections et en entités structurées. Les PDF sources ne sont pas versionnés dans ce dépôt.

Le catalogue mécanique SRD est disponible en version **1.3.1** :
langues, caractéristiques, lots/achats d'équipement, sorts, lignées et choix de
classe/origine structurés, progression et multiclassage, compteurs de jeu et
récupération après repos. REST
`/api/v1/editions/{edition}/character-mechanics` et MCP
`get_character_mechanics` acceptent une version explicite ; sans version, le
dernier catalogue est servi. **1.0.0, 1.1.0, 1.2.0 et 1.3.0 restent disponibles** pour les
adaptateurs existants. Voir
[le contrat et la procédure d'adoption par characters](docs/character-mechanics.md).

Le [contrat de résolution](docs/resolution-contract.md) décrit le moteur sans
mémoire et sans tirage de dés : requête avec tout le contexte, réponses
`roll_required`, `effects` ou `gm_referral`, paquet de système D&D 5.2.1 versionné
(**1.0.0** : tests d20, avantage/désavantage, sauvegardes, attaques, jet de
groupe, échelle des DD ; **1.1.0** : les 15 états du SRD en briques, déclencheurs
de fin, cumul, états inclus, conversion des durées en secondes de jeu, durées
d’activités et expirations ; **1.2.0** : dégâts, soins, défenses, zones
d'effet, monstres en recettes, usages limités et langues) et vocabulaire de
briques.

Le [contrat d’état de jeu](docs/game-state.md) détaille les ressources couvertes,
les preuves serveur des repos et les effets explicitement refusés.

[Systèmes de règles multiples](docs/systemes-de-regles.md) : la règle « rien de
propre à la 5e n'est figé : tout vient du module de règles », la grille pour
repérer en revue ce qui l'enfreint, la relecture des CDC existants (lot 0) et
l'architecture en modules (lot 1) : `GET /api/v1/editions/{edition}/module` et
`…/module/{facet}`, outil MCP `get_rules_module`.

## Tests de caractéristique (lot 2 JDR 4.0, FP-8)

`GET /api/v1/editions/dnd5e-srd-5.2.1/check-rules?lang=fr` et l'outil MCP
`get_check_rules` publient la table revue compétence → caractéristique du SRD
5.2.1, les noms localisés et une empreinte `sha256`. rpg-characters épingle cette
empreinte (`CHECK_RULES_SHA256`) pour calculer le modificateur des jets de
compétence ; `rpg_rules.core.checks.d20_test` fixe le total d'un d20 (face tirée
par le serveur ou saisie depuis un vrai dé, plus le modificateur). Modifier la
table exige une nouvelle revue et la mise à jour de l'empreinte des deux côtés.


## XP et montée de niveau (CDC XP, lot 0)

Le moteur publie le barème de progression du SRD 5.2.1 ; aucun autre service ne
recopie de seuil.

- `GET /api/v1/editions/{edition}/progression-rules` (MCP `get_progression_rules`) :
  seuils d'XP de chaque niveau et bonus de maîtrise (table *Character Advancement*),
  XP par facteur de puissance, empreinte `sha256` et sections sources.
- `GET /api/v1/editions/{edition}/progression/level?xp=2700` : niveau atteint pour
  un total d'XP et seuil du niveau suivant (`next_level_xp` nul au niveau 20).
- `POST /api/v1/editions/{edition}/encounter-xp` (MCP `compute_encounter_xp`) :
  `{"creatures": [{"monster": "monster/goblin-warrior", "count": 3}, {"cr": "1/4"}], "recipients": 4}`.
  Le profil du monstre fait foi (son XP prime sur la table : l'archimage vaut
  8 000 PX), `in_lair` retient l'XP dans l'antre, un FP brut lit la table (FP 0 :
  10 PX). `bonus_xp` ajoute l'XP accordée à la main par le MJ (quête, découverte),
  seul ou avec des créatures. `share` est la part de chaque bénéficiaire, arrondie à l'inférieur
  (règle générale d'arrondi du SRD).

`tests/test_experience.py` compare les deux tables au texte du SRD.

### Montée de niveau guidée (lot 2 : XP-9, XP-10)

L'assistant de rpg-characters ne code aucune règle : il demande au moteur ce qu'apporte
le niveau et lui fait vérifier chaque choix. Le corps porte l'état de progression
validé de la fiche (`state`, tel que stocké par rpg-characters) ; rien n'est stocké ici.
`version` (paramètre de requête) épingle le catalogue mécanique de la fiche (1.2.0 ou plus).

- `POST /api/v1/editions/{edition}/level-up/options` (MCP `get_level_up_options`) :
  `{"state": …, "class_ref": "class/fighter", "selections": {…}}`. Renvoie le niveau de
  classe atteint, les étapes (`hit_points`, `subclass`, `features`, `feat`, `spells`),
  `gains` (aptitudes de classe et de sous-classe avec leur nom et leur texte dans la
  langue, bonus de maîtrise, PV : dé, valeur fixe, modificateur de Constitution, gain
  moyen et plage du lancer), les champs à choisir (`name` à points, `step`, `kind`,
  `options`, `count`, bornes, valeur par défaut) et la demande `change` correspondante.
- `POST /api/v1/editions/{edition}/level-up/check` (MCP `check_level_up`) : mêmes champs,
  `complete` et `hit_points`. Chaque choix est comparé aux options publiées (`unknown_field`,
  `not_allowed`, `count`, `out_of_range`) ; le don est vérifié dès son étape (prérequis).
  Avec `complete: true`, tous les champs sont exigés (`missing`) puis la montée entière
  passe par le validateur de transition (`rules`, avec `reason`). Réponse : `valid`,
  `errors` (messages FR/EN) et, si tout est valide, `change`, `summary` et `abilities`.

Points de vie : une demande de transition accepte `hit_points` = `{"method": "average"}`
(valeur fixe, par défaut) ou `{"method": "roll", "roll": n}` avec 1 ≤ n ≤ dé de vie de la
classe. Le lancer est conservé par niveau dans `hit_point_rolls` ; la Constitution reste
rétroactive et chaque niveau donne au moins 1 PV. Le moteur ne lance aucun dé : le
service des fiches tire le dé et garde la preuve du tirage.
