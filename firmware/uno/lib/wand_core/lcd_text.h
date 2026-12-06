#pragma once
// LCD 16x2 screen contents, hardware independent (adapted from the ESP32 lcd_ui).
#include <stddef.h>

namespace lcd_text {
constexpr size_t kColumns = 16;

struct Frame {
  char top[kColumns + 1];
  char bottom[kColumns + 1];
};

enum class Screen { Boot, Calibrating, CalibrationRetry, Ready, Result, SensorError };

// `detail` is only used by Screen::Result (the text sent by the PC).
Frame render(Screen screen, const char* detail = nullptr);
}  // namespace lcd_text
