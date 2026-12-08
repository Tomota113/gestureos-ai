// Native (host) tests of the hardware-independent Uno core.
// Built and run by tests/test_firmware_core.py. With "--emit" it prints
// reference frames that the Python parser must accept (cross-language check).
#include <stdio.h>
#include <string.h>

#include "gyro_calibration.h"
#include "lcd_text.h"
#include "lcd_update.h"
#include "wand_protocol.h"

static int failures = 0;
#define CHECK(cond)                                                   \
  do {                                                                \
    if (!(cond)) {                                                    \
      ++failures;                                                     \
      fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
    }                                                                 \
  } while (0)

using wand::CommandType;

static void testCrc() {
  CHECK(wand::crc32("123456789", 9) == 0xCBF43926u);
  // Incremental computation equals one-shot computation.
  CHECK(wand::crc32("6789", 4, wand::crc32("12345", 5)) == 0xCBF43926u);
}

static void testSealAndData() {
  char buffer[wand::kMaxFrameLength];
  strcpy(buffer, "S,boot");
  CHECK(wand::seal(buffer, 6, sizeof(buffer)) == 16);
  CHECK(strncmp(buffer, "S,boot*", 7) == 0 && buffer[15] == '\n');
  char tiny[12] = "S,boot";
  CHECK(wand::seal(tiny, 6, sizeof(tiny)) == 0);

  const int16_t accel[3] = {-32768, 0, 8192};
  const int32_t gyro[3] = {-32800, 5, 32767};
  const size_t length = wand::formatData(buffer, sizeof(buffer), 65535, 4294967295u,
                                         accel, gyro, 9);
  const char* body = "D,65535,4294967295,-32768,0,8192,-32800,5,32767,9";
  CHECK(length == strlen(body) + 10);
  CHECK(strncmp(buffer, body, strlen(body)) == 0);
  CHECK(length < wand::kMaxFrameLength);
}

static void testCommands() {
  wand::Command c = wand::parseCommand("G,12,3");
  CHECK(c.type == CommandType::Show && c.id == 12 && strcmp(c.text, "3") == 0);
  c = wand::parseCommand("G,65535,INCONNU");
  CHECK(c.type == CommandType::Show && c.id == 65535 && strcmp(c.text, "INCONNU") == 0);
  c = wand::parseCommand("G,1,a,b");  // Text may contain commas.
  CHECK(c.type == CommandType::Show && strcmp(c.text, "a,b") == 0);
  c = wand::parseCommand("G,1,0123456789ABCDEF");
  CHECK(c.type == CommandType::Show && strlen(c.text) == 16);
  CHECK(wand::parseCommand("G,1,0123456789ABCDEFG").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,65536,x").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,1,").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,,x").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,a,x").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,000001,x").type == CommandType::Invalid);
  CHECK(wand::parseCommand("G,1").type == CommandType::Invalid);
  c = wand::parseCommand("P,7");
  CHECK(c.type == CommandType::Ping && c.id == 7);
  CHECK(wand::parseCommand("P,7,x").type == CommandType::Invalid);
  CHECK(wand::parseCommand("P,").type == CommandType::Invalid);
  CHECK(wand::parseCommand("C").type == CommandType::Calibrate);
  CHECK(wand::parseCommand("CX").type == CommandType::Invalid);
  CHECK(wand::parseCommand("").type == CommandType::Invalid);
  CHECK(wand::parseCommand("X,1").type == CommandType::Invalid);
}

static void testLineReader() {
  wand::LineReader reader;
  const char* input = "P,1\r\n";
  bool complete = false;
  for (const char* p = input; *p; ++p) complete = reader.feed(*p);
  CHECK(complete && strcmp(reader.line(), "P,1") == 0 && !reader.overflowed());

  for (int i = 0; i < 40; ++i) CHECK(!reader.feed('A'));
  CHECK(reader.feed('\n') && reader.overflowed());
  for (const char* p = "C\n"; *p; ++p) complete = reader.feed(*p);
  CHECK(complete && strcmp(reader.line(), "C") == 0 && !reader.overflowed());

  reader.feed('G');
  reader.feed('\x01');
  CHECK(reader.feed('\n') && reader.overflowed());
}

static void testCalibration() {
  wand::GyroCalibration calibration;
  const int16_t still[3] = {10, -5, 3};
  for (int i = 0; i < wand::GyroCalibration::kSamples - 1; ++i) CHECK(!calibration.add(still));
  CHECK(calibration.add(still) && calibration.complete() && calibration.still());
  int16_t offsets[3];
  calibration.offsets(offsets);
  CHECK(offsets[0] == 10 && offsets[1] == -5 && offsets[2] == 3);

  // Mean -0.5 rounds away from zero; one axis spread above the limit.
  calibration.reset();
  for (int i = 0; i < wand::GyroCalibration::kSamples; ++i) {
    const int16_t sample[3] = {static_cast<int16_t>(i % 2 ? 0 : -1), 0,
                               static_cast<int16_t>(i == 0 ? 65 : 0)};
    calibration.add(sample);
  }
  calibration.offsets(offsets);
  CHECK(offsets[0] == -1 && offsets[1] == 0 && !calibration.still());

  calibration.reset();
  CHECK(!calibration.complete());
}

