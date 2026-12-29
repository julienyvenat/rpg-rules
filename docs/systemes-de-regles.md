# Systèmes de règles multiples — règle commune et relecture des CDC (lot 0)

Source : CDC « Systèmes de règles multiples » v1.0 (validé le 20/12/2026),
lot 0 : SR-4 (règle dans le modèle de CDC) et SR-5 (relecture des CDC
existants). Les lots suivants (architecture en modules, module 5e, systèmes
par univers et par campagne, Starfinder 2e) s'appuient sur ce document.

## La règle

> Rien de propre à la 5e n'est figé : tout vient du module de règles de la
> campagne (SR-3, SR-4).

Un **module** de rpg-rules fournit, pour un système de jeu (SR-1) : dés et
résolution (degrés de réussite, critiques), économie d'action,
caractéristiques et compétences, états, formes de zones, distances et grille,
progression (XP, jalons, niveaux), monnaie et prix, création de personnage,
données de référence (classes, sorts, monstres, objets). La 5e (SRD 5.2.1)
est le premier module ; Starfinder 2e est le deuxième visé.

Les services (rpg-table, rpg-characters, rpg-codex, rpg-gm-agents, rpg-hub)
lisent ces éléments dans le module de la campagne. Ils peuvent afficher,
stocker et transmettre ce que le module renvoie, mais ne contiennent ni
valeur ni liste ni formule propre à un système.

SR-4 est en place : le modèle de CDC du vault (`Atlas/Sources/Templates/CDC.md`,
§7 « Exigences non fonctionnelles ») porte la ligne « **Système de règles**
(pour les CDC de JDR 4.0) : rien de propre à la 5e n'est figé ; tout vient du
module de règles de la campagne ».

## Architecture en modules (lot 1, SR-1)

Un **module** par édition : `data/<système>/<édition>/module.json`, à côté de
`edition.json`. Le code qui le lit (`rpg_rules/modules.py`) ne connaît
aucun système ; tout ce qui est propre à un système est dans le manifeste, le
paquet de résolution scellé ou le noyau (`kernel.id` du paquet).

Le manifeste porte `schema_version`, `edition_id`, `version` (semver du
module), `name` (FR/EN) et `facets`. Il déclare **les dix facettes de SR-1,
dans cet ordre** :

| Facette | Contenu |
|---|---|
| `resolution` | Dés et résolution : dé, modes, degrés de réussite, résultats naturels (décrits par le noyau), cibles des tests, échelle de difficulté, jet de groupe, critiques |
| `action_economy` | Économie d'action : ce qu'un personnage fait par tour, déplacement, durée du round |
| `abilities_skills` | Caractéristiques et compétences |
| `conditions` | États exécutables |
| `zones` | Formes de zones (libellés lus dans le paquet) |
| `grid` | Distances et grille : taille de case, conversion en mètres, diagonales, terrain, hauteur |
| `progression` | XP, niveaux, montée de niveau |
| `currency` | Monnaie (pièces, valeurs, libellés, abréviations) et prix |
| `character_creation` | Création de personnage |
| `reference` | Données de référence : classes, sorts, monstres, objets, tables |

Chaque facette vaut `null` (le module ne la fournit pas) ou un objet avec :

- `package` : chemins pointés dans le paquet de résolution (`zones.default_cell_feet`) ;
- `data` : données propres au module, libellés `{en, fr}` ;
- `routes` : routes du service qui la détaillent, parmi celles de `ROUTES`
  (chemin, méthode, outil MCP équivalent).

Une édition texte seul a un module dont toutes les facettes valent `null` ;
toute autre édition en fournit au moins une. Le service refuse de démarrer
sur un manifeste invalide : facette manquante ou en trop, facette vide (écrire
`null`), chemin absent du dernier paquet, route inconnue, noyau inconnu.

