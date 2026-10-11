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
