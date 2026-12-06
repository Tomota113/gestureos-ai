// Magic Wand IA - Arduino Uno: MPU6050 acquisition + LCD display only.
// The recognition runs on the PC. Protocol: docs/protocol.md ("mw1").
// Pins: LCD RS=12 E=11 D4=5 D5=4 D6=3 D7=2 (RW to GND), MPU6050 SDA=A4 SCL=A5.
// D0/D1 are reserved for the USB serial link to the PC.
#include <Arduino.h>
#include <LiquidCrystal.h>
#include <stdio.h>
#include <string.h>

#include "gyro_calibration.h"
#include "lcd_text.h"
#include "mpu6050.h"
#include "wand_protocol.h"

namespace {
constexpr uint32_t kBaud = 115200;
constexpr uint8_t kMaxCalibrationAttempts = 5;
constexpr uint8_t kMaxConsecutiveI2cErrors = 10;
constexpr uint32_t kSensorRetryMs = 2000;
// Samples ignored before each calibration: the gyroscope output settles after
// wake-up (first hardware boot always failed the stillness check without it),
// and the user gets time to put the wand down after a C command.
constexpr uint8_t kCalibrationSettleSamples = 50;

enum class State { SensorError, Calibrating, Streaming };

LiquidCrystal lcd(12, 11, 5, 4, 3, 2);
Mpu6050 imu;
wand::GyroCalibration calibration;
wand::LineReader reader;
State state = State::SensorError;
int16_t gyroOffset[3] = {0, 0, 0};
uint8_t calibrationAttempts = 0;
uint8_t settleSamples = 0;
uint8_t consecutiveErrors = 0;
uint16_t sequence = 0;
uint32_t lastSensorRetryMs = 0;
char frame[wand::kMaxFrameLength];

lcd_text::Frame shown = {};  // Rows on the LCD; empty strings force the first write.

// Writes only the rows that changed: one 16-char row blocks the loop ~5 ms,
// both rows ~11 ms, which exceeds the 10 ms sample period (a sample was lost).
void show(lcd_text::Screen screen, const char* detail = nullptr) {
  const lcd_text::Frame text = lcd_text::render(screen, detail);
  if (strcmp(text.top, shown.top) != 0) {
    lcd.setCursor(0, 0);
    lcd.print(text.top);
  }
  if (strcmp(text.bottom, shown.bottom) != 0) {
    lcd.setCursor(0, 1);
    lcd.print(text.bottom);
  }
  shown = text;
}

void sendBody(int length) {
  if (length <= 0 || static_cast<size_t>(length) >= sizeof(frame)) return;
  const size_t total = wand::seal(frame, static_cast<size_t>(length), sizeof(frame));
  if (total) Serial.write(reinterpret_cast<const uint8_t*>(frame), total);
}

void sendText(const char* type, const char* value) {
  sendBody(snprintf(frame, sizeof(frame), "%s,%s", type, value));
}

void enterSensorError(const char* reason) {
  state = State::SensorError;
  lastSensorRetryMs = millis();
  sendText("E", reason);
  show(lcd_text::Screen::SensorError);
}

void startCalibration(bool retry) {
  calibration.reset();
  settleSamples = kCalibrationSettleSamples;
  state = State::Calibrating;
  sendText("S", retry ? "calib_retry" : "calibrating");
  show(retry ? lcd_text::Screen::CalibrationRetry : lcd_text::Screen::Calibrating);
}

void startStreaming(bool calibrated) {
  sequence = 0;
  sendBody(snprintf(frame, sizeof(frame), "H,mw1,%u,%u,%u,%d,%d,%d,%s",
                    Mpu6050::kRateHz, Mpu6050::kAccelLsbPerG,
                    Mpu6050::kGyroLsbPerDpsX10, gyroOffset[0], gyroOffset[1],
                    gyroOffset[2], calibrated ? "ok" : "fail"));
  state = State::Streaming;
  show(lcd_text::Screen::Ready);
}

void initSensor() {
  consecutiveErrors = 0;
  const InitResult init = imu.begin();
  if (init != InitResult::Ok) {
    char reason[21];
    if (init == InitResult::NoAck) {  // Nothing at 0x68/0x69; pull-ups seen per line.
      snprintf(reason, sizeof(reason), "imu_noack_sda%dscl%d", imu.sdaPullup() ? 1 : 0,
               imu.sclPullup() ? 1 : 0);
    } else if (init == InitResult::BadIdentity) {
      snprintf(reason, sizeof(reason), "imu_id_%02x", imu.identity());  // Unexpected WHO_AM_I.
    } else {
      snprintf(reason, sizeof(reason), "imu_config");     // Register write/read-back failed.
    }
    enterSensorError(reason);
    return;
  }
  calibrationAttempts = 0;
  startCalibration(false);
}

void finishCalibration() {
  ++calibrationAttempts;
  if (calibration.still()) {
    calibration.offsets(gyroOffset);
    startStreaming(true);
  } else if (calibrationAttempts < kMaxCalibrationAttempts) {
    startCalibration(true);
  } else {
    // Streaming continues uncorrected; the PC drift estimator still applies.
    gyroOffset[0] = gyroOffset[1] = gyroOffset[2] = 0;
    startStreaming(false);
  }
}

void streamSample(const RawSample& sample) {
  int32_t gyro[3];
  uint8_t saturation = 0;
  for (int axis = 0; axis < 3; ++axis) {
    gyro[axis] = static_cast<int32_t>(sample.gyro[axis]) - gyroOffset[axis];
    if (sample.accel[axis] == INT16_MIN || sample.accel[axis] == INT16_MAX)
      saturation |= 1u << axis;
    if (sample.gyro[axis] == INT16_MIN || sample.gyro[axis] == INT16_MAX)
      saturation |= 1u << (axis + 3);
  }
  const size_t length = wand::formatData(frame, sizeof(frame), sequence++,
                                         sample.timeUs, sample.accel, gyro, saturation);
  if (length) Serial.write(reinterpret_cast<const uint8_t*>(frame), length);
}

void handleCommand(const char* line, bool overflowed) {
  if (overflowed) {
    sendText("E", "cmd_too_long");
    return;
  }
  const wand::Command command = wand::parseCommand(line);
  switch (command.type) {
    case wand::CommandType::Show:
      show(lcd_text::Screen::Result, command.text);
      // Acknowledged after the LCD write so the PC measures the full path.
      sendBody(snprintf(frame, sizeof(frame), "A,%u,%lu", command.id,
                        static_cast<unsigned long>(micros())));
      break;
    case wand::CommandType::Ping:
      sendBody(snprintf(frame, sizeof(frame), "A,%u,%lu", command.id,
                        static_cast<unsigned long>(micros())));
      break;
    case wand::CommandType::Calibrate:
      if (state == State::SensorError) {
        initSensor();
      } else {
        calibrationAttempts = 0;
        startCalibration(false);
      }
      break;
    case wand::CommandType::Invalid:
    default:
      sendText("E", "bad_cmd");
      break;
  }
}

void readCommands() {
  // Bounded per loop so a burst of input cannot starve the sensor.
  for (uint8_t i = 0; i < 32 && Serial.available(); ++i) {
    if (reader.feed(static_cast<char>(Serial.read())))
      handleCommand(reader.line(), reader.overflowed());
  }
}

void readSensor() {
  RawSample sample;
  const ReadResult result = imu.read(sample);
  if (result == ReadResult::Error) {
    if (++consecutiveErrors >= kMaxConsecutiveI2cErrors) enterSensorError("i2c");
    return;
  }
  if (result != ReadResult::Sample) return;
  consecutiveErrors = 0;
  if (state == State::Calibrating) {
    if (settleSamples > 0) {
      --settleSamples;
    } else if (calibration.add(sample.gyro)) {
      finishCalibration();
    }
  } else {
    streamSample(sample);
  }
}
}  // namespace

void setup() {
  Serial.begin(kBaud);
  lcd.begin(16, 2);
  show(lcd_text::Screen::Boot);
  sendText("S", "boot");
  initSensor();
}

void loop() {
  readCommands();
  if (state == State::SensorError) {
    if (millis() - lastSensorRetryMs >= kSensorRetryMs) initSensor();
    return;
  }
  readSensor();
}
