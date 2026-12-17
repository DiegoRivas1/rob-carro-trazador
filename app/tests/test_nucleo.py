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


def test_plan_con_plumon_adelantado_cierra_las_esquinas():
    from trazador.figuras import plan
    pasos = plan(director.desde_texto("cuadrado 20"), 15)
    assert len(pasos) == 16 and sum(p.abajo for p in pasos) == 4
    lados = [p.punta for p in pasos if p.abajo]
    esquinas = [(15, 0), (35, 0), (35, -20), (15, -20), (15, 0)]
    for k, lado in enumerate(lados):
        assert lado[0] == pytest.approx(esquinas[k], abs=1e-9) and lado[-1] == pytest.approx(esquinas[k + 1], abs=1e-9)
    assert [p.tramo.nombre for p in pasos[1:4]] == ["avance", "giro derecha", "retroceso"]


def test_circulo_con_plumon_adelantado():
    from trazador.figuras import plan
    p = [q for q in plan(director.desde_texto("circulo 20"), 15) if q.tramo.tipo == "arco"][0]
    assert p.tramo.a == pytest.approx(math.sqrt(20 ** 2 - 15 ** 2))
    xs, ys = zip(*p.punta[:-1])
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    radios = [math.hypot(x - cx, y - cy) for x, y in p.punta]
    assert max(radios) - min(radios) < 0.05 and radios[0] == pytest.approx(20, abs=0.05)
    with pytest.raises(ValueError):
        plan(director.desde_texto("circulo 10"), 15)


def test_seguimiento_con_simulador():
    import threading
    from trazador.serie import PuertoSimulado
    seg = Seguimiento(director.desde_texto("triangulo 20"), 15)
    fin = threading.Event()

    def recibir(l):
        d = leer_linea(l)
        if d is not None:
            seg.procesar(d)
            if l == "FIGURA FIN":
                fin.set()

    sim = PuertoSimulado(recibir, lambda m: None, d_pluma=15, velocidad=1000)
    sim.escribir("FIG TRIANGULO 20 H\n")
    assert fin.wait(10)
    assert seg.terminado and seg.lados == (3, 3)
    trazos = [p for p in seg.rastro if p is not None]
    assert None in seg.rastro and len(trazos) > 20
    # la punta empieza y termina en (15, 0): el triángulo cierra
    assert math.dist(trazos[0], (15, 0)) < 0.6 and math.dist(trazos[-1], (15, 0)) < 1.0


def test_plumon_detras_retrocede_primero():
    from trazador.figuras import plan
    pasos = plan(director.desde_texto("cuadrado 10"), -21)
    assert [p.tramo.nombre for p in pasos[:4]] == ["avance", "retroceso", "giro derecha", "avance"]
    assert pasos[1].tramo.a == pytest.approx(-21) and pasos[3].tramo.a == pytest.approx(21)
    lados = [p.punta for p in pasos if p.abajo]
    esquinas = [(-21, 0), (-11, 0), (-11, -10), (-21, -10), (-21, 0)]
    for k, lado in enumerate(lados):
        assert lado[0] == pytest.approx(esquinas[k], abs=1e-9) and lado[-1] == pytest.approx(esquinas[k + 1], abs=1e-9)
    with pytest.raises(ValueError):
        plan(director.desde_texto("circulo 20"), -21)


@pytest.mark.parametrize("texto", ["cuadrado 10", "triangulo 15 antihorario", "estrella 20", "poligono 6 10"])
@pytest.mark.parametrize("d,l", [(-21, 0), (-23.5, 4), (12, -3)])
def test_esquinas_cierran_con_plumon_corrido(texto, d, l):
    from trazador.figuras import plan
    lados = [p.punta for p in plan(director.desde_texto(texto), d, l) if p.abajo]
    for a, b in zip(lados, lados[1:] + lados[:1]):
        assert math.dist(a[-1], b[0]) < 1e-6   # cada lado empieza donde terminó el anterior


