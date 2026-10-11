"""Incohérences connues du PDF source, avec leur preuve.

Tout écart détecté à l'import qui n'est pas listé ici, à l'identique, bloque l'import ; une entrée
qui ne correspond plus à aucun écart bloque aussi (errata obsolète).
"""

# Sorts dont la description (chapitre « Spells ») diffère des listes de sorts des classes.
# « fields » : ensemble exact des champs en écart parmi level, school, classes ; ou « missing »
# quand le sort est absent de toutes les listes.
SPELL_LIST_DISCREPANCIES = {
    "en": {
        "spell/flaming-sphere": {
            "fields": ["school"],
            "proof": "Description p. 132 : « Level 2 Conjuration (Druid, Sorcerer, Wizard) » ; listes Druid "
            "(p. 44), Sorcerer (p. 68) et Wizard (p. 80) : « Flaming Sphere — Evocation ».",
        },
        "spell/mind-spike": {
            "fields": ["classes"],
            "proof": "Description p. 149 : « Level 2 Divination (Sorcerer, Warlock, Wizard) » ; présent dans "
            "les listes Warlock (p. 75) et Wizard (p. 80) mais absent de la liste Sorcerer (p. 67-69).",
        },
        "spell/phantasmal-force": {
            "fields": ["missing"],
            "proof": "Description p. 151 : « Level 2 Illusion (Bard, Sorcerer, Wizard) » ; absent des listes "
            "de sorts de toutes les classes (Bard p. 33, Sorcerer p. 67, Wizard p. 79).",
        },
    },
    "fr": {
        "spell/sphere-de-feu": {
            "fields": ["school"],
            "proof": "Description p. 179 : « Invocation du 2e niveau (Druide, Ensorceleur, … ) » ; listes Druide "
            "(p. 47), Ensorceleur (p. 53) et Magicien (p. 62) : « sphère de feu — Évocation » (même "
            "incohérence que dans le PDF EN).",
        },
        "spell/epine-mentale": {
            "fields": ["classes"],
            "proof": "Description p. 142 : « Divination du 2e niveau (Ensorceleur, Magicien, … ) » ; présent dans "
            "les listes Magicien (p. 61) et Occultiste (p. 73) mais absent de la liste Ensorceleur (p. 53-55).",
        },
        "spell/force-fantasmagorique": {
            "fields": ["missing"],
            "proof": "Description p. 144 : « Illusion du 2e niveau (Barde, Ensorceleur, Magicien) » ; absent des "
            "listes de sorts de toutes les classes (Barde p. 36, Ensorceleur p. 53, Magicien p. 61).",
        },
    },
}

