# Module Starfinder 2e (lot 4) — licence vérifiée et contenu importé

Source : CDC « Systèmes de règles multiples » v1.0, lot 4 : SR-10 à SR-15. Ce
document fixe d'abord la licence (SR-11, SR-15), vérifiée **avant** tout
développement le 29/12/2026, puis ce que le module importe et ce qu'il laisse
de côté.

## 1. Licence vérifiée (SR-15)

### Texte

Les règles de Starfinder seconde édition sont publiées par Paizo Inc. sous
l'**ORC License** (Open RPG Creative License), déposée à la Library of
Congress sous le numéro **TX 9-307-067**. Copies : `paizo.com/orclicense`,
`azoralaw.com/orclicense`. Texte lu : PDF de Paizo
(`downloads.paizo.com/ORC_License_FINAL.pdf`, sha256
`e03afd5ccdef506660b29291351035bb92fbf8c26bdc027bd06c9de0c30f1dcc`). La
licence ne peut être ni modifiée ni révoquée (IV, V.b).

### Ce qu'elle permet

- **Licensed Material** (I.e) : les expressions nécessaires pour transmettre
  les règles d'un jeu. Ce sont les caractéristiques, compétences, actions,
  réactions, états, niveaux, XP, combat, initiative, déplacement, degrés de
  difficulté, tests, jets de sauvegarde, la façon de déterminer la réussite
  ou l'échec, les dés et les modificateurs. L'usage est mondial, gratuit,
  irrévocable, sur tout support, modifications et traductions comprises
  (II.a), et couvre aussi les droits sur les bases de données (II.c).
- Pour Starfinder Player Core, Paizo n'a désigné aucun **Expressly
  Designated Licensed Material**.

### Conditions

1. **Avis requis (III)**, affiché dans l'application avec les règles :
   - **ORC Notice** : « This product is licensed under the ORC License
     located at the Library of Congress at TX 9-307-067 and available online
     at various locations including paizo.com/orclicense, azoralaw.com/orclicense,
     and others. All warranties are disclaimed as set forth therein. »
   - **Attribution** (III.b.i), avec la formule demandée par Paizo, ainsi que
     les auteurs de la transcription d'où viennent les données (voir §2) :
     - Starfinder Player Core © 2025 Paizo Inc., Authors: Jessica Catalan,
       Thurston Hillman, Jenny Jarzabski, Mike Kimmel, and Dustin Knight.
     - Pathfinder Player Core © 2023, Paizo Inc.; Designers: Logan Bonner,
       Jason Bulmahn, Stephen Radney-MacFarland, and Mark Seifter. Les états
       communs aux deux jeux sont transcrits depuis ce livre et repris tels
       quels par Starfinder Player Core.
   - **Crédit de rpg-rules** (III.b.ii) : « rpg-rules (JDR 4.0) ».
   - **Reserved Material de rpg-rules** (III.c) : aucun dans les données du
     module.
   - **Expressly Designated Licensed Material** (III.d) : aucun.
2. **Pas d'approbation implicite (II.d.i)** : l'application ne dit jamais, ni
   ne laisse entendre, que Paizo approuve ou soutient la plateforme.
3. **Partage à l'identique (II.b)** : les données que rpg-rules adapte depuis
   le Licensed Material (traductions, restructuration en JSON) sont offertes
   sous ORC à quiconque les reçoit. rpg-rules n'y ajoute aucune condition et
   aucune mesure technique de protection. Le code du service n'est pas
   concerné : il ne reprend pas le Licensed Material.
4. **Résiliation (V.a)** : un manquement met fin à la licence, qui est
   rétablie si l'on corrige dans les 60 jours après l'avoir découvert.

### Contenu exclu

- **Reserved Material de Paizo** (I.h et avis de Paizo). Il comprend les
  marques, les noms propres (personnages, divinités, lieux, organisations)
  et les adjectifs ou titres qui en dérivent, les illustrations, les
  dialogues, les intrigues et l'habillage. L'univers de Starfinder (les
  Mondes du Pacte, la station Absalom, la Dérive, les divinités…) en fait
  partie. L'import l'écarte (§2).
- **La marque « Starfinder »**. L'ORC ne donne aucun droit sur les marques
  (I.b). La Fan Content Policy de Paizo (v1.0 du 22/07/2024, qui remplace la
  Community Use Policy) exclut les compendiums de règles et les simulateurs,
  donc elle ne s'applique pas ici. Le nom sert seulement à **désigner** le
  système de règles que le module suit (usage nominatif), sans logo, sans
  habillage et sans revendiquer de compatibilité officielle. L'avis affiché
  le précise : « Starfinder is a trademark of Paizo Inc. rpg-rules is not
  published, endorsed, or specifically approved by Paizo. » La Paizo
  Compatibility License sur `paizo.com/licenses/compatibility` encadre
  l'usage du logo et des mentions de compatibilité. Il faudrait y adhérer
  si la plateforme était un jour proposée au public ou vendue.
