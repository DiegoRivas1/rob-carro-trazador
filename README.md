# rob-carro-trazador

Carro diferencial (Arduino + L298N + dos encoders + pluma en un servo) que dibuja figuras, y una página
en Python que muestra en vivo, desde el monitor serie, por dónde va el carro sobre el molde.

![Página en el tema menta](docs/pagina.png)

## Qué hay

```
firmware/
  original/Robot.ino             carro.c tal como lo teníamos (solo el cuadrado de 30 cm)
  carro_trazador/                firmware completo con figuras (patrón Builder)
    config.h                     pines, medidas del carro, ganancias y pluma (valores de Robot.ino)
    figuras.h                    Tramo, Figura, FiguraBuilder y Director
    carro_trazador.ino           ejecución por tramos, PID por rueda, odometría y log
datos/cuadrado_horario_01.txt    log real del cuadrado de 30 cm (sirve para probar sin carro)
app/                             página en Python (FastAPI + WebSocket)
  trazador/figuras.py            el mismo Builder en Python
  trazador/cinematica.py         velocidad de cada rueda para cada tramo (vista previa)
  trazador/protocolo.py          lee las líneas del monitor serie
  trazador/seguimiento.py        estima qué lados ya se pintaron
  trazador/serie.py              puerto serie con latido, y puerto "demo"
  trazador/web/                  la página (3 temas de chifas-plataforma)
```

## Patrón Builder: cómo se decide y se dibuja una figura

Una figura es una lista de **tramos**. Hay tres tipos:

| Tramo | Ruedas | Termina cuando |
| --- | --- | --- |
| `avance(d)` | las dos a la misma velocidad | el centro recorrió `d` cm |
| `giro(θ)` | una adelante y otra atrás | el carro giró `θ` (`(dR − dL) / B`) |
| `arco(r, θ)` | la de afuera a `v·(1 + B/2r)` y la de adentro a `v·(1 − B/2r)` | el carro giró `θ` |

El **FiguraBuilder** arma la lista paso a paso y el **Director** decide qué figura es a partir de la orden:

```cpp
// firmware/carro_trazador/figuras.h
FiguraBuilder b;
b.horario(true).avanzar(30).girar(90).avanzar(30).girar(90);   // a mano
Director::desdeOrden(linea, figura);                            // "CUADRADO 30 H", "CIRCULO 15", "POLIGONO 6 20"
```

```python
# app/trazador/figuras.py
DirectorFiguras().desde_texto("hexágono de 20 cm antihorario")  # -> Polígono de 6 lados de 20
FiguraBuilder("mi_figura", 30).avanzar(30).girar(90).arco(10, 180).construir()
```

Figuras incluidas: cuadrado, triángulo, rectángulo, círculo, polígono (3 a 10 lados) y estrella.
Para agregar una, escribe su receta en los dos lados: `Director` en `figuras.h` y `RECETAS` en `figuras.py`.

## Conexiones

| Pieza | Pines del Arduino Uno |
| --- | --- |
| L298N motor izquierdo | ENA = D5, IN1 = D12, IN2 = D11 |
| L298N motor derecho | ENB = D6, IN3 = D10, IN4 = D8 |
| Encoder izquierdo | C1 (verde) = D2, C2 (amarillo) = D4 |
| Encoder derecho | C1 (verde) = D3, C2 (amarillo) = D7 |
| Servo de la pluma | D13 (arriba 30°, abajo 20°) |

Medidas: rueda de 4,3 cm de diámetro, 1021 / 1048 pulsos por vuelta (izquierda / derecha), 13,5 cm entre ruedas.

## Firmware

1. Abre `firmware/carro_trazador/carro_trazador.ino` en el IDE de Arduino (los tres archivos de la carpeta se abren juntos).
2. Placa **Arduino Uno**, el puerto COM del carro, y **Subir**.
3. Prueba en el monitor serie del IDE (115200 baudios, "Nueva línea"): escribe `?` y debe responder `LISTO carro_trazador v1`.
4. Cierra el monitor serie del IDE antes de abrir la página.

