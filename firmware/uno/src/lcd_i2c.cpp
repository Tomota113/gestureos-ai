#include "lcd_i2c.h"

#include <Wire.h>

namespace {
constexpr uint8_t kRs = 0x01;
constexpr uint8_t kEnable = 0x04;
constexpr uint8_t kBacklight = 0x08;

bool acknowledges(uint8_t address) {
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}

// Nibble on P4-P7 with an enable pulse: data set, E high, E low. Each byte
// takes ~90 us on the bus, far above the HD44780 timing minimums.
void queuePulse(uint8_t bits) {
  Wire.write(bits);
  Wire.write(bits | kEnable);
  Wire.write(bits);
}
}  // namespace

bool LcdI2c::sendNibble(uint8_t highNibble) {
  Wire.beginTransmission(address_);
  queuePulse((highNibble & 0xF0) | kBacklight);
  return Wire.endTransmission() == 0;
}

bool LcdI2c::send(uint8_t value, bool character) {
  const uint8_t flags = kBacklight | (character ? kRs : 0);
  Wire.beginTransmission(address_);  // Both nibbles in one transmission (~0.65 ms).
  queuePulse((value & 0xF0) | flags);
  queuePulse(static_cast<uint8_t>(value << 4) | flags);
  return Wire.endTransmission() == 0;
}

bool LcdI2c::begin() {
  address_ = 0;
  const uint8_t candidates[] = {0x27, 0x3F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
                                0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E};
  for (uint8_t candidate : candidates) {
    if (acknowledges(candidate)) {
      address_ = candidate;
      break;
    }
  }
  if (address_ == 0) return false;
  // HD44780 initialisation by instruction (datasheet figure 24): works from
  // any state, including a 4-bit interface left out of nibble sync.
  delay(50);
  bool ok = sendNibble(0x30);
  delayMicroseconds(4500);
  ok = ok && sendNibble(0x30);
  delayMicroseconds(4500);
  ok = ok && sendNibble(0x30);
  delayMicroseconds(150);
  ok = ok && sendNibble(0x20);              // 4-bit interface.
  ok = ok && send(0x28, false);             // 2 lines, 5x8 font.
  ok = ok && send(0x0C, false);             // Display on, no cursor.
  ok = ok && send(0x01, false);             // Clear.
  delay(2);
  ok = ok && send(0x06, false);             // Left to right, no shift.
  if (!ok) address_ = 0;
  return ok;
}

bool LcdI2c::setCursor(uint8_t row, uint8_t column) {
  return send(0x80 | static_cast<uint8_t>(column + (row ? 0x40 : 0)), false);
}

bool LcdI2c::write(char c) {
  return send(static_cast<uint8_t>(c), true);
}