Les données de résolution exécutées par le moteur restent dans le paquet
scellé (rejouable, RM-4) ; `data` sert à ce que le moteur n'exécute pas
(libellés, économie d'action affichée). Si le moteur doit un jour s'en servir,
elles passent dans une nouvelle version du paquet.

Lecture :

- `GET /api/v1/editions/{edition}/module?lang=` : identité (identifiant, nom,
  version, sha256 du manifeste, système, langues, noyau, texte seul), licence
  et attribution dans l'enveloppe, facettes fournies et leurs routes ;
- `GET /api/v1/editions/{edition}/module/{facet}?lang=` : données de la facette
  dans la langue, version du paquet lu (`catalog`), libellés du paquet cités,
  routes ; 404 si le module ne la fournit pas ;
- outil MCP `get_rules_module(edition?, facet?, lang?)`, mêmes réponses.

Les réponses sont gardées en cache par édition, facette, langue et version
effective du paquet (traductions validées comprises) : aucun surcoût après la
première lecture.

Ajouter un système : publier son édition (données, licence vérifiée, SR-11),
son paquet de résolution avec un noyau existant ou un nouveau noyau dans
`rpg_rules/engine/kernels/` (sa méthode `describe` remplit la facette
`resolution`), puis son `module.json`. Aucun autre service ne change.

Le module 5e (`data/dnd5e/srd-5.2.1/module.json`) fournit les dix facettes à
partir du paquet existant.

## Ce que les services lisent dans le module (lot 2, SR-2 et SR-3)

La version 1.1.0 du module 5e ajoute ce que les services recopiaient :

| Facette | Champ | Remplace dans les services |
|---|---|---|
| `resolution` | `kernel.dice`, `kernel.modes`, `kernel.degrees`, `kernel.natural_results` et leurs libellés (`labels.advantage`, `labels.success`, `labels.critical_hit`…) | « d20 », avantage / désavantage, « touché / raté », critique sur 20 |
| `action_economy` | `per_turn` (`id`, `count`, `timing` : `own_turn` ou `any_time`, `label`), `movement`, `rests` (`id` reçu par le moteur, `unit` de durée dans `time.units`, `label`) | trois losanges Action / Bonus / Réaction, repos court / long |
| `abilities_skills` | `abilities`, `labels`, `abbreviations` (FOR / STR…), `skills` (`id`, `ability`, `label`) | noms et abréviations des caractéristiques, liste des compétences |
| `currency` | `trade.coins` (valeur en plus petite pièce), `trade.change`, `coin_labels` | pc / pa / pe / po / pp |

Les identifiants rendus par le module (`action`, `bonus`, `reaction`,
`short`, `str`, `stealth`, `gp`…) sont ceux que les services stockent :
un service garde l'identifiant et affiche le libellé du module. La table de
compétences de `check-rules` (épinglée par rpg-characters) et la facette
`abilities_skills` donnent les mêmes compétences ; un test le vérifie.

### Ce qui lit déjà le module, ce qui reste (liste de contrôle du lot 4)

- **rpg-table** (lot 2) : pastilles d'action (`per_turn`), repos (`rests`),
  pièces et prix (`coins`, `change`), libellés des compétences de
  marchandage ; route `GET /api/v1/sessions/{id}/rules/module` pour l'interface ;
  conversion mètres / pieds (`grid`) et formes de zones (YVE-506).
  Reste : d20, avantage et critique du plateau de dés libre et des jets cachés,
  initiative `1d20`, liste des compétences de marchandage et de crochetage
  (`market.py`, `doors.py`), diagonales de repli,
  vision dans le noir et niveaux de lumière,
  noms des caractéristiques et compétences des jets de la fiche (à recevoir
  de rpg-characters).
- **rpg-characters** (lot 2, tâche déléguée) : noms, abréviations des
  caractéristiques et compétences, pièces et libellés de résolution de la
  fiche lus dans le module ; libellé de chaque jet proposé à la table.
  Reste : modèle de fiche à six caractéristiques, formule du modificateur,
  bonus de maîtrise, neuf niveaux d'emplacements, dés de vie, branches de
  classes, étapes de création.
- **rpg-gm-agents** : consignes 5e de `agents/arbiter.py`,
  `agents/architect.py`, `agents/random_tables.py`, `table_loot.py`.

## Starfinder 2e, deuxième module (lot 4, SR-10 à SR-15)

Licence ORC vérifiée avant le développement, données importées, noyau `d20_degrees` et facettes fournies :
`docs/starfinder-2e.md`. Le contrat ne change que par ajouts (`Bonus.type`, `degree` dans `outcome.d20_test`,
`saves` dans le paquet) : voir `docs/resolution-contract.md`, « Noyau `d20_degrees` ». Ce qu'un service doit lire
dans le module pour jouer en Starfinder :

| Facette | Champ | Ce que le service en fait |
|---|---|---|
| `resolution` | `kernel.modes` | Ne propose l'avantage que si le module déclare `advantage` |
| | `kernel.degrees`, `kernel.critical_margin`, `labels` | Affiche le degré rendu par le moteur (`degree`), jamais « touché / raté » figé |
| | `kernel.natural_results` | Annonce un 20 ou un 1 avec le libellé du module (`degree_up`, `critical_hit`…) |
| | `kernel.dice` | Borne de saisie du vrai dé |
| `action_economy` | `per_turn` (`action` × 3, `reaction`), `movement.costs_action` | Pastilles d'action (SR-13) ; le déplacement coûte une action |
| `abilities_skills` | `saves` | Jets de sauvegarde distincts des caractéristiques |
| `currency` | `trade.coins`, `coin_labels` | Crédits |
| `conditions` | `encoded_conditions`, recettes | Pose et retrait d'un état par le moteur (`apply_condition`), avec sa valeur (`level` : frightened 2) |
| `grid` | `zones.meters_per_foot`, `zones.default_cell_feet` | Conversion des mètres de la carte en pieds (paquet 1.1.0, YVE-506) |
| `zones` | `zones.shapes`, `labels.shape/…` | Formes de gabarit proposées (`burst`, `cone`, `emanation`, `line`) |

La facette `progression` vaut `null`. Un service ne propose alors pas de montée de niveau pour une campagne
Starfinder, au lieu de retomber sur la 5e. La facette `character_creation` de Starfinder (module 1.1.0, YVE-505) porte
les règles de création du niveau 1 en données ; rpg-characters construit la fiche à partir d'elle (voir
`docs/starfinder-2e.md`). Les PNJ Starfinder reposent sur les créatures du module (`monster/<slug>`,
`docs/starfinder-2e.md` §2 bis) : leur `initiative.mod` et leur `speed.walk` lancent le combat.

