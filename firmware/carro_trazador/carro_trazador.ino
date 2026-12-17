// carro_trazador: carro diferencial (L298N + 2 encoders) que dibuja figuras con una pluma en servo.
//
// Parte de carro.c (Robot.ino, en el historial del repo): mismo control PID por rueda, misma odometría,
// mismo log CSV y los mismos mensajes (TRAMO, STOP meta, SALIDAS OFF), así la app de la PC lee los dos.
// Lo nuevo: la figura ya no está fija como "CUADRADO30"; la arma el Director con el FiguraBuilder.
//
// Órdenes por el puerto serie (115200, una por línea):
//   FIG CUADRADO 30 H     dibuja (también TRIANGULO, RECTANGULO a b, CIRCULO r, POLIGONO n lado, ESTRELLA)
//   FIG CASASOL 30        casa de 30 cm con techo y puerta, y un sol (círculo de radio 20): piezas separadas
//   FIG PINO 30           silueta de un pino de 30 cm de alto, un solo contorno con rectas
//   FIG TEXTO ROBOTICA 12 escribe en mayúsculas con rectas (letras A B C I O R T), 12 cm de alto
//   FIG GIRO 90 H         prueba suelta: solo gira 90° (para calibrar B); con D_PLUMA la punta gira en su sitio
//   FIG RECTA 30          prueba suelta: solo avanza 30 cm (para calibrar los cm por pulso)
//   .                     latido de la PC; sin latido por 850 ms el carro se detiene
//   !                     parada inmediata
//   U / L                 pluma arriba / abajo (en reposo)
//   Z                     reinicia la odometría (en reposo)
//   ?                     responde LISTO
//   GUARDAR FIG CUADRADO 20 H   guarda la figura en la EEPROM: al encender sin cable la dibuja sola tras 5 s
//   BORRAR / MEMORIA      borra la figura guardada / dice cuál es
//   S45                   mueve el servo a 45° (para encontrar ANGULO_ARRIBA y ANGULO_ABAJO)
#include <EEPROM.h>
#include <Servo.h>
#include <avr/wdt.h>
#include <util/atomic.h>
#include "config.h"
#include "figuras.h"
#include "texto.h"
#include "dibujos.h"

volatile long ticks[2];
Servo servo;

Figura figura;
uint8_t tramo;            // tramo de la figura (lo que dibuja la punta del plumón)
uint8_t sub;              // sub-paso dentro del tramo
uint16_t nPaso;           // número de paso del carro
GeneradorTexto generador; // para FIG TEXTO: los tramos se generan uno por uno
bool esTexto;
GeneradorDibujo dibujo;   // para FIG CASASOL: casa con sol, piezas separadas
bool esDibujo;
Tramo actual;             // tramo de la figura en curso
bool hayActual;
// Un paso es lo que hace el centro entre las ruedas: un tramo de la figura, o una maniobra
// con el plumón arriba para dejar la punta en la esquina (ver D_PLUMA en config.h).
struct Paso { Tramo t; bool abajo; };
Paso paso;
bool plumaAbajo;
enum Estado : uint8_t { REPOSO, MOVIENDO_PLUMA, MOVIENDO, FRENANDO, PAUSA };
Estado estado = REPOSO;

long base[2], previo[2];
float ref[2], vel[2], integral[2], anterior[2], vObjetivo;
float x, y, h;
unsigned long tiempo, registro, marca, contacto, inicioFigura, inicioTramo, ultimoPulso[2];
float recorrido[2];       // cm de cada rueda en el tramo actual
char linea[40]; uint8_t largo;
// Figura guardada en la EEPROM: byte 0 = MARCA_EEPROM, desde el 1 la orden ("CUADRADO 20 H").
const byte MARCA_EEPROM = 0xA7;
char guardada[34];
bool sinCable;            // dibujando la figura guardada, sin la PC: no se exige el latido
bool esperandoArranque;   // cuenta regresiva de ESPERA_SIN_CABLE
unsigned long inicioEspera;

void izquierda() { ticks[0] += (digitalRead(encB[0]) ? 1 : -1) * SIGNO_ENCODER[0]; }
void derecha()   { ticks[1] += (digitalRead(encB[1]) ? 1 : -1) * SIGNO_ENCODER[1]; }

