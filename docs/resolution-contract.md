# Contrat de résolution (v1) — moteur de règles, lots 0 à 6

Source : CDC « Moteur de règles exploitable par des routines » v1.0 (validé le
25/11/2026). Ce document fixe le contrat entre les appelants (rpg-table,
rpg-characters, MJ IA via rpg-gm-agents) et rpg-rules. Exigences couvertes :
RM-1 à RM-5, RM-24, le vocabulaire initial de RM-6 à RM-12, les états
(RM-6 à RM-11, lot 2), le temps (RM-21 à RM-23, lot 6) et le statut des
règles (RM-27). Les lots 3 et 5
(dégâts, soins, zones, monstres : RM-13, RM-17 à RM-20) puis le lot 4 (sorts :
RM-12 à RM-16) sont décrits à la fin, ainsi que les zones durables (CDC Zones
d'effet, lot 4, paquet 1.4.0), la lumière (CDC Murs, portes, vision et
éclairage, lot 4, paquet 1.5.0), puis la charge transportée et
l'identification d'objets (CDC Butin, lots 0 et 3, paquet 1.6.0), le
commerce (CDC Butin, lot 4, paquet 1.7.0), la mesure des distances (CDC
Mesure des distances, lot 0, paquet 1.8.0), la hauteur (CDC Hauteur et
altitude, lot 0, paquet 1.9.0), les tables aléatoires (CDC Tables
aléatoires, lot 0, paquet 1.10.0) et les jets en un clic (CDC Jets en un
clic, lot 0, paquet 1.11.0 : avantage choisi, critiques et variantes), puis
les voyages (CDC Carte du monde et voyages, lot 2, paquet 1.12.0 : terrain,
route et monture).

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
dés différent de celui demandé, créature absente du contexte. Pour un dé
fautif, `details` donne son chemin dans la requête (voir « Jets en un clic »).
Une édition ou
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
| `damage`, `zones`, `languages`, `monsters`, `recipes` | Dégâts, zones d'effet, langues, profils et recettes des monstres (1.2.0, lots 3 et 5) |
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
  (`"pc-1"`) ou en objet `{creature, modifier, advantage, disadvantage, bonuses, roll_mode}`.
  Les sources d'avantage et de désavantage de l'action et du lanceur
  s'additionnent. `roll_mode` (lanceur ou action) remplace le mode proposé :
  voir « Jets en un clic ».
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
  `natural` (`critical_hit`, `automatic_miss` ou `null`) et `critical`.
  Depuis le CDC États (lot 3), il rappelle aussi ce qui a fait le jet, en
  plus de `mode` : `advantage_sources`, `disadvantage_sources`, `keep` (dé gardé :
  `single`, `highest`, `lowest`) et `modifier_breakdown`. Une table qui
  envoie ses vrais dés d’un coup peut ainsi signaler l’effet des états
  (« désavantage appliqué : empoisonné »). Ces champs sont ajoutés, aucun
  n’est retiré. Les `params` du vocabulaire (`vocabulary.json`) ne sont pas
  une liste exhaustive des champs d’une brique de résultat ;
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
| `unsupported_action` | Le paquet ne sait pas résoudre ce `kind` (sorts avant le lot 4…) |
| `condition_not_encoded` | Une créature concernée porte un état sans recette **validée**, ou on pose un tel état ; `conditions` liste les états, `statuses` leur statut (`text_only`, `proposed`, `rejected`) et `rules` leur texte |
| `rule_not_validated` | Une durée d’activité n’est que proposée ; `suggested_seconds` donne l’estimation |
| `activity_not_encoded` | Activité inconnue du paquet |
| `duration_not_encoded` | Durée de sort « spéciale », non convertible |
| `insufficient_context` | Le contexte ne permet pas de conclure ; `missing` liste les chemins manquants (ex. `action.ac`) |
| `recipe_not_validated` | La recette demandée n'est pas `validated` (RM-27) ; `status`, `proposal` si une traduction est proposée, et le texte du bloc de stats |
| `rules_absent` | Édition `text-only` (univers sur un système absent de la plateforme) : aucune règle n'est appliquée, le MJ tranche ; `kind` rappelle l'action, `catalog` vaut `null` |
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
| `apply_condition` | `target`, `condition`, `source`, `level`, `end_triggers`, `check` facultatif | `effect.apply_condition` (instances à enregistrer, `replaces`), `effect.condition_immunity`, `effect.breaks_concentration`, `effect.drop_held`, `effect.death`, et la fin des états liés à la concentration rompue |
| `remove_condition` | `target`, `condition`, `source` facultative, `level` (niveaux à retirer) | `effect.remove_condition` et les états inclus qui persistent |
| `condition_event` | `event` : `{type, creature, rest}` | États qui prennent fin, ou `roll_required` pour les sauvegardes répétées |
| `describe_conditions` | `target` facultative | Briques actives par créature, états inclus compris, avec `notes` pour le non-encodé |
| `expire_conditions` | `context.clock_seconds`, `target` facultative | États expirés retirés (lot 6) |

**Pose avec sauvegarde (ET-2).** `apply_condition` accepte `check` :
`{"test": "saving_throw", "ability": "con", "dc": 13}` (`dc` entier ou clé de
`dc_scale`). Le premier appel renvoie `roll_required` avec le jet
`saving_throw:<cible>`, calculé par le noyau avec les états de la cible
(paralysé : échec d’office sur Force et Dextérité, sans dé). Sur un échec,
l’effet `outcome.d20_test` précède la pose ; sur une réussite, rien n’est posé
et la note `saved` le signale. Une cible immunisée ne lance aucun dé.
Les immunités viennent de `condition_immunities` de la créature **et** de son
stat block (`stat_block`, RM-18), avec ou sans sauvegarde. Des dés envoyés
sans `check`, ou un autre test que `saving_throw`, reçoivent une 422.

Chaque réponse d’état contient aussi `conditions` : la liste complète des
instances de chaque créature modifiée. La table la recopie telle quelle. Les
`notes` (`kept_existing`, `not_present`, `included_by_other_condition`,
`blocked_speed_zero`, `already_present`, `partially_encoded`,
`condition_not_encoded`) sont informatives.

**Catalogue des états.** `GET /api/v1/editions/{edition}/resolution/conditions?lang=fr[&version=]`
et l’outil MCP `list_conditions` renvoient, pour chaque état du paquet : `id`,
`name` et `text_md` (texte de l’état dans la langue, avec `page`), `status`,
`executable` (recette validée, appliquée par `resolve`), `effects` et
`end_triggers` (briques avec leur `description`), `stacking` (mode décrit,
`at_max` compris), `includes` et `gm_notes`. `abilities` liste les
caractéristiques de sauvegarde du système (`id`, `name`). Une table ou une routine y lit
la liste des états à proposer et leur détail, sans rien coder en dur (ET-0).
Les règles maison d’un univers ne s’y ajoutent pas (requête sans contexte) :
elles s’appliquent à la résolution, via `context.house_rules`.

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
du lanceur et de la cible (en cases, avec leur emprise et `context.grid`, voir
« Créatures » au lot 3 : deux cases adjacentes sont à 5 pieds). Sinon, il doit
être fourni. Un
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
| `estimate_duration` | `activity` : `{type, variant, pace, distance_feet` ou `distance_miles, count}` (+ `terrain`, `road`, `mounted` pour `travel`, paquet 1.12.0) | `time.estimate` : `seconds` (temps d’activité) et `elapsed_seconds` (temps écoulé) |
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

## Vocabulaire de briques (v4)

Le vocabulaire est commun à tous les systèmes et défini dans
`rpg_rules/engine/vocabulary.json`. Chaque paquet déclare les briques qu'il
sait exécuter. Les autres briques sont **déclarées** pour les lots suivants
mais pas encore produites.

| Type | Briques |
| --- | --- |
| `outcome` | `outcome.d20_test`, `outcome.group_check` (exécutables en 1.0.0) |
| `effect` | `roll_mode`, `d20_modifier`, `auto_fail`, `speed`, `cannot_act`, `cannot_speak`, `sense_lost`, `cannot_target`, `movement_restriction`, `critical_on_hit`, `breaks_concentration`, `drop_held`, `unaware`, `damage_resistance`, `damage_immunity`, `damage_vulnerability`, `condition_immunity`, `apply_condition`, `remove_condition`, `death` |
| `end_trigger` | `rounds`, `duration`, `turn_start`, `turn_end`, `repeat_save`, `concentration`, `rest`, `event` |
| `damage` / `healing` / `zone` | `damage.roll`, `healing.roll`, `zone.shape` (exécutables en 1.2.0) |
| `outcome` (1.2.0) | `outcome.zone`, `outcome.damage`, `outcome.healing` |
| `usage` (1.2.0) | `usage.limit`, `usage.consume`, `usage.recharge` |
| `spell` / `resource` (1.3.0) | `spell.preview`, `spell.confirmation`, `spell.refusal`, `spell.cast`, `resource.spend`, `item.consume` |
| `time` | `time.duration`, `time.estimate` |

