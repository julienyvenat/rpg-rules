# Chaîne de traduction des règles (lot 7)

L'IA propose, le gardien des règles valide (RM-27 à RM-30). Une règle proposée
ne s'exécute **jamais** tant qu'elle n'est pas validée.

## Statuts

| Statut | Sens |
| --- | --- |
| `text_only` | La règle n'existe qu'en texte : la résolution renvoie au MJ |
| `requested` | La préparation d'un univers a demandé sa traduction (file `requested`) |
| `proposed` | Une recette en briques attend le gardien ; elle ne s'exécute pas |
| `validated` | Le gardien l'a validée (éventuellement corrigée) : elle s'exécute |
| `rejected` | Refusée par le gardien ; la base reste en vigueur |
| `superseded` | Remplacée par une validation plus récente sur la même règle |
| `revoked` | Retirée par le gardien : retour à la recette du paquet scellé |

Chaque proposition garde son historique : auteur (sub du jeton), agent et
modèle, date, version de base du paquet, validateur, note, recette proposée et
recette validée si le gardien l'a corrigée, révision de surcouche (RM-29).

## Surcouche et version (RM-4)

Le paquet scellé n'est jamais modifié. Chaque validation ou retrait crée une
révision `N` de la surcouche ; le paquet effectif s'appelle
`<version>+tr.<N>` et son sha256 couvre son contenu. Une requête peut épingler
`catalog_version` sur l'une ou l'autre forme. Une traduction validée pour une
version du paquet est rejouée sur les suivantes seulement si elle reste
exécutable (mêmes contrôles), sinon la recette du paquet s'applique.

## Cibles traduisibles

`condition/<id>` (états), `activity/<id>` (durées hors combat),
`monster/<monstre>/<action>` (actions de monstres, lot 5) et `spell/<id>`
(sorts, paquet 1.3.0 et suivants). On ne propose que la partie mécanique :
nom, texte, source et fiche du sort (`spell` : niveau, composantes, durée,
concentration) restent ceux du paquet. Une recette de sort garde les
marqueurs `spell_save_dc`, `spell_attack` et `spellcasting_modifier`, que la
fiche du lanceur remplace au lancement ; elle doit être exécutable telle
quelle par `cast_spell` (jet cohérent avec les effets, au moins un effet,
`higher_levels` sur un sort de niveau 1+ et `cantrip_upgrade` sur un sort
mineur, états connus du paquet), sinon 422.

## Préparation, jamais en partie (RM-30)

`resolve` ne lit que les traductions validées et n'écrit rien. La préparation
d'un univers ou d'un scénario appelle `POST .../translations/requests` (ou
l'outil MCP `request_rule_translations`, jeton du gardien ou d'un service ayant
`rules:write`) avec les règles utilisées : celles
qui ne sont ni validées ni déjà proposées entrent dans la file `requested`,
que l'agent traducteur de rpg-gm-agents traite hors partie.

## API REST (`/api/v1/editions/{edition}/translations`)

| Route | Accès |
| --- | --- |
| `GET /translations?status=&target=` | public |
| `GET /translations/status?targets=a,b` | public |
| `GET /translations/rules/{target}` | public : textes EN/FR, recette en vigueur, briques exécutables, exemples |
| `POST /translations/check` | public : contrôle d'une recette sans l'enregistrer |
| `GET /translations/{id}` | public : proposition et historique |
| `POST /translations/requests` | `rules:write`, service ou gardien |
| `POST /translations` | `rules:write`, traducteur (`RULES_TRANSLATORS`) ou gardien |
| `POST /translations/{id}/decision` | `rules:write`, gardien (`RULES_GUARDIANS`, jeton utilisateur) |

`decision` vaut `validate` (avec `recipe` facultative pour corriger),
`reject` ou `revoke` ; `note` est facultative.

Outils MCP équivalents : `get_rule_translation_status`,
`get_rule_for_translation`, `list_rule_translations`, `check_rule_recipe`,
`request_rule_translations`, `propose_rule_translation`,
`review_rule_translation`. En HTTP, les outils d'écriture lisent le jeton
`Authorization: Bearer` ; en stdio, le fichier privé `RPG_TOKEN_FILE`.

## Identité

Les jetons sont émis par le hub (identity-v1, audience `rpg-rules`) et vérifiés
par rpg-kit (JWKS du hub). Le hub doit accorder `rules:write` :

- au client de service `gm-agents` (traducteur) ;
- à tout autre service qui remplirait la file `requested` (aucun aujourd'hui : le
  gardien ou gm-agents l'alimentent ; la préparation automatique depuis le codex
  est une étape suivante) ;
- aux utilisateurs via le client UI `rules` (SSO de la page d'administration) ;
  seul un sub listé dans `RULES_GUARDIANS` peut décider.

## Page d'administration

`/admin/translations` (connexion SSO du hub, client UI `rules`, retour
`<RULES_UI_ORIGIN>/auth/callback`) : file par statut, texte de la règle EN/FR,
recette en vigueur et recette proposée côte à côte, correction du JSON avant
validation, refus, retrait, historique. Les formulaires exigent la session du
gardien, un jeton CSRF lié à la session et l'en-tête `Origin` du service.

## Configuration

| Variable | Défaut |
| --- | --- |
| `RULES_STATE_DIR` | `/var/lib/rpg-rules` dans l'image (volume) : `translations.sqlite`, `sso.sqlite` |
| `RULES_ISSUER` | `https://hub.jdr.yvenat.eu` |
| `RULES_JWKS_URL` | `<issuer>/.well-known/jwks.json` |
| `RULES_GUARDIANS` | vide : personne ne peut valider. Mettre le sub hub de Julien (`user/<uuid>`) |
| `RULES_TRANSLATORS` | `service/gm-agents` |
| `RULES_UI_ORIGIN` | `https://rules.jdr.yvenat.eu` |
| `RULES_HUB_ORIGIN` | l'issuer |