static void testLcd() {
  lcd_text::Frame f = lcd_text::render(lcd_text::Screen::Result, "3");
  CHECK(strcmp(f.top, "MAGIC WAND IA   ") == 0);
  CHECK(strcmp(f.bottom, "3               ") == 0);
  f = lcd_text::render(lcd_text::Screen::Result, "0123456789ABCDEFXYZ");
  CHECK(strcmp(f.bottom, "0123456789ABCDEF") == 0);
  f = lcd_text::render(lcd_text::Screen::Result, "a~b\\c");
  CHECK(strcmp(f.bottom, "a?b?c           ") == 0);
  f = lcd_text::render(lcd_text::Screen::Result, nullptr);
  CHECK(strcmp(f.bottom, "                ") == 0);
  const lcd_text::Screen all[] = {lcd_text::Screen::Boot, lcd_text::Screen::Calibrating,
                                  lcd_text::Screen::CalibrationRetry, lcd_text::Screen::Ready,
                                  lcd_text::Screen::SensorError};
  for (lcd_text::Screen screen : all) {
    f = lcd_text::render(screen);
    CHECK(strlen(f.top) == 16 && strlen(f.bottom) == 16);
  }
}

// HD44780 seen as text + cursor (auto-increment), to check the updater.
struct FakeLcd {
  char text[2][17] = {"????????????????", "????????????????"};
  int row = -1;
  int column = -1;
  int cursorMoves = 0;
  void apply(const lcd_text::Write& write) {
    if (write.moveCursor) {
      row = write.row;
      column = write.column;
      ++cursorMoves;
    }
    CHECK(row == write.row && column == write.column);  // Never writes at a stale cursor.
    text[row][column++] = write.c;
  }
  void clear() {
    memset(text, ' ', sizeof(text));
    text[0][16] = text[1][16] = '\0';
    row = column = 0;
  }
};

// Applies at most `limit` pending writes; returns how many were made.
static int flush(lcd_text::Updater& updater, FakeLcd& lcd, int limit = 100) {
  lcd_text::Write write;
  int writes = 0;
  while (writes < limit && updater.next(write)) {
    lcd.apply(write);
    updater.done(write);
    ++writes;
  }
  return writes;
}

static void testLcdUpdater() {
  FakeLcd lcd;
  lcd_text::Updater updater;
  updater.setTarget(lcd_text::render(lcd_text::Screen::Ready));
  CHECK(updater.pending());
  CHECK(flush(updater, lcd) == 32);  // Unknown screen: everything written.
  CHECK(lcd.cursorMoves == 2);
  CHECK(strcmp(lcd.text[0], "MAGIC WAND IA   ") == 0);
  CHECK(strcmp(lcd.text[1], "PRET - TRACEZ   ") == 0);
  CHECK(!updater.pending());

  updater.setTarget(lcd_text::render(lcd_text::Screen::Result, "CHIFFRE : 3"));
  CHECK(flush(updater, lcd) < 16);  // Top row unchanged; only differing characters.
  CHECK(strcmp(lcd.text[0], "MAGIC WAND IA   ") == 0);
  CHECK(strcmp(lcd.text[1], "CHIFFRE : 3     ") == 0);

  // Update split over several sample periods, target replaced mid-way.
  updater.setTarget(lcd_text::render(lcd_text::Screen::Result, "INCONNU"));
  CHECK(flush(updater, lcd, 2) == 2);
  updater.setTarget(lcd_text::render(lcd_text::Screen::Result, "CHIFFRE : 8"));
  while (flush(updater, lcd, 3) > 0) {
  }
  CHECK(strcmp(lcd.text[1], "CHIFFRE : 8     ") == 0);

  // After an LCD re-initialisation (screen cleared) everything is rewritten.
  updater.invalidate();
  lcd.clear();
  CHECK(flush(updater, lcd) == 32);
  CHECK(strcmp(lcd.text[0], "MAGIC WAND IA   ") == 0);
  CHECK(strcmp(lcd.text[1], "CHIFFRE : 8     ") == 0);
}

int main(int argc, char** argv) {
  if (argc > 1 && strcmp(argv[1], "--emit") == 0) {
    char buffer[wand::kMaxFrameLength];
    const int16_t accel[3] = {120, -340, 8190};
    const int32_t gyro[3] = {-16, 1640, -32800};
    if (wand::formatData(buffer, sizeof(buffer), 7, 123456789u, accel, gyro, 32))
      fputs(buffer, stdout);
    strcpy(buffer, "H,mw1,100,8192,164,-12,7,30,ok");
    if (wand::seal(buffer, strlen(buffer), sizeof(buffer))) fputs(buffer, stdout);
    return 0;
  }
  testCrc();
  testSealAndData();
  testCommands();
  testLineReader();
  testCalibration();
  testLcd();
  testLcdUpdater();
  if (failures) {
    fprintf(stderr, "%d check(s) failed\n", failures);
    return 1;
  }
  puts("wand_core native tests: OK");
  return 0;
}
