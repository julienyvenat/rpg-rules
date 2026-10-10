# rpg-rules

Plateforme de référence des règles de jeux de rôle, servie à la fois aux humains (web UI), aux logiciels (API REST) et aux IA (serveur MCP). Contenu v1 : le **SRD 5.2.1** en anglais et en français, en lecture seule. La spécification complète est dans [`docs/spec-v1.md`](docs/spec-v1.md).

## État

Phase 1 (squelette, extraction) et début de phase 2 (import EN des sections et des sorts). L'API, le MCP et la web UI viendront ensuite.

## Installation

```sh
python3.10 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python scripts/fetch_sources.py   # télécharge les PDF manquants et vérifie leur sha256
```

## Utilisation

```sh
.venv/bin/rpg-rules ingest --lang en   # régénère data/dnd5e/srd-5.2.1/ à partir du PDF anglais
.venv/bin/pytest
```

L'extraction PyMuPDF est mise en cache dans `.cache/` (non versionné). Les JSON de `data/` sont la source de vérité et sont versionnés ; l'import est déterministe (deux exécutions produisent des fichiers identiques à l'octet près).

## Données

```
data/dnd5e/system.json
data/dnd5e/srd-5.2.1/edition.json            licence, sources, texte légal, mention de modification
data/dnd5e/srd-5.2.1/sections.json           arbre des sections (sommaire du PDF), corps en Markdown
data/dnd5e/srd-5.2.1/entity_types/spell.schema.json
data/dnd5e/srd-5.2.1/entities/spell.json     sorts, triés par id
data/dnd5e/srd-5.2.1/ingest_report.json      décomptes et contrôles de l'import
```

## Licence du contenu et attribution

Le contenu de `data/` provient du System Reference Document 5.2.1, publié sous licence [Creative Commons Attribution 4.0 International (CC-BY-4.0)](https://creativecommons.org/licenses/by/4.0/legalcode). Déclaration d'attribution exigée par la source :

> This work includes material from the System Reference Document 5.2.1 (“SRD 5.2.1”) by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Modifications : le texte a été restructuré en données (JSON) par rpg-rules, c'est-à-dire réorganisé en sections et en entités structurées. Les PDF sources ne sont pas versionnés dans ce dépôt.
