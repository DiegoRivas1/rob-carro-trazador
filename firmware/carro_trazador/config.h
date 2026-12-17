// Configuración del carro. Valores tomados de firmware/original/Robot.ino (carro.c).
#pragma once
#include <Arduino.h>

// ---- Pines -------------------------------------------------------------
// Encoders (del mensaje de arranque de carro.c): izquierda D2/D4, derecha D3/D7.
const byte encA[2] = {2, 3};   // canal A, con interrupción externa
const byte encB[2] = {4, 7};   // canal B, da el sentido
// L298N: ENA=5, ENB=6, IN1=12, IN2=11, IN3=10, IN4=8.
const byte pwm[2] = {5, 6};    // ENA (izquierda), ENB (derecha)
const byte in1[2] = {12, 10};
const byte in2[2] = {11, 8};
const byte PIN_SERVO = 13;     // pluma

// Prueba de avance en banco: D2/D4 negativo, D3/D7 positivo.
const int8_t SIGNO_ENCODER[2] = {-1, 1};
const int8_t SIGNO_MOTOR[2] = {1, 1};

// ---- Geometría -----------------------------------------------------------
// C = 4,3·π cm por vuelta; N = {1021, 1048} flancos ascendentes de A por vuelta.
const float CM_POR_PULSO[2] = {4.3f * PI / 1021, 4.3f * PI / 1048};
const float B = 13.5f;         // separación entre ruedas (cm)

// ---- Control ----------------------------------------------------------------
const float kp = 6.0f, ki = 12.0f, kd = 0.0f;
const float FF = 11.0f;        // avance directo: u = 11·ref + PID
// Robot.ino usaba 145 y 65. En los retrocesos del 17/12 la rueda izquierda se paró con 145:
// se deja más margen para que el integrador pueda empujarla.
const float PWM_MAX = 190.0f;
const float INTEGRAL_MAX = 100.0f;

// ---- Movimiento ------------------------------------------------------------------
const float V_CRUCERO = 5.0f;      // cm/s
const float V_FINAL = 3.4f;        // cm/s en el último tramo, como en el log
const float V_INICIO = 2.0f;       // cm/s al arrancar
const float RAMPA = 3.0f;          // cm/s²
const float ZONA_LENTA = 3.0f;     // cm antes del final
// Corte anticipado (Robot.ino): se apaga un poco antes porque el carro sigue por inercia.
const float CORTE_AVANCE = 0.15f;  // cm
const float CORTE_GIRO = 0.10f;    // cm de cada rueda (también en arcos)
const unsigned long PAUSA_TRAMO = 650;   // ms entre tramos
const unsigned long T_FRENO = 250;       // ms con freno antes de apagar salidas
const unsigned long T_SERVO = 700;       // ms para que la pluma termine de moverse
const unsigned long T_ENLACE = 850;      // ms sin '.' desde la PC => se detiene
const unsigned long T_FIGURA_MAX = 3600000UL;   // 1 h: un texto largo tarda
// Sin cable: con una figura guardada en la memoria (GUARDAR), al encender espera esto y arranca sola.
// Si en ese tiempo llega cualquier dato por el puerto serie (la página conectada), no arranca.
const unsigned long ESPERA_SIN_CABLE = 5000;

const byte ANGULO_ARRIBA = 30, ANGULO_ABAJO = 20;

// Distancia (cm) del centro entre las dos ruedas a la punta del plumón, medida en el sentido en que
// avanza el carro: positiva si el plumón va delante, negativa si va detrás. Con 0 no se compensa.
// Ajustado el 17/12 con la prueba de esquina: 18,7 cm, detrás. En cada esquina el carro levanta el plumón, retrocede, gira,
// avanza y lo vuelve a bajar: así la punta queda justo en la esquina.
const float D_PLUMA = -18.7f;
// Desplazamiento de costado (cm) de la punta respecto de la línea central del carro:
// positivo si queda a la izquierda (mirando hacia donde avanza), negativo a la derecha. MEDIR.
// Con 0 se supone el plumón centrado. Si no es 0, la maniobra de cada esquina lo corrige también.
const float L_PLUMA = 2.5f;    // ajustado con las pruebas de esquina del 17/12 (cuadrado y casa cerraron)

// Del suelo (Robot.ino): con referencias de ~2 cm/s las ruedas se paraban.
const float CORRECCION_DESFASE = 2.5f;   // frena la rueda adelantada en avances y giros
// Al arrancar cada paso, la rueda que todavía no se movió recibe un impulso que crece hasta PWM_MAX
// (antes duraba solo 250 ms y la rueda izquierda no lograba arrancar hacia atrás, registro 20261217-143322).
const unsigned long T_SIN_PULSOS = 1500; // ms sin pulsos con la rueda mandada a moverse => Fallo encoder
const float AVANCE_IMPULSO = 0.08f;      // cm: la ayuda se corta al moverse esto
const float IMPULSO_ATRAS = 92, IMPULSO_ADELANTE = 75, IMPULSO_RAMPA = 0.16f;  // PWM y PWM/ms
const unsigned long PERIODO_CONTROL = 25;  // ms
const unsigned long PERIODO_LOG = 100;     // ms