Les modes de cumul (RM-9) sont `longest_duration`, `levels` et `strongest`.
La liste des briques d'effet est tirée des 15 états du SRD 5.2.1. Depuis le
lot 2, chaque état y est encodé comme une combinaison de briques, de
déclencheurs de fin, d'un mode de cumul et d'états inclus (voir « États »).

## Versionnement

- `contract_version` (`"1"`) : forme de la requête et de la réponse. Un
  changement incompatible crée une version 2.
- `vocabulary_version` (`"9"` depuis la hauteur) : liste des briques, faits
  situationnels et statuts de règle. La v2 (lot 2) ajoute `effect.death`, le
  type `time` et les paramètres `when`/`relation` ; la v3 ajoute les briques
  de zone, de dégâts, de soins et d'usage ; la v4 (lot 4) les briques de sort
  et de ressource ; la v5 `outcome.zone_trigger` et le paramètre `lingering`
  de `spell.preview` et `spell.cast` ; la v6 `outcome.encumbrance` et
  `outcome.identification` ; la v7 `outcome.trade_offer`, `outcome.haggle`,
  `outcome.trade_payment` et `outcome.merchant_stock` ; la v8
  `outcome.distance` et `outcome.range` ; la v9 `outcome.jump`,
  `outcome.fall` et `effect.falls`. Elle reste compatible avec les paquets en
  v1 à v8
  (`compatible_versions`). On ajoute une brique seulement quand
  plusieurs règles en ont besoin (CDC §11).
- `catalog.version` et `catalog.sha256` : paquet de système utilisé, présent
  dans chaque réponse.
  Avec des traductions validées par le gardien (lot 7), la version devient
  `<paquet>+tr.<révision>` (ex. `1.2.0+tr.3`) et le sha256 couvre le paquet
  effectif. `catalog_version` accepte les deux formes : épingler
  `1.2.0+tr.3` rejoue exactement la même réponse, même après d'autres
  validations ; épingler `1.2.0` ignore toutes les traductions.

## Lots 3 et 5 : dégâts, soins, zones et monstres (paquet 1.2.0)

Le paquet `dnd5e-srd-5.2.1` **1.2.0** reprend 1.1.0 (lots 2 et 6) à l'identique et ajoute les
paramètres de dégâts (`damage`), de zones (`zones`), les langues
(`languages`), un profil par monstre (`monsters`) et les recettes de leurs
actions (`recipes`). Il est reconstruit par `rpg_rules/ingest/resolution_package.py`
(`scripts/build_resolution_package.py`, puis `scripts/seal_resolution.py`) ; un
test vérifie que le paquet publié est exactement celui que ce code produit.
Une requête peut toujours figer `catalog_version: "1.0.0"` ou `"1.1.0"`.

### Créatures

Champs ajoutés aux créatures du contexte, tous facultatifs :

| Champ | Rôle |
| --- | --- |
| `stat_block` | Identifiant d'un monstre du paquet (`monster/adult-red-dragon`) : CA, scores, sauvegardes, taille, défenses viennent de son profil quand la table ne les donne pas |
| `size_cells` | Côté de l'emprise en cases (1 = M, 2 = G, 3 = TG, 4 = Gig) ; par défaut, celui du stat block, sinon 1 |
| `saving_throws` | Bonus de sauvegarde déjà calculés (`{"dex": 6}`), prioritaires sur le calcul du lot 1 |
| `damage_resistances`, `damage_immunities`, `damage_vulnerabilities`, `condition_immunities` | Défenses (RM-18) ; `all` vaut pour tous les types. Elles s'**ajoutent** à celles du stat block |
| `hit_points` | `{current, max, temp}` : si présent, la réponse donne aussi les PV avant et après |
| `speeds` | Vitesses en pieds `{walk, fly, climb, swim, burrow, hover}` (paquet 1.9.0) ; par défaut, celles du stat block |
| `flying` | Vrai si la créature est en vol (paquet 1.9.0) : elle peut tomber, voir « Hauteur et altitude » |

`context.grid` décrit la carte comme la table : `{distance_per_cell, unit: "ft"|"m"}`.
En mètres, le paquet applique la convention du SRD FR (1,5 m = 5 pieds,
`meters_per_foot: 0.3`). Sans grille : cases de 5 pieds. Une `position` est la
case en haut à gauche de l'emprise (`x`, `y` en cases, comme les jetons de la table),
avec `altitude_m` facultatif (mètres, 0 par défaut, voir « Hauteur et altitude »).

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
  moins une de ses cases compte. Un univers peut changer ce seuil par une
  règle maison `parameter/zones-coverage-threshold` (voir « Règles maison ») ;
  `coverage_threshold` dans `outcome.zone` donne le seuil appliqué.
- La portée se mesure de l'emprise du lanceur au point d'origine, en ligne
  droite. `in_range` vaut `null` si la portée, le lanceur ou sa position ne
  sont pas connus.
- Réponse `effects` : une brique `outcome.zone` avec `touched`
  (`creature`, `cells_covered`, `max_coverage`), `unplaced` (créatures sans
  position), `in_range`, et `cells` si `include_cells` est demandé (`null`
  au-delà de 10 000 cases examinées).
- Hors v1 : murs et lignes de vue (la hauteur entre dans les zones depuis le
  paquet 1.9.0, voir « Hauteur et altitude »). Le MJ corrige la liste (ZE-10) en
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
   Les états traduits (lot 2) s'appliquent aux sauvegardes et aux attaques :
   une cible paralysée rate d'office sa sauvegarde de Dextérité (aucun jet
   demandé), une cible à terre donne l'avantage à 5 pieds, etc.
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
  "author": "…", "validator": "…", "history": [{"status": "validated", "by": "…", "date": "2026-11-25", "version": "1.2.0"}]}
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

## Lot 4 : sorts en recettes (paquet 1.3.0)

Le paquet **1.3.0** reprend 1.2.0 à l'identique et ajoute l'action
`cast_spell`, les paramètres de lancement (`spellcasting`) et une recette par
sort du SRD (339). Il est reconstruit par `rpg_rules/ingest/spell_package.py`
(`scripts/build_spell_package.py`, puis `scripts/seal_resolution.py`) ; un test
vérifie que le paquet publié est exactement celui que ce code produit.

### Recettes de sorts (RM-12, RM-15, RM-27)

Une grammaire stricte, sans IA, lit le texte EN de chaque sort : zone, cibles,
sauvegarde ou attaque de sort, dégâts (moitié en cas de réussite), soins, état
posé sur un échec avec sa sauvegarde répétée, montée en niveau (dés ou cibles
par niveau au-dessus du minimum) et amélioration des sorts mineurs. Les dés
reconnus doivent correspondre aux données du sort. Toute phrase non reconnue
qui porte un terme de règle laisse la recette en `proposed` (reste dans
`unparsed`) ; sans mécanique, `text_only`. En 1.3.0 : 14 sorts `validated`
(Boule de feu, Trait de feu, Immobilisation de personne, Soins…), 29
`proposed`, 296 `text_only`. Le DD (`spell_save_dc`), le bonus d'attaque
(`spell_attack`) et le modificateur de soins (`spellcasting_modifier`) ne
sont pas figés dans la recette : ils viennent de la fiche du lanceur.

### Lancer un sort

```json
{"kind": "cast_spell", "spell": "fireball", "user": "wiz",
 "slot_level": 5, "resource": null, "casting_class": null, "ritual": false,
 "preview": false, "confirm_consumption": false,
 "area": {"origin": {"x": 11, "y": 0}}}
```

La fiche du lanceur envoie son contexte dans la créature `user` :
`level`, `classes` (`[{"class": "class/wizard", "level": 9}]`),
`spellcasting_ability`, `spell_save_dc` et `spell_attack_bonus` (facultatifs,
sinon 8 + maîtrise + modificateur), `spell_slots` restants par niveau
(`{"3": 2}`), `pact_slots` (`{"remaining": 2, "level": 3}`, niveau déduit du
niveau d'occultiste s'il manque), `invocations`, `free_casts` (lancements
sans emplacement accordés par un don ou une espèce, `remaining` absent = à
volonté), `prepared_spells`, `inventory`, `free_hands`, `concentrating_on`.
rpg-rules ne décompte rien : il émet les briques que la fiche applique.

