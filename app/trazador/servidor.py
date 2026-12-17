"""Servidor de la página: habla con el carro por el puerto serie y empuja todo por WebSocket."""
from __future__ import annotations

import asyncio
import threading
from collections import deque
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .cinematica import ParametrosCarro, simular
from .figuras import DirectorFiguras, Figura
from .protocolo import Evento, Muestra, leer_linea
from .seguimiento import Seguimiento
from .serie import DEMO, SIMULADOR, PuertoDemo, PuertoSerie, PuertoSimulado, listar_puertos

WEB = Path(__file__).parent / "web"
REGISTROS = Path.cwd() / "registros"   # un .txt por conexión, mismo formato que datos/


class PedidoFigura(BaseModel):
    texto: str | None = None
    tipo: str | None = None
    parametros: list[float] = []
    horario: bool = True


class PedidoPuerto(BaseModel):
    puerto: str


class PedidoTexto(BaseModel):
    texto: str


class Aplicacion:
    def __init__(self, log_demo: Path | None = None, velocidad_demo: float = 1.0, pluma_simulador: float | None = None,
                 lateral_simulador: float = 0.0):
        self.log_demo, self.velocidad_demo = log_demo, velocidad_demo
        self.pluma_simulador, self.lateral_simulador = pluma_simulador, lateral_simulador
        self.director = DirectorFiguras()
        self.enlace: PuertoSerie | PuertoDemo | None = None
        self.firmware: str | None = None
        self.b = ParametrosCarro().b
        self.d = 0.0      # cm del eje a la punta del plumón; lo dice el carro al conectar
        self.l = 0.0      # cm de costado (izquierda +)
        self.seguimiento: Seguimiento | None = None
        self.consola: deque[str] = deque(maxlen=300)
        self.motores: deque[list[float]] = deque(maxlen=300)
        self.clientes: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.RLock()
        self.registro = None   # archivo abierto donde se guarda todo lo que llega

    # ---- hacia la página -----------------------------------------------------------
    def emitir(self, mensaje: dict) -> None:
        if self.loop is None:
            return
        def repartir():
            for q in list(self.clientes):
                if q.qsize() < 500:
                    q.put_nowait(mensaje)
        self.loop.call_soon_threadsafe(repartir)

    def estado(self) -> dict:
        with self._lock:
            seg = self.seguimiento
            return {
                "tipo": "estado",
                "conectado": self.enlace is not None,
                "puerto": self.enlace.nombre if self.enlace else None,
                "firmware": self.firmware,
                "b": self.b,
                "d": self.d,
                "l": self.l,
                "figura": seg.figura.como_dict(seg.d, seg.l) if seg else None,
                "seguimiento": seg.estado(con_rastro=True) if seg else None,
                "consola": list(self.consola)[-80:],
                "motores": list(self.motores),
            }

    # ---- desde el carro (hilo del puerto) ------------------------------------------------
    def al_recibir(self, linea: str) -> None:
        dato = leer_linea(linea)
        if dato is None:
            return
        with self._lock:
            if self.registro:
                self.registro.write(linea + "\n")
                self.registro.flush()
            if not isinstance(dato, Muestra):
                self.consola.append(linea)
                self.emitir({"tipo": "linea", "texto": linea})
            if isinstance(dato, Evento):
                if dato.tipo == "firmware":
                    self.firmware = dato.valor
                    self.emitir(self.estado())
                elif dato.tipo == "separacion":
                    self.b = dato.valor
                elif dato.tipo == "pluma":
                    self.d = dato.valor
                elif dato.tipo == "pluma_lateral":
                    self.l = dato.valor
                elif dato.tipo == "tramo" and self.seguimiento is None:
                    # alguien mandó la figura desde la consola: con el firmware original solo hay un cuadrado
                    self.seguimiento = Seguimiento(self.director.construir("cuadrado", 30))
                    self.emitir(self.estado())
            if isinstance(dato, Muestra):
                self.motores.append([dato.ms, dato.refL, dato.refR, dato.vL, dato.vR])
                self.emitir({"tipo": "muestra", "m": [dato.ms, dato.x, dato.y, dato.theta,
                                                       dato.refL, dato.refR, dato.vL, dato.vR]})
            if self.seguimiento and self.seguimiento.procesar(dato):
                self.emitir({"tipo": "progreso", **self.seguimiento.estado()})

    def al_cerrar(self, motivo: str) -> None:
        with self._lock:
            self.enlace, self.firmware, self.seguimiento = None, None, None
            self.d = self.l = 0.0
            if self.registro:
                self.registro.close()
                self.registro = None
            self.consola.clear()
            self.motores.clear()
        self.emitir(self.estado() | {"aviso": motivo})

    # ---- acciones -----------------------------------------------------------------------
    def conectar(self, puerto: str) -> None:
        with self._lock:
            if self.enlace:
                self.enlace.cerrar("Cambio de puerto")
            if puerto == SIMULADOR:
                if self.pluma_simulador is None:
                    raise HTTPException(400, "Inicia la app con --simulador para usar el carro simulado.")
                self.enlace = PuertoSimulado(self.al_recibir, self.al_cerrar, self.pluma_simulador, self.velocidad_demo, self.lateral_simulador)
            elif puerto == DEMO:
                if not self.log_demo:
                    raise HTTPException(400, "Inicia la app con --demo para usar la repetición.")
                self.enlace = PuertoDemo(self.log_demo, self.al_recibir, self.al_cerrar, self.velocidad_demo)
            else:
                try:
                    self.enlace = PuertoSerie(puerto, self.al_recibir, self.al_cerrar)
                except Exception as e:
                    raise HTTPException(409, f"No se pudo abrir {puerto}. Cierra el monitor serie del IDE de Arduino y prueba de nuevo. ({e})")
            REGISTROS.mkdir(exist_ok=True)
            nombre = f"{datetime.now():%Y%m%d-%H%M%S}_{Path(puerto).name}.txt"
            self.registro = open(REGISTROS / nombre, "w", encoding="utf-8")
            aviso = f"# Guardando todo el monitor serie en registros/{nombre}"
            self.consola.append(aviso)
        self.emitir(self.estado())

    def figura(self, p: PedidoFigura) -> Figura:
        try:
            if p.texto:
                return self.director.desde_texto(p.texto)
            return self.director.construir(p.tipo or "", *p.parametros, horario=p.horario)
        except ValueError as e:
            raise HTTPException(422, str(e))

    def dibujar(self, f: Figura) -> None:
        with self._lock:
            if not self.enlace:
                raise HTTPException(409, "Conecta el carro antes de dibujar.")
            if self.seguimiento and not self.seguimiento.terminado and not self.seguimiento.motivo and self.seguimiento.tramo is not None:
                raise HTTPException(409, "El carro todavía está dibujando. Detenlo primero.")
            if self.firmware == "original":
                if f.orden_serie() != "FIG CUADRADO 30 H":
                    raise HTTPException(409, "El firmware original solo dibuja el cuadrado de 30 cm en sentido horario. "
                                             "Carga firmware/carro_trazador para las demás figuras.")
                orden = "T"
            else:
                orden = f.orden_serie() + "\n"
            try:
                self.seguimiento = Seguimiento(f, self.d, self.l)
            except ValueError as e:
                raise HTTPException(422, str(e))
            self.motores.clear()
            if self.registro:
                self.registro.write(f"# {f.orden_serie()}\n")
            self.enlace.escribir(orden)
        self.emitir(self.estado())