float limitar(float v, float m) { return v > m ? m : (v < -m ? -m : v); }
float normal(float a) { while (a > PI) a -= TWO_PI; while (a < -PI) a += TWO_PI; return a; }
float signo(float v) { return v < 0 ? -1.0f : 1.0f; }

void motor(byte i, int u) {
  u *= SIGNO_MOTOR[i];
  digitalWrite(in1[i], u > 0); digitalWrite(in2[i], u < 0);
  analogWrite(pwm[i], abs(u));
}
// Freno como en Robot.ino: ambos IN en LOW y EN alto. Con IN1 = IN2 = HIGH la rueda izquierda
// salía disparada hacia adelante a ~22 cm/s al terminar los giros horarios (registro 20261217-134555).
void frenar() {
  for (byte i = 0; i < 2; i++) { ref[i] = integral[i] = 0; digitalWrite(in1[i], LOW); digitalWrite(in2[i], LOW); analogWrite(pwm[i], 255); }
}
void parar() {
  for (byte i = 0; i < 2; i++) { ref[i] = integral[i] = 0; analogWrite(pwm[i], 0); digitalWrite(in1[i], LOW); digitalWrite(in2[i], LOW); }
}
void pluma(bool abajo) {
  plumaAbajo = abajo;
  servo.write(abajo ? ANGULO_ABAJO : ANGULO_ARRIBA);
  Serial.println(abajo ? F("PLUMA ABAJO") : F("PLUMA ARRIBA"));
}

void terminar(const __FlashStringHelper* motivo) {
  parar(); if (plumaAbajo) pluma(false); estado = REPOSO; sinCable = false;
  Serial.println(motivo);
}

// ---- Tramos ------------------------------------------------------------------
const char* nombreTramo(const Tramo& t) {
  if (t.tipo == AVANCE) return t.a < 0 ? "retroceso" : "avance";
  float giro = t.tipo == GIRO ? t.a : t.b;
  if (t.tipo == GIRO) return giro < 0 ? "giro derecha" : "giro izquierda";
  return giro < 0 ? "arco derecha" : "arco izquierda";
}

// ---- Compensación del plumón adelantado --------------------------------------
uint8_t subpasos(const Tramo& f) {
  if (f.tipo == GIRO && (D_PLUMA != 0 || L_PLUMA != 0)) return 3;
  if (f.tipo == ARCO && D_PLUMA != 0) return 7;   // alinear (3), arco, volver al rumbo (3)
  return 1;
}

// Maniobra de esquina para la punta en (a, l) respecto del eje (a hacia adelante, l a la izquierda):
// mover s1 en el rumbo actual, girar θ y mover s2 en el rumbo nuevo deja la punta donde estaba.
// s1·h + s2·h' = a(h − h') + l(n − n'). Con l = 0 y 90°: s1 = a, s2 = −a.
void maniobra(float th, float& s1, float& s2) {
  float c = cos(th), sn = sin(th);
  float vx = D_PLUMA * (1 - c) + L_PLUMA * sn, vy = -D_PLUMA * sn + L_PLUMA * (1 - c);
  if (fabs(sn) < 1e-3f) { s1 = vx; s2 = 0; return; }   // giro de 180° o 360° (solo pruebas)
  s2 = vy / sn; s1 = vx - s2 * c;
}
// Radio del eje para que la punta vaya por el radio R (b < 0: arco a la derecha).
float radioEje(float R, float b) { return sqrt(R * R - D_PLUMA * D_PLUMA) + (b < 0 ? -L_PLUMA : L_PLUMA); }

// Paso del carro para (tramo, sub). Avance: igual, plumón abajo. Arco de radio R: el centro de las
// ruedas va por un radio √(R² − d²) y la punta, a d del eje, queda sobre el radio R. Giro, con el
// plumón arriba: mover d (retroceder si el plumón va detrás), girar y deshacer ese movimiento.
// Tramos de la figura, uno por uno: de la lista de la figura o del generador de texto.
void reiniciarFuente() { tramo = 0; if (esTexto) generador.reiniciar(); if (esDibujo) dibujo.reiniciar(); }
bool siguienteTramo(Tramo& t) {
  if (esTexto) return generador.siguiente(t);
  if (esDibujo) return dibujo.siguiente(t);
  if (tramo >= figura.n) return false;
  t = figura.tramos[tramo++];
  return true;
}