Allers-retours (RM-5) :

1. Sans cibles ni zone (ou avec `preview: true`) : `spell.preview` — coût
   retenu et autres options, composantes vérifiées, DD et bonus d'attaque,
   jet, zone ou nombre de cibles, dés au niveau choisi, `upgrade`
   (`{"from": ["8d6"], "to": ["10d6"]}` ou `targets_from`/`targets_to`),
   concentration et durée en secondes.
2. Si une composante est consommée : `spell.confirmation` avec les
   `item.consume` prévus. Le joueur confirme, la table renvoie la même
   action avec `confirm_consumption: true`.
3. Avec cibles ou zone : le sort s'exécute comme une recette de monstre
   (lot 3) — jets requis, puis effets. Les effets commencent par
   `spell.cast`, `effect.breaks_concentration` (concentration précédente),
   `resource.spend` et `item.consume`. Un état posé sur un échec reçoit les
   déclencheurs `end.repeat_save`, `end.concentration` et `end.duration`.

Un sort dont la recette n'est pas validée renvoie au MJ
(`recipe_not_validated`) avec son texte, l'aperçu et les briques de coût
(`referral.cast`) : le MJ tranche l'effet, la fiche dépense quand même la
ressource.

### Coût réel (RM-14)

Ordre de choix : rituel demandé (`ritual: true`, sorts rituels seulement,
+10 minutes), sort mineur (aucun coût), lancement sans emplacement
(manifestations occultes du SRD — `free_casts` du paquet, avec la classe, le
niveau minimal, `self_only` et la précondition — ou `free_casts` de la fiche),
puis emplacement de pacte ou emplacement de sort du plus bas niveau
disponible. `slot_level` et `resource` imposent un choix. Un sort lancé par
une manifestation utilise la caractéristique et le focaliseur de la classe
qui l'accorde. Refus motivés (`spell.refusal`) : `no_spell_slot`,
`no_free_cast`, `slot_below_spell_level`, `not_prepared`, `not_a_ritual`,
`self_only`.

### Composantes (RM-16)

- **V** : refus `verbal_component` si un état actif porte `effect.cannot_speak`.
- **S** : refus `somatic_component` si `free_hands` vaut 0, sauf si la main
  tient le focaliseur ou la composante d'un sort à composante M.
- **M** sans coût : sacoche à composantes ou focaliseur de la classe
  (`spellcasting.focus`), sinon refus `material_component`. Un objet marqué
  `focus` mais non identifié renvoie au MJ (`focus_unidentified`).
- **M** coûteuse ou consommée : objet désigné par la fiche
  (`component_for`) ou reconnu par son nom (mots-clés EN/FR) avec une valeur
  suffisante. Plusieurs candidats ou une valeur inconnue : renvoi au MJ
  (`material_unidentified`). Une composante consommée demande confirmation.
- Inventaire ou `free_hands` absents : la composante figure dans
  `unverified`, sans bloquer.

## Zones durables (CDC Zones d'effet, lot 4, paquet 1.4.0)

Le paquet 1.4.0 relit les sorts avec la grammaire `lingering` : un sort dont
la zone reste sur la carte (Nuage puant, Brume mortelle, Nuage incendiaire, Fléau d’insectes…)
reçoit une partie `lingering` dans sa recette :

```json
{"triggers": ["turn_start"], "effect": "own", "once_per_turn": false,
 "check": {"test": "saving_throw", "ability": "con", "dc": "spell_save_dc", "on_success": "none"},
 "on_failure_conditions": [{"brick": "effect.apply_condition", "condition": "condition/poisoned",
                            "end_triggers": [{"brick": "end.turn_end", "creature": "self"}]}]}
```

- `triggers` parmi `zones.lingering_triggers` du paquet : `enter` (la
  créature entre dans la zone), `turn_start`, `turn_end` (elle y commence ou y
  finit son tour), `moved_into` (la zone se déplace sur elle).
- `effect` : `cast` répète l'effet du lancement (Brume mortelle), `own` porte
  son propre jet et ses états (Nuage puant).
- `once_per_turn` : la table ne signale qu'un déclenchement par créature et
  par tour.
- `moves` (`{"feet": 10, "when": "user_turn_start", "direction": "away_from_user"}`) :
  le lanceur peut déplacer la zone (ZE-15) ; la table revérifie la portée
  avec `area_of_effect`.

`spell.preview` et `spell.cast` portent `lingering` (déclencheurs, une fois
par tour, déplacement) : la table sait qu'elle doit garder la zone, avec la
durée et la concentration de `spell.cast`.

### Action `zone_trigger`

```json
{"kind": "zone_trigger", "spell": "stinking-cloud", "user": "wiz", "slot_level": 3,
 "event": {"type": "turn_start", "creature": "gob-0"}, "targets": ["gob-0"]}
```

