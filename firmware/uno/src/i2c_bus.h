#pragma once
// I2C bus on A4 (SDA) / A5 (SCL), shared by the MPU6050 and the LCD backpack.
#include <Arduino.h>

// Frees a stuck bus, then starts Wire at 100 kHz with a 3 ms timeout.
// Safe to call again: each sensor retry restarts the bus this way.
void startI2cBus();

// State of a bus line while Wire is stopped: 'l' held low despite the internal
// pull-up (a device or a short to GND), '1' external pull-up seen (a module is
// connected on that line), '0' none (line floating, wire not connected).
char probeI2cLine(uint8_t pin);
