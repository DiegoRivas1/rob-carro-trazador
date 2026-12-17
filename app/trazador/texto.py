"""Texto en mayúsculas con líneas rectas (espejo de firmware/carro_trazador/texto.h).

Cada letra es una lista de puntos (x, y, trazo) en una grilla de 4 × 6; la unidad es altura / 6 y
cada letra ocupa 6 unidades. ``trazo`` False = llegar con el plumón arriba.
"""
from __future__ import annotations

import math

from .figuras import AVANCE, GIRO, MOVER, Tramo

TIPOGRAFIA: dict[str, list[tuple[int, int, bool]]] = {
    "A": [(0, 0, False), (2, 6, True), (4, 0, True), (3, 3, False), (1, 3, True)],
    "B": [(0, 0, False), (0, 6, True), (3, 6, True), (4, 5, True), (4, 4, True), (3, 3, True), (4, 2, True),
          (4, 1, True), (3, 0, True), (0, 0, True), (0, 3, False), (3, 3, True)],
    "C": [(4, 5, False), (3, 6, True), (1, 6, True), (0, 5, True), (0, 1, True), (1, 0, True), (3, 0, True), (4, 1, True)],
    "I": [(2, 0, False), (2, 6, True)],
    "O": [(1, 0, False), (0, 1, True), (0, 5, True), (1, 6, True), (3, 6, True), (4, 5, True), (4, 1, True),
          (3, 0, True), (1, 0, True)],
    "R": [(0, 0, False), (0, 6, True), (3, 6, True), (4, 5, True), (4, 4, True), (3, 3, True), (0, 3, True),
          (2, 3, False), (4, 0, True)],
    "T": [(2, 0, False), (2, 6, True), (0, 6, True), (4, 6, True)],
}
MAX_TEXTO = 10

# Silueta de un pino en una grilla de 6 × 12 (unidad = alto / 12): tronco y tres pisos de ramas, un contorno.
FORMA_PINO = [(2, 0, False), (4, 0, True), (4, 2, True), (6, 2, True), (4, 5, True), (5, 5, True), (4, 8, True),
              (5, 8, True), (3, 12, True), (1, 8, True), (2, 8, True), (1, 5, True), (2, 5, True), (0, 2, True),
              (2, 2, True), (2, 0, True)]


def tramos_texto(palabra: str, altura: float) -> list[Tramo]:
    """Igual que GeneradorTexto::siguiente(): girar hacia el punto siguiente y avanzar (o mover)."""
    palabra = palabra.upper()
    if not palabra or len(palabra) > MAX_TEXTO or altura <= 0:
        raise ValueError(f"El texto va de 1 a {MAX_TEXTO} letras y la altura tiene que ser mayor que cero.")
    faltan = sorted({c for c in palabra if c != " " and c not in TIPOGRAFIA})
    if faltan:
        raise ValueError(f"No tengo las letras {', '.join(faltan)}. Hay: {' '.join(sorted(TIPOGRAFIA))}.")
    return _recorrer([TIPOGRAFIA.get(c, []) for c in palabra], altura / 6)


def tramos_pino(alto: float) -> list[Tramo]:
    if alto <= 0:
        raise ValueError("El alto del pino tiene que ser mayor que cero.")
    return _recorrer([FORMA_PINO], alto / 12)


def _recorrer(formas: list[list[tuple[int, int, bool]]], u: float) -> list[Tramo]:
    """Igual que GeneradorTexto::siguiente() del firmware."""
    px = py = ph = 0.0
    salida: list[Tramo] = []
    for k, forma in enumerate(formas):
        for gx, gy, trazo in forma:
            x, y = (k * 6 + gx) * u, gy * u
            dist = math.hypot(x - px, y - py)
            if dist < 0.05:
                continue
            rumbo = math.atan2(y - py, x - px)
            giro = (rumbo - ph + math.pi) % (2 * math.pi) - math.pi
            if abs(giro) > math.pi - 0.001:
                giro = math.pi   # media vuelta: siempre a la izquierda (igual que texto.h)
            if abs(giro) > 0.01:
                salida += [Tramo(GIRO, giro / 2)] * 2 if abs(giro) > 2.36 else [Tramo(GIRO, giro)]
            salida.append(Tramo(AVANCE if trazo else MOVER, dist))
            px, py, ph = x, y, rumbo
    return salida