La table signale l'événement ; rpg-rules dit s'il déclenche la zone selon la
recette. Le sort n'est pas relancé : ni coût, ni concentration, le DD reste
celui du lanceur (`user` doit être dans le contexte), les dés suivent
`slot_level`. La réponse commence par `outcome.zone_trigger`
(`triggered: false` si la recette ne réagit pas à cet événement, ex. Nuage
puant à l'entrée en SRD 5.2.1), puis les jets et effets comme pour un sort.
Un état posé par la zone reçoit `end.concentration` et `end.duration` du
sort. Recette non validée : renvoi au MJ (`recipe_not_validated`) ; paquet
antérieur à 1.4.0 : `unsupported_action`.

## Lumière et vision dans le noir (CDC Murs, portes, vision et éclairage, lot 4, paquet 1.5.0)

Le paquet 1.5.0 reprend 1.4.0 et ajoute `light`, la règle « Vision and Light »
du SRD 5.2.1 (MV-15, MV-18). La table calcule l'éclairage de la case de
chaque créature et l'envoie avec la créature ; la vision dans le noir vient de
la fiche (rpg-characters) ou du stat block :

```json
{"id": "pc-1", "position": {"x": 3, "y": 4}, "light": "dim", "darkvision_ft": 60}
```

- `light` : `bright`, `dim` ou `darkness` ; absent, rien ne change.
- `darkvision_ft` : portée en pieds. À portée, la créature voit la lumière
  faible comme vive et les ténèbres comme lumière faible.
- La case regardée est celle de la cible (`action.target`), sinon celle du
  lanceur ; la vision dans le noir ne s'applique à la cible que si les deux
  positions sont connues et à portée.
- Effets, sur les tests de caractéristique qui reposent sur la vue : lumière
  faible vue = désavantage en Perception (source `light:dim`) ; ténèbres vues
  = échec automatique (`automatic: "fail"`, source `light:darkness`). Un test
  de Perception repose sur la vue sauf `facts.requires_sight: false` (bruit,
  odeur) ; un autre test seulement avec `requires_sight: true`.
- La règle `rule:light` est citée dans `rules`. Un paquet épinglé antérieur
  à 1.5.0 ignore `light`.

Le catalogue (`GET …/resolution`, `light`) publie les portées de vision dans
le noir : `species_darkvision_ft` (trait « Darkvision » des espèces du SRD, lu
par rpg-characters pour la fiche ; les entités et les catalogues mécaniques
publiés ne changent pas)
et `monster_darkvision_ft` (sens des stat blocks, pour les créatures de la
table). Une lignée qui allonge la portée (elfe drow, 120 pieds) n'est pas
encore lue : la portée de l'espèce s'applique.

## Charge transportée et identification (CDC Butin, lots 0 et 3, paquet 1.6.0)

Le paquet 1.6.0 reprend 1.5.0 et ajoute deux données, sans toucher aux
recettes : `carrying`
(glossaire « Carrying Capacity » : livres par point de Force selon la taille,
double pour tirer, soulever ou pousser, Vitesse 5 pieds au plus au-delà de la
capacité ; le Goliath compte une taille de plus) et `identification` (méthodes
d'identification d'un objet inconnu). rpg-rules ne stocke rien : la fiche
(rpg-characters) envoie le poids porté et reçoit le palier et ses effets.

La créature accepte trois champs optionnels : `size`, `species` (id
`species/<slug>`) et `carrying_capacity_lb` (capacité fixe d'une monture ou
d'un stat block, qui remplace le calcul par la Force).

### Action `encumbrance` (BU-10, BU-11)

```json
{"kind": "encumbrance", "target": "pc-1", "load_lb": 145, "adding_lb": 10}
```

Réponse : `outcome.encumbrance` (`load_lb`, `capacity_lb`,
`drag_lift_push_lb`, `status` parmi `within`, `over_capacity`,
`over_limit`) ; avec `adding_lb`, aussi `after_lb`, `after_status` et
`warning: true` si l'ajout fait monter d'un palier (avertissement avant
dépassement). Au palier final `over_capacity`, `effect.speed` plafonne la
Vitesse à 5 (`max`, nouveau paramètre de la v6) ; à `over_limit`, la fixe à 0 (`set`). Force absente et pas de `carrying_capacity_lb` :
`insufficient_context`.

### Action `identify_item` (BU-13)

```json
{"kind": "identify_item", "method": "arcana_check", "user": "pc-1", "dc": 15, "rarity": "rare"}
```

`method` parmi `spell` (sort *Identification*), `study` (étude pendant un
repos court, faits `short_rest_completed` et `physical_contact` requis),
`arcana_check` et `merchant`. Les deux premières viennent du SRD et
répondent `outcome.identification` (`identified`, `curse_revealed: false`).
Le test d'Arcanes et le marchand sont demandés par le CDC mais absents du
SRD : statut `proposed`. Sans `dc`, `arcana_check` renvoie au MJ
(`rule_not_validated`) avec `suggested_dc` selon `rarity` ; avec le DD du MJ,
le test d'Intelligence (Arcanes) est demandé puis conclu, et la réponse porte
une note `rule_not_validated`. `merchant` renvoie toujours au MJ, qui joue le
marchand. Paquet antérieur à 1.6.0 : `unsupported_action`.

## Commerce (CDC Butin, lot 4, paquet 1.7.0)

Le paquet 1.7.0 reprend 1.6.0 et ajoute `trade`, sans toucher aux recettes :
`coins` (SRD « Coin Values », valeur de chaque pièce en pc), `resale` (SRD
« Selling Equipment » : moitié du prix pour un équipement, prix entier pour un
objet de valeur ou une marchandise), `magic_items` (SRD « Magic Item Rarities
and Values » : valeur par rareté, moitié pour une potion, raretés en vente
selon le lieu), `haggle` et `merchants` (absents du SRD : `proposed`).
rpg-rules ne stocke rien : la table envoie l'objet, le prix ou la bourse et
garde l'étal, le stock et la difficulté du marchand.

### Action `trade_offer` (BU-15, BU-18)

```json
{"kind": "trade_offer", "item": "equipment/longsword", "side": "sell"}
```

`item` (équipement ou objet magique du catalogue), `price_cp` ou `price` (objet
préparé au prix du MJ, en pc ou en pièces : `{"gp": 400}`), `side` parmi `buy` et `sell`, fait `valuable` pour une
marchandise ou un objet de valeur. Réponse : `outcome.trade_offer` (`unit_cp`,
`price_cp`). Objet magique de rareté variable ou artefact : renvoi au MJ
`price_not_set`. Objet inconnu : 422.

### Action `haggle` (BU-17)

```json
{"kind": "haggle", "skill": "persuasion", "side": "buy", "price_cp": 1500, "dc": 15, "rollers": ["pc-1"]}
```

`skill` parmi `persuasion`, `deception`, `intimidation` (test de Charisme).
Sans `dc`, renvoi au MJ `rule_not_validated` avec `suggested_dc`. Avec le DD
du marchand, le test est demandé (`roll_required`) puis conclu :
`outcome.d20_test` et `outcome.haggle` (`success`, `price_cp`,
`new_price_cp` : -10 % à l'achat, +10 % à la vente en cas de réussite), avec
une note `rule_not_validated`. Le DD est dans la requête et la réponse : c'est
à l'appelant (la table) de ne pas le transmettre aux joueurs.

### Action `trade_payment`

```json
{"kind": "trade_payment", "price_cp": 250, "purse": {"gp": 5}}
```

Réponse : `outcome.trade_payment` (`affordable`, `pay` : les plus petites
pièces d'abord, `change` : la monnaie rendue en po, pa et pc). Bourse
insuffisante : `affordable: false`, rien n'est payé. Avec `"side": "sell"` (sans
bourse), le marchand paie le prix : `pay` est vide et `change` donne les pièces
reçues.

### Action `merchant_stock` (BU-15)

```json
{"kind": "merchant_stock", "merchant": "blacksmith", "settlement": "town", "seed": 42}
```

`merchant` parmi `blacksmith`, `general_store`, `stable`, `alchemist`,
`magic_shop` ; `settlement` parmi `village`, `town`, `city`. Réponse :
`outcome.merchant_stock` (`items` : `item`, `unit_cp`, `quantity`), identique
pour la même graine, avec une note `rule_not_validated`. Paquet antérieur à
1.7.0 : `unsupported_action` pour les quatre actions.

## Mesure des distances (CDC Mesure des distances, lot 0, paquet 1.8.0)

Le paquet 1.8.0 reprend 1.7.0 et ajoute `distances`, sans toucher aux
recettes : `diagonal_method` (SRD « Playing on a Grid » : entrer dans une case
adjacente, diagonale comprise, coûte une case : `equal`),
`difficult_terrain_multiplier` (glossaire « Difficult Terrain » : ×2),
`melee_reach_feet` (5), `reach_property_feet` (10, propriété Allonge),
`touch_feet` (5) et `max_path_cells` (2 000). Deux méthodes de diagonales,
absentes du SRD, ne s'appliquent que par règle maison : `alternate` (1 case,
puis 2, en alternance sur tout le trajet) et `euclidean` (longueur en ligne
droite). rpg-rules ne stocke rien : la table envoie le trajet, les cases de
terrain difficile (elle seule connaît la carte, les murs et ce que voit chaque
joueur) et les créatures placées. Positions en cases, coin haut gauche comme
les jetons ; une position non entière compte pour la case qui la contient. La
hauteur entre dans les distances depuis le paquet 1.9.0 (« Hauteur et
altitude » ci-dessous). Paquet antérieur à 1.8.0 : `unsupported_action` pour les deux actions.

### Action `measure_path` (MD-1, MD-2, MD-4, MD-6, MD-16)

```json
{"kind": "measure_path", "path": [{"x": 0, "y": 0}, {"x": 3, "y": 3}, {"x": 3, "y": 6}],
 "user": "pc-1", "difficult_cells": [{"x": 3, "y": 4}], "movement_left_feet": 30}
```

`path` : 2 à 200 points, un segment par point de passage ; chaque segment
entre dans les cases d'une ligne droite (une case adjacente à chaque pas).
`difficult_cells` (facultatif) : cases de terrain difficile ; entrer dans une
case dont l'espace de `user` (facultatif, sa taille vient de la fiche ou du
stat block) touche une de ces cases coûte `difficult_terrain_multiplier` fois
plus ; la case de départ ne coûte rien. En diagonales euclidiennes, le surcoût
d'un segment suit la part de ses cases entrées qui sont difficiles. Réponse : `outcome.distance` avec
`cells`, `feet`, `meters` (longueur), `movement_cells`, `movement_feet`,
`movement_meters` (déplacement dépensé, terrain difficile compris),
`difficult_cells` (cases difficiles entrées), `segments` (mêmes valeurs par
segment, `from` / `to` en cases), `diagonal_method` et `rules`
(`rule:grid_movement`, `rule:diagonal_methods` hors méthode du SRD,
`rule:difficult_terrain` si le trajet en traverse). Avec
`movement_left_feet` : `remaining_feet` (jamais négatif) et
`within_movement` (faux : le déplacement dépasse le restant, MD-6). Les mètres
suivent `zones.meters_per_foot` (1,5 m pour 5 pieds). Moins de deux points,
trajet de plus de `max_path_cells` cases ou `user` inconnu : 422.

### Action `check_range` (MD-7)

```json
{"kind": "check_range", "user": "pc-1", "targets": ["orc-1", "orc-2"], "item": "equipment/longbow"}
```

Une source de portée, et une seule : `item` (arme du catalogue), `spell` (sort
du catalogue) ou `range_feet` avec `long_range_feet` facultatif, jamais plus
court (attaque hors catalogue, action de monstre). `targets` (ou `target`) et `user` doivent être
placés ; une position non entière compte pour la case qui la contient.
Distance (SRD « Ranges ») : d'une case adjacente à l'espace du tireur
jusque dans l'espace de la cible, par le plus court chemin, selon la méthode
des diagonales en vigueur. Arme de corps à corps : allonge (5 pieds, 10 avec
Allonge) ; arme de corps à corps de jet : allonge ou portée normale, puis
portée longue ; arme à distance : portées normale et longue de la propriété
Munitions, ou Lancer (fléchette). Sort : contact = 5 pieds, personnel = le
lanceur seul (une autre cible relève de la zone qui part du lanceur,
`area_of_effect` : renvoi au MJ `range_self`), à vue ou illimité = sans limite
(la table vérifie la vue), portée spéciale : renvoi au MJ `range_special`. Réponse : un `outcome.range` par cible (`distance_cells`,
`distance_feet`, `normal_feet`, `long_feet`, `band` parmi `normal`, `long`,
`out_of_range`, `disadvantage` vrai en portée longue, `rules`). Objet inconnu
ou qui n'est pas une arme, aucune ou plusieurs sources, créature non placée :
422. Le moteur ne refuse rien : la table grise les cibles hors de portée et le
MJ peut accorder une exception (MD-12 à MD-14).

## Hauteur et altitude (CDC Hauteur et altitude, lot 0, paquet 1.9.0)

Le paquet 1.9.0 reprend 1.8.0 et ajoute `heights`, sans toucher aux
recettes : `climb_extra_cost` (glossaire « Climbing » : chaque pied
d'escalade coûte un pied de plus, sauf avec une vitesse d'escalade), `jump`
(« Long Jump », « High Jump »), `fall` (« Falling » : 1d6 contondants par
tranche de 10 pieds, 20d6 au plus, à terre si la chute inflige des dégâts) et
`flying_falls_when` (« Flying »). La forme `cylinder` devient un vrai cylindre
(disque de base et hauteur), et chaque monstre reçoit ses vitesses
(`monsters[*].speed`). Rien n'est conservé (RM-2) : la table envoie
l'altitude de chaque position.

**Altitude.** `altitude_m` (mètres, de −10 000 à 10 000, 0 par défaut) s'ajoute
à toute `position` et à tout point de `path` ; l'ancien champ `z`, jamais lu,
est refusé (422). L'altitude se convertit en cases de la grille
(`distance_per_cell` ; 1,5 m = 1 case) et devient une troisième coordonnée :
une créature occupe autant de cases de haut que de large, à partir de son
altitude. Sans altitude (toutes à 0) ou avec un paquet antérieur à 1.9.0,
toutes les réponses sont celles du paquet 1.8.0 (l'altitude est ignorée).

**Distances (HA-8, HA-11).** `measure_path` et `check_range` comptent la
hauteur comme une direction de plus de la grille, avec la méthode des
diagonales en vigueur : en `equal`, un pas en diagonale, montée comprise,
coûte une case ; `alternate` compte les diagonales en alternance ; `euclidean`
mesure la ligne droite en 3 dimensions. Les attaques au contact, la vision
dans le noir et `area_of_effect` (`in_range`) mesurent aussi la hauteur. En
cases (`measure_path`, `check_range`, contact, vision), une altitude non entière
compte pour la case qui la contient, comme `x` et `y`.

**Déplacement (HA-10).** `measure_path` accepte `movement_mode` (`walk`, par
défaut, ou `fly`). Dès qu'un point a une altitude ou qu'un mode est donné,
`outcome.distance` ajoute `movement_mode`, `climbing` (vrai si un pas à pied
change d'altitude) et, dans `segments`, `altitude_m` de `from` et `to`.
- À pied, un pas qui change d'altitude est de l'escalade : il coûte
  `climb_extra_cost` case de plus (règle `rule:climbing`), sauf si `user` a une
  vitesse d'escalade (`rule:climb_speed`). Le terrain difficile (au sol)
  s'ajoute.
- En vol (`rule:fly_speed`), sans vitesse de vol : `allowed: false` et
  `refusal: "no_fly_speed"`. Le terrain difficile au sol ne compte pas
  au-dessus du sol.
- Sans `movement_left_feet`, avec `movement_mode` : le déplacement restant est
  la vitesse du mode (`speeds.walk` ou `speeds.fly`, sinon celle du stat
  block) ; `within_movement: false` refuse un trajet trop long.

**Zones (HA-9).** L'origine d'une zone a une altitude (`origin.altitude_m`, ou
celle de `origin_creature` pour une émanation) ; `direction` reste horizontale
(`altitude_m` non nul : 422). Une créature est touchée si la zone couvre une de
ses cases à la hauteur de son espace la plus proche de la zone :
- `sphere` : boule de rayon `size_feet` ; une créature en l'air dans le rayon
  est touchée, pas au-delà ;
- `cone` : cône horizontal depuis l'origine, aussi large en hauteur qu'en
  largeur ; un cône soufflé au sol ne touche pas une créature à 15 m ;
- `line` et `cube` : aussi hauts que larges, centrés sur l'altitude de
  l'origine (la direction étant horizontale, l'origine est au milieu d'une face
  verticale) : un cube de 15 pieds lancé du sol couvre jusqu'à 2,25 m de haut,
  pas une créature qui vole à 3 m ;
- `cylinder` : du disque de base (altitude de l'origine) jusqu'à
  `area.height_feet` au-dessus ; sans `height_feet`, hauteur illimitée ;
- `emanation` : autour de l'espace en 3 dimensions de la créature d'origine.

### Action `jump` (HA-10)

```json
{"kind": "jump", "user": "pc-1", "jump": "long", "running_start": true, "jump_feet": 12, "movement_left_feet": 20}
```

`jump` : `long` (la valeur de Force, en pieds) ou `high` (3 + modificateur de
Force, 0 au moins) ; moitié sans `running_start` (10 pieds d'élan). Réponse :
`outcome.jump` avec `max_feet`, `max_meters`, `max_cells`, `movement_feet`
(chaque pied sauté coûte un pied de déplacement), `rules`
(`rule:long_jump` ou `rule:high_jump`) ; avec `jump_feet`, `allowed` (faux
au-delà du maximum) ; avec `movement_left_feet`, `remaining_feet` et
`within_movement`. Force inconnue (ni fiche, ni stat block) : renvoi au MJ
`insufficient_context`. Type de saut absent ou `user` inconnu : 422.

### Action `fall` (HA-10)

```json
{"kind": "fall", "user": "pc-1", "landing_altitude_m": 0}
```

Hauteur de chute : `fall_m`, sinon l'altitude de `user` moins
`landing_altitude_m` (0 par défaut ; plus haut que la créature : 422).
Le moteur demande les dés (`roll_required`, 1d6 par tranche de 3 m, 20d6 au
plus), puis, avec les dés obtenus, renvoie `outcome.fall` (`fall_meters`,
`fall_feet`, `dice`, `damage_type`, `prone`, `rule:falling`),
`outcome.damage` (résistances et immunités comprises) et la pose de l'état à
terre si la chute inflige des dégâts (`effect.apply_condition`, `conditions`,
événements `damage` puis `condition_applied`). Moins de 3 m : `outcome.fall`
seul, sans dé. Ni hauteur ni position : 422.

**Créature en vol qui tombe.** Quand une réponse pose un état (action
`apply_condition`, sort, état inclus par un autre) sur une créature
`flying: true`, en l'air, sans vol stationnaire (`speeds.hover` ou stat
block), et que l'état la rend neutralisée, à terre, ou met sa vitesse à 0, la
réponse ajoute `effect.falls` (`creature`, `altitude_m`, `reason` :
`condition/incapacitated`, `condition/prone` ou `speed_zero`, `rule:flying`).
La table résout ensuite la chute par l'action `fall`.

Paquet antérieur à 1.9.0 : `unsupported_action` pour `jump` et `fall`, pas
d'`effect.falls`.

## Tables aléatoires (CDC Tables aléatoires, lot 0, paquet 1.10.0)

Le paquet 1.10.0 reprend 1.9.0 et ajoute `random_tables`, sans toucher aux
recettes. rpg-rules ne stocke ni table d'univers ni tirage (RM-2) : les tables
d'un univers ou du MJ sont rangées par rpg-codex et envoyées dans la requête,
le tirage est noté au journal de la partie par la table. Le hasard reste
celui du moteur : le dé vient de l'appelant (`roll_required`) ou d'une graine
(`seed`), comme `merchant_stock` ; mêmes entrées, même ligne.

**Tables de base (TA-1), lecture seule.** Ce que le SRD 5.2.1 fournit
réellement :
- « Trinkets » / « Babioles » (création du personnage, 1d100) :
  `random_table/trinkets`, reprise telle quelle en EN et FR, statut `validated` ;
- la rareté de chaque objet magique (« Magic Item Rarity ») : une table par
  rareté (`random_table/magic-items-common` … `-legendary`), chaque objet du
  SRD au même poids, statut `validated` ;
- l'XP de chaque monstre et le budget d'XP par personnage selon le niveau et
  la difficulté (« Combat Encounter Difficulty ») : le filtre par niveau.

Le SRD 5.2.1 n'a **ni table de trésor, ni table de rencontres, ni habitat des
monstres**. Les tables `random_table/encounters-<environnement>` (arctic,
coastal, desert, forest, grassland, hill, mountain, swamp, underdark, urban :
monstres du SRD seulement) et `random_table/treasure` (trésor selon le niveau
du groupe) sont donc des propositions de rpg-rules, statut `proposed` : tout
tirage qui passe par elles porte la note `rule_not_validated`. Le MJ les
remplace par ses propres tables.

Lecture : `GET /api/v1/editions/{edition}/resolution/random-tables`
(`category` facultatif ; outil MCP `list_random_tables`) donne les tables sans
leurs lignes (`rows` = nombre de lignes) ;
`GET …/resolution/random-tables/{slug}` (ou `random_table/<slug>` ; outil
`get_random_table`) donne les lignes et la règle citée. Paquet sans tables :
404. Le catalogue `GET …/resolution` ne garde que les réglages et les `ids`.

**Modèle de table (TA-4).** Une table envoyée par l'appelant (`action.table`
ou `action.tables` pour les tables liées, 50 au plus) :

```json
{"id": "codex:random-table/rumors", "name": {"fr": "Rumeurs", "en": "Rumors"}, "category": "rumor",
 "origin": "gm", "status": "corrected",
 "dice": {"count": 1, "faces": 6},
 "rows": [{"id": "r1", "label": {"fr": "…"}, "range": [1, 2]},
          {"id": "r2", "ref": "rules:monster/goblin-warrior", "range": [3, 5], "levels": {"min": 1, "max": 4}},
          {"id": "r3", "table": "rules:random_table/trinkets", "range": [6, 6]}]}
```

Chaque ligne a un `id`, un texte (`label` FR/EN), une référence (`ref`) ou un
renvoi (`table`), et un `weight` (1 par défaut) **ou** une `range` du dé de
la table, jamais les deux. Avec `dice`, les plages couvrent le dé de 1 à
`faces` sans trou ni chevauchement ; sans `dice`, pas de plage, et le moteur
lance un dé de la somme des poids (1 000 au plus). `levels` limite la ligne à
un niveau du groupe. `themes` (20 au plus) donne les thèmes sensibles de la
ligne, ids du CDC Garde-fous de table (`spiders-insects`, `gore`… : minuscules,
chiffres et tirets, 64 caractères au plus) : voir « Lignes des joueurs ». Un renvoi `rules:random_table/<slug>` vise une table de
base ; tout autre id, une table de `action.tables`. `origin` (`ai`, `gm`) et
`status` (`proposed`, `corrected`), facultatifs, sont ceux du codex : ils sont
recopiés dans chaque étape du résultat (`caller` et `null` sans eux). Nom :
200 caractères au plus par langue. Un id de ligne en double,
une table inconnue, un cycle de renvois ou plus de 5 renvois enchaînés : 422,
avant tout tirage.

### Action `roll_table` (TA-4, TA-8, TA-9, TA-10)

```json
{"kind": "roll_table", "table": "random_table/encounters-forest", "party": {"level": 5, "size": 4},
 "difficulty": "moderate", "seed": 42}
```

`table` : id d'une table de base ou table envoyée. Sans `seed`, le moteur
demande le dé (`roll_required`, `table_roll:<n>`, un d`faces` par table
tirée, renvois compris : `table_roll:0` pour la première, `table_roll:1` pour
la table liée…), puis tire avec les dés obtenus ; `seed` et dés ensemble, dé
hors du dé de la table ou id de dé inattendu : 422.

**Niveau du groupe (TA-9).** `party` (`level` 1 à 20, `size` 4 par défaut)
et `difficulty` (`low`, `moderate` par défaut, `high`). Une ligne hors de
ses `levels` est écartée. Dans une table `encounter`, un monstre (`ref`
`monster/…`) n'est retenu que si un nombre de ces créatures tient dans le
budget d'XP du groupe (budget par personnage × `size`) en dépensant au moins
la moitié du budget, deux créatures par personnage au plus : la ligne
tirée porte `count` et `xp`. Une table qui filtre par niveau, ou une
rencontre de monstres, sans `party` : renvoi au MJ `insufficient_context`
(`missing: ["action.party"]`). Les lignes écartées ne sont pas tirées : le dé
devient la somme des largeurs des lignes restantes : un dé numérique (un « d73 »
est possible), lancé par la table de jeu, jamais un dé physique.

**Lignes des joueurs (TA-9, lot 4).** `lines` (30 au plus) : les thèmes sur
la ligne d'au moins un joueur, regroupés pour la table et sans nom (le MJ IA
les lit dans `get_table_limits` de rpg-hub, avec les thèmes que le créateur a
retirés du scénario). Avant tout tirage, dans chaque table tirée (tables liées
comprises), une ligne dont un des `themes` est dans `lines` est écartée
(`reason: "player_line"`), qu'il y ait ou non un `party` ; le dé ne couvre
que les lignes restantes, et `choose` ne peut pas viser une ligne écartée
(422). Les thèmes de `lines` ne sont jamais recopiés dans le résultat. Seules
les lignes marquées sont écartées : les tables de base n'ont pas de `themes`.

**Rien à tirer.** Table vide : renvoi au MJ `table_empty` (`table`) ; toutes
les lignes écartées par le niveau ou les lignes des joueurs : `table_filtered`
(`table`, `filtered` : `row`, `reason` `party_level` ou `player_line`). Rien
n'est tiré, même au bout d'un renvoi : un renvoi vers une table entièrement
écartée prévient le MJ avec l'id de cette table.

**Choix du MJ et relance (TA-10).** `choose` : id de la ligne choisie par le
MJ dans la première table (sans dé ; ligne inconnue ou écartée : 422) ; ses
renvois sont tirés. `reroll_of` : `request_digest` du tirage relancé, recopié
dans le résultat. La relance est un nouveau tirage : autres dés, ou la même
graine, mêlée au `reroll_of` (autre tirage, toujours reproductible).

Réponse : `outcome.table_roll`, prêt pour le journal de la partie (TA-8) :
`table`, `name`, `category`, `mode` (`roll`, `choice` ou `reroll`),
`reroll_of`, `steps` (une étape par table : `table`, `name`, `category`,
`origin`, `status`, `die` `{faces, value}` ou `null` si choisie, `chosen`,
`eligible`, `filtered`, `row`), `result` (ligne finale : `table`, `row`,
`label`, et `ref`, `count`, `xp` s'il y a lieu), `context` (`party`,
`difficulty`, `budget_xp`, `seed`), `used: false` et `shown: false` : la table
les met à jour quand le MJ utilise ou montre le résultat. Paquet antérieur à
1.10.0 : `unsupported_action`.

## Jets en un clic (CDC Jets en un clic, lot 0, paquet 1.11.0)

Le paquet 1.11.0 reprend 1.10.0 et ajoute `critical` :
`{"damage": "double_dice", "fumble_effect": "none"}` (base SRD 5.2.1), plus
les libellés FR/EN `critical_damage:*`, `fumble:*` et `roll_mode:proposed` /
`roll_mode:chosen`. Recettes et noyau inchangés. Tous les champs ci-dessous
sont ajoutés : sans `roll_mode` ni variante, les briques `effects` sont celles
du paquet 1.10.0.

**Avantage proposé, puis choisi (JU-11).** Le moteur propose le mode d'un jet
d20 (`mode`, avec sa raison dans `advantage_sources` /
`disadvantage_sources` : états, vision, terrain, sources de l'appelant).
L'appelant peut le remplacer par `roll_mode` (`normal`, `advantage`,
`disadvantage`), sur un lanceur (choix du joueur) ou sur l'action (choix du
MJ, pour tous les lanceurs) ; le choix d'un lanceur passe avant celui de
l'action. Avec un choix, `mode` et `dice` suivent le choix, les sources
restent la raison proposée, et le jet (`roll_required` comme
`outcome.d20_test`) porte `proposed_mode` et `chosen_mode`. Sans choix, ni
l'un ni l'autre. Vaut pour les tests, sauvegardes et attaques, y compris
celles d'une recette, d'un sort et les sauvegardes d'état (pose avec
`check`, sauvegarde répétée : choix de l'action seulement). Le choix ne
dépend pas du paquet : il s'applique aussi avec une version antérieure, dont
seuls les libellés `roll_mode:*` manquent.

