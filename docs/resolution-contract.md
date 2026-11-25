# Contrat de résolution (v1) — moteur de règles, lots 0 et 1

Source : CDC « Moteur de règles exploitable par des routines » v1.0 (validé le
25/11/2026). Ce document fixe le contrat entre les appelants (rpg-table,
rpg-characters, MJ IA via rpg-gm-agents) et rpg-rules. Exigences couvertes :
RM-1 à RM-5, RM-24, et le vocabulaire initial de RM-6 à RM-12.

## Principes

- **RM-1 Une seule logique, deux façades.** `POST /api/v1/editions/{edition}/resolve`
  et l'outil MCP `resolve_action` appellent la même fonction et renvoient le
  même JSON, à l'octet près (tests de cohérence REST/MCP).
- **RM-2 Sans mémoire.** Chaque requête porte tout le contexte : phase, round,
  horloge, créatures (extraits de fiche ou de stat block, positions, états
  actifs), règles maison. rpg-rules ne stocke aucune donnée de partie. La table
  reste la seule source de vérité.
- **RM-3 Aucun tirage.** rpg-rules ne lance jamais de dés. Il n'y a pas
  d'erreur bloquante pour une règle : trois issues seulement, `roll_required`,
  `effects` et `gm_referral`.
- **RM-4 Déterminisme.** Mêmes entrées (dés compris) et même version de
  catalogue donnent la même réponse. Le moteur n'utilise ni hasard, ni horloge
  système, ni identifiant aléatoire. Chaque réponse porte `catalog.version`,
  `catalog.sha256` et `request_digest` (sha256 de la requête normalisée, de
  l'édition et de la langue), utile pour rejouer ou auditer.
- **RM-5 Allers-retours.** Une action peut demander plusieurs appels. La table
  renvoie la même requête avec les dés obtenus dans `rolls`. Tant qu'il
  manque des dés, la réponse ne liste que les jets encore attendus.

Une requête mal formée est une erreur de l'appelant, et non une règle
inconnue. Elle reçoit `422` en REST, ou `isError=true` avec le code
`validation_error` en MCP. Exemples : champ inconnu, dé hors bornes, nombre de
dés différent de celui demandé, créature absente du contexte. Une édition ou
une version de catalogue inconnue reçoit `404` (`not_found`). Si rpg-rules ne
répond pas, la table bascule d'elle-même en renvoi au MJ (CDC §7).

## Paquet de système (RM-24)

Un système de règles est un **paquet** publié, immuable et versionné :
`data/<système>/<édition>/resolution_versions/<version>.json`. Il contient :

| Champ | Rôle |
| --- | --- |
| `kernel` | Identifiant du **noyau de résolution** (`d20`) et ses paramètres : faces, règle de réussite, modes avantage/désavantage, résultats naturels, calcul du modificateur |
| `abilities`, `tests` | Caractéristiques et types de tests, avec leur valeur cible (`dc` ou `ac`) |
| `actions` | Types d'action que le paquet sait résoudre |
| `dc_scale` | Échelle des DD, utilisable par libellé (`"dc": "hard"`) |
| `group_check` | Règle de réussite d'un jet de groupe (fraction minimale de réussites) |
| `bricks.executable` | Briques que ce paquet sait produire |
| `encoded_conditions` | États traduits en briques et relus (vide en 1.0.0, voir lot 2) |
| `rules` | Provenance de chaque règle : section du SRD ou texte embarqué avec attribution |
| `labels` | Libellés FR/EN |

Le `sha256` couvre tout le contenu, sauf lui-même. Un paquet publié n'est
jamais réécrit : toute correction devient une nouvelle version, et
`scripts/seal_resolution.py` refuse de sceller un paquet déjà scellé. La
requête peut figer une version avec `catalog_version`. Sinon, la dernière
version est utilisée.

Le code générique (validation du contrat, choix du paquet, renvois au MJ,
enveloppe) ne connaît pas D&D. Les mécanismes propres au système vivent dans
le noyau (`rpg_rules/engine/kernels/`) et dans les données du paquet. Pour
ajouter un système, on écrit un paquet et, si besoin, un nouveau noyau
enregistré dans `KERNELS`.

Lecture : `GET /api/v1/editions/{edition}/resolution?lang=fr[&version=1.0.0]`
et l'outil MCP `get_resolution_catalog`. La réponse ajoute le vocabulaire de
briques projeté dans la langue demandée et le texte de chaque règle citée.

## Requête

```json
{
  "contract_version": "1",
  "catalog_version": "1.0.0",
  "context": {
    "phase": "combat",
    "round": 2,
    "turn": "goblin-1",
    "clock_seconds": 3600,
    "creatures": [
      {"id": "pc-1", "kind": "character", "name": "Lia",
       "position": {"x": 10, "y": 15},
       "conditions": [{"id": "condition/prone", "source": "goblin-1"}],
       "abilities": {"str": 10, "dex": 14, "con": 12, "int": 8, "wis": 13, "cha": 16},
       "proficiency_bonus": 2, "save_proficiencies": ["dex"],
       "skill_proficiencies": ["perception"], "skill_expertise": ["stealth"],
       "armor_class": 15}
    ],
    "house_rules": []
  },
  "action": {
    "kind": "saving_throw", "label": "Piège à fléchettes",
    "ability": "dex", "skill": null, "dc": 12,
    "target": null, "ac": null,
    "rollers": ["pc-1"],
    "advantage": [], "disadvantage": ["embuscade"],
    "bonuses": [{"source": "Bénédiction", "value": 2}]
  },
  "rolls": [{"id": "saving_throw:pc-1", "dice": [15, 8]}]
}
```

- `phase` vaut `combat` ou `out_of_combat`. Les créatures acceptent des champs
  supplémentaires (fiche complète, stat block) : ils sont transmis mais ne
  sont pas interprétés tant qu'aucune règle ne les utilise.
- `rollers` liste les créatures qui lancent. Chacune s'écrit en raccourci
  (`"pc-1"`) ou en objet `{creature, modifier, advantage, disadvantage, bonuses}`.
  Les sources d'avantage et de désavantage de l'action et du lanceur
  s'additionnent.
- `modifier` explicite l'emporte sur le calcul. Sinon, le noyau utilise
  modificateur de caractéristique + maîtrise (sauvegarde maîtrisée, compétence
  maîtrisée, ou expertise ×2) + `bonuses`. Le détail est renvoyé dans
  `modifier_breakdown`.
- `dc` est un entier ou une clé de `dc_scale`. Pour `attack_roll`, la cible
  est la CA : `ac`, ou à défaut `armor_class` de la créature `target`.
- L'identifiant d'un jet vaut `<kind>:<créature>`. La table le reçoit dans
  `roll_required` et le renvoie tel quel avec les dés.

## Réponse

Enveloppe commune, dans `data` (plus `lang`, `license` et `attribution`, comme
les autres routes) :

```json
{"contract_version": "1", "edition": "dnd5e-srd-5.2.1", "system": "dnd5e",
 "catalog": {"version": "1.0.0", "sha256": "…"}, "request_digest": "…",
 "action": {"kind": "saving_throw", "label": "Piège à fléchettes"},
 "outcome": "roll_required | effects | gm_referral", "…": "…"}
```

**`roll_required`** : `rolls[]`, un élément par jet attendu, avec `id`,
`creature`, `test`, `ability`, `skill`, `target` (`{kind: dc|ac, value}`),
`mode` (`normal|advantage|disadvantage`) et ses sources, `dice`
(`{count, faces, keep: single|highest|lowest}`), `modifier`,
`modifier_breakdown` et `rules` (références des règles appliquées).

**`effects`** : `effects[]`, une liste de briques à appliquer. Le lot 1
produit :
- `outcome.d20_test` : `dice`, `kept`, `modifier`, `total`, `success`,
  `natural` (`critical_hit`, `automatic_miss` ou `null`) et `critical` ;
- `outcome.group_check` : `members`, `successes`, `required` et `success`.

**`gm_referral`** : `referral.reason` et `referral.rules[]`. Chaque règle
citée porte `ref`, `title`, `page` et `text_md` dans la langue demandée.
Raisons possibles :

| Raison | Quand |
| --- | --- |
| `unsupported_action` | Le paquet ne sait pas résoudre ce `kind` (sorts, monstres… avant les lots 3 à 5) |
| `condition_not_encoded` | Une créature concernée porte un état non traduit en briques ; `conditions` liste les états et `rules` leur texte SRD |
| `house_rules_not_supported` | Des règles maison sont fournies (lot 8) |
| `insufficient_context` | Le contexte ne permet pas de conclure ; `missing` liste les chemins manquants (ex. `action.ac`) |

Le MJ (humain ou IA) tranche, puis la table enregistre sa décision. Le tour
n'est jamais bloqué.

## Noyau D&D 5.2.1 (`d20`, paquet 1.0.0)

- **Test d20** : d20 + modificateurs ; réussite si total ≥ DD ou CA (SRD
  p. 6).
- **Avantage / désavantage** : deux d20, on garde le plus haut ou le plus
  bas. Les sources ne se cumulent pas, et la présence des deux annule les
  deux (p. 7).
- **Sauvegardes et tests de caractéristique** : DD fixe. Un 20 ou un 1
  naturel n'a pas d'effet particulier.
- **Jets d'attaque** : un 20 naturel touche et donne un coup critique, un 1
  naturel rate, quels que soient les modificateurs (p. 7).
- **Échelle des DD** : très facile 5, facile 10, moyen 15, difficile 20, très
  difficile 25, presque impossible 30 (p. 6).
- **Jet de groupe** : chaque membre fait le test ; le groupe réussit si au
  moins la moitié réussit (arrondi supérieur : 2 réussites sur 3, 2 sur 4).
  Cette règle **est absente du SRD 5.2.1**. Elle est reprise du SRD 5.1
  (CC-BY-4.0, « Working Together › Group Checks »), avec son attribution et
  une traduction FR propre à rpg-rules. Le texte est servi par `rules.group_check`.

Hors du lot 1, et donc renvoyé au MJ ou laissé à l'appelant :
- l'Inspiration héroïque et les relances (la table renvoie simplement les dés
  retenus) ;
