#pragma once
// HD44780 16x2 LCD behind a PCF8574 I2C backpack (the common "LCD 1602 I2C"
// module), standard wiring of the expander: P0=RS, P1=RW, P2=E, P3=backlight,
// P4-P7=D4-D7. Every call reports I2C failures instead of ignoring them.
#include <Arduino.h>

class LcdI2c {
 public:
  // Finds the backpack (0x27, 0x3F, then 0x20-0x26 and 0x38-0x3E) and
  // initialises the display: about 60 ms when found. Wire must be started.
  bool begin();
  bool ready() const { return address_ != 0; }
  uint8_t address() const { return address_; }
  // After a failed write: the LCD is considered absent until begin() succeeds.
  void lost() { address_ = 0; }
  bool setCursor(uint8_t row, uint8_t column);
  bool write(char c);

 private:
  uint8_t address_ = 0;
  bool send(uint8_t value, bool character);
  bool sendNibble(uint8_t highNibble);
};