**Résultats naturels (JU-12).** Chaque jet d20 demandé porte `naturals` : ce
que provoque chaque face, selon le paquet et les règles maison.
Base SRD 5.2.1 : attaque `{"20": {"result": "critical_hit", "damage":
"double_dice"}, "1": {"result": "automatic_miss"}}` ; tests et sauvegardes
`{}`. Une variante d'échec critique ajoute `"fumble"` à la face `1` ; un 1
naturel gardé ajoute alors `fumble` à l'`outcome.d20_test`. Paquet antérieur
à 1.11.0 : pas de `naturals`.

**Variantes de critiques (JU-13).** Deux paramètres de règle maison
(`parameter/<slug>`, voir « Règles maison ») :

| Paramètre | Valeurs | Effet |
| --- | --- | --- |
| `critical-damage` | `double_dice` (base), `max_plus_roll` | Dés de dégâts d'un critique : lancés deux fois, ou dés normaux plus leur maximum |
| `critical-fumble-effect` | `none` (base), `gm_choice`, `drop_weapon` | Effet d'un 1 naturel en plus de l'échec : aucun, le MJ décrit une complication, l'arme tombe |

`drop_weapon` est signalé (`fumble`) : la table ou le MJ l'applique, le
moteur ne pose aucun état.

**Nombre de dés en critique (JU-14).** Les jets de dégâts demandés après un
critique disent toujours combien de dés lancer dans `dice.count` : le double
en base, le nombre normal avec `max_plus_roll`, qui ajoute aussi
`critical_bonus` (maximum de ces dés). Le composant de `outcome.damage`
reprend `critical_bonus`, compté dans `base`.