## Détecter une règle propre à la 5e en revue

Chaque revue de PR d'un service autre que rpg-rules vérifie les lignes
ajoutées. Est **propre à un système** et doit venir du module :

| Domaine | Exemples 5e à ne pas figer hors du module |
|---|---|
| Résolution | `d20` comme dé de test, avantage / désavantage, critique sur 20 et échec sur 1, DD fixes (5, 10, 15…), jet de groupe « la moitié réussit » |
| Économie d'action | action / action bonus / réaction, trois losanges, un mouvement par tour |
| Caractéristiques | les six caractéristiques (FOR, DEX, CON, INT, SAG, CHA / STR … CHA), formule `(valeur - 10) // 2`, bonus de maîtrise, liste des compétences |
| États | liste des 15 états du SRD, épuisement à niveaux, leurs effets |
| Zones | cône, cube, cylindre, ligne, sphère, émanation comme seules formes |
| Distances | case de 1,5 m / 5 ft, règle des diagonales, dégâts de chute |
| Vision | vision dans le noir, lumière vive / faible, portées en mètres |
| Progression | seuils d'XP, niveaux 1 à 20, jalons, amélioration de caractéristique |
| Monnaie | pc / pa / pe / po / pp, prix et encombrement du SRD |
| Référence | classes, sorts, monstres, objets ou tables du SRD recopiés dans le service |

Ce qui reste permis hors du module : afficher une valeur reçue du module,
passer l'identifiant du système (`edition_id`, ex. `dnd5e-srd-5.2.1`) et les
identifiants qu'il renvoie, des données de test qui imitent une réponse du
module, et l'aspect visuel (formes graphiques et couleurs de la charte, SR-13).

