# Catalogue mécanique des personnages

Route publique GET /api/v1/editions/{edition}/character-mechanics et outil
MCP get_character_mechanics(edition,lang). Édition explicite obligatoire,
lang en/fr par défaut en ; attribution CC-BY conservée. Aucun scope pour
ces lectures publiques, comme les autres références rules.

Génération hors runtime : `.venv/bin/python scripts/build_mechanics.py`.
Sources : entités SRD5.2.1 validées par leurs JSONSchema, complétées par le
registre déclaratif rpg_rules/ingest/mechanics.py vérifié contre les PDF
[officiels](https://media.dndbeyond.com/compendium-images/srd/5.2/SRD_CC_v5.2.1.pdf).
Hash SHA256 des PDF EN/FR conservés. Artifact character_mechanics.json versionné,
importé dans une table propre à rules lors de reconstruction de sa base.
API/MCP ne lisent pas de Markdown et ne génèrent pas les tables au runtime.

Envelope data : schema_version, edition_id, version, sha256, source_hashes,
capabilities, mechanics, labels et pages localisés. mechanics porte les
données neutres :12 classes et progression1..20, sous-classes, espèces,
historiques, dons, équipement, sorts et conditions. Hash canonique couvre
version, édition, sources, capacités et données neutres ; FR/EN identiques.
Changer des données à version identique est refusé par le générateur :
augmenter version, conserver les snapshots de fiches existantes chez characters.
Maximum artifact2MiB ; le client du catalogue doit accepter au moins cette
borne, distincte des petits endpoints de référence.

Le catalogue déclare les capacités calculables et les limites. Il ne promet
pas une validation complète de création, multiclassage, exécution des effets
de sorts ou de tous les dons/sous-classes. Les effets persistants explicitement
structurés couvrent modificateurs, PB, PV fixes/minimum1/Constitution rétroactive,
CA par armure et défenses alternatives, DD/attaque de sort, initiative,
charge, bonus nain/goliath, capstones barbare/moine et dons connus.
Les autres choix peuvent être affichés comme références mais ne doivent pas
être considérés mécaniquement validés sans effet et capacité supportés.
require_capability refuse une capacité fausse ou absente ; un adaptateur doit
aussi refuser tout effet demandé qui ne figure pas dans le registre supporté.
Une fiche dérivée indique précisément son périmètre ; aucun calcul partiel
ne peut être présenté comme une validation complète de tous ses choix.

Les ressources tabulaires exposent leur maximum, pas une règle de recharge
inventée. characters06 devra définir chaque opération/repos supporté et
refuser ceux dont les conditions n'ont pas été structurées et vérifiées.
Prose intégrale consultable via get_entity ; seules données structurées
sont consommées pour calculer. Licences/attributions de la source restent
conservées et ne sont jamais reconstruites depuis le nom traduit.

## Création SRD au niveau 1 — version 1.1.0

La version 1.1.0 ajoute `mechanics.rules.creation`, compilé hors runtime depuis
les entités SRD et le registre `ingest/creation.py`. Il couvre les 12 classes,
9 espèces et 4 historiques du SRD. Les identifiants sont neutres ; les noms des
entités restent localisés par `labels`. Chaque groupe de choix contient
`options`, `count`, `distinct` et sa provenance PDF. Les pages de provenance du
registre désignent explicitement le PDF EN ; les pages des entités sont
localisées dans `pages` et les empreintes des deux PDF restent conservées.

Les domaines suivants sont disponibles :

- Langues : Commun accordé, deux langues standard distinctes, table de tirage
  d12 ; langues rares accessibles seulement par une source qui les autorise.
  Le roublard reçoit le jargon des voleurs et choisit une langue supplémentaire,
  le druide reçoit le druidique. Une langue accordée ne constitue pas un nouveau
  choix de langue.
- Caractéristiques : tableau standard, achat de points, six jets serveur de
  quatre d6 en gardant les trois meilleurs ; affectation par permutation,
  augmentations +2/+1 ou +1/+1/+1 parmi les caractéristiques de l'historique,
  plafond 20. `server_rolls` doit provenir du serveur, jamais du corps envoyé
  par le joueur. La génération aléatoire et sa persistance appartiennent à
  characters ; rules fournit les paramètres et vérifie les résultats.
- Équipement : alternatives A/B, A/B/C du guerrier, lots et pièces de cuivre,
  instrument du barde, outil du moine et jeu du soldat. Les liens `bindings`
  imposent le même outil que la maîtrise choisie. Les quantités des lots sont
  des objets individuels ; les achats utilisent des unités de vente explicites
  (`quantity_per_unit`), notamment 20 flèches par achat. Les objets à variantes
  utilisent `equipment/<slug>#<variante>` ; les identifiants courts des groupes
  instrument/jeu désignent les variantes de ces outils. Les focus initiaux et
  le grimoire accordé par la classe sont conservés.
- Sorts : listes de classe et nombres de tours de magie/sorts préparés au
  niveau 1, six sorts dans le grimoire du magicien et quatre préparés parmi
  ceux-ci. Les sorts toujours préparés (Marque du chasseur, Communication avec
  les animaux) sont accordés séparément et ne peuvent consommer un choix de
  sort préparé. L'ordre du clerc/druide modifie le nombre de tours de magie.
- Origine et classe : lignées/ascendances, caractéristique d'incantation,
  compétence elfique/humaine, don humain, options de dons d'origine et
  répétabilité. L'Initiation à la magie d'acolyte utilise la liste du clerc,
  celle du sage la liste du magicien ; un second exemplaire exige une autre
  liste. Expertise nécessite une compétence maîtrisée ; maîtrise d'arme et
  invocations respectent leurs options/prérequis de niveau 1. Le pacte du tome
  réserve ses sorts aux rituels du niveau 1 et exclut les sorts déjà préparés.

Les helpers purs de `core/choices.py` vérifient ces domaines et servent aux
tests positifs/négatifs. Ils n'exécutent aucun effet de sort et ne finalisent
aucune fiche. Les sélections dépendantes exigent leur contexte (`subset_of`,
`requires`, `count_by_choice`, exclusions) ; une dépendance absente échoue.
Les doublons, choix supplémentaires, références étrangères, quantités
booléennes/négatives et dépenses supérieures au budget sont refusés.

Les capacités `creation_languages`, `ability_score_generation`,
`starting_equipment_choices`, `spell_selection_level_one`,
`origin_choices_level_one` et `class_choices_level_one` sont déclarées. Leur
périmètre est `creation.scope` : mono-classe, niveau 1, contenu SRD.
`complete_character_creation_validation` reste **false** : il ne faut pas
confondre la disponibilité des données de chaque étape avec une validation
intégrale effectuée par un adaptateur, ni avec des effets de combat pris en
charge. Characters doit valider chaque étape, les dépendances entre étapes et
ses propres entrées avant de finaliser ; le booléen global ne doit pas servir
à masquer la distinction entre données disponibles et validation effectuée.

## Adoption et compatibilité

`GET /api/v1/editions/{edition}/character-mechanics?version=1.1.0&lang=fr`
et `get_character_mechanics(edition, lang="fr", version="1.1.0")` exposent les
mêmes données. Sans version, la dernière version sémantique disponible est
servie. Une version inconnue renvoie 404. La version 1.0.0 reste accessible en
précisant `version=1.0.0` ; son hash mécanique est inchangé :
`9675b3eeb41f657c199a0bd12895b9371a57658d1d44d4cab669a0e455892335`.
Les archives de `character_mechanics_versions/` sont importées dans SQLite
avec une clé édition/version. Changer une version publiée est refusé.

Pour reprendre characters04 : adopter explicitement le nouveau numéro/hash
et une fixture revue, transmettre la version demandée par REST/MCP, puis
remplacer les blocages de données par la consommation des six capacités
ci-dessus. Garder l'ancien adaptateur pour les fiches épinglées à 1.0.0.
Aucune migration silencieuse ni modification de rpg-characters n'est réalisée
par le générateur de rules.

## Progression et multiclassage SRD — version 1.2.0

`mechanics.rules.progression` et `progression_choices` structurent les niveaux
1–20 : aptitudes de classe/sous-classe, prérequis de multiclassage et maîtrises
réduites, choix, dons/augmentations, grimoire, sorts, expertise, invocations,
métamagie et formes animales. Les déclarations portent les pages du PDF EN et
les empreintes des PDF EN/FR restent attachées au catalogue. Les formes animales
sont distillées hors runtime depuis les stat blocks Beast du SRD : CR et vol
admis selon le niveau du druide, sans condition d'observation héritée de 2014.

Les prérequis 13 s'appliquent aux classes existantes et à celle ajoutée, avec
`all`/`any` explicites. Les HP sont maximaux au premier niveau du personnage,
puis fixes avec Constitution rétroactive ; le bonus de maîtrise dépend du
niveau total. Les emplacements multiclasse combinent les classes Spellcasting,
en arrondissant séparément les demi-casters au supérieur ; Pact Magic reste
séparé. Les sorts admis, préparations et caractéristiques d'incantation restent
attribués au niveau de chaque classe. Extra Attack ne se cumule pas ; les attaques
propres à l'arme de pacte sont identifiées séparément.

Les fonctions pures `core/progression_transition.py` consomment un état serveur
issu de la création validée. `progression_initial_state(rules, creation)` produit
le niveau initial ; `validate_level_transition(rules, entities, state, request)`
ajoute exactement un niveau de classe et contrôle ses groupes conditionnels,
prérequis, budgets et remplacements. Une requête contient `class_ref`, `choices`,
puis uniquement les champs accordés à ce niveau (`spells`, `subclass_ref`, `feat`,
`invocations`, etc.). `replacements` décrit les substitutions facultatives,
y compris Magic Initiate par index d'instance ; `class_ref` identifie sa source
lorsque le don provient d'une invocation. L'état complet n'est jamais une entrée
joueur. Les sorts/maîtrises/dons de toutes les classes servent aux exclusions et
aux prérequis. Les dons d'invocations accordent réellement compétences, outils
et sorts ; leur suppression retire ces avantages et ne peut laisser une
expertise sans maîtrise.

`validate_rest_transition` vérifie séparément les changements autorisés après
repos court/long, sans ajouter de niveau, de don, ni de sort au grimoire. Le
magicien peut changer une préparation au repos court à partir du niveau 5.
Les budgets du Tome, des formes animales, de la maîtrise d'arme et des choix
de sous-classe restent propres à leur source et à leur déclencheur.

Les capacités `multiclass_progression_tables`, `progression_choice_domains` et
`progression_transitions` désignent les données et ce périmètre de choix.
Elles ne promettent pas l'exécution des effets arbitraires de combat :
`spell_effect_execution`, `arbitrary_feat_effects`, `arbitrary_subclass_effects`
et `complete_character_creation_validation` restent false.

La version doit être demandée explicitement :
`GET /api/v1/editions/dnd5e-srd-5.2.1/character-mechanics?version=1.2.0&lang=fr`
ou `get_character_mechanics(edition, lang="fr", version="1.2.0")`.
Les archives 1.0.0 et 1.1.0 conservent leurs octets et hashes ; générer une
nouvelle version vérifie d'abord les anciennes archives et refuse toute dérive.
Characters doit adopter explicitement la version/hash et ses propres validations
avant de permettre la progression d'une fiche. Aucune migration silencieuse.

La reconstruction EN→FR prépare le catalogue courant après EN, puis fige les
archives seulement après l'appariement FR. Cela évite de conserver une projection
FR vide dans une archive créée trop tôt, tout en préservant intégralement les
archives déjà publiées. Les tests reconstruisent la séquence depuis les PDF et
comparent tous les JSON versionnés octet par octet.

## État de jeu SRD — version 1.3.0

`mechanics.rules.game_state` ajoute les repos, dépenses de dés de vie,
conséquences de l'épuisement et ressources actives explicitement déclarées.
Les archives 1.0.0/1.1.0/1.2.0 sont conservées sans modification.
Voir le [contrat d'état de jeu et ses limites](game-state.md).
Les opérations sur les compteurs exigent des preuves serveur, un historique
persistant et une protection contre les doubles récupérations côté characters.

### Correctif de provenance 1.3.1

Favored Enemy cite désormais la page EN 58 (description, recharge et table).
La page 57 de l'archive 1.3.0 reste immuable ; aucun comportement ne change.
