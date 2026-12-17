#include <Arduino.h>
#include <util/atomic.h>

#include <Servo.h>
#include <avr/wdt.h>

// Conexiones de carro.c. Cada arreglo sigue el orden izquierda, derecha.
constexpr byte ENA=5, ENB=6, IN1=12, IN2=11, IN3=10, IN4=8;
constexpr byte C1_Izquierdo=2, C2_Izquierdo=4, C1_Derecho=3, C2_Derecho=7;
constexpr byte encA[]={C1_Izquierdo,C1_Derecho}; // verde
constexpr byte encB[]={C2_Izquierdo,C2_Derecho}; // amarillo
constexpr byte pwm[]={ENA,ENB}, in1[]={IN1,IN3}, in2[]={IN2,IN4};
constexpr bool cableadoConfirmado=true;
constexpr bool pruebaUnica=true; // Una orden por reinicio. T dibuja, Q recorre sin dibujar.
bool usada=false;
bool cuadrado=false;
bool dibujando=false;
byte tramo=0;
unsigned long contacto, inicioCuadrado;
long base[2];
unsigned long finFreno;
bool frenando=false;
constexpr bool leerEncoders=true;
constexpr byte pinServo=13, anguloArriba=30, anguloAbajo=20;
constexpr unsigned long tiempoServo=700;
Servo miServo;
unsigned long inicioServo;
bool moviendoServo=false;
char modo;
void pluma(byte angulo){
  if(!cableadoConfirmado || modo)return;
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE){
    if(!miServo.attached())miServo.attach(pinServo);
    miServo.write(angulo);
  }
  Serial.println(angulo==anguloArriba?F("PLUMA ARRIBA 30"):F("PLUMA ABAJO 20"));
  inicioServo=millis();
  moviendoServo=true;
}
// Prueba de avance en banco: D2/D4 negativo, D3/D7 positivo.
constexpr int signoEnc[]={-1,1}, signoMotor[]={1,1};
constexpr float N[]={1021,1048}, B=13.5f; // flancos ascendentes de A/vuelta y separación en cm
constexpr float C=4.3f*PI;
constexpr float kp=6, ki=12, kd=0; // inicio PI, ajustar experimentalmente
volatile long ticks[2];
// Diagnóstico de cambios de nivel en el puerto D del Uno, sin sumar signos.
volatile uint32_t cambios[4];
volatile byte anteriorD;
ISR(PCINT2_vect){
  byte actual=PIND, diferencia=actual^anteriorD;
  anteriorD=actual;
  if(diferencia & _BV(PD2)) ++cambios[0];
  if(diferencia & _BV(PD4)) ++cambios[1];
  if(diferencia & _BV(PD3)) ++cambios[2];
  if(diferencia & _BV(PD7)) ++cambios[3];
}
long previo[2];
void izquierda(){ticks[0]+=digitalRead(encB[0])?signoEnc[0]:-signoEnc[0];}
void derecha(){ticks[1]+=digitalRead(encB[1])?signoEnc[1]:-signoEnc[1];}
bool listo(){return leerEncoders && cableadoConfirmado && N[0]>0 && N[1]>0 && B>0;}
float x,y,h,vel[2],ref[2],integral[2],anterior[2],destX,destY,angulo;
unsigned long tiempo,inicio,ultimoPulso[2],registro;
int punto;
float limitar(float a,float b){return constrain(a,-b,b);}
float normal(float a){return atan2(sin(a),cos(a));}
void motor(byte i,int u){
  if(!cableadoConfirmado)return;
  u*=signoMotor[i];
  analogWrite(pwm[i],0);
  digitalWrite(in1[i],u>0); digitalWrite(in2[i],u<0);
  analogWrite(pwm[i],abs(u));
}
void parar(){
  modo=0;
  for(byte i=0;i<2;i++){motor(i,0); integral[i]=anterior[i]=ref[i]=0;}
}
void comenzarTramo(const long *n,unsigned long t){
  // La pose se conserva durante los ocho tramos, solo se renuevan los pulsos de origen.
  const int8_t vx[]={30,30,0,0}, vy[]={0,-30,-30,0};
  destX=vx[tramo/2]; destY=vy[tramo/2];
  modo=(tramo%2==0)?'A':'D';
  inicio=ultimoPulso[0]=ultimoPulso[1]=t;
  for(byte i=0;i<2;i++)base[i]=n[i];
  Serial.print(F("TRAMO "));Serial.print(tramo+1);Serial.println(modo=='A'?F(" avance"):F(" giro derecha"));
}
void finPrueba(const __FlashStringHelper *motivo,bool meta=false){
  if(cuadrado){
    if(!meta){cuadrado=false;Serial.println(F("CUADRADO ABORTADO"));}
    else ++tramo;
  }
  parar();
  if(dibujando){
    if(!cuadrado || tramo==8 || tramo%2)pluma(anguloArriba);
    else pluma(anguloAbajo);
    if(!cuadrado || tramo==8)dibujando=false;
  }
  // Ambos IN a LOW, EN alto brevemente para frenar el L298N.
  for(byte i=0;i<2;i++)analogWrite(pwm[i],255);
  finFreno=millis();frenando=true;
  Serial.println(motivo);
}
void pruebaRuedas(float dt,unsigned long t,const long *n){
  const bool giro=modo=='I'||modo=='D';
  const float meta=giro?PI*B/4.0f:30.0f;
  const float corte=meta-(giro?0.10f:0.15f);
  const int sentido[]={modo=='I'?-1:1,modo=='D'?-1:1};
  float cm[2];
  for(byte i=0;i<2;i++)cm[i]=sentido[i]*(n[i]-base[i])*C/N[i];
  if(t-inicio>=(giro?6000UL:10000UL) || dt>0.15f || fabs(cm[0]-cm[1])>2.0f){
    finPrueba(F("STOP tiempo o desvio"));return;
  }
  if(cm[0]>meta+0.8f || cm[1]>meta+0.8f){finPrueba(F("STOP limite"));return;}
  if(cm[0]>=corte && cm[1]>=corte){finPrueba(F("STOP meta"),true);return;}
  for(byte i=0;i<2;i++){
    if(cm[i]<-0.15f || cm[i]>meta+0.8f){
      finPrueba(F("STOP sentido o limite"));return;
    }
    if(cm[i]<corte && t-ultimoPulso[i]>=450){
      finPrueba(i==0 ? F("STOP sin pulsos izquierda") : F("STOP sin pulsos derecha"));return;
    }
    if(cm[i]>=corte){
      ref[i]=0;motor(i,0);analogWrite(pwm[i],255);continue;
    }
    // Limitar la velocidad base antes de corregir el desfase entre ruedas.
    float baseCm=1.8f*(meta-cm[i]);
    float rampa=2.0f+0.003f*(t-inicio);
    float crucero=min(5.0f,rampa);
    // En suelo las ruedas se detuvieron con referencias de unos 2 cm/s.
    // Mantener la rampa de arranque y la corrección de la rueda adelantada.
    float minimo=min(3.4f,crucero);
    float v=constrain(baseCm,minimo,crucero);
    float ventaja=max(0.0f,cm[i]-cm[1-i]);
    float corregida=v-2.5f*ventaja;
    ref[i]=constrain(corregida,0.0f,5.0f);
    if(ref[i]<0.15f){
      motor(i,0);integral[i]=anterior[i]=0;ultimoPulso[i]=t;
      continue;
    }
    ref[i]*=sentido[i];
    float error=sentido[i]*(ref[i]-vel[i]);
    integral[i]=limitar(integral[i]+ki*error*dt,65);
    float u=11*fabs(ref[i])+kp*error+integral[i]+kd*(error-anterior[i])/dt;
    anterior[i]=error;
    // Rampa breve para vencer la fricción al girar. Cada rueda deja
    // de recibir ayuda al recorrer 0,08 cm o al cumplirse 250 ms.
    if(giro && t-inicio<250 && cm[i]<0.08f){
      float impulso=(sentido[i]<0?92.0f:75.0f)+0.16f*(t-inicio);
      u=max(u,impulso);
    }
    motor(i,sentido[i]*(int)constrain(u,0.0f,110.0f));
  }
}
void objetivo(){
  if(modo=='Q'){
    const int8_t xx[]={30,30,0,0}, yy[]={0,-30,-30,0};
    destX=xx[punto]; destY=yy[punto];
  }else if(modo=='C'){
    float a=(punto+1)*TWO_PI/48;
    destX=10*sin(a); destY=10*(1-cos(a));
  }else if(modo=='P'){
    const int8_t xx[]={2,2,8,4,7,0,-7,-4,-8,-2,-2,0};
    const byte yy[]={0,4,4,11,11,22,11,11,4,4,0,0};
    destX=xx[punto]; destY=yy[punto];
  }
}
void iniciar(char c){
  if(!listo()){Serial.println(F("BLOQUEADO: comprobar pines, N y B"));return;}
  if(modo)return;
  x=y=h=destX=destY=0;
  modo=c; punto=0; inicio=ultimoPulso[0]=ultimoPulso[1]=millis();
  if(c=='A')destX=30;
  if(c=='R')destX=-15;
  angulo=c=='I'?HALF_PI:(pruebaUnica?-HALF_PI:-PI/4);
  objetivo();
}
void control(float dt,unsigned long t){
  if(t-inicio>90000UL){parar();Serial.println(F("Tiempo excedido"));return;}
  float v=0,w=0;
  bool giro=modo=='I'||modo=='D';
  float dx=destX-x,dy=destY-y,d=hypot(dx,dy);
  float e=giro?normal(angulo-h):normal(atan2(dy,dx)-h-(modo=='R'?PI:0));
  if(giro?fabs(e)<0.025:d<(modo=='C' && punto<47?0.85:0.35)){
    int total=modo=='Q'?4:modo=='C'?48:modo=='P'?12:1;
    if(++punto>=total){parar();Serial.println(F("Fin"));return;}
    objetivo();
    for(byte i=0;i<2;i++){motor(i,0); integral[i]=anterior[i]=ref[i]=0; ultimoPulso[i]=t;}
    return;
  }
  if(!giro && fabs(e)<0.3)v=min(5.0f,1.8f*d)*(modo=='R'?-1:1);
  w=limitar(3*e,0.9);
  ref[0]=v-B*w/2; ref[1]=v+B*w/2; // cm/s en la periferia
  for(byte i=0;i<2;i++){
    if(fabs(ref[i])<0.15){motor(i,0);integral[i]=0;ultimoPulso[i]=t;continue;}
    if((t-ultimoPulso[i]>700 && fabs(ref[i])>0.6) || (vel[i]*ref[i]<-2 && anterior[i]*ref[i]>0 && fabs(vel[i])>3)){
      parar();Serial.println(F("Fallo encoder o sentido"));return;
    }
    float error=ref[i]-vel[i];
    integral[i]=limitar(integral[i]+ki*error*dt,65);
    float u=11*ref[i]+kp*error+integral[i]+kd*(error-anterior[i])/dt;
    anterior[i]=error;
    motor(i,u*ref[i]>0?(int)limitar(u,145):0);
  }
}
void setup(){
  wdt_disable();
  Serial.begin(115200);
  if(pruebaUnica)Serial.println(F("CUADRADO30 HORARIO detenido | A I D Q T"));
  Serial.println(F("carro.c | L298N detenido | encoders D2/D4 D3/D7 | servo D13"));
  Serial.print(F("Separacion (cm) = ")); Serial.println(B);
  // Incluso durante la calibración, mantener el L298N detenido como en carro.c.
  for(byte i=0;i<2;i++){
    pinMode(pwm[i],OUTPUT); analogWrite(pwm[i],0);
    pinMode(in1[i],OUTPUT); digitalWrite(in1[i],LOW);
    pinMode(in2[i],OUTPUT); digitalWrite(in2[i],LOW);
  }
  if(leerEncoders){
    for(byte i=0;i<2;i++){pinMode(encA[i],INPUT_PULLUP);pinMode(encB[i],INPUT_PULLUP);}
    if(!cableadoConfirmado){
      anteriorD=PIND;
      PCMSK2=_BV(PD2)|_BV(PD4)|_BV(PD3)|_BV(PD7);
      PCICR |= _BV(PCIE2);
    }
    attachInterrupt(digitalPinToInterrupt(encA[0]),izquierda,RISING);
    attachInterrupt(digitalPinToInterrupt(encA[1]),derecha,RISING);
  }
  Serial.println(F("ms,nL,nR,x,y,theta,metaX,metaY,refL,refR,vL,vR,errorL,errorR"));
  if(!cableadoConfirmado)Serial.println(F("Motores bloqueados. Z reinicia pulsos D2-D4 y D3-D7."));
  if(pruebaUnica && cableadoConfirmado)pluma(anguloArriba);
  tiempo=millis();
  if(pruebaUnica)wdt_enable(WDTO_500MS);
}
void loop(){
  static char orden;
  if(pruebaUnica)wdt_reset();
  if(frenando && millis()-finFreno>=250){
    parar();frenando=false;Serial.println(F("SALIDAS OFF"));
  }
  if(moviendoServo && millis()-inicioServo>=tiempoServo)moviendoServo=false;
  while(Serial.available()){
    char c=Serial.read();
    if(c=='!'){
      cuadrado=false;parar();orden=0;usada=true;frenando=false;
      if(dibujando){pluma(anguloArriba);dibujando=false;}
      return;
    }
    if(pruebaUnica){
      if(c=='?' && !modo && !usada && listo())Serial.println(F("CUADRADO30 HORARIO disponible T20 U30"));
      if(c=='.' && cuadrado)contacto=millis();
      if((c=='A'||c=='I'||c=='D'||c=='Q'||c=='T') && !usada && listo()){orden=c;usada=true;}
      continue;
    }
    if(!modo && (c=='U'||c=='L'))pluma(c=='U'?anguloArriba:anguloAbajo);
    if(c=='Z'&&!modo){
      ATOMIC_BLOCK(ATOMIC_RESTORESTATE){ticks[0]=ticks[1]=0; for(auto &v:cambios)v=0;}
      previo[0]=previo[1]=0;x=y=h=0;
    }
    if(!modo && !frenando && !moviendoServo && c && strchr("ARIDQCP",c))orden=c;
  }
  unsigned long t=millis();
  if(t-tiempo<(pruebaUnica?25:50))return;
  float dt=(t-tiempo)*0.001f;tiempo=t;
  long n[2];
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE){n[0]=ticks[0];n[1]=ticks[1];}
  for(byte i=0;i<2;i++){
    long dn=n[i]-previo[i];previo[i]=n[i];
    if(dn)ultimoPulso[i]=t;
    vel[i]=N[i]>0?C*dn/N[i]/dt:0;
  }
  if(listo()){
    float ds=(vel[1]+vel[0])*dt/2,dh=(vel[1]-vel[0])*dt/B;
    x+=ds*cos(h+dh/2);y+=ds*sin(h+dh/2);h=normal(h+dh);
  }
  if(orden){
    for(byte i=0;i<2;i++)base[i]=n[i];
    if(pruebaUnica && (orden=='Q'||orden=='T')){
      cuadrado=true;tramo=0;x=y=h=0;
      contacto=inicioCuadrado=t;
      dibujando=orden=='T';
      if(dibujando){
        finFreno=t;
        pluma(anguloAbajo);
      }else comenzarTramo(n,t);
    }else if(!moviendoServo)iniciar(orden);
    orden=0;
  }
  if(cuadrado && (t-contacto>850 || t-inicioCuadrado>72000UL)){
    finPrueba(F("STOP enlace o tiempo total"));
  }
  if(cuadrado && !modo && !frenando && !moviendoServo && t-finFreno>=(tramo%2?1500UL:650UL)){
    if(fabs(vel[0])>0.1f || fabs(vel[1])>0.1f){
      finPrueba(F("STOP movimiento en pausa"));
    }else if(tramo==8){
      cuadrado=false;Serial.println(F("CUADRADO FIN"));
    }else comenzarTramo(n,t);
  }
  if(modo=='A'||modo=='I'||(pruebaUnica && modo=='D'))pruebaRuedas(dt,t,n);
  else if(modo)control(dt,t);
  if(t-registro>=(pruebaUnica?100:200)){
    static unsigned long informe;
    if(!cableadoConfirmado && t-informe>=1000){
      informe=t;
      uint32_t copia[4];
      ATOMIC_BLOCK(ATOMIC_RESTORESTATE){for(byte i=0;i<4;i++)copia[i]=cambios[i];}
      const byte canales[]={2,4,3,7};
      Serial.print(F("# pin=nivel/cambios"));
      for(byte i=0;i<4;i++){
        Serial.print(F(" D"));Serial.print(canales[i]);Serial.print('=');
        Serial.print(digitalRead(canales[i]));Serial.print('/');Serial.print(copia[i]);
      }
      Serial.println();
    }
    registro=t;Serial.print(t);
    for(byte i=0;i<2;i++){Serial.print(',');Serial.print(n[i]);}
    float datos[]={x,y,h,destX,destY,ref[0],ref[1],vel[0],vel[1],ref[0]-vel[0],ref[1]-vel[1]};
    for(float a:datos){Serial.print(',');Serial.print(a,3);}
    Serial.println();
  }
}

