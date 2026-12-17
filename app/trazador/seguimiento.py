"""Estima por dónde va el carro dentro de la figura y qué parte del molde ya pintó."""
from __future__ import annotations

import math

from .figuras import ARCO, AVANCE, GIRO, Figura, plan, punta
from .protocolo import Evento, Muestra

MAX_RASTRO = 6000


class Seguimiento:
    def __init__(self, figura: Figura, d_pluma: float = 0.0, l_pluma: float = 0.0):
        self.figura = figura
        self.d, self.l = d_pluma, l_pluma
        self.pasos = plan(figura, d_pluma, l_pluma)    # lo que hace el carro, como calcularPaso() del firmware
        self.tramo: int | None = None          # índice (0..n-1) del paso en curso
        self.progreso = [0.0] * len(self.pasos)
        self.rastro: list[tuple[float, float] | None] = []   # punta del plumón; None = plumón arriba
        self.punta: tuple[float, float] | None = None
        self.pose: tuple[float, float, float] | None = None
        self.terminado = False
        self.motivo: str | None = None          # por qué se detuvo, si no terminó bien
        self._anterior: Muestra | None = None
        self._acumulado = 0.0

    # ---- eventos del carro -------------------------------------------------------
    def procesar(self, dato: Muestra | Evento) -> bool:
        """Devuelve True si cambió algo que la página tiene que redibujar."""
        if isinstance(dato, Muestra):
            return self._muestra(dato)
        if dato.tipo == "tramo":
            k = dato.valor[0] - 1
            if 0 <= k < len(self.progreso):
                for i in range(k):           # si se perdió un STOP meta, lo anterior ya está hecho
                    self.progreso[i] = max(self.progreso[i], 1.0)
                self.tramo, self._acumulado = k, 0.0
            return True
        if dato.tipo == "meta" and self.tramo is not None:
            self.progreso[self.tramo] = 1.0
            return True
        if dato.tipo == "fin":
            self.progreso = [1.0] * len(self.progreso)
            self.terminado, self.tramo, self.punta = True, None, None
            return True
        if dato.tipo == "parada":
            self.motivo = dato.texto
            return True
        return False

    def _muestra(self, m: Muestra) -> bool:
        a = self._anterior
        self._anterior = m
        self.pose = (m.x, m.y, m.theta)
        abajo = self.tramo is not None and self.pasos[self.tramo].abajo and not self.terminado
        if abajo:
            self.punta = punta(m.x, m.y, m.theta, self.d, self.l)
            u = self.rastro[-1] if self.rastro else None
            if u is None or math.dist(u, self.punta) > 0.05:
                self.rastro.append(self.punta)
        else:
            self.punta = None
            if self.rastro and self.rastro[-1] is not None:
                self.rastro.append(None)
        del self.rastro[:-MAX_RASTRO]
        if a is None or self.tramo is None or self.progreso[self.tramo] >= 1.0:
            return True
        t = self.pasos[self.tramo].tramo
        if t.tipo == AVANCE:
            self._acumulado += math.hypot(m.x - a.x, m.y - a.y)
            total = abs(t.a)
        else:
            dh = (m.theta - a.theta + math.pi) % (2 * math.pi) - math.pi
            self._acumulado += abs(dh)
            total = abs(t.a) if t.tipo == GIRO else abs(t.b)
        self.progreso[self.tramo] = min(0.99, self._acumulado / total)
        return True

    # ---- para la página --------------------------------------------------------------
    @property
    def lados(self) -> tuple[int, int]:
        """(lados pintados, lados totales) contando solo tramos que dibujan."""
        dibujan = [i for i, p in enumerate(self.pasos) if p.abajo]
        return sum(self.progreso[i] >= 1.0 for i in dibujan), len(dibujan)

    def estado(self, con_rastro: bool = False) -> dict:
        hechos, total = self.lados
        d = {
            "tramo": self.tramo,
            "progreso": [round(p, 3) for p in self.progreso],
            "pose": self.pose,
            "lados": [hechos, total],
            "terminado": self.terminado,
            "motivo": self.motivo,
            "punta": self.punta,
        }
        if con_rastro:
            d["rastro"] = self.rastro
        return d