- l'effet des états (lot 2) ;
- les dégâts, soins et zones (lot 3) ;
- les sorts et monstres (lots 4–5) ;
- les règles maison (lot 8).

## Vocabulaire de briques (v1)

Le vocabulaire est commun à tous les systèmes et défini dans
`rpg_rules/engine/vocabulary.json`. Chaque paquet déclare les briques qu'il
sait exécuter. Les autres briques sont **déclarées** pour les lots suivants
mais pas encore produites.

| Type | Briques |
| --- | --- |
| `outcome` | `outcome.d20_test`, `outcome.group_check` (exécutables en 1.0.0) |
| `effect` | `roll_mode`, `d20_modifier`, `auto_fail`, `speed`, `cannot_act`, `cannot_speak`, `sense_lost`, `cannot_target`, `movement_restriction`, `critical_on_hit`, `breaks_concentration`, `drop_held`, `unaware`, `damage_resistance`, `damage_immunity`, `damage_vulnerability`, `condition_immunity`, `apply_condition`, `remove_condition` |
| `end_trigger` | `rounds`, `duration`, `turn_start`, `turn_end`, `repeat_save`, `concentration`, `rest`, `event` |
| `damage` / `healing` / `zone` | `damage.roll`, `healing.roll`, `zone.shape` |

Les modes de cumul (RM-9) sont `longest_duration`, `levels` et `strongest`.
La liste des briques d'effet est tirée des 15 états du SRD 5.2.1. Le lot 2
encodera chaque état comme une combinaison de briques, de déclencheurs de fin,
d'un mode de cumul et d'états inclus.

## Versionnement

- `contract_version` (`"1"`) : forme de la requête et de la réponse. Un
  changement incompatible crée une version 2.
- `vocabulary_version` (`"1"`) : liste des briques. On ajoute une brique
  seulement quand plusieurs règles en ont besoin (CDC §11).
- `catalog.version` et `catalog.sha256` : paquet de système utilisé, présent
  dans chaque réponse.
