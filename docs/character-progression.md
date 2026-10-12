# Registre de progression SRD en préparation

Ticket14 reste `doing`. Les modules `ingest/progression*.py` ne sont pas encore
branchés au générateur de catalogue : les artifacts publiés1.0.0/1.1.0 restent
inchangés. Aucune capacité générale de validation des choix ou de multiclassage
n'est annoncée avant revue du contrat complet et publication1.2.0.

Le registre de tables vérifié contre les PDF locaux couvre prérequis13 avec
opérateurs `all`/`any`, maîtrises réduites des12classes, PV de base fixes,
Constitution rétroactive, PB du niveau total, dés de vie groupés, emplacements
multiclasse20lignes, demi-niveaux paladin/rôdeur arrondis au supérieur et PactMagic
séparé. Les emplacements combinés exigent au moins deux classes Spellcasting.
Les tables des12classes et références des12sous-classes sont conservées1–20.
ExtraAttack emploie un maximum ; les formules de CA doivent être choisies.
`progression_summary` calcule uniquement ces tables, à partir de caractéristiques
effectives fournies ; ses PV excluent les effets de sous-classe. Son résultat
indique `progression_choices_validated: false`.

Les registres de domaines couvrent dons/ASI/boons et prérequis/plafonds,
préparations/tours de magie/listes par niveau de classe, grimoire, remplacements,
expertise, styles, maîtrise d'arme, métamagie,28invocations et MysticArcanum,
ainsi que choix et sorts toujours préparés de sous-classes. Les provenances
citent les pages imprimées EN, les empreintes des PDF restant dans le catalogue.
La taille estimée du catalogue avec ces registres est inférieure à2Mio.

Les helpers purs contrôlent une sélection, un don attribué, les instances
finales d'invocations ou une transition de sorts d'une classe. Leurs contextes
(état antérieur, attribution du don, capacités acquises, maîtrises et sorts
accordés) doivent provenir de l'appelant validé. Ils ne prouvent pas le budget
global d'une fiche et n'approuvent aucune montée de niveau complète. Les
changements de sorts respectent leur déclencheur : niveau de classe ou repos.
Les emplacements globaux ne donnent pas accès à des sorts de niveau supérieur
aux emplacements propres à la classe.

L'extraction `spell.damage_dice` contient les dés de Guidance/Resistance et
omet TrueStrike ; elle ne prouve donc pas qu'un sort inflige des dégâts. Les
options des invocations qui ciblent des tours de magie utilisent des listes
explicites vérifiées, puis exigent leur connaissance comme sorts de Warlock.
Le validateur conserve les dépendances entre invocations et leurs restrictions
de répétition par tour de magie ou don d'origine distinct.

Restent à terminer : EvocationSavant, validation de transition globale avec
budgets et remplacements inter-classes, génération immuable1.2.0 et tests
REST/MCP versionnés, revue indépendante puis adoption dans characters05.
Aucun périmètre incomplet ne doit être marqué comme validation complète.
