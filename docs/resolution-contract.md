# Contrat de résolution (v1) — moteur de règles, lots 0, 1, 2 et 6

Source : CDC « Moteur de règles exploitable par des routines » v1.0 (validé le
25/11/2026). Ce document fixe le contrat entre les appelants (rpg-table,
rpg-characters, MJ IA via rpg-gm-agents) et rpg-rules. Exigences couvertes :
RM-1 à RM-5, RM-24, le vocabulaire initial de RM-6 à RM-12, les états
(RM-6 à RM-11, lot 2), le temps (RM-21 à RM-23, lot 6) et le statut des
règles (RM-27).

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
| `encoded_conditions` | États dont la recette est **validée** (vide en 1.0.0, les 15 états du SRD en 1.1.0) |
| `conditions` | Recettes d’états (1.1.0) : briques, déclencheurs de fin, cumul, états inclus, statut et historique |
| `time` | Unités de temps en secondes de jeu, durées d’activités hors combat (1.1.0) |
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
- Un état actif s’écrit au minimum `{"id": "prone"}`. La table conserve tel
  quel ce que renvoie `apply_condition` : `instance`, `level`, `source`,
  `parent`, `applied_at` (horloge), `applied_round`, `applied_turn`,
  `expires_at` et `end_triggers`. Une créature peut déclarer
  `condition_immunities` (stat block).
- `action.facts` (et `facts` par lanceur) décrit la situation : voir
  « Faits situationnels » plus bas.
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

Depuis le lot 2, un test d20 peut aussi conclure sans dé : `automatic: "fail"`
et `automatic_sources` (ex. sauvegarde de Dextérité d’une créature
paralysée). `critical_sources` liste les états qui rendent critique un coup
qui touche.

**`gm_referral`** : `referral.reason` et `referral.rules[]`. Chaque règle
citée porte `ref`, `title`, `page` et `text_md` dans la langue demandée.
Raisons possibles :

| Raison | Quand |
| --- | --- |
| `unsupported_action` | Le paquet ne sait pas résoudre ce `kind` (sorts, monstres… avant les lots 3 à 5) |
| `condition_not_encoded` | Une créature concernée porte un état sans recette **validée**, ou on pose un tel état ; `conditions` liste les états, `statuses` leur statut (`text_only`, `proposed`, `rejected`) et `rules` leur texte |
| `rule_not_validated` | Une durée d’activité n’est que proposée ; `suggested_seconds` donne l’estimation |
| `activity_not_encoded` | Activité inconnue du paquet |
| `duration_not_encoded` | Durée de sort « spéciale », non convertible |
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
- l'effet des états (lot 2, paquet 1.1.0, voir ci-dessous) ;
- les dégâts, soins et zones (lot 3) ;
- les sorts et monstres (lots 4–5) ;
- les règles maison (lot 8).

## États (lot 2, paquet 1.1.0)

Un état est une **recette** (RM-7) dans `conditions` du paquet :

| Champ | Rôle |
| --- | --- |
| `effects` | Briques d’effet : `roll_mode`, `auto_fail`, `d20_modifier`, `speed`, `cannot_act`… |
| `end_triggers` | Déclencheurs propres à l’état (ex. à terre : se relever ; épuisement : repos long, −1 niveau) |
| `stacking` | Mode de cumul (RM-9) : `longest_duration`, `levels` (avec `max` et `at_max`) ou `strongest` |
| `includes` | États inclus (RM-10) avec `ends_with_parent` |
| `status`, `author`, `validator`, `history` | Statut (RM-27) et historique (RM-29) |
| `gm_notes` | Partie du texte qui ne rentre dans aucune brique, signalée au MJ (RM-11) |

Les 15 états du SRD 5.2.1 sont encodés à la main, relus et marqués
`validated`. Seules les recettes validées s’exécutent. Un état sans recette
(`text_only`), proposé ou refusé est renvoyé au MJ avec son texte.

**Instances.** Chaque pose crée une instance identifiée par `instance` :
`condition/frightened@dragon` (état@source), `condition/exhaustion` (cumul par
niveaux ou version la plus forte : une instance par créature), ou
`<parent>>condition/prone` pour un état inclus. Une `instance` envoyée par la
table doit correspondre à cette clé (sinon 422), et un niveau au-delà du
maximum du cumul est refusé. Les effets d’un même état ne
s’additionnent jamais. Garder une instance par source permet que chaque source
garde ses propres déclencheurs de fin (concentration du lanceur…).

