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
    }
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
    }
}