MONSTER_ERRATA = {
    "en": {
        # Entrées du sommaire dont le titre diffère de celui du stat block.
        "toc_aliases": {
            "Crawling Claws, Swarm of": "Swarm of Crawling Claws",
        },
        "toc_alias_proofs": {
            "Crawling Claws, Swarm of": "Sommaire p. 278 : « Crawling Claws, Swarm of » ; titre du stat block "
            "p. 278 : « Swarm of Crawling Claws ».",
        },
        # Feuilles du sommaire qui sont des groupes sans stat block propre.
        "toc_groups_without_children": {
            "Warriors": "Sommaire : « Warriors » (niveau 3, p. 336) est suivi de « Warrior Infantry » (niveau 3, "
            "p. 336) et « Warrior Veteran » (niveau 3, p. 337) au même niveau au lieu d'en être les enfants ; "
            "p. 336, le titre 18 pt « Warriors » est immédiatement suivi du stat block « Warrior Infantry ».",
        },
        # Valeurs de stat block incohérentes (mod ≠ (valeur − 10) // 2, ou JS ∉ {mod, mod + BM}).
        "value_fixes": {
            "monster/young-white-dragon": {
                "abilities.int.save": {
                    "pdf": 2,
                    "value": -2,
                    "proof": "p. 340, ligne des caractéristiques : « Int 6 −2 2 » (signe absent) ; avec Int 6 "
                    "(mod −2) et BM +3, le JS ne peut valoir que −2 ou +1 ; les autres dragons blancs ont JS Int = "
                    "mod (Wyrmling « Int 5 −3 −3 », Adult « Int 8 −1 −1 », Ancient « Int 10 +0 +0 »).",
                },
            },
        },
    },
    "fr": {
        "toc_aliases": {
            "Guenaude nocturne (tormante)": "Guenaude nocturne",
            "Hibours (ours-hibou)": "Hibours",
            "Horriflamme (destrier noir)": "Horriflamme",
            "Sénestre": "Nuée de sénestres",
        },
        "toc_alias_proofs": {
            "Guenaude nocturne (tormante)": "Titre de section p. 321 : « Guenaude nocturne (tormante) » ; titre du "
            "stat block p. 321 : « Guenaude nocturne ».",
            "Hibours (ours-hibou)": "Titre de section p. 323 : « Hibours (ours-hibou) » ; titre du stat block "
            "p. 323 : « Hibours ».",
            "Horriflamme (destrier noir)": "Titre de section p. 324 : « Horriflamme (destrier noir) » ; titre du "
            "stat block p. 324 : « Horriflamme ».",
            "Sénestre": "Titre de section p. 347 : « Sénestre » ; titre du stat block p. 347 : « Nuée de sénestres » "
            "(en EN : « Crawling Claws, Swarm of » / « Swarm of Crawling Claws »).",
        },
        "toc_groups_without_children": {
            "Soldats": "p. 348, le titre 18 pt « Soldats » est immédiatement suivi du stat block « Fantassin » "
            "(titre 18 pt « Fantassin ») : « Soldats » est un titre de groupe sans stat block propre, comme "
            "« Warriors » en EN.",
        },
        "value_fixes": {
            "monster/jeune-dragon-blanc": {
                "abilities.int.save": {
                    "pdf": 2,
                    "value": -2,
                    "proof": "p. 286, ligne des caractéristiques : « Int 6 −2 2 » (signe absent) ; même "
                    "incohérence que dans le PDF EN : avec Int 6 (mod −2) et BM +3, le JS ne peut valoir que −2 "
                    "ou +1.",
                },
            },
        },
    },
}

# Aptitudes dont le libellé du tableau de progression diffère du titre « Niveau N : Nom » de leur description.
CLASS_ERRATA = {
    "en": {"feature_label_aliases": {}},
    "fr": {
        "feature_label_aliases": {"class/barbare": {"Bond agressif": "Bond instinctif"}},
        "proofs": {
            "class/barbare/Bond agressif": "Tableau « Aptitudes de barbare » p. 30 : niveau 7 « Bond agressif, "
            "Instinct sauvage » ; titre de la description p. 31 : « Niveau 7 : Bond instinctif » ; en EN, tableau "
            "p. 28 et titre p. 29 disent « Instinctive Pounce ».",
        },
    },
}

# Valeurs d'entités qui diffèrent entre les deux PDF (clé : identifiant EN). La valeur neutre retenue est celle
# du PDF EN ; l'écart FR est listé ici avec sa preuve. Toute autre divergence de `data` bloque l'import.
DATA_DIVERGENCES = {
    "equipment/entertainers-pack": {
        "fr_id": "equipment/paquetage-dartiste",
        "fields": {"weight_lb": {"en": 58.5, "fr": 58.0}},
        "proof": "Tableau des équipements d'aventurier : EN p. 95 « Entertainer’s Pack 58½ lb. » ; FR p. 101 "
        "« Paquetage d’artiste 29 kg » (arrondi de 29,25 kg ; 29 kg = 58 lb).",
    },
}

