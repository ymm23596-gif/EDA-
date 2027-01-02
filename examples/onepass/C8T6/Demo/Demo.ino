// Arduino C8T6 / STM32duino
#include <Arduino.h>
constexpr uint32_t LED_PIN=PB0, KEY_PIN=PA0, INTERVAL=500;
uint32_t last;
bool lit=false;
void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  pinMode(KEY_PIN, INPUT_PULLUP);
  last=millis();
}
void loop() {
  const uint32_t now=millis();
  uint32_t steps=(now-last)/INTERVAL; last+=steps*INTERVAL; if(steps&1) lit=!lit;
  digitalWrite(LED_PIN, lit ? HIGH : LOW);
}
