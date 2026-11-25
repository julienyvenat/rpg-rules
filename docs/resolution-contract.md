# Contrat de résolution (v1) — moteur de règles, lots 0 et 1

Source : CDC « Moteur de règles exploitable par des routines » v1.0 (validé le
25/11/2026). Ce document fixe le contrat entre les appelants (rpg-table,
rpg-characters, MJ IA via rpg-gm-agents) et rpg-rules. Exigences couvertes :
RM-1 à RM-5, RM-24, et le vocabulaire initial de RM-6 à RM-12. Les lots 3 et 5
(dégâts, soins, zones, monstres : RM-13, RM-17 à RM-20) sont décrits à la fin.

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
| `unsupported_action` | Le paquet ne sait pas résoudre ce `kind` (sorts avant le lot 4…) |
| `condition_not_encoded` | Une créature concernée porte un état non traduit en briques ; `conditions` liste les états et `rules` leur texte SRD |
| `house_rules_not_supported` | Des règles maison sont fournies (lot 8) |
| `insufficient_context` | Le contexte ne permet pas de conclure ; `missing` liste les chemins manquants (ex. `action.ac`) |
| `recipe_not_validated` | La recette demandée n'est pas `validated` (RM-27) ; `status`, `proposal` si une traduction est proposée, et le texte du bloc de stats |
| `out_of_range` | Le point d'origine de la zone est hors de portée du lanceur ; `zone` décrit la zone calculée |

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
- les sorts (lot 4) ;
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
| `damage` / `healing` / `zone` | `damage.roll`, `healing.roll`, `zone.shape` (exécutables en 1.1.0) |
| `outcome` (1.1.0) | `outcome.zone`, `outcome.damage`, `outcome.healing` |
| `usage` (1.1.0) | `usage.limit`, `usage.consume`, `usage.recharge` |

Les modes de cumul (RM-9) sont `longest_duration`, `levels` et `strongest`.
La liste des briques d'effet est tirée des 15 états du SRD 5.2.1. Le lot 2
encodera chaque état comme une combinaison de briques, de déclencheurs de fin,
d'un mode de cumul et d'états inclus.

## Versionnement

- `contract_version` (`"1"`) : forme de la requête et de la réponse. Un
  changement incompatible crée une version 2.
- `vocabulary_version` (`"2"` depuis les lots 3 et 5) : liste des briques. On
  ajoute une brique seulement quand plusieurs règles en ont besoin (CDC §11).
  Le vocabulaire ne fait que s'enrichir : un paquet déclare la version
  minimale dont il a besoin et reste valide avec un vocabulaire plus récent.
- `catalog.version` et `catalog.sha256` : paquet de système utilisé, présent
  dans chaque réponse.

## Lots 3 et 5 : dégâts, soins, zones et monstres (paquet 1.1.0)

Le paquet `dnd5e-srd-5.2.1` **1.1.0** reprend 1.0.0 à l'identique et ajoute les
paramètres de dégâts (`damage`), de zones (`zones`), les langues
(`languages`), un profil par monstre (`monsters`) et les recettes de leurs
actions (`recipes`). Il est reconstruit par `rpg_rules/ingest/resolution_package.py`
(`scripts/build_resolution_package.py`, puis `scripts/seal_resolution.py`) ; un
test vérifie que le paquet publié est exactement celui que ce code produit.
Une requête peut toujours figer `catalog_version: "1.0.0"`.

### Créatures

Champs ajoutés aux créatures du contexte, tous facultatifs :

| Champ | Rôle |
| --- | --- |
| `stat_block` | Identifiant d'un monstre du paquet (`monster/adult-red-dragon`) : CA, scores, sauvegardes, taille, défenses viennent de son profil quand la table ne les donne pas |
| `size_cells` | Côté de l'emprise en cases (1 = M, 2 = G, 3 = TG, 4 = Gig) ; par défaut, celui du stat block, sinon 1 |
| `saving_throws` | Bonus de sauvegarde déjà calculés (`{"dex": 6}`), prioritaires sur le calcul du lot 1 |
| `damage_resistances`, `damage_immunities`, `damage_vulnerabilities`, `condition_immunities` | Défenses (RM-18) ; `all` vaut pour tous les types. Elles s'**ajoutent** à celles du stat block |
| `hit_points` | `{current, max, temp}` : si présent, la réponse donne aussi les PV avant et après |