# Appariements FR -> EN que les champs neutres ne départagent pas (entités au même `data`, textes sans nombre
# ni lien croisé distinctif). Chaque entrée est vérifiée contre les pages des deux PDF (nom de l'entrée).
PAIRING_ERRATA: dict[str, dict] = {
    "glossary_term/danger": {"en": "glossary_term/hazard", "proof": "EN p. 182 « Hazard » ; FR p. 191 « Danger » : péril environnemental, renvois à asphyxie/chute/déshydratation/embrasement/malnutrition."},
    "glossary_term/des-de-vie": {"en": "glossary_term/hit-point-dice", "proof": "EN p. 183 « Hit Point Dice » ; FR p. 191 « Dés de vie » : maximum de PV et dépense des dés pendant un repos court."},
    "glossary_term/facteur-de-puissance": {"en": "glossary_term/challenge-rating", "proof": "EN p. 178 « Challenge Rating » ; FR p. 193 « Facteur de puissance » : menace d'un monstre contre quatre personnages, renvoi aux rencontres de combat."},
    "glossary_term/reptation": {"en": "glossary_term/crawling", "proof": "EN p. 179 « Crawling » ; FR p. 199 « Reptation » : coût de déplacement doublé (triplé en terrain difficile), renvoi à la vitesse. Nombres exprimés différemment entre langues."},
    "equipment/acide": {"en": "equipment/acid", "proof": "EN p. 94 « Acid » ; FR p. 100 « Acide »"},
    "equipment/carquois": {"en": "equipment/quiver", "proof": "EN p. 99 « Quiver » ; FR p. 102 « Carquois »"},
    "equipment/carte": {"en": "equipment/map", "proof": "EN p. 98 « Map » ; FR p. 102 « Carte »"},
    "equipment/eau-benite": {"en": "equipment/holy-water", "proof": "EN p. 97 « Holy Water » ; FR p. 102 « Eau bénite »"},
    "equipment/etui-a-cartes-ou-a-parchemins": {"en": "equipment/case-map-or-scroll", "proof": "EN p. 96 « Case, Map or Scroll » ; FR p. 102 « Étui à cartes ou à parchemins »"},
    "equipment/etui-pour-carreaux-darbalete": {"en": "equipment/case-crossbow-bolt", "proof": "EN p. 96 « Case, Crossbow Bolt » ; FR p. 102 « Étui pour carreaux d’arbalète »"},
    "equipment/fiole": {"en": "equipment/vial", "proof": "EN p. 100 « Vial » ; FR p. 103 « Fiole »"},
    "equipment/focaliseur-arcanique": {"en": "equipment/arcane-focus", "proof": "EN p. 96 « Arcane Focus » ; FR p. 103 « Focaliseur arcanique »"},
    "equipment/focaliseur-druidique": {"en": "equipment/druidic-focus", "proof": "EN p. 97 « Druidic Focus » ; FR p. 103 « Focaliseur druidique »"},
    "equipment/munitions": {"en": "equipment/ammunition", "proof": "EN p. 94 « Ammunition » ; FR p. 104 « Munitions »"},
    "equipment/outils-de-cordonnier": {"en": "equipment/cobblers-tools", "proof": "EN p. 93 « Cobbler’s Tools » ; FR p. 99 « Outils de cordonnier »"},
    "equipment/outils-de-menuisier": {"en": "equipment/woodcarvers-tools", "proof": "EN p. 94 « Woodcarver’s Tools » ; FR p. 99 « Outils de menuisier »"},
    "equipment/outils-de-tanneur": {"en": "equipment/leatherworkers-tools", "proof": "EN p. 93 « Leatherworker’s Tools » ; FR p. 100 « Outils de tanneur »"},
    "equipment/outils-de-tisserand": {"en": "equipment/weavers-tools", "proof": "EN p. 94 « Weaver’s Tools » ; FR p. 100 « Outils de tisserand »"},
    "equipment/pelle": {"en": "equipment/shovel", "proof": "EN p. 99 « Shovel » ; FR p. 105 « Pelle »"},
    "equipment/pied-de-biche": {"en": "equipment/crowbar", "proof": "EN p. 97 « Crowbar » ; FR p. 105 « Pied-de-biche »"},
    "equipment/sac-a-dos": {"en": "equipment/backpack", "proof": "EN p. 96 « Backpack » ; FR p. 106 « Sac à dos »"},
    "equipment/symbole-sacre": {"en": "equipment/holy-symbol", "proof": "EN p. 97 « Holy Symbol » ; FR p. 106 « Symbole sacré »"},
    "feat/archerie": {"en": "feat/archery", "proof": "EN p. 87 « Archery » ; FR p. 93 « Archerie »"},
    "feat/armes-a-deux-mains": {"en": "feat/great-weapon-fighting", "proof": "EN p. 88 « Great Weapon Fighting » ; FR p. 93 « Armes à deux mains »"},
    "feat/combat-a-deux-armes": {"en": "feat/two-weapon-fighting", "proof": "EN p. 88 « Two-Weapon Fighting » ; FR p. 93 « Combat à deux armes »"},
    "feat/defense": {"en": "feat/defense", "proof": "EN p. 88 « Defense » ; FR p. 93 « Défense »"},
    "feat/faveur-dattaque-irresistible": {"en": "feat/boon-of-irresistible-offense", "proof": "EN p. 88 « Boon of Irresistible Offense » ; FR p. 93 « Faveur d’attaque irrésistible »"},
    "feat/faveur-de-deplacement-dimensionnel": {"en": "feat/boon-of-dimensional-travel", "proof": "EN p. 88 « Boon of Dimensional Travel » ; FR p. 93 « Faveur de déplacement dimensionnel »"},
    "feat/faveur-de-lesprit-nocturne": {"en": "feat/boon-of-the-night-spirit", "proof": "EN p. 88 « Boon of the Night Spirit » ; FR p. 93 « Faveur de l’esprit nocturne »"},
    "feat/faveur-de-memoire-magique": {"en": "feat/boon-of-spell-recall", "proof": "EN p. 88 « Boon of Spell Recall » ; FR p. 93 « Faveur de mémoire magique »"},
    "feat/faveur-de-prouesse-martiale": {"en": "feat/boon-of-combat-prowess", "proof": "EN p. 88 « Boon of Combat Prowess » ; FR p. 93 « Faveur de prouesse martiale »"},
    "feat/faveur-de-vision-lucide": {"en": "feat/boon-of-truesight", "proof": "EN p. 88 « Boon of Truesight » ; FR p. 94 « Faveur de Vision lucide »"},
    "feat/faveur-du-destin": {"en": "feat/boon-of-fate", "proof": "EN p. 88 « Boon of Fate » ; FR p. 94 « Faveur du destin »"},
    "glossary_term/abris": {"en": "glossary_term/cover", "proof": "EN p. 179 « Cover » ; FR p. 187 « Abris »"},
    "glossary_term/action": {"en": "glossary_term/action", "proof": "EN p. 176 « Action » ; FR p. 187 « Action »"},
    "glossary_term/alignement": {"en": "glossary_term/alignment", "proof": "EN p. 176 « Alignment » ; FR p. 188 « Alignement »"},
    "glossary_term/allie": {"en": "glossary_term/ally", "proof": "EN p. 176 « Ally » ; FR p. 188 « Allié »"},
    "glossary_term/amical": {"en": "glossary_term/friendly", "proof": "EN p. 182 « Friendly » ; FR p. 188 « Amical »"},
    "glossary_term/arme": {"en": "glossary_term/weapon", "proof": "EN p. 191 « Weapon » ; FR p. 188 « Arme »"},
    "glossary_term/arrondis-a-linferieur": {"en": "glossary_term/round-down", "proof": "EN p. 187 « Round Down » ; FR p. 188 « Arrondis à l’inférieur »"},
    "glossary_term/asphyxie": {"en": "glossary_term/suffocation", "proof": "EN p. 189 « Suffocation » ; FR p. 188 « Asphyxie »"},
    "glossary_term/attaque-darme": {"en": "glossary_term/weapon-attack", "proof": "EN p. 191 « Weapon Attack » ; FR p. 189 « Attaque d’arme »"},
    "glossary_term/attaque-de-sort": {"en": "glossary_term/spell-attack", "proof": "EN p. 188 « Spell Attack » ; FR p. 189 « Attaque de sort »"},
    "glossary_term/aventure": {"en": "glossary_term/adventure", "proof": "EN p. 176 « Adventure » ; FR p. 189 « Aventure »"},
    "glossary_term/campagne": {"en": "glossary_term/campaign", "proof": "EN p. 178 « Campaign » ; FR p. 190 « Campagne »"},
    "glossary_term/cat-de-taille": {"en": "glossary_term/size", "proof": "EN p. 188 « Size » ; FR p. 190 « Cat. de taille »"},
    "glossary_term/cible": {"en": "glossary_term/target", "proof": "EN p. 190 « Target » ; FR p. 190 « Cible »"},
    "glossary_term/competence": {"en": "glossary_term/skill", "proof": "EN p. 188 « Skill » ; FR p. 190 « Compétence »"},
    "glossary_term/degre-de-difficulte": {"en": "glossary_term/difficulty-class", "proof": "EN p. 181 « Difficulty Class » ; FR p. 191 « Degré de difficulté »"},
    "glossary_term/deshydratation": {"en": "glossary_term/dehydration", "proof": "EN p. 181 « Dehydration » ; FR p. 191 « Déshydratation »"},
    "glossary_term/effet-magique": {"en": "glossary_term/magical-effect", "proof": "EN p. 185 « Magical Effect » ; FR p. 191 « Effet magique »"},
    "glossary_term/effets-simultanes": {"en": "glossary_term/simultaneous-effects", "proof": "EN p. 187 « Simultaneous Effects » ; FR p. 191 « Effets simultanés »"},
    "glossary_term/ennemi": {"en": "glossary_term/enemy", "proof": "EN p. 181 « Enemy » ; FR p. 192 « Ennemi »"},
    "glossary_term/espace-inoccupe": {"en": "glossary_term/unoccupied-space", "proof": "EN p. 191 « Unoccupied Space » ; FR p. 192 « Espace inoccupé »"},
    "glossary_term/espace-occupe": {"en": "glossary_term/occupied-space", "proof": "EN p. 185 « Occupied Space » ; FR p. 192 « Espace occupé »"},
    "glossary_term/fiche-de-personnage": {"en": "glossary_term/character-sheet", "proof": "EN p. 178 « Character Sheet » ; FR p. 193 « Fiche de personnage »"},
    "glossary_term/harmonisation": {"en": "glossary_term/attunement", "proof": "EN p. 177 « Attunement » ; FR p. 193 « Harmonisation »"},
    "glossary_term/illusions": {"en": "glossary_term/illusions", "proof": "EN p. 183 « Illusions » ; FR p. 193 « Illusions »"},
    "glossary_term/immunite": {"en": "glossary_term/immunity", "proof": "EN p. 183 « Immunity » ; FR p. 194 « Immunité »"},
    "glossary_term/indifferent": {"en": "glossary_term/indifferent", "proof": "EN p. 184 « Indifferent » ; FR p. 194 « Indifférent »"},
    "glossary_term/inspiration-heroique": {"en": "glossary_term/heroic-inspiration", "proof": "EN p. 183 « Heroic Inspiration » ; FR p. 194 « Inspiration héroïque »"},
    "glossary_term/jet-dattaque": {"en": "glossary_term/attack-roll", "proof": "EN p. 177 « Attack Roll » ; FR p. 195 « Jet d’attaque »"},
    "glossary_term/jet-de-degats": {"en": "glossary_term/damage-roll", "proof": "EN p. 180 « Damage Roll » ; FR p. 195 « Jet de dégâts »"},
    "glossary_term/jet-de-sauvegarde": {"en": "glossary_term/saving-throw", "proof": "EN p. 187 « Saving Throw » ; FR p. 195 « Jet de sauvegarde »"},
    "glossary_term/jet-de-sauvegarde-contre-la-mort": {"en": "glossary_term/death-saving-throw", "proof": "EN p. 181 « Death Saving Throw » ; FR p. 195 « Jet de sauvegarde contre la mort »"},
    "glossary_term/js": {"en": "glossary_term/save", "proof": "EN p. 187 « Save » ; FR p. 195 « JS »"},
    "glossary_term/maitrise": {"en": "glossary_term/proficiency", "proof": "EN p. 186 « Proficiency » ; FR p. 195 « Maîtrise »"},
    "glossary_term/malnutrition": {"en": "glossary_term/malnutrition", "proof": "EN p. 185 « Malnutrition » ; FR p. 196 « Malnutrition »"},
    "glossary_term/monstre": {"en": "glossary_term/monster", "proof": "EN p. 185 « Monster » ; FR p. 196 « Monstre »"},
    "glossary_term/objet": {"en": "glossary_term/object", "proof": "EN p. 185 « Object » ; FR p. 196 « Objet »"},
    "glossary_term/personnage-joueur": {"en": "glossary_term/player-character", "proof": "EN p. 186 « Player Character » ; FR p. 197 « Personnage-joueur »"},
    "glossary_term/personnage-non-joueur": {"en": "glossary_term/nonplayer-character", "proof": "EN p. 185 « Nonplayer Character » ; FR p. 197 « Personnage non-joueur »"},
    "glossary_term/points-de-vie": {"en": "glossary_term/hit-points", "proof": "EN p. 183 « Hit Points » ; FR p. 197 « Points de vie »"},
    "glossary_term/points-de-vie-temporaires": {"en": "glossary_term/temporary-hit-points", "proof": "EN p. 190 « Temporary Hit Points » ; FR p. 197 « Points de vie temporaires »"},
    "glossary_term/points-dexperience": {"en": "glossary_term/experience-points", "proof": "EN p. 182 « Experience Points » ; FR p. 197 « Points d’expérience »"},
    "glossary_term/rencontre": {"en": "glossary_term/encounter", "proof": "EN p. 181 « Encounter » ; FR p. 198 « Rencontre »"},
    "glossary_term/rituel": {"en": "glossary_term/ritual", "proof": "EN p. 187 « Ritual » ; FR p. 199 « Rituel »"},
    "glossary_term/saut-en-hauteur": {"en": "glossary_term/high-jump", "proof": "EN p. 183 « High Jump » ; FR p. 199 « Saut en hauteur »"},
    "glossary_term/soins": {"en": "glossary_term/healing", "proof": "EN p. 182 « Healing » ; FR p. 200 « Soins »"},
    "glossary_term/sort": {"en": "glossary_term/spell", "proof": "EN p. 188 « Spell » ; FR p. 200 « Sort »"},
    "glossary_term/sort-mineur": {"en": "glossary_term/cantrip", "proof": "EN p. 178 « Cantrip » ; FR p. 200 « Sort mineur »"},
    "glossary_term/stabilise": {"en": "glossary_term/stable", "proof": "EN p. 188 « Stable » ; FR p. 200 « Stabilisé »"},
    "glossary_term/teleportation": {"en": "glossary_term/teleportation", "proof": "EN p. 190 « Teleportation » ; FR p. 200 « Téléportation »"},
    "glossary_term/valeur-et-modificateur-de-caracteristique": {"en": "glossary_term/ability-score-and-modifier", "proof": "EN p. 176 « Ability Score and Modifier » ; FR p. 201 « Valeur et modificateur de caractéristique »"},
    "glossary_term/vol-stationnaire": {"en": "glossary_term/hover", "proof": "EN p. 183 « Hover » ; FR p. 202 « Vol stationnaire »"},
    "glossary_term/zone-deffet": {"en": "glossary_term/area-of-effect", "proof": "EN p. 177 « Area of Effect » ; FR p. 202 « Zone d’effet »"},
    "magic_item/amulette-dantidetection": {"en": "magic_item/amulet-of-proof-against-detection-and-location", "proof": "EN p. 209 « Amulet of Proof against Detection and Location » ; FR p. 220 « Amulette d’antidétection »"},
    "magic_item/amulette-de-sante": {"en": "magic_item/amulet-of-health", "proof": "EN p. 209 « Amulet of Health » ; FR p. 220 « Amulette de santé »"},
    "magic_item/anneau-de-feuille-morte": {"en": "magic_item/ring-of-feather-falling", "proof": "EN p. 238 « Ring of Feather Falling » ; FR p. 222 « Anneau de feuille morte »"},
    "magic_item/anneau-de-protection": {"en": "magic_item/ring-of-protection", "proof": "EN p. 238 « Ring of Protection » ; FR p. 222 « Anneau de protection »"},
    "magic_item/arme-1-2-ou-3": {"en": "magic_item/weapon-1-2-or-3", "proof": "EN p. 253 « Weapon, +1, +2, or +3 » ; FR p. 224 « Arme +1, +2 ou +3 »"},
    "magic_item/arme-brutale": {"en": "magic_item/vicious-weapon", "proof": "EN p. 250 « Vicious Weapon » ; FR p. 224 « Arme brutale »"},
    "magic_item/balai-volant": {"en": "magic_item/broom-of-flying", "proof": "EN p. 214 « Broom of Flying » ; FR p. 228 « Balai volant »"},
    "magic_item/bandeau-dintelligence": {"en": "magic_item/headband-of-intellect", "proof": "EN p. 225 « Headband of Intellect » ; FR p. 228 « Bandeau d’intelligence »"},
    "magic_item/baton-de-feu": {"en": "magic_item/staff-of-fire", "proof": "EN p. 245 « Staff of Fire » ; FR p. 229 « Bâton de feu »"},
    "magic_item/baton-de-givre": {"en": "magic_item/staff-of-frost", "proof": "EN p. 245 « Staff of Frost » ; FR p. 229 « Bâton de givre »"},
    "magic_item/bottes-ailees": {"en": "magic_item/winged-boots", "proof": "EN p. 253 « Winged Boots » ; FR p. 232 « Bottes ailées »"},
    "magic_item/bottes-elfiques": {"en": "magic_item/boots-of-elvenkind", "proof": "EN p. 213 « Boots of Elvenkind » ; FR p. 232 « Bottes elfiques »"},
    "magic_item/bracelets-darcher": {"en": "magic_item/bracers-of-archery", "proof": "EN p. 214 « Bracers of Archery » ; FR p. 234 « Bracelets d’archer »"},
    "magic_item/bracelets-de-defense": {"en": "magic_item/bracers-of-defense", "proof": "EN p. 214 « Bracers of Defense » ; FR p. 234 « Bracelets de défense »"},
    "magic_item/cape-de-protection": {"en": "magic_item/cloak-of-protection", "proof": "EN p. 216 « Cloak of Protection » ; FR p. 235 « Cape de protection »"},
    "magic_item/carquois-efficace": {"en": "magic_item/efficient-quiver", "proof": "EN p. 219 « Efficient Quiver » ; FR p. 236 « Carquois efficace »"},
    "magic_item/cube-de-force": {"en": "magic_item/cube-of-force", "proof": "EN p. 216 « Cube of Force » ; FR p. 239 « Cube de force »"},
    "magic_item/epee-aceree": {"en": "magic_item/sword-of-sharpness", "proof": "EN p. 248 « Sword of Sharpness » ; FR p. 240 « Épée acérée »"},
    "magic_item/epee-mordante": {"en": "magic_item/sword-of-wounding", "proof": "EN p. 248 « Sword of Wounding » ; FR p. 240 « Épée mordante »"},
    "magic_item/epee-voleuse-de-vie": {"en": "magic_item/sword-of-life-stealing", "proof": "EN p. 248 « Sword of Life Stealing » ; FR p. 240 « Épée voleuse de vie »"},
    "magic_item/manteau-de-resistance-aux-sorts": {"en": "magic_item/mantle-of-spell-resistance", "proof": "EN p. 229 « Mantle of Spell Resistance » ; FR p. 247 « Manteau de résistance aux sorts »"},
    "magic_item/manuel-de-vitalite": {"en": "magic_item/manual-of-bodily-health", "proof": "EN p. 229 « Manual of Bodily Health » ; FR p. 247 « Manuel de vitalité » (Constitution +2, EN p. 229 / FR p. 247)"},
    "magic_item/manuel-de-vivacite": {"en": "magic_item/manual-of-quickness-of-action", "proof": "EN p. 230 « Manual of Quickness of Action » ; FR p. 247 « Manuel de vivacité » (Dextérité +2)"},
    "magic_item/manuel-dexercices-physiques": {"en": "magic_item/manual-of-gainful-exercise", "proof": "EN p. 229 « Manual of Gainful Exercise » ; FR p. 247 « Manuel d’exercices physiques » (Force +2)"},
    "magic_item/marteau-volant-des-nains": {"en": "magic_item/dwarven-thrower", "proof": "EN p. 219 « Dwarven Thrower » ; FR p. 248 « Marteau volant des nains »"},
    "magic_item/masse-destructrice": {"en": "magic_item/mace-of-smiting", "proof": "EN p. 229 « Mace of Smiting » ; FR p. 248 « Masse destructrice »"},
    "magic_item/pierre-porte-bonheur": {"en": "magic_item/stone-of-good-luck-luckstone", "proof": "EN p. 248 « Stone of Good Luck (Luckstone) » ; FR p. 252 « Pierre porte-bonheur »"},
    "magic_item/projectile-1-2-ou-3": {"en": "magic_item/ammunition-1-2-or-3", "proof": "EN p. 209 « Ammunition, +1, +2, or +3 » ; FR p. 255 « Projectile +1, +2 ou +3 »"},
    "magic_item/traite-dautorite-et-dinfluence": {"en": "magic_item/tome-of-leadership-and-influence", "proof": "EN p. 249 « Tome of Leadership and Influence » ; FR p. 265 « Traité d’autorité et d’influence » (Charisme +2)"},
    "magic_item/traite-de-comprehension": {"en": "magic_item/tome-of-understanding", "proof": "EN p. 250 « Tome of Understanding » ; FR p. 266 « Traité de compréhension » (Sagesse +2, FR p. 266 / EN p. 250)"},
    "magic_item/traite-de-perspicacite": {"en": "magic_item/tome-of-clear-thought", "proof": "EN p. 249 « Tome of Clear Thought » ; FR p. 265 « Traité de perspicacité » (Intelligence +2, FR p. 265 / EN p. 249)"},
    "magic_item/tueuse-de-dragons": {"en": "magic_item/dragon-slayer", "proof": "EN p. 219 « Dragon Slayer » ; FR p. 266 « Tueuse de dragons »"},
    "magic_item/voleuse-de-vie": {"en": "magic_item/nine-lives-stealer", "proof": "EN p. 233 « Nine Lives Stealer » ; FR p. 266 « Voleuse de vie »"},
    "magic_item/yeux-de-lynx": {"en": "magic_item/eyes-of-the-eagle", "proof": "EN p. 221 « Eyes of the Eagle » ; FR p. 266 « Yeux de lynx »"},
}