**Cumul (RM-9).**
- `longest_duration` : reposer le même état depuis la même source garde la
  durée restante la plus longue. Une instance sans déclencheur de temps compte
  comme la plus longue. Si l’instance existante est gardée, la réponse contient
  la note `kept_existing`.
- `levels` : les niveaux s’additionnent jusqu’au maximum. Au maximum, les
  briques `at_max` sont produites (épuisement 6 : `effect.death`).
- `strongest` : la version de plus haut `level` l’emporte, puis la plus longue.

**États inclus (RM-10).** Inconscient inclut neutralisé (fin avec l’état
principal) et à terre (persiste). Paralysé, pétrifié et étourdi incluent
neutralisé. Quand l’état principal prend fin, l’inclus qui persiste devient une
instance autonome (`persisted_from`). Un état inclus aussi posé par une autre
source reste actif, car c’est une autre instance. Si la table n’a enregistré
que l’état principal, rpg-rules déduit ses états inclus de la recette.

**Actions.**

| `kind` | Entrée | Réponse `effects` |
| --- | --- | --- |
| `apply_condition` | `target`, `condition`, `source`, `level`, `end_triggers` | `effect.apply_condition` (instances à enregistrer, `replaces`), `effect.condition_immunity`, `effect.breaks_concentration`, `effect.drop_held`, `effect.death`, et la fin des états liés à la concentration rompue |
| `remove_condition` | `target`, `condition`, `source` facultative, `level` (niveaux à retirer) | `effect.remove_condition` et les états inclus qui persistent |
| `condition_event` | `event` : `{type, creature, rest}` | États qui prennent fin, ou `roll_required` pour les sauvegardes répétées |
| `describe_conditions` | `target` facultative | Briques actives par créature, états inclus compris, avec `notes` pour le non-encodé |
| `expire_conditions` | `context.clock_seconds`, `target` facultative | États expirés retirés (lot 6) |

Chaque réponse d’état contient aussi `conditions` : la liste complète des
instances de chaque créature modifiée. La table la recopie telle quelle. Les
`notes` (`kept_existing`, `not_present`, `included_by_other_condition`,
`blocked_speed_zero`, `already_present`, `partially_encoded`,
`condition_not_encoded`) sont informatives.

**Déclencheurs de fin (RM-8).** La table signale l’événement, et rpg-rules
répond si l’état prend fin.

| Brique | Paramètres | Événement |
| --- | --- | --- |
| `end.duration` | `seconds`, ou `amount` + `unit` | Expiration (`expire_conditions`). Sans déclencheur de temps, un `expires_at` fourni par la table est gardé |
| `end.rounds` | `count` (1 round = 6 s) | Expiration |
| `end.turn_start` / `end.turn_end` | `creature` (`self`, `source` ou id), `next` | `turn_start` / `turn_end` de cette créature ; avec `next`, pas pendant le tour où l’état a été posé (`applied_round` + `applied_turn`) |
| `end.repeat_save` | `ability`, `dc`, `when` (`turn_start`/`turn_end`) | Jet `repeat_save:<créature>:<instance>` résolu par le noyau, avec les effets des états du lanceur ; l’état prend fin sur une réussite |
| `end.concentration` | `creature` (défaut `source`) | `concentration_ended` ; poser un état qui neutralise le concentrateur le déclenche aussi |
| `end.rest` | `rest` (`short` : repos court ou long ; `long` : repos long), `levels` | `rest` (`rest`, `creature` facultative) |
| `end.event` | `event`, `requires_movement` | Événement nommé de la créature : `damage_taken`, `stand_up`… ; se relever est refusé si la vitesse est à 0 |

**Effets sur les tests d20.** Le noyau applique les briques des états du
lanceur (`scope: self`) et de la cible (`scope: against`) : avantage et
désavantage (avec leurs sources `condition/…`), échec automatique, malus par
niveau (épuisement : −2 par niveau) et coup critique à 5 pieds ou moins.
Les modificateurs dus aux états sont ajoutés au détail, même avec un
`modifier` déclaré : la table ne doit pas les y inclure.

**Faits situationnels.** Certaines briques dépendent de la situation
(`when`, `range`, `relation`). Les faits décrivant l’action valent `false`
s’ils sont absents : `initiative` et `social_interaction`. Les faits de situation sont obligatoires s’ils sont
utiles : `requires_sight` et `requires_hearing` (seulement pour une créature
aveuglée ou assourdie), `fear_source_in_sight`, `attacker_sees_target`,
`target_sees_attacker`. `attacker_within_5ft` est calculé depuis les positions
du lanceur et de la cible, exprimées en pieds. Sinon, il doit être fourni. Un
fait manquant donne un `gm_referral` `insufficient_context`, avec
`missing: ["action.facts.<fait>"]`. `relation` compare l’autre créature à la
source de l’état : la cible de l’attaque, ou le lanceur pour `against`
(empoigné : désavantage contre toute cible autre que l’agrippeur ; charmé :
avantage social du charmeur seulement). Un état à `relation` sans `source`
donne aussi un renvoi `insufficient_context`. `effect.critical_on_hit` ne
connaît que la portée de 5 pieds du SRD. Un état dont la créature est immunisée
par un autre état (pétrifié → empoisonné) reste enregistré, mais n’a plus
d’effet.

