"""Figuras con patrón Builder (espejo de firmware/carro_trazador/figuras.h).

    Tramo          un movimiento: avanzar, girar en el sitio o recorrer un arco
    Figura         la lista de tramos, con su orden para el carro y su geometría
    FiguraBuilder  arma la figura paso a paso: .avanzar(30).girar(90)...
    DirectorFiguras decide qué figura es ("círculo 15", "cuadrado 30") y la arma

Ángulos: positivo = antihorario (izquierda). Con ``horario(True)`` el builder invierte los giros,
igual que el firmware, así "cuadrado 30" va a la derecha como en el log del carro.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

AVANCE, GIRO, ARCO, MOVER = "avance", "giro", "arco", "mover"   # mover: avanzar con el plumón arriba
MAX_TRAMOS = 24  # igual que en el firmware


@dataclass(frozen=True)
class Tramo:
    tipo: str
    a: float        # avance: cm · giro: rad · arco: radio en cm
    b: float = 0.0  # arco: rad

    @property
    def nombre(self) -> str:
        """El texto que imprime el firmware en 'TRAMO k ...'."""
        if self.tipo in (AVANCE, MOVER):
            return "retroceso" if self.a < 0 else "avance"
        giro = self.a if self.tipo == GIRO else self.b
        return f"{self.tipo} {'derecha' if giro < 0 else 'izquierda'}"

    @property
    def dibuja(self) -> bool:
        return self.tipo in (AVANCE, ARCO)

    @property
    def largo(self) -> float:
        """Lo que recorre el centro del carro (cm); en un giro, lo que recorre cada rueda con B=1."""
        if self.tipo in (AVANCE, MOVER):
            return abs(self.a)
        if self.tipo == ARCO:
            return abs(self.a * self.b)
        return abs(self.a)


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    h: float


@dataclass
class TramoGeometria:
    indice: int
    tramo: Tramo
    inicio: Pose
    fin: Pose
    puntos: list[tuple[float, float]]


@dataclass
class Figura:
    tipo: str
    parametros: tuple[float, ...]
    horario: bool
    tramos: list[Tramo] = field(default_factory=list)
    palabra: str = ""   # solo para tipo "texto"

    @property
    def nombre(self) -> str:
        if self.tipo == "texto":
            return f"Texto {self.palabra} de {self.parametros[0]:g}"
        if self.tipo == "pino":
            return f"Pino de {self.parametros[0]:g}"
        if self.tipo == "casasol":
            return f"Casa con sol de {self.parametros[0]:g}"
        if self.tipo == "poligono":
            return f"Polígono de {self.parametros[0]:g} lados de {self.parametros[1]:g}"
        if self.tipo == "giro":
            return f"Giro de {self.parametros[0]:g}°"
        p = " × ".join(f"{v:g}" for v in self.parametros)
        etiqueta = ETIQUETAS.get(self.tipo, self.tipo.title())
        return f"{etiqueta} {p}"

    def orden_serie(self) -> str:
        """La línea que entiende el firmware nuevo: 'FIG CUADRADO 30 H'."""
        p = " ".join(f"{v:g}" for v in self.parametros)
        if self.tipo == "texto":
            return f"FIG TEXTO {self.palabra} {p}"
        return f"FIG {self.tipo.upper()} {p} {'H' if self.horario else 'A'}"

    def geometria(self, paso_cm: float = 0.5) -> list[TramoGeometria]:
        """Recorre los tramos desde (0, 0) mirando a +x, como el carro al empezar."""
        pose = Pose(0.0, 0.0, 0.0)
        salida = []
        for i, t in enumerate(self.tramos):
            puntos = [(pose.x, pose.y)]
            if t.tipo in (AVANCE, MOVER):
                fin = Pose(pose.x + t.a * math.cos(pose.h), pose.y + t.a * math.sin(pose.h), pose.h)
                puntos.append((fin.x, fin.y))
            elif t.tipo == GIRO:
                fin = Pose(pose.x, pose.y, _normal(pose.h + t.a))
            else:
                r, ang = t.a, t.b
                lado = 1 if ang > 0 else -1
                cx = pose.x - lado * r * math.sin(pose.h)
                cy = pose.y + lado * r * math.cos(pose.h)
                pasos = max(8, int(abs(r * ang) / paso_cm))
                for k in range(1, pasos + 1):
                    hk = pose.h + ang * k / pasos
                    puntos.append((cx + lado * r * math.sin(hk), cy - lado * r * math.cos(hk)))
                fin = Pose(puntos[-1][0], puntos[-1][1], _normal(pose.h + ang))
            salida.append(TramoGeometria(i, t, pose, fin, puntos))
            pose = fin
        return salida

    def como_dict(self, d_pluma: float = 0.0, l_pluma: float = 0.0) -> dict:
        """Para la página: los pasos del carro, con los puntos por donde pasa la punta del plumón."""
        pasos = plan(self, d_pluma, l_pluma)
        return {
            "tipo": self.tipo,
            "nombre": self.nombre,
            "parametros": list(self.parametros),
            "horario": self.horario,
            "orden": self.orden_serie(),
            "palabra": self.palabra,
            "d_pluma": d_pluma,
            "l_pluma": l_pluma,
            "tramos": [
                {"indice": i, "tipo": p.tramo.tipo,
                 "nombre": p.tramo.nombre + ("" if p.abajo else " (plumón arriba)"),
                 "dibuja": p.abajo, "puntos": [[round(x, 3), round(y, 3)] for x, y in p.punta]}
                for i, p in enumerate(pasos)
            ],
        }


class FiguraBuilder:
    def __init__(self, tipo: str, *parametros: float):
        self._tipo = tipo
        self._parametros = tuple(float(p) for p in parametros)
        self._tramos: list[Tramo] = []
        self._sentido = -1  # horario por defecto, como el carro

    def horario(self, si: bool = True) -> "FiguraBuilder":
        self._sentido = -1 if si else 1
        return self

    def avanzar(self, cm: float) -> "FiguraBuilder":
        self._tramos.append(Tramo(AVANCE, float(cm)))
        return self

    def girar(self, grados: float) -> "FiguraBuilder":
        """Grados positivos = en el sentido elegido con horario()."""
        self._tramos.append(Tramo(GIRO, self._sentido * math.radians(grados)))
        return self

    def arco(self, radio: float, grados: float) -> "FiguraBuilder":
        self._tramos.append(Tramo(ARCO, float(radio), self._sentido * math.radians(grados)))
        return self

    def construir(self) -> Figura:
        if not self._tramos:
            raise ValueError("La figura no tiene tramos.")
        if len(self._tramos) > MAX_TRAMOS:
            raise ValueError(f"La figura tiene {len(self._tramos)} tramos; el carro acepta {MAX_TRAMOS}.")
        return Figura(self._tipo, self._parametros, self._sentido < 0, list(self._tramos))


# ---- Director ----------------------------------------------------------------------
Receta = Callable[[FiguraBuilder, tuple[float, ...]], None]


def _poligono(b: FiguraBuilder, lados: int, lado: float) -> None:
    for _ in range(lados):
        b.avanzar(lado).girar(360 / lados)


def _rectangulo(b: FiguraBuilder, p: tuple[float, ...]) -> None:
    for _ in range(2):
        b.avanzar(p[0]).girar(90).avanzar(p[1]).girar(90)


def _casa(b: FiguraBuilder, p: tuple[float, ...]) -> None:
    """El cuadrado y, sobre su primer lado, un techo de triángulo equilátero, en un solo trazo."""
    l = p[0]
    b.avanzar(l).girar(90).avanzar(l).girar(90).avanzar(l).girar(90).avanzar(l)
    b.girar(30).avanzar(l).girar(120).avanzar(l)


def _estrella(b: FiguraBuilder, p: tuple[float, ...]) -> None:
    for _ in range(5):
        b.avanzar(p[0]).girar(144)


ETIQUETAS = {
    "cuadrado": "Cuadrado", "triangulo": "Triángulo", "rectangulo": "Rectángulo",
    "circulo": "Círculo", "poligono": "Polígono", "estrella": "Estrella", "casa": "Casa",
    "recta": "Recta", "giro": "Giro", "esquina": "Esquina",
}

# nombre -> (parámetros que pide, receta, validación)
RECETAS: dict[str, tuple[tuple[str, ...], Receta]] = {
    "cuadrado": (("lado",), lambda b, p: _poligono(b, 4, p[0])),
    "triangulo": (("lado",), lambda b, p: _poligono(b, 3, p[0])),
    "rectangulo": (("ancho", "alto"), _rectangulo),
    "circulo": (("radio",), lambda b, p: b.arco(p[0], 360)),
    "poligono": (("lados", "lado"), lambda b, p: _poligono(b, int(p[0]), p[1])),
    "estrella": (("lado",), _estrella),
    "casa": (("lado",), _casa),
    # pruebas sueltas para calibrar el carro
    "recta": (("largo",), lambda b, p: b.avanzar(p[0])),
    "giro": (("grados",), lambda b, p: b.girar(p[0])),
    "esquina": (("lado",), lambda b, p: b.avanzar(p[0]).girar(90).avanzar(p[0])),
}

SINONIMOS = {"circunferencia": "circulo", "hexagono": "poligono:6", "pentagono": "poligono:5",
             "octogono": "poligono:8", "rombo": "cuadrado"}


class DirectorFiguras:
    """Decide qué figura es y le dice al builder cómo armarla."""

    def construir(self, tipo: str, *parametros: float, horario: bool = True) -> Figura:
        tipo = _limpiar(tipo)
        if tipo == "casasol":
            if not parametros:
                raise ValueError("Casa con sol necesita: lado.")
            return self.casasol(parametros[0])
        if tipo == "pino":
            if not parametros:
                raise ValueError("Pino necesita: alto.")
            return self.pino(parametros[0])
        if tipo in SINONIMOS:
            destino = SINONIMOS[tipo]
            if ":" in destino:
                tipo, lados = destino.split(":")
                parametros = (float(lados), *parametros)
            else:
                tipo = destino
        if tipo not in RECETAS:
            raise ValueError(f"No conozco la figura «{tipo}». Opciones: {', '.join(RECETAS)}.")
        nombres, receta = RECETAS[tipo]
        if len(parametros) < len(nombres):
            raise ValueError(f"{ETIQUETAS[tipo]} necesita: {', '.join(nombres)}.")
        parametros = tuple(float(p) for p in parametros[: len(nombres)])
        if any(p <= 0 for p in parametros):
            raise ValueError("Las medidas tienen que ser mayores que cero.")
        if tipo == "giro" and parametros[0] > 720:
            raise ValueError("Un giro de prueba va hasta 720°.")
        if tipo == "poligono" and not 3 <= parametros[0] <= 10:
            raise ValueError("Un polígono va de 3 a 10 lados.")
        b = FiguraBuilder(tipo, *parametros).horario(horario)
        receta(b, parametros)
        return b.construir()

    def casasol(self, lado: float) -> Figura:
        """Casa de 'lado' cm con techo y puerta, y un sol (círculo de radio 20), piezas separadas."""
        from .dibujos import CASA_SOL, tramos_dibujo
        return Figura("casasol", (float(lado),), True, tramos_dibujo(CASA_SOL, float(lado)))

    def pino(self, alto: float) -> Figura:
        """Silueta de un pino de 'alto' cm, un solo contorno con rectas."""
        from .texto import tramos_pino
        return Figura("pino", (float(alto),), True, tramos_pino(float(alto)))

    def texto(self, palabra: str, altura: float) -> Figura:
        """Palabra en mayúsculas con rectas, 'altura' cm de alto."""
        from .texto import tramos_texto
        palabra = _limpiar(palabra).upper()
        return Figura("texto", (float(altura),), True, tramos_texto(palabra, float(altura)), palabra)

    def desde_texto(self, texto: str) -> Figura:
        """'círculo 15', 'cuadrado de 30 cm antihorario', 'polígono 6 20', 'hexágono 20', 'texto robotica 12'."""
        limpio = _limpiar(texto)
        if limpio.split()[:1] == ["casasol"] or limpio.startswith("casa con sol"):
            numeros = re.findall(r"\d+(?:[.,]\d+)?", limpio)
            return self.casasol(float(numeros[0].replace(",", ".")) if numeros else 30)
        if limpio.split()[:1] == ["pino"]:
            numeros = re.findall(r"\d+(?:[.,]\d+)?", limpio)
            return self.pino(float(numeros[0].replace(",", ".")) if numeros else 30)
        if limpio.startswith("texto "):
            partes = limpio.split()
            numeros = [p for p in partes[1:] if p.replace(".", "", 1).isdigit()]
            palabras = [p for p in partes[1:] if not p.replace(".", "", 1).isdigit()]
            if not palabras:
                raise ValueError("Escribe la palabra: texto ROBOTICA 12.")
            return self.texto(" ".join(palabras), float(numeros[0]) if numeros else 12)
        horario = not re.search(r"\b(antihorario|anti|izquierda|a)\b", limpio)
        numeros = [float(n) for n in re.findall(r"\d+(?:[.,]\d+)?", limpio.replace(",", "."))]
        palabras = re.findall(r"[a-z]+", limpio)
        tipo = next((p for p in palabras if p in RECETAS or p in SINONIMOS), None)
        if tipo is None:
            raise ValueError(f"No reconozco una figura en «{texto}».")
        return self.construir(tipo, *numeros, horario=horario)


def _limpiar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sin_tildes.strip().lower()


def _normal(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


# ---- Plumón adelantado ---------------------------------------------------------------
@dataclass
class Paso:
    """Lo que hace el centro entre las ruedas (igual que calcularPaso() del firmware)."""
    tramo: Tramo
    abajo: bool                     # plumón abajo
    dibujo: int                     # tramo de la figura al que pertenece
    punta: list[tuple[float, float]] = field(default_factory=list)  # recorrido de la punta (cm)


def maniobra(th: float, d: float, l: float) -> tuple[float, float]:
    """Esquina con la punta en (d, l) respecto del eje (d adelante, l a la izquierda).

    Mover s1 en el rumbo actual, girar th y mover s2 en el rumbo nuevo deja la punta en su sitio:
    s1·h + s2·h' = d(h − h') + l(n − n'). Igual que maniobra() del firmware.
    """
    c, sn = math.cos(th), math.sin(th)
    vx, vy = d * (1 - c) + l * sn, -d * sn + l * (1 - c)
    if abs(sn) < 1e-3:
        return vx, 0.0
    s2 = vy / sn
    return vx - s2 * c, s2


def radio_eje(r: float, b: float, d: float, l: float) -> float:
    """Radio del eje para que la punta vaya por el radio r (b < 0: arco a la derecha)."""
    return math.sqrt(r ** 2 - d ** 2) + (-l if b < 0 else l)


def plan(figura: Figura, d: float = 0.0, l: float = 0.0) -> list[Paso]:
    """Pasos del carro para que la punta del plumón, a d cm del eje, dibuje la figura.

    d > 0: el plumón va delante; d < 0: va detrás (como en el carro del 17/12, d = −21).
    l > 0: la punta queda a la izquierda de la línea central del carro; l < 0: a la derecha.
    Avance: igual. Giro, con el plumón arriba: mover d (retroceder si va detrás), girar y deshacer
    ese movimiento, así la punta vuelve a la esquina. Arco de radio R: el eje va por √(R² − d²).
    """
    pasos: list[Paso] = []
    for i, t in enumerate(figura.tramos):
        if t.tipo == AVANCE:
            pasos.append(Paso(t, True, i))
        elif t.tipo == MOVER:
            pasos.append(Paso(Tramo(AVANCE, t.a), False, i))
        elif t.tipo == ARCO:
            if t.a <= abs(d) or radio_eje(t.a, t.b, d, l) <= 1:
                raise ValueError(f"El radio ({t.a:g} cm) tiene que ser mayor que la distancia al plumón ({abs(d):g} cm).")
            arco = Paso(Tramo(ARCO, radio_eje(t.a, t.b, d, l), t.b), True, i)
            if d != 0:   # alinear para que la punta salga tangente, como alinearArco() del firmware
                phi = math.atan2(d if t.b < 0 else -d, math.sqrt(t.a ** 2 - d ** 2))
                pasos += _giro(phi, d, l, i) + [arco] + _giro(-phi, d, l, i)
            else:
                pasos.append(arco)
        elif d != 0 or l != 0:
            pasos += _giro(t.a, d, l, i)
        else:
            pasos.append(Paso(t, False, i))
    # punta del plumón a lo largo de cada paso
    eje = Figura(figura.tipo, figura.parametros, figura.horario, [p.tramo for p in pasos])
    for p, g in zip(pasos, eje.geometria()):
        hs = _rumbos(g)
        p.punta = [punta(x, y, h, d, l) for (x, y), h in zip(g.puntos, hs)]
    return pasos


def _giro(th: float, d: float, l: float, i: int) -> list[Paso]:
    """Giro con la maniobra de esquina (plumón arriba), como pasoGiro() del firmware."""
    s1, s2 = maniobra(th, d, l)
    return [Paso(Tramo(AVANCE, s1), False, i), Paso(Tramo(GIRO, th), False, i), Paso(Tramo(AVANCE, s2), False, i)]


def punta(x: float, y: float, h: float, d: float, l: float = 0.0) -> tuple[float, float]:
    """Punta del plumón con el eje en (x, y) y rumbo h."""
    return x + d * math.cos(h) - l * math.sin(h), y + d * math.sin(h) + l * math.cos(h)


def _rumbos(g: TramoGeometria) -> list[float]:
    """Rumbo del carro en cada punto de la geometría de un tramo."""
    n = len(g.puntos)
    if g.tramo.tipo == ARCO:
        return [g.inicio.h + g.tramo.b * k / (n - 1) for k in range(n)]
    if g.tramo.tipo == GIRO:
        return [g.fin.h] * n
    return [g.inicio.h] * n
