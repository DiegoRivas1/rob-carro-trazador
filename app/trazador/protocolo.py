"""Lee las líneas del monitor serie del carro (firmware original o carro_trazador v1)."""
from __future__ import annotations

import re
from dataclasses import dataclass

COLUMNAS = ("ms", "nL", "nR", "x", "y", "theta", "metaX", "metaY", "refL", "refR", "vL", "vR", "errorL", "errorR")


@dataclass(frozen=True)
class Muestra:
    ms: int
    nL: int
    nR: int
    x: float
    y: float
    theta: float
    refL: float
    refR: float
    vL: float
    vR: float


@dataclass(frozen=True)
class Evento:
    tipo: str         # firmware, separacion, figura, tramo, meta, salidas_off, fin, parada, error, texto
    texto: str
    valor: object = None


_TRAMO = re.compile(r"^TRAMO (\d+) (.+)$")
_FIGURA = re.compile(r"^FIGURA (\S+) (\d+)$")


def leer_linea(linea: str) -> Muestra | Evento | None:
    linea = linea.strip()
    if not linea:
        return None
    partes = linea.split(",")
    if len(partes) == len(COLUMNAS) and partes[0].isdigit():
        try:
            v = [float(p) for p in partes]
        except ValueError:
            return Evento("texto", linea)
        d = dict(zip(COLUMNAS, v))
        return Muestra(int(d["ms"]), int(d["nL"]), int(d["nR"]), d["x"], d["y"], d["theta"],
                       d["refL"], d["refR"], d["vL"], d["vR"])
    if linea.startswith("ms,"):
        return Evento("texto", linea)
    if m := _TRAMO.match(linea):
        return Evento("tramo", linea, (int(m[1]), m[2]))
    if m := _FIGURA.match(linea):
        return Evento("figura", linea, (m[1], int(m[2])))
    if linea.startswith("carro_trazador"):
        return Evento("firmware", linea, "v1")
    if linea.startswith("CUADRADO30") or linea.startswith("carro.c"):
        return Evento("firmware", linea, "original")
    if linea.startswith("Pluma lateral (cm)"):
        try:
            return Evento("pluma_lateral", linea, float(linea.split("=")[1]))
        except (IndexError, ValueError):
            return Evento("texto", linea)
    if linea.startswith("Pluma (cm)"):
        try:
            return Evento("pluma", linea, float(linea.split("=")[1]))
        except (IndexError, ValueError):
            return Evento("texto", linea)
    if linea.startswith("Separacion"):
        try:
            return Evento("separacion", linea, float(linea.split("=")[1]))
        except (IndexError, ValueError):
            return Evento("texto", linea)
    if linea == "STOP meta":
        return Evento("meta", linea)
    if linea == "SALIDAS OFF":
        return Evento("salidas_off", linea)
    if linea in ("CUADRADO FIN", "FIGURA FIN"):
        return Evento("fin", linea)
    if linea.startswith("STOP") or linea.startswith("Fallo"):
        return Evento("parada", linea)
    if linea.startswith("ERROR"):
        return Evento("error", linea)
    return Evento("texto", linea)
