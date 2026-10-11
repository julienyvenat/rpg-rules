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
