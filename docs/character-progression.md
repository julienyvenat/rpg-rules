# Registre de progression SRD publié

Le registre a été publié en1.2.0 après revue indépendante, puis conservé dans le
catalogue courant1.3.1. Le générateur versionné inclut `progression` et
`progression_choices` ; les archives1.0.0/1.1.0 restent immuables. Les transitions
de niveau et de repos sont validées dans le périmètre déclaré du catalogue et
adoptées par Characters. Les capacités non annoncées restent refusées.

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
global d'une fiche et ne remplacent pas les validateurs complets
`validate_level_transition` et `validate_rest_transition`. Les
changements de sorts respectent leur déclencheur : niveau de classe ou repos.
Les emplacements globaux ne donnent pas accès à des sorts de niveau supérieur
aux emplacements propres à la classe.

L'extraction `spell.damage_dice` contient les dés de Guidance/Resistance et
omet TrueStrike ; elle ne prouve donc pas qu'un sort inflige des dégâts. Les
options des invocations qui ciblent des tours de magie utilisent des listes
explicites vérifiées, puis exigent leur connaissance comme sorts de Warlock.
Le validateur conserve les dépendances entre invocations et leurs restrictions
de répétition par tour de magie ou don d'origine distinct.

La publication1.2.0, EvocationSavant et les transitions globales sont validées
(tâche14, puis adoption Characters05). `progression_summary` reste un calcul
partiel de tables ; son indicateur `progression_choices_validated: false` ne
signifie pas que le validateur de transition publié est indisponible. Les choix
et états antérieurs doivent toujours venir du serveur autorisé.