// Giro θ con la maniobra de esquina: k = 0 mover s1, k = 1 girar, k = 2 mover s2 (plumón arriba).
Paso pasoGiro(float th, uint8_t k) {
  if (k == 1) return {{GIRO, th, 0}, false};
  float s1, s2; maniobra(th, s1, s2);
  return {{AVANCE, k == 0 ? s1 : s2, 0}, false};
}
// Con el plumón a D_PLUMA del eje, para que la punta salga tangente al arco (y el centro quede donde se
// quiere) el carro tiene que mirar φ = atan2(±D, √(R² − D²)) respecto del rumbo del dibujo.
float alinearArco(const Tramo& f) { return atan2(f.b < 0 ? D_PLUMA : -D_PLUMA, sqrt(f.a * f.a - D_PLUMA * D_PLUMA)); }

Paso calcularPaso() {
  const Tramo& f = actual;
  if (f.tipo == MOVER) return {{AVANCE, f.a, 0}, false};
  if (f.tipo == AVANCE) return {f, true};
  if (f.tipo == ARCO) {
    if (subpasos(f) == 1 || sub == 3) return {{ARCO, radioEje(f.a, f.b), f.b}, true};
    return sub < 3 ? pasoGiro(alinearArco(f), sub) : pasoGiro(-alinearArco(f), sub - 4);
  }
  if (subpasos(f) == 1) return {f, false};
  return pasoGiro(f.a, sub);
}
uint16_t totalPasos() {
  uint16_t s = 0; Tramo t;
  reiniciarFuente();
  while (siguienteTramo(t)) s += subpasos(t);
  reiniciarFuente();
  return s;
}

void comenzarTramo(const long n[2], unsigned long t);
// Prepara el paso siguiente: primero mueve el plumón si hace falta, luego arranca.
void prepararPaso(const long n[2], unsigned long t) {
  if (!hayActual) { terminar(F("FIGURA FIN")); return; }
  paso = calcularPaso();
  if (paso.abajo != plumaAbajo) { pluma(paso.abajo); marca = t; estado = MOVIENDO_PLUMA; }
  else comenzarTramo(n, t);
}
void avanzarPaso() { nPaso++; if (++sub >= subpasos(actual)) { sub = 0; hayActual = siguienteTramo(actual); } }

void comenzarTramo(const long n[2], unsigned long t) {
  base[0] = n[0]; base[1] = n[1];
  for (byte i = 0; i < 2; i++) { integral[i] = 0; anterior[i] = 0; ultimoPulso[i] = t; }
  vObjetivo = V_INICIO; inicioTramo = t; recorrido[0] = recorrido[1] = 0;
  estado = MOVIENDO;
  Serial.print(F("TRAMO ")); Serial.print(nPaso + 1); Serial.print(' ');
  Serial.println(nombreTramo(paso.t));
}

// Calcula las referencias de rueda del tramo y avisa si ya llegó.
bool referencias(const long n[2], float dt) {
  const Tramo& t = paso.t;
  float dL = (n[0] - base[0]) * CM_POR_PULSO[0];
  float dR = (n[1] - base[1]) * CM_POR_PULSO[1];
  recorrido[0] = dL; recorrido[1] = dR;
  float falta;                      // cm que le quedan a la rueda o al centro
  float kL, kR;                     // reparto de velocidad entre ruedas
  if (t.tipo == AVANCE) {
    falta = fabs(t.a) - fabs((dL + dR) / 2);
    kL = kR = signo(t.a);
  } else if (t.tipo == GIRO) {
    float girado = (dR - dL) / B;
    falta = (fabs(t.a) - fabs(girado)) * B / 2;
    kL = -signo(t.a); kR = signo(t.a);
  } else {                          // ARCO de radio t.a, ángulo t.b
    float girado = (dR - dL) / B;
    falta = (fabs(t.b) - fabs(girado)) * t.a;
    float r = B / (2 * t.a);
    kL = t.b > 0 ? 1 - r : 1 + r;   // antihorario: la derecha va más rápido
    kR = t.b > 0 ? 1 + r : 1 - r;
  }
  if (falta <= (t.tipo == AVANCE ? CORTE_AVANCE : CORTE_GIRO)) return true;
  float destino = falta < ZONA_LENTA ? V_FINAL : V_CRUCERO;
  vObjetivo = vObjetivo < destino ? min(destino, vObjetivo + RAMPA * dt) : destino;
  ref[0] = vObjetivo * kL; ref[1] = vObjetivo * kR;
  if (t.tipo != ARCO) {             // como en Robot.ino: frenar la rueda que va adelantada
    float ventaja = fabs(dL) - fabs(dR);
    byte adelantada = ventaja > 0 ? 0 : 1;
    float m = max(0.0f, vObjetivo - CORRECCION_DESFASE * fabs(ventaja));
    ref[adelantada] = m * signo(ref[adelantada]);
  }
  return false;
}