@pytest.mark.parametrize("horario", [True, False])
def test_circulo_con_plumon_de_costado(horario):
    from trazador.figuras import plan
    p = [q for q in plan(director.construir("circulo", 30, horario=horario), -21, 4) if q.tramo.tipo == "arco"][0]
    xs, ys = zip(*p.punta[:-1])
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    radios = [math.hypot(x - cx, y - cy) for x, y in p.punta]
    assert max(radios) - min(radios) < 0.05 and radios[0] == pytest.approx(30, abs=0.05)


def test_guardar_en_el_carro_con_simulador():
    from fastapi.testclient import TestClient
    import time
    from trazador.servidor import crear_app
    with TestClient(crear_app(pluma_simulador=-21, velocidad_demo=50)) as c:
        assert c.post("/api/conectar", json={"puerto": "simulador"}).status_code == 200
        time.sleep(0.6)
        r = c.post("/api/guardar", json={"tipo": "cuadrado", "parametros": [10]})
        assert r.status_code == 200 and r.json()["orden"] == "FIG CUADRADO 10 H"
        time.sleep(0.2)
        assert any(l.startswith("GUARDADA FIG CUADRADO 10 H") for l in c.app.state.trazador.consola)
        assert c.post("/api/guardar", json={"tipo": "circulo", "parametros": [15]}).status_code == 422
        c.post("/api/desconectar", json={})


@pytest.mark.parametrize("d,l", [(0, 0), (-18.7, 2.5)])
def test_casa(d, l):
    from trazador.figuras import plan
    f = director.desde_texto("casa 15")
    assert f.orden_serie() == "FIG CASA 15 H" and len(f.tramos) == 11
    lados = [p.punta for p in plan(f, d, l) if p.abajo]
    assert len(lados) == 6
    for a, b in zip(lados, lados[1:]):
        assert math.dist(a[-1], b[0]) < 1e-6          # trazo continuo
    x0, y0 = lados[0][0]
    vertice = lados[4][-1]                             # punta del techo
    assert vertice == pytest.approx((x0 + 7.5, y0 + 15 * math.sqrt(3) / 2), abs=1e-6)
    assert lados[5][-1] == pytest.approx((x0 + 15, y0), abs=1e-6)


def test_tipografia_igual_al_firmware():
    import re
    from trazador.texto import TIPOGRAFIA
    h = (Path(__file__).resolve().parents[2] / "firmware" / "carro_trazador" / "texto.h").read_text(encoding="utf-8")
    fw = {}
    for letra, cuerpo in re.findall(r"LETRA_([A-Z])\[\] PROGMEM = \{(.*?)FIN_LETRA\}", h):
        fw[letra] = [(int(x), int(y), k == "P") for k, x, y in re.findall(r"([PS])\((\d), (\d)\)", cuerpo)]
    assert fw == TIPOGRAFIA


@pytest.mark.parametrize("d,l", [(0, 0), (-18.7, 2.5)])
def test_texto_robotica(d, l):
    from trazador.figuras import plan
    from trazador.texto import TIPOGRAFIA
    f = director.desde_texto("texto robotica 12")
    assert f.orden_serie() == "FIG TEXTO ROBOTICA 12" and f.nombre == "Texto ROBOTICA de 12"
    u = 2.0
    esperados = [((k * 6 + a[0]) * u, a[1] * u, (k * 6 + b[0]) * u, b[1] * u)
                 for k, c in enumerate("ROBOTICA") for a, b in zip(TIPOGRAFIA[c], TIPOGRAFIA[c][1:]) if b[2]]
    pasos = plan(f, d, l)
    x0, y0 = pasos[0].punta[0]                         # la punta al empezar = origen del texto
    trazos = [(p.punta[0][0] - x0, p.punta[0][1] - y0, p.punta[-1][0] - x0, p.punta[-1][1] - y0) for p in pasos if p.abajo]
    assert len(trazos) == len(esperados) == 47
    for t, e in zip(trazos, esperados):
        assert t == pytest.approx(e, abs=1e-6)
    with pytest.raises(ValueError):
        director.desde_texto("texto hola 12")


