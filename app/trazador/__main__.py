"""python -m trazador [--demo ../datos/cuadrado_horario_01.txt] [--puerto-web 8000]"""
import argparse
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .servidor import crear_app


def main() -> None:
    p = argparse.ArgumentParser(description="Página del carro trazador")
    p.add_argument("--puerto-web", type=int, default=8000)
    p.add_argument("--demo", type=Path, help="log para probar sin carro (agrega el puerto 'demo')")
    p.add_argument("--simulador", type=float, metavar="D_PLUMA", help="agrega un carro simulado con el plumón a D_PLUMA cm del eje")
    p.add_argument("--lateral", type=float, default=0.0, help="con --simulador: plumón corrido de costado (cm, izquierda +)")
    p.add_argument("--velocidad-demo", type=float, default=1.0, help="2 = repetir el log o simular al doble")
    p.add_argument("--sin-navegador", action="store_true")
    a = p.parse_args()
    url = f"http://127.0.0.1:{a.puerto_web}"
    if not a.sin_navegador:
        threading.Timer(1.2, webbrowser.open, args=(url,)).start()
    print(f"Carro trazador en {url}")
    uvicorn.run(crear_app(a.demo, a.velocidad_demo, a.simulador, a.lateral), host="127.0.0.1", port=a.puerto_web, log_level="warning")


if __name__ == "__main__":
    main()