**Jet libre depuis la fiche (lot 1, JU-1).** Un test de caractéristique ou
une sauvegarde (`ability_check`, `saving_throw`) peut omettre `dc` : le joueur
lance depuis sa fiche sans DD annoncé. Le jet est demandé et calculé comme
d'habitude (bonus, mode proposé ou choisi), avec `target: null` ; le
`outcome.d20_test` donne le total avec `success: null` (et `critical: false`),
le MJ tranche. Une attaque sans CA reste renvoyée au MJ (`missing:
["action.ac"]`) ; un jet de groupe, la sauvegarde d'un sort ou d'un état
exigent toujours leur DD. Ne dépend pas du paquet.

**Dé impossible (JU-8).** Un dé hors bornes, un nombre de dés différent de
celui demandé, ou un total sans dés pour un d20 reçoit l'enveloppe d'erreur
commune (`422`, `validation_error` ; en MCP `isError=true`) avec son chemin
dans la requête :

```json
{"error": {"code": "validation_error", "message": "Invalid parameters",
  "details": [{"field": "rolls[0].dice[0]", "code": "out_of_range"}]}}
```

Codes : `out_of_range` (dé ou `total` hors bornes), `wrong_count`,
`dice_required`. La valeur fautive n'est pas renvoyée.

## Voyages (CDC Carte du monde et voyages, lot 2, MO-8, paquet 1.12.0)