// Mismo PID por rueda de control() en Robot.ino.
void control(float dt, unsigned long t) {
  for (byte i = 0; i < 2; i++) {
    if (fabs(ref[i]) < 0.15) { motor(i, 0); integral[i] = 0; ultimoPulso[i] = t; continue; }
    if (t - ultimoPulso[i] > T_SIN_PULSOS && fabs(ref[i]) > 0.6) { terminar(F("Fallo encoder o sentido")); return; }
    float error = ref[i] - vel[i];
    integral[i] = limitar(integral[i] + ki * error * dt, INTEGRAL_MAX);
    float u = FF * ref[i] + kp * error + integral[i] + kd * (error - anterior[i]) / dt;
    anterior[i] = error;
    // Impulso breve para vencer la fricción al arrancar (de Robot.ino, ahora en todos los pasos).
    if (fabs(recorrido[i]) < AVANCE_IMPULSO) {
      float impulso = (ref[i] < 0 ? IMPULSO_ATRAS : IMPULSO_ADELANTE) + IMPULSO_RAMPA * (t - inicioTramo);
      u = signo(ref[i]) * max(fabs(u), impulso);
    }
    motor(i, u * ref[i] > 0 ? (int)limitar(u, PWM_MAX) : 0);
  }
}

// ---- Órdenes -----------------------------------------------------------------
// Arma la figura de una orden ("CUADRADO 20 H") sin tocar la cadena. false si no sirve.
bool armarFigura(const char* orden) {
  char copia[sizeof(guardada)];
  strncpy(copia, orden, sizeof(copia) - 1); copia[sizeof(copia) - 1] = 0;
  esDibujo = false;
  if (!strncmp(copia, "CASASOL ", 8)) {   // CASASOL 30: casa de 30 cm con techo, puerta y sol de radio 20
    esTexto = false;
    esDibujo = dibujo.preparar(CASA_SOL, atof(copia + 8));
    if (!esDibujo) { Serial.println(F("ERROR casasol: falta el lado en cm")); return false; }
    if (20 <= fabs(D_PLUMA)) { Serial.println(F("ERROR el radio debe ser mayor que la distancia al plumon")); esDibujo = false; return false; }
    strncpy(figura.nombre, "CASASOL", sizeof(figura.nombre)); figura.n = 0;
    return true;
  }
  if (!strncmp(copia, "PINO ", 5)) {    // PINO 30: silueta de 30 cm de alto
    esTexto = generador.prepararPino(atof(copia + 5));
    if (!esTexto) { Serial.println(F("ERROR pino: falta el alto en cm")); return false; }
    strncpy(figura.nombre, "PINO", sizeof(figura.nombre)); figura.n = 0;
    return true;
  }
  esTexto = !strncmp(copia, "TEXTO ", 6);
  if (esTexto) {                       // TEXTO ROBOTICA 12
    char* palabra = strtok(copia + 6, " ");
    char* alto = strtok(nullptr, " ");
    if (!palabra || !alto || !generador.preparar(palabra, atof(alto))) {
      Serial.println(F("ERROR texto: letras A B C I O R T, hasta 10, y la altura en cm")); return false;
    }
    strncpy(figura.nombre, "TEXTO", sizeof(figura.nombre)); figura.n = 0;
    return true;
  }
  if (!Director::desdeOrden(copia, figura)) { Serial.println(F("ERROR figura")); return false; }
  for (uint8_t i = 0; i < figura.n; i++)
    if (figura.tramos[i].tipo == ARCO && (figura.tramos[i].a <= fabs(D_PLUMA) || radioEje(figura.tramos[i].a, figura.tramos[i].b) <= 1)) {
      Serial.println(F("ERROR el radio debe ser mayor que la distancia al plumon")); return false;
    }
  return true;
}

