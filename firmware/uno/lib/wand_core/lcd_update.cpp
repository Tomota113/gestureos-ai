#include "lcd_update.h"

namespace lcd_text {
Updater::Updater() {
  for (uint8_t row = 0; row < kRows; ++row)
    for (uint8_t column = 0; column < kColumns; ++column) wanted_[row][column] = ' ';
  invalidate();
}

void Updater::setTarget(const Frame& frame) {
  for (uint8_t column = 0; column < kColumns; ++column) {
    wanted_[0][column] = frame.top[column];
    wanted_[1][column] = frame.bottom[column];
  }
}

void Updater::invalidate() {
  for (uint8_t row = 0; row < kRows; ++row)
    for (uint8_t column = 0; column < kColumns; ++column) shown_[row][column] = 0;
  cursorRow_ = cursorColumn_ = kUnknown;
}

bool Updater::next(Write& write) const {
  for (uint8_t row = 0; row < kRows; ++row) {
    for (uint8_t column = 0; column < kColumns; ++column) {
      if (shown_[row][column] == wanted_[row][column]) continue;
      write.row = row;
      write.column = column;
      write.c = wanted_[row][column];
      write.moveCursor = row != cursorRow_ || column != cursorColumn_;
      return true;
    }
  }
  return false;
}

bool Updater::pending() const {
  Write write;
  return next(write);
}

void Updater::done(const Write& write) {
  shown_[write.row][write.column] = write.c;
  cursorRow_ = write.row;
  cursorColumn_ = write.column + 1;  // HD44780 auto-increment.
}
}  // namespace lcd_text