Le paquet 1.12.0 reprend 1.11.0 et enrichit `time.activities.travel` (recettes
et noyau inchangés) : `terrains` (tableau « Travel Terrain » de la boîte à
outils, colonne « Maximum Pace »), `pace_order` (`slow`, `normal`, `fast`),
`road_steps: 1` (« Good Roads ») et `mount` (`gallop_hours_per_day: 1`,
`gallop_factor: 2`, « Travel Pace » de « Playing the Game »), plus la règle
`rule:travel_terrain` et les libellés FR/EN `terrain:*`, `pace:*`,
`travel:road`, `travel:mounted`.

Trois champs facultatifs de `activity` pour `type: travel` :

| Champ | Effet |
| --- | --- |
| `terrain` | Terrain dominant de l'étape (`arctic`, `coastal`, `desert`, `forest`, `grassland`, `hill`, `mountain`, `swamp`, `underdark`, `urban`, `waterborne`). Plafonne l'allure : un rythme plus rapide que l'allure maximale est ramené à celle-ci (`requested_pace` garde le rythme demandé). `waterborne` : allure du navire, renvoi au MJ (`vessel_speed`). Terrain inconnu : 422 |
| `road` | Bonne route (avec `terrain`) : l'allure maximale du terrain monte d'un cran |
| `mounted` | Groupe à cheval ou sur une monture : deux fois la distance pendant 1 heure par journée de voyage (puis repos des montures ; le repos long de la nuit les remet en état). Sous 1 mile, toute la distance au galop |

`time.estimate` ajoute, en 1.12.0 : `pace` (rythme appliqué), `terrain`,
`max_pace`, `road` (si terrain ou route), `mounted`, et de quoi avancer
l'horloge jour par jour (MO-8) : `miles_per_day`, `day_seconds` (journée de
voyage), `last_day_miles` et `last_day_seconds` (dernière journée). Exemple :
72 miles au rythme normal donnent `days: 3`, `seconds` 24 h de marche,
`elapsed_seconds` 2 jours et 8 h. Un paquet antérieur à 1.12.0 refuse
`terrain`, `road` et `mounted` (422) et ne renvoie pas ces champs.

## Traductions validées (lot 7, RM-27 à RM-30)

Voir [translations.md](translations.md). La résolution lit seulement les
traductions **validées** ; elle n'en déclenche jamais (RM-30). Une
proposition en attente ne change ni la réponse ni le digest.

## Règles maison (lot 8, RM-26)

`context.house_rules` porte les règles maison **d'un seul univers**, telles que
rpg-codex les publie (`GET /api/v1/universes/{id}/house-rules/context`) :

```json
{"id": "hr-poison", "universe": "universe/<uuid>", "target": "condition/poisoned",
 "mode": "replace", "recipe": {"stacking": {"mode": "longest_duration"}, "effects": []},
 "status": "validated", "validator": "user/<uuid>", "validated_at": "2026-11-25T20:00:00Z",
 "revision": 3, "title": {"en": "Mild poison", "fr": "Poison léger"}}
```

