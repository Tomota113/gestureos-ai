#include "lcd_text.h"

namespace lcd_text {
namespace {
// Pads with spaces so a write fully replaces the previous row (no lcd.clear()).
void fillRow(char (&target)[kColumns + 1], const char* source) {
  for (size_t i = 0; i < kColumns; ++i) target[i] = ' ';
  target[kColumns] = '\0';
  if (!source) return;
  for (size_t i = 0; i < kColumns && source[i]; ++i) {
    unsigned char c = static_cast<unsigned char>(source[i]);
    // '\' and '~' are not ASCII glyphs in the HD44780 A00 ROM.
    if (c < 32 || c > 125 || c == '\\') c = '?';
    target[i] = static_cast<char>(c);
  }
}
}  // namespace

Frame render(Screen screen, const char* detail) {
  Frame frame{};
  switch (screen) {
    case Screen::Boot:
      fillRow(frame.top, "MAGIC WAND IA");
      fillRow(frame.bottom, "DEMARRAGE...");
      break;
    case Screen::Calibrating:
      fillRow(frame.top, "CALIBRATION");
      fillRow(frame.bottom, "NE PAS BOUGER");
      break;
    case Screen::CalibrationRetry:
      fillRow(frame.top, "CALIBRATION");
      fillRow(frame.bottom, "BOUGE: REPRISE");
      break;
    case Screen::Ready:
      fillRow(frame.top, "MAGIC WAND IA");
      fillRow(frame.bottom, "PRET - TRACEZ");
      break;
    case Screen::Result:
      fillRow(frame.top, "MAGIC WAND IA");
      fillRow(frame.bottom, detail);
      break;
    case Screen::SensorError:
    default:
      fillRow(frame.top, "ERREUR CAPTEUR");
      fillRow(frame.bottom, "VERIF. CABLAGE");
      break;
  }
  return frame;
}
}  // namespace lcd_text