void iniciarFigura(const char* orden, unsigned long t) {
  if (!armarFigura(orden)) return;
  Serial.print(F("FIGURA ")); Serial.print(figura.nombre); Serial.print(' '); Serial.println(totalPasos());
  sub = nPaso = 0; x = y = h = 0;
  reiniciarFuente();
  hayActual = siguienteTramo(actual);
  contacto = inicioFigura = marca = t;
  long n[2];
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { n[0] = ticks[0]; n[1] = ticks[1]; }
  prepararPaso(n, t);
}

void leerMemoria() {
  guardada[0] = 0;
  if (EEPROM.read(0) != MARCA_EEPROM) return;
  for (uint8_t i = 0; i < sizeof(guardada) - 1; i++) { guardada[i] = EEPROM.read(1 + i); if (!guardada[i]) break; }
  guardada[sizeof(guardada) - 1] = 0;
}
void decirMemoria() {
  if (guardada[0]) { Serial.print(F("MEMORIA FIG ")); Serial.println(guardada); }
  else Serial.println(F("MEMORIA vacia"));
}

void ordenLinea(unsigned long t) {
  linea[largo] = 0;
  for (uint8_t i = 0; i < largo; i++) linea[i] = toupper(linea[i]);
  if (estado != REPOSO) { largo = 0; return; }
  if (!strncmp(linea, "FIG ", 4)) {
    iniciarFigura(linea + 4, t);
  } else if (!strncmp(linea, "GUARDAR FIG ", 12)) {
    const char* orden = linea + 12;
    if (strlen(orden) >= sizeof(guardada)) Serial.println(F("ERROR orden muy larga"));
    else if (armarFigura(orden)) {
      EEPROM.update(0, MARCA_EEPROM);
      for (uint8_t i = 0; i <= strlen(orden); i++) EEPROM.update(1 + i, orden[i]);
      leerMemoria();
      Serial.print(F("GUARDADA FIG ")); Serial.println(guardada);
    }
  } else if (!strcmp(linea, "BORRAR")) {
    EEPROM.update(0, 0); leerMemoria(); Serial.println(F("MEMORIA BORRADA"));
  } else if (!strcmp(linea, "MEMORIA")) {
    decirMemoria();
  } else if (largo == 1) {
    char c = linea[0];
    if (c == 'U' || c == 'L') pluma(c == 'L');
    else if (c == 'Z') { ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { ticks[0] = ticks[1] = 0; } previo[0] = previo[1] = 0; x = y = h = 0; }
    else if (c == '?') Serial.println(F("LISTO carro_trazador v1"));
  } else if (linea[0] == 'S' && largo > 1) {   // S45: mover el servo a 45° para buscar el ángulo de la pluma
    int a = atoi(linea + 1);
    if (a >= 0 && a <= 180) { servo.write(a); Serial.print(F("SERVO ")); Serial.println(a); }
  }
  largo = 0;
}

void leerSerie(unsigned long t) {
  while (Serial.available()) {
    char c = Serial.read();
    if (esperandoArranque) { esperandoArranque = false; Serial.println(F("MEMORIA no arranca: hay conexion")); }
    if (c == '!') { if (estado != REPOSO) terminar(F("STOP usuario")); largo = 0; continue; }
    if (c == '.') { contacto = t; continue; }
    if (c == '\n' || c == '\r') { if (largo) ordenLinea(t); continue; }
    if (largo < sizeof(linea) - 1) linea[largo++] = c;
  }
}