- `replace` remplace la recette de base, `extend` la complète (listes
  ajoutées, autres champs remplacés), `add` crée une règle absente du paquet
  (ex. un état propre à l'univers).
- Mêmes briques et mêmes contrôles qu'une traduction : une recette invalide,
  deux règles validées sur la même cible, plusieurs univers ou un mode
  incohérent avec la base donnent une 422.
- Seules les règles `validated` s'exécutent. Les autres laissent la base en
  vigueur et ajoutent une note `house_rule_not_validated`.
- La règle s'applique pour la requête seulement (RM-2) :
  `catalog.house_rules` liste les règles appliquées (id, univers, cible,
  mode, révision, sha256) ; `catalog.version` reste celle du paquet.
- Une règle maison peut aussi régler un **paramètre du système** : cible
  `parameter/<slug>`, mode `replace` seulement, recette `{"value": …}`.
  Paramètres réglables : `zones-coverage-threshold` (seuil de couverture des
  zones, nombre avec `0 < value ≤ 1`, base `0.4`),
  `distances-diagonal-method` (choix parmi `equal`, `alternate`,
  `euclidean`, base `equal`, paquet 1.8.0) et
  `distances-difficult-terrain-multiplier` (nombre avec `0 < value ≤ 10`,
  base `2`, paquet 1.8.0), puis `critical-damage` et
  `critical-fumble-effect` (choix, paquet 1.11.0, voir « Jets en un
  clic »). Le catalogue de résolution les publie dans
  `house_rule_parameters`, avec leur valeur de base, et `values` pour un
  choix (`type: "enum"`) au lieu de `min_exclusive` / `max`. Un paquet qui
  n'a pas la donnée visée refuse cette cible (422). Les traductions du gardien ne touchent
  jamais un paramètre.

## Événements de combat (CDC Effets visuels de combat, lot 1, EV-5, EV-6)

Toute réponse `effects` d'une action résolue porte aussi `events[]` : ce qui s'est passé, dans l'ordre des briques, pour
que la table déclenche les effets visuels sans relire les briques. Ce champ est ajouté et rien n'est retiré.

- **Jamais avant les dés (EV-6)** : `roll_required` et `gm_referral` n'ont pas d'`events`. Un aperçu de sort
  (`spell.preview`), un jet de sauvegarde seul ou une conversion de durée donnent `events: []`. La surbrillance d'une
  zone (`area_of_effect`, avant validation) n'en a pas du tout.
- Les événements sont déduits des briques, sans calcul de règle supplémentaire. Le moteur reste déterministe (RM-4)
  et le JSON est identique en REST et en MCP (RM-1).

| `type` | Champs | Brique d'origine |
| --- | --- | --- |
| `spell_cast` | `source`, `targets` (cibles données, ou créatures touchées par la zone) | `spell.cast` |
| `zone_placed` | `source`, `shape`, `size_feet`, `width_feet`, `origin`, `direction` (`{x, y}` en cases), `feet_per_cell`, `targets`, `lingering` (zone durable) | `outcome.zone` d'un sort ou d'une recette posés |
| `attack_resolved` | `source`, `target`, `hit`, `critical`, `natural` (`critical_hit`, `automatic_miss`, `null`) | `outcome.d20_test` d'un jet d'attaque |
| `damage` | `source`, `target`, `damage_types`, `total`, `result` (`full`, `half`), `critical`, `dropped_to_zero` (`null` si les PV ne sont pas connus) | `outcome.damage` |
| `healing` | `source`, `target`, `total` | `outcome.healing` |
| `condition_applied` | `source`, `target`, `condition` | `effect.apply_condition` |
| `condition_removed` | `target`, `condition`, `reason` | `effect.remove_condition` |

Chaque événement porte `element`, la cause de l'action. C'est ce qui permet d'associer automatiquement un effet visuel
(EV-8, association tenue par rpg-codex) :

```json
{"kind": "spell", "ref": "spell/fireball", "label": null, "school": "evocation", "damage_types": ["fire"],
 "shape": "sphere", "delivery": "save", "range": "feet", "healing": false}
```

- `kind` peut valoir :
  - `spell` (sort, y compris une zone durable déclenchée) ;
  - `monster_action` (recette de monstre) ;
  - `condition` (état posé ou retiré à la main) ;
  - `action`, pour une attaque, des dégâts ou des soins décrits par la table (arme, piège, décision du MJ). Dans ce cas,
    `ref` vaut `null` et `label` reprend `action.label` : la table, qui sait quelle arme ou quel objet elle a envoyé,
    complète la référence quand elle relaie l'événement.
- `school` : école de magie du sort (`null` hors sort). `damage_types` : types de dégâts de la recette ou de l'action,
  même sur un coup raté. `shape` : forme de zone.
- `delivery` : `ranged`, `melee`, `attack` (attaque sans portée connue), `save` (sauvegarde) ou `null`.
  `range` : genre de portée de la recette (`feet`, `touch`, `self`, `reach`). `healing` : l'élément soigne.
- Un état posé par un sort porte l'élément du sort, avec son école. Un état posé à la main porte `kind: "condition"`.

Ce qu'un joueur a le droit de voir n'est pas décidé ici : rpg-rules ne connaît ni la vision ni les jets cachés. La
table filtre les événements par écran (EV-11 à EV-13, lots 2 et 3 du CDC).

## Noyau `d20_degrees` (CDC Systèmes de règles multiples, lot 4, Starfinder 2e)

Deuxième noyau, pour un système à quatre degrés de réussite et sans avantage (paquet `sf2e-player-core` 1.0.0, voir
`docs/starfinder-2e.md`). Les tests `ability_check`, `saving_throw` et `attack_roll` gardent le même contrat :

- **Un seul dé** (`dice: {count: 1, faces: 20, keep: "single"}`), aucun mode autre que `normal`. Une requête qui porte
  `advantage`, `disadvantage` ou `roll_mode` autre que `normal` (action ou lanceur) est refusée en 422.
- **Degré de réussite** : `degree` dans l'effet `outcome.d20_test` (vocabulaire 11), parmi les `degrees` du paquet.
  Le total atteint la difficulté : `success`. Il la dépasse de la `critical_margin` (10) : `critical_success`. Il est en
  dessous : `failure`. Il est en dessous de la marge ou plus : `critical_failure`. Ensuite, `natural_results` déplace le
  degré d'un cran : `degree_up` sur un 20 naturel, `degree_down` sur un 1. `success` vaut vrai pour `success` et
  `critical_success`. `critical` vaut vrai pour `critical_success`. `natural` porte `degree_up`, `degree_down` ou `null`.
  Sans difficulté connue (jet libre), `degree` et `success` valent `null`.
- **Bonus typés** : `Bonus.type` est facultatif et vaut `circumstance`, `item` ou `status`. Pour chaque type, seuls le
  meilleur bonus et le pire malus s'appliquent ; les bonus et malus sans type s'additionnent. `modifier_breakdown`
  marque chaque ligne `applied: true|false`. Le noyau `d20` ignore `type`.
- **Modificateur** : celui que déclare la fiche (`rollers[].modifier`). Sans lui, le noyau prend la sauvegarde de la
  fiche (`saving_throws`), ou la caractéristique pour un test sans compétence. Sinon, il renvoie au MJ
  (`insufficient_context`). Attention : avec ce noyau, `creatures[].abilities` porte des **modificateurs**
  (`ability_modifier.kind: "modifier"` du paquet), pas des valeurs de 3 à 20 comme en 5e. Une table qui envoie une
  valeur de 5e à une créature Starfinder fausse le total.
- **Empreinte des requêtes** : `Bonus.type` fait partie de la requête normalisée (`type: null` par défaut). Le
  `request_digest` d'une requête 5e qui porte des bonus change donc avec ce lot, comme lors de l'ajout de `roll_mode`.
  Une requête rejouée garde le même résultat.
- **Sauvegardes** : `action.ability` est une sauvegarde du paquet (`saves` : `fortitude`, `reflex`, `will`), pas une
  caractéristique.
- Paquet 1.0.0 : les états importés sont `text_only` : une créature qui en porte un est renvoyée au MJ
  (`condition_not_encoded`). Les autres actions (dégâts, sorts, zones, temps, commerce…) ne sont pas dans `actions` et
  renvoient `unsupported_action`.

### Paquet `sf2e-player-core` 1.1.0 : créatures et états (YVE-506)

- **Vocabulaire 12** : `effect.d20_modifier` reçoit `type` (bonus typé, `circumstance`, `item` ou `status`), `scope` et
  `abilities`. `scope: "self"` (défaut) : le modificateur s'applique aux tests de la créature, cumulé avec les bonus de
  l'action selon leur type. `scope: "against"` : il s'applique à la **défense** de la créature (sa CA) contre un
  `attack_roll`. Le noyau `d20_degrees` cumule ces modificateurs de défense entre eux, puis rend la cible sous la forme
  `{kind: "ac", value: <CA effective>, base: <CA d'origine>, modifiers: [{source, value, type, applied}], creature}`.
  Le noyau `d20` (5e) ne change pas : aucune recette de la 5e ne porte ces paramètres.
- **États** : `apply_condition`, `remove_condition`, `condition_event`, `describe_conditions` et `expire_conditions`
  sont dans `actions`. Recettes validées : `off-guard` (-2 de circonstance à la CA), `frightened` et `sickened` (malus
  de statut égal à la valeur à tous les tests et à la CA), `clumsy` (Dextérité, Réflexes et CA), `enfeebled` (Force),
  `drained` (Constitution, Vigueur), `stupefied` (Intelligence, Sagesse, Charisme, Volonté), `prone` (off-guard inclus,
  -2 de circonstance aux attaques), `immobilized` (vitesse 0), `grabbed` et `restrained` (off-guard et immobilized
  inclus). Un état à valeur est en cumul `strongest` : `level` porte la valeur (frightened 2), la plus forte l'emporte,
  et `remove_condition` avec `level` la baisse d'autant (une valeur qui tombe à 0 retire l'état). Ce qui n'entre dans
  aucune brique (baisse de frightened en fin de tour, PV perdus par drained…) est dans `gm_notes`. Les autres états
  restent `text_only` et renvoient au MJ.
- **Créatures** : `monsters` porte le profil de règles des créatures de Starfinder Alien Core importées
  (`entities/monster.json`, `docs/starfinder-2e.md` §2 bis) : CA, sauvegardes (`saving_throws` : `fortitude`,
  `reflex`, `will`), modificateurs de caractéristique, compétences, Perception, PV, taille en cases et immunités d'états.
  Une créature du contexte qui porte `stat_block: "monster/<slug>"` est complétée par ce profil, comme en 5e (RM-18).
  Sans `modifier` déclaré, un test de compétence prend la compétence du profil.
- **Zones** : `zones` donne les cases de 5 pieds, 0,3 m par pied, et les formes de Starfinder (`burst`, `cone`,
  `emanation`, `line`). Aucune action de zone n'est encore dans `actions`.