- **Les combats de vaisseaux** : exclus par le CDC (§4), même s'ils sont
  sous ORC.
- **Le code, les icônes et les automatisations de la transcription** (§2). Le
  code est sous Apache 2.0, les icônes ont leurs propres licences, et les
  « rule elements » sont l'automatisation propre à Foundry VTT. Rien de cela
  n'est importé.

### Langues (SR-10, exigence « Langues »)

La traduction française officielle est celle de Black Book Éditions. Elle
n'est pas publiée sous licence ouverte, et aucune traduction libre n'existe.
Le texte des règles importées est donc **en anglais seulement**. L'édition et
son module déclarent `languages: ["en"]`, et chaque page web de l'édition
l'indique en français. Une réponse demandée en français rend le texte anglais. Les libellés du module
(degrés de réussite, actions, caractéristiques, compétences) et le texte des
règles de résolution embarquées dans le paquet sont traduits par rpg-rules
(traduction de Licensed Material, permise par II.a), dans les deux langues.

## 2. Données importées (SR-10)

**Source** : la transcription communautaire des règles de Starfinder seconde
édition pour Foundry VTT (système `sf2e`, développé par des bénévoles avec
l'accord de Paizo). Dépôt `github.com/foundryvtt/pf2e`, commit épinglé
`cdd522a98af56a92a2218c8e04c24a0fe18d11a3`. Chaque entrée porte
`publication.license` et `publication.title`. L'import ne garde que :

- les entrées sous licence `ORC` ;
- celles de **Starfinder Player Core**, ou de **Pathfinder Player Core** pour
  les états communs aux deux jeux ;
- les entrées dont ni le nom ni le texte ne citent un terme réservé (liste
  `RESERVED` de `rpg_rules/ingest/foundry.py` ; les peuples de Starfinder et la
  Diaspora, liste `PEOPLES`, sans tenir compte de la casse). Une phrase qui en cite un est retirée, et une entrée
  dont le nom en cite un est écartée.

Ce qui est importé : les **états** (`condition/…`, y compris `glitching`,
`suppressed` et `untethered`, propres à Starfinder) et les **actions** de
Starfinder Player Core (`action/…`). Le balisage de Foundry (`@UUID`,
`@Check`, `@Damage`, HTML) devient du Markdown. Le script :
`scripts/build_sf2e.py` (voir l'en-tête). Le rapport `ingest_report.json`
liste, pour chaque fichier source, son sha256 et ce qui a été retiré.

**Référence de création** (YVE-505, `scripts/sf2e_creation.py`, appelé par
`build_sf2e.py`) : les six classes, les ascendances, leurs héritages, les
historiques, les aptitudes et options de classe du niveau 1, les dons
d'ascendance et de classe du niveau 1 (plus ceux qu'accorde un historique),
les armures et armes courantes de niveau 0. Le Reserved Material est relu
entrée par entrée, en plus de la liste `RESERVED` :

- seules les ascendances au **nom commun** sont importées (Human, Android) :
  les noms des peuples de l'univers sont des noms propres possibles, ils sont
  écartés et listés dans le rapport ;
- `EXCLUDED` écarte une entrée dont le nom vient de l'univers (organisation,
  planète, créature, peuple) ou dont la règle exige une divinité ;
- un historique dont la connaissance (Lore) cite un terme réservé, ou dont
  un don accordé est écarté, est écarté aussi ;
- les noms des peuples de l'univers (toutes les ascendances du paquet hors
  noms communs) et des entrées écartées sont cherchés sans tenir compte de la
  casse, adjectifs compris (« kasathan ») : une entrée qui en porte un dans son
  nom est écartée, une arme ou armure dont le texte en cite un aussi (arme d'un
  peuple), une phrase qui en cite un est retirée, un trait qui en est un est
  retiré.

Chaque écart est écrit dans `ingest_report.json` avec sa raison. Restent hors
import : les sorts, les langues et les crédits de départ. Les créatures
viennent d'*Alien Core* (§2 bis).

### 2 bis. Créatures (YVE-506)