// ---- Arduino ----------------------------------------------------------------------
void setup() {
  wdt_disable();
  Serial.begin(115200);
  for (byte i = 0; i < 2; i++) {
    pinMode(pwm[i], OUTPUT); analogWrite(pwm[i], 0);
    pinMode(in1[i], OUTPUT); digitalWrite(in1[i], LOW);
    pinMode(in2[i], OUTPUT); digitalWrite(in2[i], LOW);
    pinMode(encA[i], INPUT_PULLUP); pinMode(encB[i], INPUT_PULLUP);
  }
  attachInterrupt(digitalPinToInterrupt(encA[0]), izquierda, RISING);
  attachInterrupt(digitalPinToInterrupt(encA[1]), derecha, RISING);
  servo.attach(PIN_SERVO); pluma(false);
  Serial.println(F("carro_trazador v1 | FIG CUADRADO TRIANGULO RECTANGULO CIRCULO POLIGONO ESTRELLA CASA CASASOL PINO TEXTO RECTA GIRO ESQUINA"));
  Serial.print(F("Separacion (cm) = ")); Serial.println(B);
  Serial.print(F("Pluma (cm) = ")); Serial.println(D_PLUMA);
  Serial.print(F("Pluma lateral (cm) = ")); Serial.println(L_PLUMA);
  Serial.println(F("ms,nL,nR,x,y,theta,metaX,metaY,refL,refR,vL,vR,errorL,errorR"));
  tiempo = millis();
  leerMemoria();
  decirMemoria();
  if (guardada[0]) { esperandoArranque = true; inicioEspera = millis(); Serial.println(F("MEMORIA arranca sola en 5 s si no hay conexion")); }
  wdt_enable(WDTO_500MS);
}

void loop() {
  wdt_reset();
  unsigned long t = millis();
  leerSerie(t);
  if (t - tiempo < PERIODO_CONTROL) return;
  float dt = (t - tiempo) * 0.001f; tiempo = t;

  long n[2];
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { n[0] = ticks[0]; n[1] = ticks[1]; }
  float d[2];
  for (byte i = 0; i < 2; i++) {
    long dn = n[i] - previo[i]; previo[i] = n[i];
    if (dn) ultimoPulso[i] = t;
    d[i] = dn * CM_POR_PULSO[i];
    vel[i] = d[i] / dt;
  }
  float ds = (d[0] + d[1]) / 2, dh = (d[1] - d[0]) / B;
  x += ds * cos(h + dh / 2); y += ds * sin(h + dh / 2); h = normal(h + dh);

  bool activa = estado != REPOSO;
  if (esperandoArranque && t - inicioEspera >= ESPERA_SIN_CABLE) {
    esperandoArranque = false;
    if (estado == REPOSO) { Serial.println(F("SIN CABLE arranca")); iniciarFigura(guardada, t); sinCable = estado != REPOSO; }
  }
  if (activa && !sinCable && t - contacto > T_ENLACE) terminar(F("STOP enlace"));
  else if (activa && t - inicioFigura > T_FIGURA_MAX) terminar(F("STOP tiempo total"));

  switch (estado) {
    case MOVIENDO_PLUMA:
      if (t - marca >= T_SERVO) comenzarTramo(n, t);
      break;
    case MOVIENDO:
      if (referencias(n, dt)) { frenar(); marca = t; estado = FRENANDO; Serial.println(F("STOP meta")); }
      else control(dt, t);
      break;
    case FRENANDO:
      if (t - marca >= T_FRENO) { parar(); marca = t; estado = PAUSA; Serial.println(F("SALIDAS OFF")); }
      break;
    case PAUSA:
      if (t - marca < PAUSA_TRAMO) break;
      if (fabs(vel[0]) > 0.1f || fabs(vel[1]) > 0.1f) { terminar(F("STOP movimiento en pausa")); break; }
      avanzarPaso();
      prepararPaso(n, t);
      break;
    default: break;
  }

  if (t - registro >= PERIODO_LOG) {
    registro = t; Serial.print(t);
    for (byte i = 0; i < 2; i++) { Serial.print(','); Serial.print(n[i]); }
    float datos[] = {x, y, h, 0, 0, ref[0], ref[1], vel[0], vel[1], ref[0] - vel[0], ref[1] - vel[1]};
    for (float a : datos) { Serial.print(','); Serial.print(a, 3); }
    Serial.println();
  }
}
