#pragma once
// Incremental LCD refresh, hardware independent. An I2C LCD needs ~0.65 ms
// per character (a row ~11 ms, more than the 10 ms sample period), so the
// screen is updated one character at a time between samples, only where it
// differs from the wanted frame.
#include <stdint.h>

#include "lcd_text.h"

namespace lcd_text {
struct Write {
  uint8_t row;
  uint8_t column;
  char c;
  bool moveCursor;  // The cursor is not at (row, column): set it first.
};

class Updater {
 public:
  Updater();
  void setTarget(const Frame& frame);
  // The screen content and cursor become unknown (after an LCD init or error).
  void invalidate();
  // Next character to write; false when the screen shows the target.
  bool next(Write& write) const;
  bool pending() const;
  // Records that `write` reached the LCD (the cursor then moves right).
  void done(const Write& write);

 private:
  static constexpr uint8_t kRows = 2;
  static constexpr uint8_t kUnknown = 0xFF;
  char wanted_[kRows][kColumns];
  char shown_[kRows][kColumns];  // 0 = unknown.
  uint8_t cursorRow_;
  uint8_t cursorColumn_;
};
}  // namespace lcd_text