Commande d'appui pour le relecteur, à lancer à la racine du dépôt, sur le diff de la PR. Elle affiche chaque
ligne ajoutée suspecte avec son fichier ; les correspondances sont des pistes
à lire, pas des refus automatiques :

```bash
A=$(mktemp)
git diff -U0 origin/main...HEAD -- . ':!tests' ':!**/tests/**' ':!test_*' ':!**/test_*' ':!**/*.test.*' ':!**/*.spec.*' ':!**/__tests__/**' \
  | awk '/^\+\+\+ /{f=substr($0,7);next} /^\+/{print f": "substr($0,2)}' > "$A"
{ LC_ALL=C.UTF-8 grep -E '\b(FOR|DEX|CON|INT|SAG|CHA|STR|WIS)\b' "$A"
  LC_ALL=C.UTF-8 grep -i -E '[=<>!]=? ?(1|20)\b|\(1, ?20\)|d20|\b(max|min)\(.*(roll|d20|dice|die|dé|jet)|- ?10\) ?(//|/) ?2|avantage|advantage|critique|critical|nat(ural)? ?(20|1)\b|action bonus|bonus action|réaction|reaction|maîtrise|proficiency|\b1[.,]5\b|\b5 ?(ft|feet|pieds)\b|diagonal|vision dans le noir|darkvision|pénombre|\b(pc|pa|pe|po|pp|cp|sp|ep|gp)\b|pièces? d.or|gold|srd|\b(dd|dc)\b|niveau 20|level 20|\bxp\b|ability score|caractéristique|strength|dexterity|constitution|intelligence|wisdom|charisma|à terre|prone|aveugl|blinded|empoisonn|poisoned|étourdi|stunned|agripp|grappled|entrav|restrained|paralys|pétrifi|petrified|inconscient|unconscious|charmé|charmed|effrayé|frightened|assourdi|deafened|neutralisé|incapacitated|épuisement|exhaustion|c[ôo]ne|\bcube\b|sph[èe]re|cylind|émanation|emanation|repos (long|court)|(long|short)_?rest|concentration|emplacement|spell_?slot|moitié|half' "$A"; } | sort -u
rm -f "$A"
```

La commande ne voit pas tout : un `max(a, b)` sans mot qui évoque un dé, une
liste de compétences, des seuils d'XP, la formule du bonus de maîtrise ou des
poids d'objets passent à travers. La grille ci-dessus, lue par le relecteur,
reste la référence.

Une correspondance justifiée (valeur lue dans le module, affichage d'un
libellé reçu) est expliquée dans la PR. Sinon, la revue demande que la
valeur vienne du module : tant que le module n'expose pas l'élément (lots 1 et
2), le relecteur exige au minimum qu'il soit lu dans rpg-rules (catalogue ou
moteur de résolution), jamais une nouvelle copie dans le service.

## Relecture des CDC (SR-5)

Relecture faite le 29/12/2026 sur les 43 CDC de `My Work/Projects/JDR 4.0`
(hors celui-ci) et la note projet. Chaque ligne cite l'exigence ou la section du CDC et
dit ce qui doit venir du module. Une correction s'applique **avant le
développement** du CDC concerné (SR-5) ; pour un CDC déjà livré, le code
correspondant est repris au lot 2 (module 5e, services qui lisent le
module) et la ligne sert de liste de contrôle.

### CDC qui figent la 5e

