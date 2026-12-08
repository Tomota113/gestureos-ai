#include "i2c_bus.h"

#include <Wire.h>

namespace {
// True if an external pull-up pulls the line high: discharge it, release it
// without the internal pull-up, read it 5 us later. A floating, unconnected
// line stays low that briefly. The line is never driven high (write LOW
// before switching to OUTPUT).
bool hasExternalPullup(uint8_t pin) {
  pinMode(pin, INPUT);
  digitalWrite(pin, LOW);
  pinMode(pin, OUTPUT);
  delayMicroseconds(10);
  pinMode(pin, INPUT);
  delayMicroseconds(5);
  return digitalRead(pin) == HIGH;
}

// The MPU6050 is not reset with the Uno: a reset in the middle of a read
// (opening the serial port does it) can leave it driving SDA low, waiting for
// the clocks of the byte it was sending. Seen on the real board: the sensor
// stayed silent for ~10 s after such resets. Clock SCL until SDA is released,
// then send a STOP. Lines are only pulled low, never driven high.
void recoverBus() {
  pinMode(SDA, INPUT_PULLUP);
  pinMode(SCL, INPUT_PULLUP);
  delayMicroseconds(10);
  for (uint8_t i = 0; i < 18 && digitalRead(SDA) == LOW; ++i) {
    digitalWrite(SCL, LOW);  // Pull-up off, then pull the line low.
    pinMode(SCL, OUTPUT);
    delayMicroseconds(5);
    pinMode(SCL, INPUT_PULLUP);
    delayMicroseconds(5);
  }
  if (digitalRead(SDA) == LOW || digitalRead(SCL) == LOW) return;  // Left to the probe.
  digitalWrite(SDA, LOW);  // STOP: SDA rises while SCL is high.
  pinMode(SDA, OUTPUT);
  delayMicroseconds(5);
  pinMode(SDA, INPUT_PULLUP);
  delayMicroseconds(5);
}
}  // namespace

void startI2cBus() {
  recoverBus();
  Wire.begin();
  Wire.setClock(100000);  // PCF8574 (LCD backpack) maximum.
  Wire.setWireTimeout(3000, true);  // Never hang the loop on a stuck bus.
}

char probeI2cLine(uint8_t pin) {
  pinMode(pin, INPUT_PULLUP);
  delayMicroseconds(10);
  if (digitalRead(pin) == LOW) return 'l';
  return hasExternalPullup(pin) ? '1' : '0';
}
