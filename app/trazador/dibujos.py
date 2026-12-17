"""Dibujos compuestos con piezas separadas (espejo de firmware/carro_trazador/dibujos.h)."""
from __future__ import annotations

import math

from .figuras import ARCO, AVANCE, GIRO, MOVER, Tramo

SALTO, TRAZO, RUMBO, CIRCULO = 0, 1, 2, 3

# Casa de 30 cm con techo, puerta y sol (opción A del 17/12). Posiciones en cm para lado = 30.
CASA_SOL = [
    (TRAZO, 30, 0), (TRAZO, 30, 30), (TRAZO, 15, 56), (TRAZO, 0, 30), (TRAZO, 0, 0),   # paredes y techo
    (SALTO, 0, 30), (TRAZO, 30, 30),                                                   # línea del techo
    (SALTO, 11.25, 0), (TRAZO, 11.25, 13.5), (TRAZO, 18.75, 13.5), (TRAZO, 18.75, 0),  # puerta
    (SALTO, 60, 80), (RUMBO, 0, 0), (CIRCULO, 20, 0),                                  # sol
]

DIBUJOS = {"casasol": CASA_SOL}


def tramos_dibujo(ops: list[tuple[int, float, float]], lado: float) -> list[Tramo]:
    """Igual que GeneradorDibujo::siguiente()."""
    if lado <= 0:
        raise ValueError("El lado tiene que ser mayor que cero.")
    s = lado / 30
    px = py = ph = 0.0
    salida: list[Tramo] = []

    def girar_a(rumbo: float) -> None:
        nonlocal ph
        giro = (rumbo - ph + math.pi) % (2 * math.pi) - math.pi
        if abs(giro) > math.pi - 0.001:
            giro = math.pi
        if abs(giro) > 0.01:
            salida.extend([Tramo(GIRO, giro / 2)] * 2 if abs(giro) > 2.36 else [Tramo(GIRO, giro)])
        ph = rumbo

    for op, a, b in ops:
        if op == RUMBO:
            girar_a(math.radians(a))
        elif op == CIRCULO:
            salida.append(Tramo(ARCO, a, -2 * math.pi))
        else:
            x, y = a * s, b * s
            dist = math.hypot(x - px, y - py)
            if dist < 0.05:
                continue
            girar_a(math.atan2(y - py, x - px))
            salida.append(Tramo(AVANCE if op == TRAZO else MOVER, dist))
            px, py = x, y
    return salida
