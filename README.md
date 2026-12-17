# rob-carro-trazador

Carro diferencial (Arduino + L298N + dos encoders + pluma en un servo) que dibuja figuras, y una página
en Python que muestra en vivo, desde el monitor serie, por dónde va el carro sobre el molde.

![Página en el tema menta](docs/pagina.png)

## Qué hay

```
firmware/
  carro_trazador/                firmware completo con figuras (patrón Builder)
    config.h                     pines, medidas del carro, ganancias y pluma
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

Figuras incluidas: cuadrado, triángulo, rectángulo, círculo, polígono (3 a 10 lados), estrella y casa
(cuadrado con techo de triángulo, en un solo trazo).
Además hay pruebas sueltas para calibrar: `RECTA 30` (solo avanza), `GIRO 90` (solo gira) y `ESQUINA 10`
(lado, giro de 90° y lado: muestra si `D_PLUMA` y `L_PLUMA` están bien).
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

Todos los valores de `config.h` salen de nuestro `carro.c` anterior (`Robot.ino`, queda en el historial del repo):
pines, signos de los encoders, `C`, `N`, `B`, `kp = 6`, `ki = 12`, `kd = 0`, el impulso para arrancar los giros,
la corrección de la rueda adelantada y el corte anticipado. Si recalibran algo, se cambia solo ahí.

## Dónde está el plumón: `D_PLUMA`

El carro calcula todo sobre el centro entre las dos ruedas, pero la punta del plumón está a 21 cm, detrás según el sentido en que avanza.
Sin compensar, en cada giro en el sitio la punta barre un cuarto de círculo y el cuadrado sale como una flor
(prueba del 17/12). Por eso, en `config.h`:

1. `D_PLUMA` es la distancia del centro entre las dos ruedas a la punta del plumón: **positiva si el plumón va
   delante, negativa si va detrás**. Medida el 17/12: `-21`. Si el plumón no está centrado de lado, céntralo.
2. Con eso el firmware hace en cada esquina: **levanta el plumón, retrocede 21 cm, gira, avanza 21 cm
   y lo vuelve a bajar** (con el plumón delante sería al revés). La punta queda justo en la esquina.
3. `L_PLUMA` es cuánto está corrida la punta **de costado** respecto de la línea central del carro: positiva a la
   izquierda (mirando hacia donde avanza), negativa a la derecha. Si no es 0, la maniobra de la esquina también lo
   corrige (los dos movimientos rectos dejan de ser iguales).

**Cómo medir.** `D_PLUMA`: desde la línea que une los centros de las dos ruedas con motor (no desde el centro del
chasis) hasta la punta. `L_PLUMA`: desde el punto medio entre esas dos ruedas, de costado, hasta la punta.
Si las esquinas no cierran, el error es el mismo para cualquier tamaño de figura: se nota más en las chicas.

**Ajustar desde el dibujo.** Dibuja **Prueba: esquina** (o un cuadrado) en sentido horario y mira la esquina (el lado 1 termina, el lado 2 empieza):
- `A` = cuánto más allá del final del lado 1 empieza el lado 2, medido en la dirección del lado 1 (negativo si queda antes).
- `C` = cuánto más adelante de la esquina empieza el lado 2, medido en la dirección del lado 2 (negativo si queda atrás).

Entonces `D_PLUMA_nuevo = D_PLUMA − (A − C)/2` y `L_PLUMA_nuevo = L_PLUMA + (A + C)/2`.
4. En los círculos el centro de las ruedas va por un radio menor, √(R² − D_PLUMA²), y la punta queda sobre R.
   Por eso el radio tiene que ser mayor que 21 cm (círculos de 22 cm o más).

La página lee `D_PLUMA` del carro al conectar (`Pluma (cm) = …`), dibuja la punta (el punto, unido al carro por
una línea fina) y pinta el **trazo del plumón**, que se corta cuando el plumón está arriba.

## Calibrar los giros (antes de dibujar)

El firmware no mide el ángulo directamente: lo calcula con los encoders, `ángulo = (dR − dL) / B`, y corta un poco antes
porque el carro sigue por inercia. Si las ruedas patinan o `B` no es exacto, el giro real no sale de 90°.

1. Pega una cinta en el piso alineada con el carro y manda **Prueba: giro** de 360° (`FIG GIRO 360 H`).
2. Si el carro **gira de menos** (no vuelve a la cinta), **sube `B`** en `config.h`; si **gira de más**, bájalo.
   La regla: `B_nuevo = B × ángulo_que_querías / ángulo_que_hizo`. Ejemplo: pediste 360° y giró 340° → `B = 13,5 × 360/340 = 14,3`.
3. Repite con `FIG GIRO 90 H` y con `FIG GIRO 90 A` (a la izquierda): si un lado sale distinto, revisa el impulso
   (`IMPULSO_ATRAS`, `IMPULSO_ADELANTE`) o el suelo.
4. Para las rectas, **Prueba: recta** de 30 cm (`FIG RECTA 30`) y mide con regla. Si avanza de menos, sube
   `CM_POR_PULSO` en la misma proporción.
5. Recién entonces, el cuadrado: las esquinas deben cerrar a menos de 1 cm, como en `datos/cuadrado_horario_01.txt`.

Órdenes por el monitor serie (115200 baudios, una por línea):

| Orden | Qué hace |
| --- | --- |
| `FIG CUADRADO 30 H` | dibuja (`H` horario, `A` antihorario). También `TRIANGULO 25`, `RECTANGULO 30 20`, `CIRCULO 15`, `POLIGONO 6 20`, `ESTRELLA 25` |
| `.` | latido de la PC. Sin latido por 850 ms el carro se detiene (`STOP enlace`) |
| `!` | parada inmediata |
| `U` / `L` | pluma arriba / abajo |
| `Z` | reinicia la odometría |
| `?` | responde `LISTO carro_trazador v1` |
| `GUARDAR FIG CUADRADO 20 H` | guarda la figura para dibujarla sin cable al encender |
| `MEMORIA` / `BORRAR` | dice / borra la figura guardada |
| `S45` | mueve el servo de la pluma a 45° (para encontrar `ANGULO_ARRIBA` y `ANGULO_ABAJO`) |

El log tiene el mismo formato que el de `carro.c` (`ms,nL,nR,x,y,theta,…`, `TRAMO k avance`, `STOP meta`, `SALIDAS OFF`),
por eso el log viejo del cuadrado sirve para probar la página sin el carro.

La pluma se supone en el centro del eje de las ruedas. Si está adelantada, el dibujo sale desplazado en los giros.

## Casa con sol

`FIG CASASOL 30` (en la página: **Casa con sol**, lado) dibuja una casa de 30 cm con techo de triángulo y puerta, y un
sol de radio 20 arriba a la derecha. Son piezas separadas; entre una y otra el carro va con el plumón arriba. El sol no
puede ser más chico: el radio tiene que ser mayor que |`D_PLUMA`|. Unos 6 min en el simulador. El recorrido está en
`firmware/carro_trazador/dibujos.h` y `app/trazador/dibujos.py` (iguales; una prueba lo comprueba).

Antes de cada arco el carro gira en el sitio para que la punta salga tangente al círculo, y al terminar vuelve a su
rumbo: así el centro queda donde se quiere aunque el plumón esté lejos del eje.

![Plan de la casa con sol](docs/casasol_plan.png)

## Pino

`FIG PINO 30` (en la página: **Pino**, alto) dibuja la silueta de un pino de 30 cm de alto y 15 de ancho: tronco y
tres pisos de ramas, un solo contorno cerrado de 15 lados. Empieza y termina en la esquina izquierda del tronco.
Con `D_PLUMA = -18.7` y `L_PLUMA = 2.5` tarda unos 4 min en el simulador.

![Plan del pino](docs/pino_plan.png)

## Texto

`FIG TEXTO ROBOTICA 12` (en la página: **Texto**, palabra y altura) escribe en mayúsculas solo con rectas.
Letras disponibles: **A B C I O R T** (hasta 10, se pueden separar con espacios); cada una mide 4 × 6 unidades
de `altura / 6` y ocupa 6 de ancho. Entre una letra y otra el carro se mueve con el plumón arriba.
La tipografía está en `firmware/carro_trazador/texto.h` y `app/trazador/texto.py`; una prueba comprueba que sean
iguales. Para agregar una letra, agrégala en los dos.

Con 12 cm de alto, ROBOTICA mide 92 × 12 cm y tiene 66 giros: en el simulador tarda unos 17 min.

![Plan de ROBOTICA](docs/robotica_plan.png)

## Dibujar sin cable

1. Con el carro conectado a la página, elige la figura y pulsa **Guardar en el carro (sin cable)**.
   El carro la graba en su memoria (EEPROM), que no se borra al apagarlo, y responde `GUARDADA FIG …`.
2. Desconecta el cable USB, pon el carro en el piso y enciéndelo (o pulsa reset).
3. A los **5 s** empieza a dibujar la figura guardada. Sin cable no se exige el latido de la PC.

Si al encender hay una página conectada, el latido cancela el arranque solo y el carro espera órdenes como siempre.
Sin cable la página no muestra nada: el trazo solo se ve con el cable puesto. Desde el Monitor serie: `MEMORIA`
dice qué figura está guardada y `BORRAR` la borra. El tiempo de espera es `ESPERA_SIN_CABLE` en `config.h`.

## Página

Necesita Python 3.10 o más nuevo.

**Si PowerShell dice que `python` no se reconoce**, Python no está instalado o no está en el PATH:

- Prueba primero con el lanzador de Windows: `py --version`. Si responde, usa `py` en lugar de `python` abajo.
- Si tampoco existe, instálalo: `winget install Python.Python.3.12`, o desde python.org marcando
  **"Add python.exe to PATH"**. Cierra y vuelve a abrir PowerShell.

Luego, en PowerShell:

```powershell
cd app
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m trazador            # abre http://127.0.0.1:8000 en el navegador
```

Si `Activate.ps1` dice que la ejecución de scripts está deshabilitada, ejecuta una vez
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` y vuelve a activar. Otra opción es no activar nada y usar
`.venv\Scripts\python.exe -m pip install -r requirements.txt` y `.venv\Scripts\python.exe -m trazador`.

