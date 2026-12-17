"""Conexión con el carro: el puerto serie real y un puerto de demostración que repite un log."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Callable

AlRecibir = Callable[[str], None]
AlCerrar = Callable[[str], None]

BAUDIOS = 115200
LATIDO_S = 0.25  # el firmware se detiene si pasan 850 ms sin '.'
DEMO = "demo"
SIMULADOR = "simulador"


def listar_puertos(con_demo: bool, con_simulador: bool = False) -> list[dict]:
    from serial.tools import list_ports

    puertos = [{"id": p.device, "descripcion": p.description or p.device} for p in list_ports.comports()]
    if con_demo:
        puertos.append({"id": DEMO, "descripcion": "Repetición del log (sin carro)"})
    if con_simulador:
        puertos.append({"id": SIMULADOR, "descripcion": "Carro simulado (firmware v1)"})
    return puertos


class PuertoSerie:
    """Lee líneas en un hilo y manda el latido '.' cada 250 ms mientras esté abierto."""

    def __init__(self, puerto: str, al_recibir: AlRecibir, al_cerrar: AlCerrar):
        import serial

        self.nombre = puerto
        self._serial = serial.Serial(puerto, BAUDIOS, timeout=0.2)
        self._al_recibir, self._al_cerrar = al_recibir, al_cerrar
        self._lock = threading.Lock()
        self._vivo = True
        threading.Thread(target=self._leer, daemon=True).start()
        threading.Thread(target=self._latido, daemon=True).start()

    def escribir(self, texto: str) -> None:
        with self._lock:
            self._serial.write(texto.encode("ascii", "ignore"))

    def cerrar(self, motivo: str = "Desconectado") -> None:
        if not self._vivo:
            return
        self._vivo = False
        try:
            self._serial.close()
        finally:
            self._al_cerrar(motivo)

    def _leer(self) -> None:
        resto = b""
        while self._vivo:
            try:
                bloque = self._serial.read(self._serial.in_waiting or 1)
            except Exception as e:  # cable desconectado, puerto tomado por otro programa...
                self.cerrar(f"Se perdió el puerto {self.nombre}: {e}")
                return
            resto += bloque
            *lineas, resto = resto.split(b"\n")
            for l in lineas:
                self._al_recibir(l.decode("utf-8", "replace").rstrip("\r"))

    def _latido(self) -> None:
        while self._vivo:
            try:
                self.escribir(".")
            except Exception:
                pass  # _leer se entera y cierra
            time.sleep(LATIDO_S)


class PuertoDemo:
    """Se comporta como el carro con el firmware original: al recibir 'T' repite el log del cuadrado."""

    def __init__(self, log: Path, al_recibir: AlRecibir, al_cerrar: AlCerrar, velocidad: float = 1.0):
        self.nombre = DEMO
        self._lineas = log.read_text(encoding="utf-8").splitlines()
        self._al_recibir, self._al_cerrar = al_recibir, al_cerrar
        self._velocidad = velocidad
        self._vivo = True
        self._corriendo: threading.Event | None = None
        threading.Thread(target=self._saludo, daemon=True).start()

    def _saludo(self) -> None:
        time.sleep(0.4)
        for l in ("CUADRADO30 HORARIO detenido | A I D Q T",
                  "carro.c | L298N detenido | encoders D2/D4 D3/D7 | servo D13",
                  "Separacion (cm) = 13.50",
                  "ms,nL,nR,x,y,theta,metaX,metaY,refL,refR,vL,vR,errorL,errorR"):
            self._al_recibir(l)

    def escribir(self, texto: str) -> None:
        if "!" in texto and self._corriendo:
            self._corriendo.set()
            self._al_recibir("STOP usuario")
        if texto.strip() in ("T", "Q") and not self._corriendo:
            self._corriendo = threading.Event()
            threading.Thread(target=self._repetir, args=(self._corriendo,), daemon=True).start()

    def _repetir(self, parar: threading.Event) -> None:
        previo = None
        for l in self._lineas:
            if parar.is_set() or not self._vivo:
                break
            ms = l.split(",")[0]
            if ms.isdigit():
                if previo is not None:
                    time.sleep(max(0, int(ms) - previo) / 1000 / self._velocidad)
                previo = int(ms)
            self._al_recibir(l)
        self._corriendo = None

    def cerrar(self, motivo: str = "Desconectado") -> None:
        if self._vivo:
            self._vivo = False
            if self._corriendo:
                self._corriendo.set()
            self._al_cerrar(motivo)


class PuertoSimulado:
    """Imita al firmware carro_trazador v1: recibe 'FIG ...' y responde con el log que daría un carro ideal."""

    def __init__(self, al_recibir: AlRecibir, al_cerrar: AlCerrar, d_pluma: float = -21.0, velocidad: float = 1.0,
                 l_pluma: float = 0.0):
        self.nombre = SIMULADOR
        self._al_recibir, self._al_cerrar = al_recibir, al_cerrar
        self._d, self._l, self._velocidad = d_pluma, l_pluma, velocidad
        self._vivo = True
        self._parar: threading.Event | None = None
        threading.Thread(target=self._saludo, daemon=True).start()

    def _saludo(self) -> None:
        time.sleep(0.3)
        for l in ("carro_trazador v1 | FIG CUADRADO TRIANGULO RECTANGULO CIRCULO POLIGONO ESTRELLA CASA CASASOL PINO TEXTO RECTA GIRO ESQUINA",
                  "Separacion (cm) = 13.50", f"Pluma (cm) = {self._d:.2f}", f"Pluma lateral (cm) = {self._l:.2f}",
                  "ms,nL,nR,x,y,theta,metaX,metaY,refL,refR,vL,vR,errorL,errorR"):
            self._al_recibir(l)

    def escribir(self, texto: str) -> None:
        texto = texto.strip()
        if texto.upper().startswith("GUARDAR FIG "):
            self._al_recibir("GUARDADA " + texto[8:].upper())
            return
        if "!" in texto and self._parar:
            self._parar.set()
        if texto.upper().startswith("FIG ") and not self._parar:
            self._parar = threading.Event()
            threading.Thread(target=self._dibujar, args=(texto[4:], self._parar), daemon=True).start()

    def _dibujar(self, orden: str, parar: threading.Event) -> None:
        from .cinematica import simular
        from .figuras import DirectorFiguras, plan

        partes = orden.upper().split()
        horario = partes[-1] != "A"
        numeros = [float(p) for p in partes[1:] if p.replace(".", "", 1).isdigit()]
        try:
            if partes[0] == "TEXTO":
                f = DirectorFiguras().texto(partes[1], numeros[0])
            else:
                f = DirectorFiguras().construir(partes[0].lower(), *numeros, horario=horario)
            pasos = plan(f, self._d, self._l)
        except ValueError:
            self._al_recibir("ERROR figura")
            self._parar = None
            return
        s = simular(f, cada=4, d_pluma=self._d, l_pluma=self._l)
        self._al_recibir(f"FIGURA {partes[0]} {len(pasos)}")
        previo, abajo = None, False
        for k in range(len(s["t"])):
            if parar.is_set() or not self._vivo:
                self._al_recibir("STOP usuario")
                break
            i = s["tramo"][k]
            if i != previo:
                if previo is not None:
                    self._al_recibir("STOP meta")
                    self._al_recibir("SALIDAS OFF")
                if pasos[i].abajo != abajo:
                    abajo = pasos[i].abajo
                    self._al_recibir("PLUMA ABAJO" if abajo else "PLUMA ARRIBA")
                self._al_recibir(f"TRAMO {i + 1} {pasos[i].tramo.nombre}")
                previo = i
            ms = int(s["t"][k] * 1000)
            self._al_recibir(f"{ms},0,0,{s['x'][k]:.3f},{s['y'][k]:.3f},{s['theta'][k]:.3f},0,0,"
                             f"{s['refL'][k]:.3f},{s['refR'][k]:.3f},{s['refL'][k]:.3f},{s['refR'][k]:.3f},0,0")
            time.sleep(0.1 / self._velocidad)
        else:
            self._al_recibir("STOP meta")
            self._al_recibir("SALIDAS OFF")
            if abajo:
                self._al_recibir("PLUMA ARRIBA")
            self._al_recibir("FIGURA FIN")
        self._parar = None

    def cerrar(self, motivo: str = "Desconectado") -> None:
        if self._vivo:
            self._vivo = False
            if self._parar:
                self._parar.set()
            self._al_cerrar(motivo)
