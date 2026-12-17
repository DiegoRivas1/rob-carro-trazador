"""Cómo se mueven los motores para dibujar una figura (carro diferencial ideal).

Reproduce la lógica de ``referencias()`` del firmware: rampa de arranque, velocidad de crucero,
zona lenta antes del final y reparto de velocidad entre ruedas según el tipo de tramo.
Sirve para la vista previa: muestra la velocidad de cada rueda antes de mandar la figura.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .figuras import ARCO, AVANCE, GIRO, Figura, Tramo, plan, punta


@dataclass(frozen=True)
class ParametrosCarro:
    b: float = 13.5          # separación entre ruedas (cm)
    v_crucero: float = 5.0   # cm/s
    v_final: float = 3.4
    v_inicio: float = 2.0
    rampa: float = 3.0       # cm/s²
    zona_lenta: float = 3.0  # cm
    pausa: float = 0.9       # s entre tramos (freno + pausa)
    dt: float = 0.025


def reparto(tramo: Tramo, b: float) -> tuple[float, float]:
    """Factor de velocidad de cada rueda (izquierda, derecha) respecto a la del tramo."""
    if tramo.tipo == AVANCE:
        s = math.copysign(1, tramo.a)
        return s, s
    if tramo.tipo == GIRO:
        s = math.copysign(1, tramo.a)
        return -s, s
    r = b / (2 * tramo.a)
    return (1 - r, 1 + r) if tramo.b > 0 else (1 + r, 1 - r)


def recorrido_rueda(tramo: Tramo, b: float) -> float:
    """Distancia (cm) que mide el firmware para decidir que el tramo terminó."""
    if tramo.tipo == AVANCE:
        return abs(tramo.a)
    if tramo.tipo == GIRO:
        return abs(tramo.a) * b / 2
    return abs(tramo.b) * tramo.a


def simular(figura: Figura, p: ParametrosCarro = ParametrosCarro(), cada: int = 4, d_pluma: float = 0.0, l_pluma: float = 0.0) -> dict:
    """Serie de tiempos con refL, refR, x, y, theta (eje), px, py (punta del plumón), plumón abajo y paso."""
    t = x = y = h = 0.0
    serie = {"t": [], "refL": [], "refR": [], "x": [], "y": [], "theta": [], "tramo": [], "px": [], "py": [], "abajo": []}
    pasos = plan(figura, d_pluma, l_pluma)

    def guardar(i: int, rl: float, rr: float) -> None:
        px, py = punta(x, y, h, d_pluma, l_pluma)
        vals = (t, rl, rr, x, y, h, i, px, py, int(pasos[i].abajo))
        for k, v in zip(serie, vals):
            serie[k].append(round(v, 4))

    paso = 0
    for i, tramo in enumerate(pa.tramo for pa in pasos):
        kl, kr = reparto(tramo, p.b)
        total = recorrido_rueda(tramo, p.b)
        hecho, v = 0.0, p.v_inicio
        while hecho < total:
            falta = total - hecho
            destino = p.v_final if falta < p.zona_lenta else p.v_crucero
            v = min(destino, v + p.rampa * p.dt) if v < destino else destino
            vl, vr = v * kl, v * kr
            dl, dr = vl * p.dt, vr * p.dt
            ds, dh = (dl + dr) / 2, (dr - dl) / p.b
            x += ds * math.cos(h + dh / 2)
            y += ds * math.sin(h + dh / 2)
            h = (h + dh + math.pi) % (2 * math.pi) - math.pi
            hecho += v * p.dt
            t += p.dt
            paso += 1
            if paso % cada == 0:
                guardar(i, vl, vr)
        guardar(i, 0.0, 0.0)
        t += p.pausa
        guardar(i, 0.0, 0.0)
    serie["duracion"] = round(t, 2)
    return serie