Todos los valores de `config.h` salen de `Robot.ino`: pines, signos de los encoders, `C`, `N`, `B`, `kp = 6`, `ki = 12`,
el impulso para arrancar los giros y la corrección de la rueda adelantada. Si recalibran algo, se cambia solo ahí.

Órdenes por el monitor serie (115200 baudios, una por línea):

| Orden | Qué hace |
| --- | --- |
| `FIG CUADRADO 30 H` | dibuja (`H` horario, `A` antihorario). También `TRIANGULO 25`, `RECTANGULO 30 20`, `CIRCULO 15`, `POLIGONO 6 20`, `ESTRELLA 25` |
| `.` | latido de la PC. Sin latido por 850 ms el carro se detiene (`STOP enlace`) |
| `!` | parada inmediata |
| `U` / `L` | pluma arriba / abajo |
| `Z` | reinicia la odometría |
| `?` | responde `LISTO carro_trazador v1` |

El log sigue igual que en `carro.c` (`ms,nL,nR,x,y,theta,…`, `TRAMO k avance`, `STOP meta`, `SALIDAS OFF`), así la
página funciona con los dos firmwares. Con `Robot.ino` solo se puede dibujar el cuadrado de 30 cm horario (orden `T`),
y acepta una sola orden por reinicio: pulsa reset en el Arduino entre una prueba y otra.

La pluma se supone en el centro del eje de las ruedas. Si está adelantada, el dibujo sale desplazado en los giros.

## Página

Necesita Python 3.10 o más nuevo. En Windows (PowerShell):

```powershell
cd app
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m trazador            # abre http://127.0.0.1:8000 en el navegador
```

En Linux o macOS es igual, activando con `source .venv/bin/activate`.

Para probar sin el carro, con el log real del cuadrado:

```bash
python -m trazador --demo ../datos/cuadrado_horario_01.txt --velocidad-demo 4
```

Aparece el puerto "demo"; conéctate y pulsa Dibujar.

### Uso

1. Conecta el carro por USB, elige su puerto a la izquierda y pulsa **Conectar**.
   La placa muestra qué firmware respondió (`carro_trazador v1` o `carro.c original`).
2. **Molde:** elige una foto o dibujo de la figura; se ajusta al tamaño de la figura y se ve detrás con la transparencia que elijas.
3. Elige la figura y sus medidas, o escríbela ("hexágono 20", "círculo 15 antihorario"): el Director decide cuál es.
4. **Ver cómo la dibuja:** simula el recorrido y las velocidades de cada rueda, sin mover el carro.
5. **Dibujar:** cada lado se pinta mientras el carro lo recorre. La línea azul delgada es el camino real (odometría del carro)
   y el contador dice cuántos lados van. **Parar el carro** lo detiene al instante.
6. Abajo está el **Monitor serie**: todo lo que imprime el carro y un campo para mandarle órdenes.

Sin conexión la página no muestra nada; si se desconecta el cable se limpia sola. Mientras está conectada manda el
latido `.` cada 250 ms; si la página se cierra, el carro se detiene solo en menos de un segundo.

Temas ámbar, menta y violeta (los mismos de `chifas-plataforma`), en el selector de abajo a la izquierda.

### Si algo falla

| Mensaje | Qué hacer |
| --- | --- |
| No se pudo abrir COMx | Cierra el monitor serie del IDE de Arduino u otro programa que use el puerto |
| `STOP enlace` | Se cortó el latido de la PC: revisa el cable o que la página siga abierta |
| `Fallo encoder o sentido` | Una rueda no da pulsos: revisa los cables del encoder o el signo en `config.h` |
| `STOP movimiento en pausa` | El carro seguía moviéndose entre tramos: suelo inclinado o freno flojo |
| `ERROR figura` | La orden no es válida, por ejemplo un polígono de más de 10 lados |

## Pruebas

```bash
cd app
python -m pytest
```

Revisan el Builder y el Director, la simulación de los motores, la lectura del monitor serie y que al repetir
`datos/cuadrado_horario_01.txt` se pinten los cuatro lados.