## Temps (lot 6, paquet 1.1.0)

Toutes les durées sont exprimées en **secondes de jeu** (RM-21). Unités du
paquet : `round` 6, `minute` 60, `hour` 3 600, `day` 86 400, `short_rest`
3 600, `long_rest` 28 800.

| `kind` | Entrée | Réponse |
| --- | --- | --- |
| `convert_duration` | `duration` : `{amount, unit}` ou `{spell}` | `time.duration` : `seconds`, `rounds` si entier, `kind`, `concentration`, `up_to`. Instantané = 0, jusqu’à dissipation = `null`, spécial = renvoi au MJ |
| `estimate_duration` | `activity` : `{type, variant, pace, distance_feet` ou `distance_miles, count}` | `time.estimate` : `seconds` (temps d’activité) et `elapsed_seconds` (temps écoulé) |
| `expire_conditions` | horloge du contexte | États qui devraient avoir expiré (RM-23) |

Activités validées (SRD) : `travel` (rythmes `fast`, `normal`, `slow` ; à
l’échelle de la minute sous 1 mile, de l’heure au-delà ; au-delà d’une journée
de voyage, `elapsed_seconds` compte des journées de 24 h, et une journée de
voyage couvre la distance quotidienne du tableau : 7 h 30 en rapide, 8 h en
normal, 9 h en lent), `short_rest`, `long_rest`, `ritual_casting_extra`, `don_armor` et
`doff_armor` (`variant` : `light`, `medium`, `heavy`), `recover_ammunition`,
`light_fire`, `recover_caltrops`, `recover_ball_bearings`, `dig_5ft_hole`.
`search` et `conversation` sont des estimations de rpg-rules absentes du SRD.
Leur statut est `proposed`, et elles restent renvoyées au MJ avec
`suggested_seconds` tant que le gardien des règles ne les a pas validées.

## Vocabulaire de briques (v2)

Le vocabulaire est commun à tous les systèmes et défini dans
`rpg_rules/engine/vocabulary.json`. Chaque paquet déclare les briques qu'il
sait exécuter. Les autres briques sont **déclarées** pour les lots suivants
mais pas encore produites.

| Type | Briques |
| --- | --- |
| `outcome` | `outcome.d20_test`, `outcome.group_check` (exécutables en 1.0.0) |
| `effect` | `roll_mode`, `d20_modifier`, `auto_fail`, `speed`, `cannot_act`, `cannot_speak`, `sense_lost`, `cannot_target`, `movement_restriction`, `critical_on_hit`, `breaks_concentration`, `drop_held`, `unaware`, `damage_resistance`, `damage_immunity`, `damage_vulnerability`, `condition_immunity`, `apply_condition`, `remove_condition`, `death` |
| `end_trigger` | `rounds`, `duration`, `turn_start`, `turn_end`, `repeat_save`, `concentration`, `rest`, `event` |
| `damage` / `healing` / `zone` | `damage.roll`, `healing.roll`, `zone.shape` |
| `time` | `time.duration`, `time.estimate` |

Les modes de cumul (RM-9) sont `longest_duration`, `levels` et `strongest`.
La liste des briques d'effet est tirée des 15 états du SRD 5.2.1. Depuis le
lot 2, chaque état y est encodé comme une combinaison de briques, de
déclencheurs de fin, d'un mode de cumul et d'états inclus (voir « États »).

## Versionnement

- `contract_version` (`"1"`) : forme de la requête et de la réponse. Un
  changement incompatible crée une version 2.
- `vocabulary_version` (`"2"` depuis le lot 2) : liste des briques, faits
  situationnels et statuts de règle. La v2 ajoute `effect.death`, le type
  `time` et les paramètres `when`/`relation`. Elle reste compatible avec les
  paquets en v1 (`compatible_versions`). On ajoute une brique seulement quand
  plusieurs règles en ont besoin (CDC §11).
- `catalog.version` et `catalog.sha256` : paquet de système utilisé, présent
  dans chaque réponse.
