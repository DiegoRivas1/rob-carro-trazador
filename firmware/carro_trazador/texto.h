// Texto en mayúsculas con líneas rectas.
//
// Cada letra es una lista de puntos en una grilla de 4 de ancho por 6 de alto (unidad = altura / 6).
// Un punto con TRAZO se une al anterior con el plumón abajo; uno con SALTO se alcanza con el plumón
// arriba. Cada letra ocupa 6 unidades (4 de letra y 2 de espacio). El primer punto de cada letra es un
// salto. La misma tipografía está en app/trazador/texto.py; una prueba comprueba que coinciden.
//
// Los tramos se generan uno por uno (no caben todos en la memoria del Uno): girar hacia el punto
// siguiente y avanzar hasta él. Un giro de más de 135° se parte en dos mitades, porque la maniobra del
// plumón no puede corregir el lado (L_PLUMA) en un giro de 180°.
#pragma once
#include <Arduino.h>
#include <avr/pgmspace.h>
#include "figuras.h"

#define P(x, y) (uint8_t)(0x80 | ((x) << 4) | (y))   // trazo hasta (x, y)
#define S(x, y) (uint8_t)(((x) << 4) | (y))          // salto hasta (x, y)
const uint8_t FIN_LETRA = 0xFF;

const uint8_t LETRA_A[] PROGMEM = {S(0, 0), P(2, 6), P(4, 0), S(3, 3), P(1, 3), FIN_LETRA};
const uint8_t LETRA_B[] PROGMEM = {S(0, 0), P(0, 6), P(3, 6), P(4, 5), P(4, 4), P(3, 3), P(4, 2), P(4, 1), P(3, 0), P(0, 0), S(0, 3), P(3, 3), FIN_LETRA};
const uint8_t LETRA_C[] PROGMEM = {S(4, 5), P(3, 6), P(1, 6), P(0, 5), P(0, 1), P(1, 0), P(3, 0), P(4, 1), FIN_LETRA};
const uint8_t LETRA_I[] PROGMEM = {S(2, 0), P(2, 6), FIN_LETRA};
const uint8_t LETRA_O[] PROGMEM = {S(1, 0), P(0, 1), P(0, 5), P(1, 6), P(3, 6), P(4, 5), P(4, 1), P(3, 0), P(1, 0), FIN_LETRA};
const uint8_t LETRA_R[] PROGMEM = {S(0, 0), P(0, 6), P(3, 6), P(4, 5), P(4, 4), P(3, 3), P(0, 3), S(2, 3), P(4, 0), FIN_LETRA};
const uint8_t LETRA_T[] PROGMEM = {S(2, 0), P(2, 6), P(0, 6), P(4, 6), FIN_LETRA};

// Silueta de un pino en una grilla de 6 × 12 (unidad = alto / 12): tronco y tres pisos de ramas, un solo
// contorno cerrado. Se dibuja con el mismo generador, como si fuera una letra '^'.
const uint8_t FORMA_PINO[] PROGMEM = {S(2, 0), P(4, 0), P(4, 2), P(6, 2), P(4, 5), P(5, 5), P(4, 8), P(5, 8), P(3, 12),
                                      P(1, 8), P(2, 8), P(1, 5), P(2, 5), P(0, 2), P(2, 2), P(2, 0), FIN_LETRA};

inline const uint8_t* letraDe(char c) {
  switch (c) {
    case 'A': return LETRA_A; case 'B': return LETRA_B; case 'C': return LETRA_C; case 'I': return LETRA_I;
    case 'O': return LETRA_O; case 'R': return LETRA_R; case 'T': return LETRA_T;
    case '^': return FORMA_PINO;
    default: return nullptr;
  }
}
const char LETRAS_TEXTO[] = "ABCIORT";
const uint8_t MAX_TEXTO = 10;

class GeneradorTexto {
 public:
  // "ROBOTICA", 12 cm de alto. false si alguna letra no está en la tipografía.
  // Pino de 'alto' cm: la forma '^' con unidad alto / 12.
  bool prepararPino(float alto) {
    if (alto <= 0) return false;
    texto_[0] = '^'; texto_[1] = 0; unidad_ = alto / 12; reiniciar();
    return true;
  }
  bool preparar(const char* palabra, float altura) {
    uint8_t n = 0;
    for (; palabra[n] && n < MAX_TEXTO; n++) if (palabra[n] == '^' || (palabra[n] != ' ' && !letraDe(palabra[n]))) return false;
    if (n == 0 || palabra[n] || altura <= 0) return false;
    strncpy(texto_, palabra, MAX_TEXTO); texto_[MAX_TEXTO] = 0;
    unidad_ = altura / 6;
    reiniciar();
    return true;
  }
  void reiniciar() { letra_ = punto_ = nCola_ = iCola_ = 0; px_ = py_ = ph_ = 0; }

  bool siguiente(Tramo& t) {
    while (iCola_ == nCola_) {
      iCola_ = nCola_ = 0;
      char c = texto_[letra_];
      if (!c) return false;
      const uint8_t* l = letraDe(c);
      uint8_t cod = l ? pgm_read_byte(l + punto_) : FIN_LETRA;
      if (cod == FIN_LETRA) { letra_++; punto_ = 0; continue; }
      punto_++;
      float x = (letra_ * 6 + ((cod >> 4) & 7)) * unidad_, y = (cod & 15) * unidad_;
      float dx = x - px_, dy = y - py_, dist = sqrt(dx * dx + dy * dy);
      if (dist < 0.05f) continue;
      float rumbo = atan2(dy, dx), giro = rumbo - ph_;
      while (giro > PI) giro -= TWO_PI;
      while (giro < -PI) giro += TWO_PI;
      if (fabs(giro) > PI - 0.001f) giro = PI;   // media vuelta: siempre a la izquierda (igual que texto.py)
      if (fabs(giro) > 0.01f) {
        if (fabs(giro) > 2.36f) { cola_[nCola_++] = {GIRO, giro / 2, 0}; cola_[nCola_++] = {GIRO, giro / 2, 0}; }
        else cola_[nCola_++] = {GIRO, giro, 0};
      }
      cola_[nCola_++] = {(cod & 0x80) ? AVANCE : MOVER, dist, 0};
      px_ = x; py_ = y; ph_ = rumbo;
    }
    t = cola_[iCola_++];
    return true;
  }

  const char* texto() const { return texto_; }

 private:
  char texto_[MAX_TEXTO + 1];
  float unidad_, px_, py_, ph_;
  uint8_t letra_, punto_, nCola_, iCola_;
  Tramo cola_[3];
};