| CDC (statut, version) | Passages | Ce qui doit venir du module |
|---|---|---|
| Direction artistique (validé, v1.0) | §5 étape 5, DA-5, CB-DA-5, §12 lot 3 : losanges Action / Bonus / Réaction, cyan = action bonus, magenta = réaction, barre de déplacement | Nombre, nom et sens des pastilles d'action et de la réaction ; déplacement compté à part ou comme une action (SR-13 : formes et couleurs inchangées) |
| | CB-DA-1 : cases de 1,5 m | Taille et unité de case |
| | CB-DA-4 : identification par un jet (nature, arcanes…) | Compétences d'identification |
| Refonte table de jeu virtuelle (validé, v1.3) | R-2 : création « espèce, classe, origine, caractéristiques, équipement » | Étapes de création de personnage |
| | FP-1 : en-tête (espèce, classe, niveau, XP, PV, CA, initiative, vitesse) | Champs de l'en-tête de fiche |
| | FP-3 : 6 caractéristiques, bonus de maîtrise, compétences maîtrisées | Caractéristiques, système de maîtrise (rangs en Starfinder 2e), compétences |
| | FP-5 : sorts préparés par niveau | Organisation des sorts (niveau ou rang, préparés ou spontanés) et ressources |
| Jets en un clic (livré, v1.0) | Intro, §4, JU-11, §12 lot 0, §15 : avantage et désavantage proposés | Modificateurs de situation (deux d20 ou bonus et malus chiffrés) |
| | §5 vrai dé, JU-5 : deux d20 saisis en avantage ; JU-8 : « 23 sur un d20 » refusé | Nombre de dés à saisir et bornes du dé |
| | §5 « Avec un vrai dé » étape 4, JU-12, §13 : 20 naturel double les dés, 1 rate toujours | Déclencheur du critique (20 naturel ou ±10 de la difficulté) et son effet |
| | JU-9, §9, §11 : « touché » ou « raté » | Degrés de réussite (deux en 5e, quatre en Starfinder 2e) |
| | §5 attaque : avantage car la cible est à terre | Effet de l'état « à terre » |
| États sur les jetons (livré, v1.0) | §4, ET-0, ET-4, ET-5, §5 vrai dé : avantage / désavantage, « relance ton dé » | Nature du modificateur d'un état (second dé ou valeur chiffrée) |
| | ET-7, §14 DoD 3 : concentration rompue | Mécanisme de maintien (concentration ou maintien d'un sort) |
| | ET-8, §5, §13, §14 DoD 4 : repos long ou court | Types de repos |
| | §9 : état = identifiant, cible, source | Ajouter une valeur d'état (ex. « effrayé 2 » en Starfinder 2e) |
| Zones d'effet (livré, v1.0) | §4, §15 : exemple cône, sphère, cube, ligne, cylindre, émanation | Liste des formes (déjà lue dans le système ; exemple seul) |
| | ZE-14, §5 étape 3, §13, §14 DoD 4 : concentration rompue | Mécanisme de maintien |
| Mesure des distances (livré, v1.1) | MD-7 : portée longue avec désavantage | Paliers de portée et leur pénalité |
| | MD-16, §13 : terrain difficile compte double | Coût de chaque type de terrain |
| Murs, portes, vision et éclairage (livré, v1.2) | MV-15 : vision dans le noir (pénombre vue comme lumière vive…) | Sens et leur effet |
| | MV-18 : désavantage en Perception dans la pénombre | Effet de chaque niveau de lumière |
| | MV-23, §8, §15 : Perception passive contre porte secrète | Mécanisme de détection passive ou de recherche |
| Jets cachés (livré, v1.0) | §10 : échelle de DD, règle du jet de groupe | Échelle de difficulté (selon le niveau en Starfinder 2e) |
| | §4 exclus : perception passive | Existence d'une valeur passive |
| Effets visuels de combat (validé, v1.1) | EV-8 : selon l'école de magie | Classification des sorts (école ou traits) |
| | EV-3 : coup critique, échec ; états (poison, à terre, étourdi) | Degrés de réussite et liste des états |
| XP et montée de niveau (validé, v1.0) | §1, §5 « Montée de niveau » étape 2, XP-9, §9 : PV lancés ou moyenne, amélioration de caractéristique ou don, sous-classe | Étapes et options de chaque niveau ; réglage « PV lancés / moyenne » seulement si le module le déclare |
| | §4 exclus : progression hors SRD 5.2.1 | Progression du module de la campagne |
| | XP-2 : barème du SRD | Barème d'XP |
| | XP-5 : XP partagée entre les personnages | Mode de répartition (divisée en 5e, totale en Starfinder 2e) |
| | §12 lot 4 : recette au niveau 4 (amélioration de caractéristique) | Niveau de recette lu dans le module |
| Butin, inventaire de groupe et commerce (validé, v1.0) | §5 étape 1 : « 45 po » | Unités et abréviations de monnaie |
| | BU-10, §9 : poids de chaque objet | Unité de charge (poids ou Encombrement) |
| | BU-13, §5, BU-17 : Arcanes, Persuasion, Tromperie, Intimidation | Compétences d'identification et de marchandage |
| | BU-18 : rachat à la moitié du prix (SRD) | Taux de rachat |
| Tables aléatoires (validé, v1.1) | TA-1 : niveau de danger | Mesure de difficulté d'une rencontre |
| | TA-4, TA-12 : exemples (objets magiques mineurs, magie sauvage) | Catégories d'objets ; exemples seulement |
| | §7 : tables depuis le SRD | Licence du module (CC-BY pour la 5e, ORC pour Starfinder 2e) |
| Moteur de règles exploitable par des routines (livré, v1.0) | Le noyau d20, les états du SRD et la recette « Boule de feu » sont le module 5e lui-même : rien à corriger | — |
| | RM-3, RM-6 : avantage / désavantage dans le contrat et les briques communes | Bonus et malus chiffrés et typés comme briques communes ; avantage déclaré par le module 5e (contrat au lot 1, module 5e au lot 2) |
| | RM-8, RM-21 : repos court ou long, round de 6 s, repos de 1 h et 8 h | Types et durées de repos, durée du round |
| | RM-12 : effets selon réussite ou échec (moitié des dégâts) | Effets indexés sur les degrés de réussite du module |
| | RM-14, RM-15, RM-16 : emplacements, « par niveau au-dessus du minimum », composantes V/S/M | Ressources de sort, unité de montée en puissance, composantes |
| | RM-18, RM-19, §9 : résistances / vulnérabilités, recharge 5-6 | Modificateurs de dégâts (faiblesses chiffrées), formes d'usage limité |
| | RM-25, §15 : « un système par univers » | Contredit SR-6 et SR-7 (plusieurs systèmes par univers, choix par campagne) : SR-6/SR-7 font foi |

### Corrections hors 5e

- **Créer un univers par chat** (validé, v1.1) : rien ne fige la 5e (UC-22 à
  UC-24 renvoient au module), mais l'exemple « Starfinder, pas encore dans
  la plateforme » (§5, critère 7) devient faux avec SR-14 : prendre un autre
  système absent comme exemple.
- **Exports PDF** (livré, v1.0) : PDF-1 parle déjà de « la fiche officielle
  du système » ; le §9 ne prévoit des modèles de mise en page que par style
  d'univers. Il faut un modèle par module.
- **IA Boosted platforme…** (note projet) : trois mentions du SRD 5e
  décrivent l'ancien AIGM archivé ; aucune correction de code.

### CDC de la liste de départ sans passage à corriger

- **Hauteur et altitude** : tout passe déjà par le moteur ; seuls les
  exemples du §5 (magicien, rôdeur, boule de feu) sont de couleur D&D.
- **Garde-fous de table**, **Claude comme MJ IA** : les CDC n'écrivent pas de
  consigne propre à la 5e. Les consignes 5e sont dans le code de
  rpg-gm-agents (`agents/arbiter.py`, `agents/architect.py`,
  `agents/random_tables.py`, `table_loot.py`) : à reprendre au lot 2.

### CDC sans passage à corriger

Accès rapide aux tables, Chat vocal, Dessin et pointeur partagé, Messages
d'erreur guidés, Pupitre d'ambiance, Écran salle, Carnet du joueur, Carte du
monde et voyages, Direction artistique par univers, Décors et cartes de
combat en 3D (DC-10 applique déjà la règle), Identité visuelle et sonore des
PNJ, Partage d'univers, Mémoire de campagne, Préparation du scénario, Faux
fournisseur IA réactif, Parcours jusqu'à la première séance, Rôle
observateur, Musique générée en local, Saisie vocale avec Whisper, Claude API
pour les tests et la préprod, Fournisseurs d'IA en production, Page santé de
la plateforme, Agents de déploiement, Documentation de mise en préprod,
Intégration continue.