def test_pino_igual_al_firmware_y_cerrado():
    import re
    from trazador.figuras import plan
    from trazador.texto import FORMA_PINO
    h = (Path(__file__).resolve().parents[2] / "firmware" / "carro_trazador" / "texto.h").read_text(encoding="utf-8")
    cuerpo = re.search(r"FORMA_PINO\[\] PROGMEM = \{(.*?)FIN_LETRA\}", h, re.S).group(1)
    assert [(int(x), int(y), k == "P") for k, x, y in re.findall(r"([PS])\((\d+), (\d+)\)", cuerpo)] == FORMA_PINO
    f = director.desde_texto("pino 30")
    assert f.orden_serie() == "FIG PINO 30 H" and f.nombre == "Pino de 30"
    for d, l in [(0, 0), (-18.7, 2.5)]:
        lados = [p.punta for p in plan(f, d, l) if p.abajo]
        assert len(lados) == 15
        for a, b in zip(lados, lados[1:] + lados[:1]):
            assert math.dist(a[-1], b[0]) < 1e-6        # contorno cerrado y continuo
        ys = [y for lado in lados for _, y in lado]
        assert max(ys) - min(ys) == pytest.approx(30)


def test_casa_con_sol():
    import re
    from trazador.dibujos import CASA_SOL
    from trazador.figuras import plan
    h = (Path(__file__).resolve().parents[2] / "firmware" / "carro_trazador" / "dibujos.h").read_text(encoding="utf-8")
    cuerpo = re.search(r"CASA_SOL\[\] PROGMEM = \{(.*?)\{FIN_DIBUJO", h, re.S).group(1)
    nombres = {"SALTO": 0, "TRAZO": 1, "RUMBO": 2, "CIRCULO": 3}
    fw = [(nombres[o], float(x.rstrip("f")), float(y.rstrip("f"))) for o, x, y in re.findall(r"\{(\w+), ([\d.f]+), ([\d.f]+)\}", cuerpo)]
    assert fw == [(o, float(x), float(y)) for o, x, y in CASA_SOL]
    f = director.desde_texto("casa con sol 30")
    assert f.orden_serie() == "FIG CASASOL 30 H"
    for d, l in [(0, 0), (-18.7, 2.5)]:
        pasos = [p for p in plan(f, d, l) if p.abajo]
        x0, y0 = pasos[0].punta[0]
        rectas = [p for p in pasos if p.tramo.tipo == "avance"]
        assert len(rectas) == 9
        esperado = [(0, 0), (30, 0), (30, 30), (15, 56), (0, 30), (0, 0)]
        for p, (a, b) in zip(rectas[:5], zip(esperado, esperado[1:])):
            assert (p.punta[0][0] - x0, p.punta[0][1] - y0) == pytest.approx(a, abs=0.05)
            assert (p.punta[-1][0] - x0, p.punta[-1][1] - y0) == pytest.approx(b, abs=0.05)
        sol = [p for p in pasos if p.tramo.tipo == "arco"][0]
        radios = [math.hypot(x - x0 - 60, y - y0 - 60) for x, y in sol.punta]
        assert min(radios) == pytest.approx(20, abs=0.05) and max(radios) == pytest.approx(20, abs=0.05)


@pytest.mark.parametrize("horario", [True, False])
@pytest.mark.parametrize("d,l", [(-18.7, 2.5), (12, -3)])
def test_circulo_centrado_con_plumon(horario, d, l):
    from trazador.figuras import plan
    pasos = plan(director.construir("circulo", 25, horario=horario), d, l)
    x0, y0 = pasos[0].punta[0]
    arco = [p for p in pasos if p.tramo.tipo == "arco"][0]
    assert arco.punta[0] == pytest.approx((x0, y0), abs=1e-6)        # la punta no se movió al alinear
    cy = y0 - 25 if horario else y0 + 25                              # centro a la derecha o a la izquierda
    for x, y in arco.punta:
        assert math.hypot(x - x0, y - cy) == pytest.approx(25, abs=0.05)
