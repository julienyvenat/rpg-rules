"""Zones d'effet (RM-13) : créatures touchées case par case, avec un seuil de recouvrement (CDC Zones d'effet, ZE-6/7).

Géométrie générique en unités de case. Le paquet de système déclare ses formes (nom → géométrie), le seuil et la
taille des cases ; ce module ne connaît aucun système. Les calculs sont déterministes : la part couverte d'une
case est estimée sur une grille fixe de points d'échantillonnage.

Hauteur (CDC Hauteur et altitude, HA-9) : une zone a une étendue verticale autour de son origine (`vertical`, en cases),
et une créature occupe autant de cases de haut que de large à partir de son altitude. La couverture d'une créature se
mesure à la hauteur de son espace la plus proche de la zone. Sans altitude, tout est à 0 : résultats à plat inchangés.
"""
from __future__ import annotations

import math

EPSILON = 1e-9
GEOMETRIES = ("radius", "cone", "line", "square_from_face", "emanation", "cylinder")


def rect_distance(px, py, rect):
    x0, y0, x1, y1 = rect
    dx = max(x0 - px, 0.0, px - x1)
    dy = max(y0 - py, 0.0, py - y1)
    return math.hypot(dx, dy)


def interval_distance(value, interval):
    low, high = interval
    return max(low - value, 0.0, value - high)


def nearest_height(span, core):
    """Hauteur de l'espace `span` d'une créature la plus proche de l'étendue verticale `core` de la zone (milieu de la
    partie commune s'ils se recouvrent)."""
    low, high = max(span[0], core[0]), min(span[1], core[1])
    if low <= high:
        return (low + high) / 2
    return span[1] if span[1] < core[0] else span[0]


class Zone:
    """Une forme posée sur la grille. Longueurs en cases ; `origin_rect` est l'emprise de la créature d'origine (émanation) ;
    `vertical` l'étendue verticale de l'origine : un point, l'espace de la créature d'origine ou la hauteur d'un cylindre."""

    def __init__(self, geometry, size, origin=None, direction=None, width=None, width_ratio=1.0, origin_rect=None,
                 vertical=(0.0, 0.0), altitude=0.0):
        if geometry not in GEOMETRIES:
            raise ValueError("Unknown zone geometry")
        self.geometry, self.size, self.width, self.ratio = geometry, size, width, width_ratio
        self.origin, self.rect, self.vertical, self.altitude = origin, origin_rect, vertical, altitude
        if geometry in ("cone", "line", "square_from_face"):
            norm = math.hypot(*direction) if direction else 0.0
            if norm <= EPSILON:
                raise ValueError("Zone direction required")
            self.ux, self.uy = direction[0] / norm, direction[1] / norm

    def axial(self, px, py):
        dx, dy = px - self.origin[0], py - self.origin[1]
        return dx*self.ux + dy*self.uy, abs(-dx*self.uy + dy*self.ux)

    def contains(self, px, py, pz=None):
        """Le point (px, py) est-il dans la zone, à la hauteur pz (None : dans l'étendue verticale de l'origine) ?"""
        g = self.geometry
        dz = 0.0 if pz is None else interval_distance(pz, self.vertical)
        if g == "radius":
            return math.hypot(px - self.origin[0], py - self.origin[1], dz) <= self.size + EPSILON
        if g == "cylinder":
            return dz <= EPSILON and math.hypot(px - self.origin[0], py - self.origin[1]) <= self.size + EPSILON
        if g == "emanation":
            x0, y0, x1, y1 = self.rect
            inside_origin = (x0 + EPSILON < px < x1 - EPSILON and y0 + EPSILON < py < y1 - EPSILON
                             and (pz is None or self.vertical[0] + EPSILON < pz < self.vertical[1] - EPSILON))
            return not inside_origin and math.hypot(rect_distance(px, py, self.rect), dz) <= self.size + EPSILON
        t, lateral = self.axial(px, py)
        if g == "cone":
            return EPSILON < t <= self.size + EPSILON and math.hypot(lateral, dz) <= self.ratio*t/2 + EPSILON
        half = (self.width if g == "line" else self.size) / 2
        return -EPSILON <= t <= self.size + EPSILON and lateral <= half + EPSILON and dz <= half + EPSILON

    def bounds(self):
        if self.geometry == "emanation":
            x0, y0, x1, y1 = self.rect
            return x0 - self.size, y0 - self.size, x1 + self.size, y1 + self.size
        if self.geometry in ("radius", "cylinder"):
            r = self.size
        else:
            half = {"cone": self.ratio*self.size/2, "line": (self.width or 0)/2, "square_from_face": self.size/2}[self.geometry]
            r = math.hypot(self.size, half)
        return self.origin[0] - r, self.origin[1] - r, self.origin[0] + r, self.origin[1] + r

    def coverage(self, cx, cy, samples, pz=None):
        """Part de la case [cx, cx+1] × [cy, cy+1] couverte par la zone à la hauteur pz, en nombre de points sur samples²."""
        corners = [self.contains(cx + i, cy + j, pz) for i in (0, 1) for j in (0, 1)]
        if all(corners) and self.geometry != "emanation":
            return samples*samples
        step = 1 / samples
        return sum(self.contains(cx + (i + 0.5)*step, cy + (j + 0.5)*step, pz) for i in range(samples) for j in range(samples))


def covered(zone, cx, cy, samples, threshold, pz=None):
    count = zone.coverage(cx, cy, samples, pz)
    return count, count >= math.ceil(threshold*samples*samples - EPSILON)


def footprint(position, size_cells):
    x, y = position
    return [(x + i, y + j) for i in range(size_cells) for j in range(size_cells)]


def touched(zone, creatures, samples, threshold, exclude=()):
    """Créatures dont au moins une case est couverte au-delà du seuil, avec leur meilleure couverture. Chaque créature
    est (id, position, taille en cases, étendue verticale en cases)."""
    result = []
    for cid, position, size_cells, span in creatures:
        if cid in exclude:
            continue
        pz = nearest_height(span, zone.vertical)
        cells = [covered(zone, cx, cy, samples, threshold, pz) for cx, cy in footprint(position, size_cells)]
        best = max(count for count, _ in cells)
        hit = sum(ok for _, ok in cells)
        if hit:
            result.append({"creature": cid, "cells_covered": hit, "max_coverage": round(best / (samples*samples), 4)})
    return result


def template_cells(zone, samples, threshold, limit):
    """Cases du gabarit au-delà du seuil, à la hauteur de l'origine ; None si la zone dépasse `limit` cases à examiner."""
    x0, y0, x1, y1 = zone.bounds()
    xs, ys = range(math.floor(x0), math.ceil(x1)), range(math.floor(y0), math.ceil(y1))
    if len(xs)*len(ys) > limit:
        return None
    return [[cx, cy] for cy in ys for cx in xs if covered(zone, cx, cy, samples, threshold)[1]]
