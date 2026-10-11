"""Conversions des unités locales de la traduction FR vers les unités neutres du champ data.

Le champ data est identique dans les deux langues (pieds, miles, livres, pièces EN) : les valeurs FR
(mètres, kilomètres, kilogrammes, po/pa/pc) sont converties avec les rapports de la traduction officielle
(1 pied = 0,3 m ; 1 mile = 1,5 km ; 1 lb = 0,5 kg). Une valeur qui ne tombe pas sur un nombre entier est
une erreur d'extraction ou une incohérence de la source, jamais arrondie en silence.
"""
from __future__ import annotations

import re
from decimal import Decimal

FOOT_M = Decimal("0.3")
MILE_KM = Decimal("1.5")
POUND_KG = Decimal("0.5")


class UnitError(ValueError):
    pass


def decimal(text: str) -> Decimal:
    """« 4,50 » -> Decimal('4.50') ; « 1 000 » -> Decimal('1000')."""
    t = re.sub(r"[   ]", "", text.strip()).replace(",", ".")
    try:
        return Decimal(t)
    except Exception as e:
        raise UnitError(f"nombre illisible : {text!r}") from e


def _exact(value: Decimal, unit: Decimal, what: str) -> int:
    q = value / unit
    if q != q.to_integral_value():
        raise UnitError(f"{what} : {value} ne correspond pas à un nombre entier d'unités EN ({q})")
    return int(q)


def m_to_ft(text: str) -> int:
    return _exact(decimal(text), FOOT_M, "mètres -> pieds")


def km_to_miles(text: str) -> int:
    return _exact(decimal(text), MILE_KM, "kilomètres -> miles")


def kg_to_lb(text: str) -> Decimal:
    """Kilogrammes -> livres (peut être fractionnaire : 0,5 kg = 1 lb ; 0,125 kg = 1/4 lb)."""
    return decimal(text) / POUND_KG
