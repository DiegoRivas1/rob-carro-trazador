// Dibujos compuestos: varias figuras simples separadas, con el plumón arriba entre una y otra.
//
// Un dibujo es una lista de operaciones en cm (para lado = 30; las posiciones se escalan con lado / 30,
// el radio del círculo no, porque no puede bajar de |D_PLUMA|):
//   SALTO x y    ir a (x, y) con el plumón arriba
//   TRAZO x y    ir a (x, y) dibujando
//   RUMBO g      girar en el sitio hasta mirar a g grados (0 = hacia +x)
//   CIRCULO r    círculo horario de radio r desde donde está, mirando a +x (centro r más abajo)
// Igual que el texto, los tramos se generan uno por uno. La misma lista está en app/trazador/dibujos.py.
#pragma once
#include <Arduino.h>
#include <avr/pgmspace.h>
#include "figuras.h"

enum OpDibujo : uint8_t { SALTO = 0, TRAZO = 1, RUMBO = 2, CIRCULO = 3, FIN_DIBUJO = 9 };
struct Op { uint8_t op; float x, y; };

// Casa de 30 cm con techo, puerta y sol (opción A del 17/12).
const Op CASA_SOL[] PROGMEM = {
  {TRAZO, 30, 0}, {TRAZO, 30, 30}, {TRAZO, 15, 56}, {TRAZO, 0, 30}, {TRAZO, 0, 0},   // paredes y techo
  {SALTO, 0, 30}, {TRAZO, 30, 30},                                                  // línea del techo
  {SALTO, 11.25f, 0}, {TRAZO, 11.25f, 13.5f}, {TRAZO, 18.75f, 13.5f}, {TRAZO, 18.75f, 0},  // puerta
  {SALTO, 60, 80}, {RUMBO, 0, 0}, {CIRCULO, 20, 0},                                 // sol
  {FIN_DIBUJO, 0, 0}};

class GeneradorDibujo {
 public:
  bool preparar(const Op* ops, float lado) {
    if (lado <= 0) return false;
    ops_ = ops; escala_ = lado / 30; reiniciar();
    return true;
  }
  void reiniciar() { i_ = nCola_ = iCola_ = 0; px_ = py_ = ph_ = 0; }

  bool siguiente(Tramo& t) {
    while (iCola_ == nCola_) {
      iCola_ = nCola_ = 0;
      Op o; memcpy_P(&o, ops_ + i_, sizeof(Op));
      if (o.op == FIN_DIBUJO) return false;
      i_++;
      if (o.op == RUMBO) { girarA(radians(o.x)); continue; }
      if (o.op == CIRCULO) {
        cola_[nCola_++] = {ARCO, o.x, -TWO_PI};   // vuelve al mismo punto y rumbo
        continue;
      }
      float x = o.x * escala_, y = o.y * escala_;
      float dx = x - px_, dy = y - py_, dist = sqrt(dx * dx + dy * dy);
      if (dist < 0.05f) continue;
      girarA(atan2(dy, dx));
      cola_[nCola_++] = {o.op == TRAZO ? AVANCE : MOVER, dist, 0};
      px_ = x; py_ = y;
    }
    t = cola_[iCola_++];
    return true;
  }

 private:
  // Encola el giro para mirar a 'rumbo' (dos mitades si pasa de 135°, igual que el texto).
  void girarA(float rumbo) {
    float giro = rumbo - ph_;
    while (giro > PI) giro -= TWO_PI;
    while (giro < -PI) giro += TWO_PI;
    if (fabs(giro) > PI - 0.001f) giro = PI;
    if (fabs(giro) > 0.01f) {
      if (fabs(giro) > 2.36f) { cola_[nCola_++] = {GIRO, giro / 2, 0}; cola_[nCola_++] = {GIRO, giro / 2, 0}; }
      else cola_[nCola_++] = {GIRO, giro, 0};
    }
    ph_ = rumbo;
  }
  const Op* ops_;
  float escala_, px_, py_, ph_;
  uint8_t i_, nCola_, iCola_;
  Tramo cola_[3];
};