En Linux o macOS es igual, activando con `source .venv/bin/activate`.

Para probar sin el carro, con el log real del cuadrado:

```bash
python -m trazador --demo ../datos/cuadrado_horario_01.txt --velocidad-demo 4
```

Aparece el puerto "demo"; conéctate y pulsa Dibujar.

Para probar cualquier figura con el firmware nuevo y el plumón adelantado, sin mover el carro:

```bash
python -m trazador --simulador -21 --lateral 0 --velocidad-demo 4      # D_PLUMA y L_PLUMA en cm
```

Aparece el puerto "simulador": responde como `carro_trazador v1` con un carro ideal.

### Uso

1. Conecta el carro por USB, elige su puerto a la izquierda y pulsa **Conectar**.
   La placa debe decir `carro_trazador v1`.
2. **Molde:** elige una foto o dibujo de la figura; se ajusta al tamaño de la figura y se ve detrás con la transparencia que elijas.
3. Elige la figura y sus medidas, o escríbela ("hexágono 20", "círculo 15 antihorario"): el Director decide cuál es.
4. **Ver cómo la dibuja:** simula el recorrido y las velocidades de cada rueda, sin mover el carro.
5. **Dibujar:** cada lado se pinta mientras el carro lo recorre. La línea azul delgada es el camino real (odometría del carro)
   y el contador dice cuántos lados van. **Parar el carro** lo detiene al instante.
6. Abajo está el **Monitor serie**: todo lo que imprime el carro y un campo para mandarle órdenes.
7. Cada conexión se guarda completa en `app/registros/<fecha>_<puerto>.txt` (mismo formato que `datos/`).
   Ese archivo es el que sirve para revisar un giro que salió mal.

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
| `Fallo encoder` al retroceder | El plumón no sube lo suficiente y frena el carro al ir hacia atrás: sube `ANGULO_ARRIBA` (prueba con `S`) |

## Pruebas

```bash
cd app
python -m pytest
```

Revisan el Builder y el Director, la simulación de los motores, la lectura del monitor serie y que al repetir
`datos/cuadrado_horario_01.txt` se pinten los cuatro lados.