**Source** : *Starfinder Alien Core*, sous licence ORC, dans la même
transcription (`packs/sf2e/alien-core-bestiary`, même commit). Attribution
ajoutée à l'édition : « Starfinder Alien Core © 2025 Paizo Inc. Authors: Kate
Baker, … and Basil Wright » (liste complète dans `edition.json`, formule
relevée sur la page des licences d'Archives of Nethys, `2e.aonsrd.com/Licenses`).

Beaucoup de créatures d'Alien Core portent le nom d'une organisation, d'un
peuple, d'un lieu ou d'un personnage de l'univers (Aeon Guard, Corpse Fleet,
Free Captain, Hellknight, Sihedron Guard, Xenowarden, Driftdead…), donc du
Reserved Material. L'import ne prend donc que **38 créatures relues une à
une** (liste `CREATURES` de `scripts/build_sf2e_bestiary.py`), au nom
descriptif : robots, oozes, morts-vivants, bêtes, drakes, géants… Le texte
d'ambiance des créatures n'est jamais repris ; le texte de leurs capacités
passe par le filtre des termes réservés, et une frappe ou une capacité dont le
nom en cite un est écartée (`bestiary_report.json`). Le test
`test_no_reserved_material_in_published_data` relit toutes les données publiées. Les autres
créatures attendent une relecture.

Chaque créature est une entité `monster/<slug>` (schéma
`entity_types/monster.schema.json`) : niveau, taille, CA, PV, Perception,
`initiative` (`mod`, la Perception), vitesses en pieds (`speed.walk`…),
sauvegardes, modificateurs de caractéristique, compétences, attaques
(`strikes`), immunités, résistances, faiblesses et `localized.actions` (une
entrée par attaque ou capacité). Elle sert de `stat_block.base` à un PNJ du
codex (`rules:monster/<slug>`) : la table y lit l'initiative et la vitesse
pour lancer un combat. Son profil de règles est dans le paquet 1.1.0
(`monsters`).

## 3. Ce que le module fournit (SR-12, SR-14)

Édition `sf2e-player-core`, module `data/sf2e/player-core/module.json`
(1.2.0), paquet de résolution 1.1.0 (1.0.0 au lot 4) avec le noyau `d20_degrees`
(`rpg_rules/engine/kernels/degrees.py`) :

| Facette | Starfinder 2e |
|---|---|
| `resolution` | 1d20 + modificateur, **aucun mode** autre que `normal` (pas d'avantage) ; **quatre degrés de réussite** (`critical_failure`, `failure`, `success`, `critical_success`) ; critique à **±10** de la difficulté ; 20 naturel : un degré de mieux, 1 naturel : un degré de moins ; bonus et malus **typés** (`circumstance`, `item`, `status` : seul le plus fort de chaque type compte, les malus sans type s'additionnent) ; DD simples par rang de maîtrise |
| `action_economy` | **trois actions** (`action`, `count: 3`) et une **réaction** par tour ; le déplacement coûte une action (`movement.costs_action`) ; repos de 8 heures |
| `abilities_skills` | six modificateurs de caractéristique (FOR … CHA), trois jets de sauvegarde (Vigueur, Réflexes, Volonté), dix-huit compétences (dont Informatique et Pilotage) |
| `conditions` | états importés ; ceux qui changent un test sont appliqués par le moteur (off-guard, frightened, sickened, clumsy, enfeebled, drained, stupefied, prone, immobilized, grabbed, restrained, voir `docs/resolution-contract.md`), les autres sont en `text_only` : la table les affiche, le MJ les arbitre |
| `currency` | crédits |
| `reference` | états, actions, référence de création et créatures importés (entités, sections) |
| `character_creation` | création au niveau 1 (module 1.1.0, YVE-505) : étapes, primes et pénalités de caractéristique, rangs de maîtrise, Perception, sauvegardes, CA, PV, vitesse, initiative = Perception ; options (ascendances, héritages, historiques, classes et leurs options, dons, armures, armes) citées par identifiant, avec leur nom anglais (`names`). Une option dont l'effet n'est pas calculé liste les statistiques qu'elle touche (`affects`) : un service ne présente pas ces valeurs comme calculées |
| `grid` | cases de 5 pieds, 0,3 m par pied (1,5 m la case) (module 1.2.0, YVE-506) |
| `zones` | formes `burst` (explosion), `cone`, `emanation`, `line` ; aucune action de zone encore (module 1.2.0, YVE-506) |
| `progression` | non fournie (`null`) : la table ne propose pas de montée de niveau pour cette campagne |

Le contrat de résolution ne change que par ajouts compatibles. `Bonus.type`
est facultatif. L'effet `outcome.d20_test` reçoit `degree` (vocabulaire 11).
Un jet avec avantage, désavantage ou un mode autre que `normal` est refusé
(422) dans un système qui ne déclare pas ces modes.
