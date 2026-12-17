import math
from pathlib import Path

import pytest

from trazador.cinematica import simular
from trazador.figuras import ARCO, AVANCE, GIRO, DirectorFiguras
from trazador.protocolo import Evento, Muestra, leer_linea
from trazador.seguimiento import Seguimiento

LOG = Path(__file__).resolve().parents[2] / "datos" / "cuadrado_horario_01.txt"
director = DirectorFiguras()


def test_cuadrado_igual_al_firmware_original():
    f = director.desde_texto("cuadrado 30")
    assert [t.nombre for t in f.tramos] == ["avance", "giro derecha"] * 4
    assert f.orden_serie() == "FIG CUADRADO 30 H"
    fin = f.geometria()[-1].fin
    assert math.isclose(fin.x, 0, abs_tol=1e-9) and math.isclose(fin.y, 0, abs_tol=1e-9)
    # primer lado hacia +x, segundo hacia -y (horario, como el log)
    assert f.geometria()[2].fin.y == pytest.approx(-30)


@pytest.mark.parametrize("texto,tipo,n", [
    ("círculo 15", "circulo", 1), ("Polígono 6 20", "poligono", 12), ("hexágono 20", "poligono", 12),
    ("rectángulo 30 20 antihorario", "rectangulo", 8), ("estrella 25", "estrella", 10), ("triangulo 25", "triangulo", 6),
])
def test_director_decide_la_figura(texto, tipo, n):
    f = director.desde_texto(texto)
    assert f.tipo == tipo and len(f.tramos) == n


def test_figuras_cerradas_vuelven_al_inicio():
    for texto in ("círculo 15", "polígono 7 12", "estrella 20", "rectángulo 30 20", "triángulo 25 antihorario"):
        fin = director.desde_texto(texto).geometria()[-1].fin
        assert math.hypot(fin.x, fin.y) < 0.2, texto


def test_circulo_es_un_arco_a_la_derecha():
    f = director.desde_texto("circulo 10")
    t = f.tramos[0]
    assert t.tipo == ARCO and t.b == pytest.approx(-2 * math.pi)
    ys = [p[1] for p in f.geometria()[0].puntos]
    assert min(ys) == pytest.approx(-20, abs=0.05)


@pytest.mark.parametrize("texto", ["triángulo", "nube 10", "polígono 12 5", "cuadrado 0"])
def test_ordenes_invalidas(texto):
    with pytest.raises(ValueError):
        director.desde_texto(texto)


def test_simulacion_motores():
    s = simular(director.desde_texto("cuadrado 30"))
    assert s["x"][-1] == pytest.approx(0, abs=0.6) and s["y"][-1] == pytest.approx(0, abs=0.6)  # el paso de 25 ms se pasa un poco, como el carro
    assert max(s["refL"]) == pytest.approx(5.0)
    giro = [i for i, k in enumerate(s["tramo"]) if k == 1 and s["refL"][i] != 0]
    assert all(s["refL"][i] > 0 > s["refR"][i] for i in giro)  # giro a la derecha


def test_lectura_de_lineas():
    m = leer_linea("1413,5,0,0.033,-0.000,-0.005,30.000,0.000,2.060,2.225,1.588,0.000,0.472,2.225")
    assert isinstance(m, Muestra) and m.nL == 5 and m.refR == pytest.approx(2.225)
    assert leer_linea("TRAMO 2 giro derecha").valor == (2, "giro derecha")
    assert leer_linea("CUADRADO30 HORARIO detenido | A I D Q T").valor == "original"
    assert leer_linea("carro_trazador v1 | FIG CUADRADO").valor == "v1"
    assert leer_linea("Separacion (cm) = 13.50").valor == 13.5
    assert leer_linea("STOP enlace").tipo == "parada"


def test_repetir_log_pinta_los_cuatro_lados():
    seg = Seguimiento(director.desde_texto("cuadrado 30"))
    a_medias = None
    for linea in LOG.read_text().splitlines():
        dato = leer_linea(linea)
        if dato is None:
            continue
        seg.procesar(dato)
        if seg.tramo == 2 and 0.4 < seg.progreso[2] < 0.6:
            a_medias = seg.estado()
    assert a_medias is not None and a_medias["lados"] == [1, 4]
    assert seg.terminado and seg.lados == (4, 4)
    x, y, _ = seg.pose
    assert math.hypot(x, y) < 1.0  # el log cierra el cuadrado a menos de 1 cm
    assert len(seg.rastro) > 100


def test_pruebas_sueltas():
    giro = director.desde_texto("giro 90")
    assert [t.nombre for t in giro.tramos] == ["giro derecha"] and giro.orden_serie() == "FIG GIRO 90 H"
    assert director.desde_texto("recta 30").orden_serie() == "FIG RECTA 30 H"