`context.grid` décrit la carte comme la table : `{distance_per_cell, unit: "ft"|"m"}`.
En mètres, le paquet applique la convention du SRD FR (1,5 m = 5 pieds,
`meters_per_foot: 0.3`). Sans grille : cases de 5 pieds. Une `position` est la
case en haut à gauche de l'emprise (`x`, `y` en cases, comme les jetons de la table).

### Zones d'effet (RM-13, CDC Zones d'effet ZE-6, ZE-7, ZE-9)

`kind: "area_of_effect"` sert à la surbrillance avant validation. On l'appelle
à l'arrêt du doigt :

```json
{"kind": "area_of_effect", "user": "pc-1", "range_feet": 150, "include_cells": true,
 "area": {"shape": "sphere", "size_feet": 20, "origin": {"x": 12, "y": 7.5}}}
```

- Formes déclarées par le paquet : `sphere` et `cylinder` (disque autour de
  l'origine), `cone` (largeur = distance à l'origine), `line` (`width_feet`,
  5 pieds par défaut), `cube` (l'origine est le centre de la face de départ) et
  `emanation` (autour de l'emprise de `origin_creature`, ou de `user` ; la
  créature d'origine est exclue). `cone`, `line` et `cube` demandent une
  `direction` (vecteur `{x, y}`).
- Une case compte si au moins **40 %** de sa surface est couverte
  (`zones.coverage_threshold`). La part couverte est estimée sur 10 × 10 points
  fixes par case, ce qui est déterministe. Une créature est touchée si au
  moins une de ses cases compte.
- La portée se mesure de l'emprise du lanceur au point d'origine, en ligne
  droite. `in_range` vaut `null` si la portée, le lanceur ou sa position ne
  sont pas connus.
- Réponse `effects` : une brique `outcome.zone` avec `touched`
  (`creature`, `cells_covered`, `max_coverage`), `unplaced` (créatures sans
  position), `in_range`, et `cells` si `include_cells` est demandé (`null`
  au-delà de 10 000 cases examinées).
- Hors v1 : murs, lignes de vue et hauteur. Le MJ corrige la liste (ZE-10) en
  renvoyant l'action avec `targets` explicites, qui remplacent alors le calcul.

### Dégâts et soins (lot 3)

`kind: "damage"` et `kind: "healing"` décrivent un effet ad hoc, par exemple un
piège ou une décision du MJ. `kind: "recipe"` exécute une recette du paquet
(lot 5). Les trois suivent le même déroulé :

```json
{"kind": "damage", "user": "trap", "targets": ["pc-1", "pc-2"],
 "check": {"test": "saving_throw", "ability": "dex", "dc": 15, "on_success": "half"},
 "damage": [{"dice": "8d6", "bonus": 0, "damage_type": "fire"}]}
```

1. **Cibles** : `targets`, ou la zone (`area`) calculée comme ci-dessus.
   Ensuite, un état non traduit sur le lanceur ou une cible renvoie au MJ.
2. **Jets demandés** :
   - avec une sauvegarde, tous les jets en un seul aller-retour : une
     sauvegarde par cible (`saving_throw:<cible>`) et **un seul** jet de
     dégâts pour toutes les cibles (`damage:<n>`, SRD « Damage against
     Multiple Targets »). Si toutes les sauvegardes réussissent et que la
     réussite n'inflige rien, les dégâts ne sont plus demandés ;
   - avec une attaque (`check.test: "attack_roll"`, `bonus`), d'abord un jet
     par cible (`attack_roll:<cible>`, contre la CA de la cible), puis les
     dégâts des cibles touchées (`damage:<cible>:<n>`). Sur un coup critique,
     le nombre de dés est doublé, pas le bonus ;
   - les soins demandent un jet par composante (`healing:<n>`), commun à
     toutes les cibles.
3. **Dés** : chaque dé dans `dice`, ou seulement la somme dans `total`. Cette
   seconde forme sert aux dégâts, soins et recharges lancés avec de vrais dés.
   Un test d20 exige toujours `dice`.
4. **Effets** :
   - `outcome.d20_test` pour chaque sauvegarde ou attaque ;
   - `outcome.damage` par cible. Pour chaque composante : `rolled`, `bonus`,
     `base` (jamais négatif), `after_check` (moitié arrondie à l'inférieur si
     la sauvegarde réussit), `adjustments` et `amount`. Puis `total` et,
     s'ils sont connus, `hit_points`. Les PV temporaires sont perdus en
     premier, et `dropped_to_zero` signale une chute à 0 PV ;
   - `outcome.healing` : les soins, plafonnés au maximum de PV ;
   - `usage.consume` quand la recette a un usage limité.

Ordre d'application du SRD : ajustements (dont la moitié), puis immunité
(0 dégât), puis résistance (moitié, arrondie à l'inférieur), puis
vulnérabilité (×2). Plusieurs résistances au même type comptent pour une
seule. La moitié se calcule par composante, chaque type de dégâts restant
distinct pour les défenses. La table applique les effets ; l'inconscience et
les jets contre la mort relèvent des états (lot 2).

### Monstres (lot 5)

Les actions des monstres sont des **recettes**, au même format que les futurs
sorts (lot 4) :

```json
"monster/adult-red-dragon/fire-breath": {
  "source": "monster/adult-red-dragon", "name": {"en": "Fire Breath", "fr": "Souffle de feu"},
  "status": "validated", "activation": "actions",
  "usage": {"brick": "usage.limit", "kind": "recharge", "die": {"count": 1, "faces": 6}, "min": 5},
  "check": {"test": "saving_throw", "ability": "dex", "dc": 21, "on_success": "half"},
  "area": {"shape": "cone", "size_feet": 60}, "range": {"kind": "self"},
  "on_failure": [{"brick": "damage.roll", "dice": {"count": 17, "faces": 6}, "bonus": 0, "damage_type": "fire"}],
  "author": "…", "validator": "…", "history": [{"status": "validated", "by": "…", "date": "2026-11-25", "version": "1.1.0"}]}
```

- Chaque entrée des 330 blocs de stats (traits, actions, actions bonus,
  réactions, actions légendaires) a une recette avec un statut (RM-27). Une
  grammaire stricte, sans IA, reconnaît les jets d'attaque, les jets de
  sauvegarde, les dégâts et les zones (cône, ligne, cube, émanation, sphère),
  et vérifie la moyenne imprimée de chaque dé.
  - `validated` : le texte est entièrement couvert par la grammaire.
  - `proposed` : un reste n'est pas couvert, par exemple un état posé ou une
    condition. Ce reste est dans `unparsed`.
  - `text_only` : aucune mécanique n'est reconnue, par exemple les attaques
    multiples ou les traits.

  Seules les recettes `validated` s'exécutent. Les autres renvoient au MJ
  avec le texte du bloc de stats (`recipe:<id>` dans `rules`). La relecture
  par le gardien et la file de validation arrivent au lot 7.
- `{"kind": "recipe", "recipe": "<id>", "user": "<créature>", "targets" | "area"}` :
  `user` est requis. Si son `stat_block` est renseigné, la recette doit lui
  appartenir.
- **Usages limités (RM-19)** : `usage.limit` décrit la règle
  (`recharge` avec `die` et `min`, `per_day` avec `uses` et `uses_in_lair`,
  `per_rest`). rpg-rules ne compte rien : après l'action, `usage.consume`
  demande à la table de marquer l'usage. Au début du tour du monstre, la table
  envoie `{"kind": "recharge", "user": "dragon", "recipes": [...]}`. Elle reçoit
  le jet à faire (`recharge:<créature>:<recette>`, 1d6), puis
  `usage.recharge` avec `recharged`.
- **Profil (RM-18, RM-20)** : `GET /api/v1/editions/{edition}/resolution/monsters/{slug}`
  et l'outil MCP `get_monster_rules`. Le profil contient la CA, les PV, les
  scores et sauvegardes, la taille, les défenses, les usages limités et les
  recettes. Il expose aussi les **langues** :
  - `speaks` et `understands` : identifiants communs avec les fiches
    (`common`, `deep_speech`, `thieves_cant`…, dialectes primordiaux compris) ;
  - `all`, `additional` (« plus N other languages »), `telepathy_feet`,
    `notes` ;
  - le texte du bloc de stats et les libellés dans la langue demandée.

  Le catalogue liste les libellés des langues et le nombre de monstres et de
  recettes par statut, sans les embarquer.
