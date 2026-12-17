// Figuras con patrón Builder.
//
//   Tramo          un movimiento: avanzar, girar en el sitio o recorrer un arco
//   Figura         la lista de tramos (el "producto")
//   FiguraBuilder  arma la figura paso a paso: .avanzar(30).girar(90)...
//   Director       decide qué figura es a partir de la orden ("CUADRADO 30 H",
//                  "CIRCULO 15", "POLIGONO 6 20") y le dice al builder cómo armarla
//
// El mismo diseño está en Python (app/trazador/figuras.py) para que la PC sepa qué
// tramos va a recorrer el carro. Si agregas una figura aquí, agrégala allá también.
#pragma once
#include <Arduino.h>
#include <string.h>
#include <stdlib.h>

// MOVER: avanzar con el plumón arriba (para pasar de una letra o un trazo a otro).
enum TipoTramo : uint8_t { AVANCE = 0, GIRO = 1, ARCO = 2, MOVER = 3 };

struct Tramo {
  TipoTramo tipo;
  float a;   // AVANCE: cm. GIRO: radianes (+ antihorario). ARCO: radio en cm
  float b;   // ARCO: radianes (+ antihorario). Sin uso en los otros
};

const uint8_t MAX_TRAMOS = 24;

struct Figura {
  char nombre[12];
  Tramo tramos[MAX_TRAMOS];
  uint8_t n;
};

class FiguraBuilder {
 public:
  FiguraBuilder() { reiniciar(); }

  FiguraBuilder& reiniciar() {
    f_.n = 0; f_.nombre[0] = 0; sentido_ = -1; desborde_ = false;
    return *this;
  }
  FiguraBuilder& nombre(const char* n) {
    strncpy(f_.nombre, n, sizeof(f_.nombre) - 1); f_.nombre[sizeof(f_.nombre) - 1] = 0;
    return *this;
  }
  // Horario: los giros van a la derecha (ángulo negativo).
  FiguraBuilder& horario(bool h) { sentido_ = h ? -1 : 1; return *this; }
  FiguraBuilder& avanzar(float cm) { return agregar(AVANCE, cm, 0); }
  // grados positivos = en el sentido elegido con horario()
  FiguraBuilder& girar(float grados) { return agregar(GIRO, sentido_ * radians(grados), 0); }
  FiguraBuilder& arco(float radio, float grados) { return agregar(ARCO, radio, sentido_ * radians(grados)); }

  // Devuelve false si la figura no entra en MAX_TRAMOS o quedó vacía.
  bool construir(Figura& salida) {
    if (desborde_ || f_.n == 0) return false;
    salida = f_;
    return true;
  }

 private:
  FiguraBuilder& agregar(TipoTramo t, float a, float b) {
    if (f_.n >= MAX_TRAMOS) { desborde_ = true; return *this; }
    f_.tramos[f_.n++] = {t, a, b};
    return *this;
  }
  Figura f_;
  int8_t sentido_;
  bool desborde_;
};

namespace Director {

inline void poligono(FiguraBuilder& b, uint8_t lados, float lado) {
  for (uint8_t i = 0; i < lados; i++) b.avanzar(lado).girar(360.0f / lados);
}
inline void cuadrado(FiguraBuilder& b, float lado) { poligono(b, 4, lado); }
inline void triangulo(FiguraBuilder& b, float lado) { poligono(b, 3, lado); }
inline void rectangulo(FiguraBuilder& b, float ancho, float alto) {
  for (uint8_t i = 0; i < 2; i++) b.avanzar(ancho).girar(90).avanzar(alto).girar(90);
}
inline void circulo(FiguraBuilder& b, float radio) { b.arco(radio, 360); }
// Casa: el cuadrado y, sobre su primer lado, un techo de triángulo equilátero, en un solo trazo.
// Lados: techo-base, pared, piso, pared, y luego las dos aguas del techo (giros de 30° y 120°).
inline void casa(FiguraBuilder& b, float lado) {
  b.avanzar(lado).girar(90).avanzar(lado).girar(90).avanzar(lado).girar(90).avanzar(lado)
   .girar(30).avanzar(lado).girar(120).avanzar(lado);
}
inline void estrella(FiguraBuilder& b, float lado) {
  for (uint8_t i = 0; i < 5; i++) b.avanzar(lado).girar(144);
}

// Orden: "<FIGURA> <p1> [p2] [H|A]". H = horario (por defecto), A = antihorario.
//   CUADRADO 30 | TRIANGULO 25 | RECTANGULO 30 20 | CIRCULO 15 | POLIGONO 6 20 | ESTRELLA 25 | CASA 15
//   Pruebas sueltas: RECTA 30 | GIRO 90 | ESQUINA 10 (lado, giro de 90°, lado: para calibrar el plumón)
// Modifica la línea (usa strtok). Devuelve false si no reconoce la orden o los números.
inline bool desdeOrden(char* linea, Figura& salida) {
  char* tok[5]; uint8_t n = 0;
  for (char* t = strtok(linea, " ,"); t && n < 5; t = strtok(nullptr, " ,")) tok[n++] = t;
  if (n < 2) return false;
  bool horario = true;
  if (n >= 3 && (strcmp(tok[n - 1], "A") == 0 || strcmp(tok[n - 1], "H") == 0)) {
    horario = tok[n - 1][0] == 'H'; n--;
  }
  float p1 = atof(tok[1]), p2 = n >= 3 ? atof(tok[2]) : 0;
  if (p1 <= 0) return false;

  FiguraBuilder b;
  b.horario(horario).nombre(tok[0]);
  const char* f = tok[0];
  if (!strcmp(f, "CUADRADO")) cuadrado(b, p1);
  else if (!strcmp(f, "TRIANGULO")) triangulo(b, p1);
  else if (!strcmp(f, "CIRCULO")) circulo(b, p1);
  else if (!strcmp(f, "ESTRELLA")) estrella(b, p1);
  else if (!strcmp(f, "CASA")) casa(b, p1);
  else if (!strcmp(f, "RECTA")) b.avanzar(p1);
  else if (!strcmp(f, "GIRO")) b.girar(p1);
  else if (!strcmp(f, "ESQUINA")) b.avanzar(p1).girar(90).avanzar(p1);
  else if (!strcmp(f, "RECTANGULO")) { if (p2 <= 0) return false; rectangulo(b, p1, p2); }
  else if (!strcmp(f, "POLIGONO")) {
    uint8_t lados = (uint8_t)p1;
    if (lados < 3 || lados > 10 || p2 <= 0) return false;
    poligono(b, lados, p2);
  } else return false;
  return b.construir(salida);
}

}  // namespace Director