def crear_app(log_demo: Path | None = None, velocidad_demo: float = 1.0, pluma_simulador: float | None = None,
              lateral_simulador: float = 0.0) -> FastAPI:
    api = FastAPI(title="Carro trazador")
    app = Aplicacion(log_demo, velocidad_demo, pluma_simulador, lateral_simulador)
    api.state.trazador = app

    @api.on_event("startup")
    async def _inicio() -> None:
        app.loop = asyncio.get_running_loop()

    @api.get("/")
    def inicio():
        return FileResponse(WEB / "index.html")

    @api.get("/api/puertos")
    def puertos():
        return listar_puertos(app.log_demo is not None, app.pluma_simulador is not None)

    @api.post("/api/conectar")
    def conectar(p: PedidoPuerto):
        app.conectar(p.puerto)
        return {"ok": True}

    @api.post("/api/desconectar")
    def desconectar():
        if app.enlace:
            app.enlace.cerrar("Desconectado desde la página")
        return {"ok": True}

    @api.post("/api/vista-previa")
    def vista_previa(p: PedidoFigura):
        f = app.figura(p)
        try:
            return {"figura": f.como_dict(app.d, app.l),
                    "simulacion": simular(f, ParametrosCarro(b=app.b), d_pluma=app.d, l_pluma=app.l)}
        except ValueError as e:
            raise HTTPException(422, str(e))

    @api.post("/api/dibujar")
    def dibujar(p: PedidoFigura):
        app.dibujar(app.figura(p))
        return {"ok": True}

    @api.post("/api/guardar")
    def guardar(p: PedidoFigura):
        """Graba la figura en la EEPROM del carro para dibujarla sin cable."""
        f = app.figura(p)
        if not app.enlace:
            raise HTTPException(409, "Conecta el carro para guardarle la figura.")
        if app.firmware != "v1":
            raise HTTPException(409, "Guardar en el carro necesita el firmware carro_trazador.")
        try:
            Seguimiento(f, app.d, app.l)        # mismo chequeo que al dibujar (radio vs plumón)
        except ValueError as e:
            raise HTTPException(422, str(e))
        app.enlace.escribir("GUARDAR " + f.orden_serie() + "\n")
        return {"ok": True, "orden": f.orden_serie()}

    @api.post("/api/parar")
    def parar():
        if app.enlace:
            app.enlace.escribir("!")
        return {"ok": True}

    @api.post("/api/enviar")
    def enviar(p: PedidoTexto):
        if not app.enlace:
            raise HTTPException(409, "Conecta el carro primero.")
        app.enlace.escribir(p.texto.strip() + "\n")
        return {"ok": True}

    @api.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        cola: asyncio.Queue = asyncio.Queue()
        app.clientes.add(cola)
        try:
            await socket.send_json(app.estado())
            while True:
                await socket.send_json(await cola.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            app.clientes.discard(cola)

    api.mount("/static", StaticFiles(directory=WEB), name="static")
    return api
