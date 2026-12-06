#include "mpu6050.h"

#include <Wire.h>

namespace {
constexpr uint8_t kRegSampleRateDivider = 0x19;
constexpr uint8_t kRegConfig = 0x1A;
constexpr uint8_t kRegGyroConfig = 0x1B;
constexpr uint8_t kRegAccelConfig = 0x1C;
constexpr uint8_t kRegIntEnable = 0x38;
constexpr uint8_t kRegIntStatus = 0x3A;
constexpr uint8_t kRegAccelXHigh = 0x3B;
constexpr uint8_t kRegPowerManagement1 = 0x6B;
constexpr uint8_t kRegPowerManagement2 = 0x6C;
constexpr uint8_t kRegWhoAmI = 0x75;

// True if an external pull-up (the GY-521 resistors) pulls the line high:
// discharge it, release it without the internal pull-up, read it 5 us later.
// A floating, unconnected line stays low that briefly. The line is never
// driven high (write LOW before switching to OUTPUT).
bool hasExternalPullup(uint8_t pin) {
  pinMode(pin, INPUT);
  digitalWrite(pin, LOW);
  pinMode(pin, OUTPUT);
  delayMicroseconds(10);
  pinMode(pin, INPUT);
  delayMicroseconds(5);
  return digitalRead(pin) == HIGH;
}

// 'l': held low despite the internal pull-up (a device or a short to GND);
// '1': external pull-up seen; '0': none (line floating, wire not connected).
char lineState(uint8_t pin) {
  pinMode(pin, INPUT_PULLUP);
  delayMicroseconds(10);
  if (digitalRead(pin) == LOW) return 'l';
  return hasExternalPullup(pin) ? '1' : '0';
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

int16_t word(const uint8_t* bytes) {
  return static_cast<int16_t>((static_cast<uint16_t>(bytes[0]) << 8) | bytes[1]);
}
}  // namespace

bool Mpu6050::readBytes(uint8_t reg, uint8_t* data, uint8_t size) {
  Wire.beginTransmission(address_);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(address_, size, static_cast<uint8_t>(true)) != size) return false;
  for (uint8_t i = 0; i < size; ++i) data[i] = Wire.read();
  return true;
}

bool Mpu6050::writeChecked(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(address_);
  Wire.write(reg);
  Wire.write(value);
  if (Wire.endTransmission() != 0) return false;
  uint8_t actual = 0;
  return readBytes(reg, &actual, 1) && actual == value;
}

InitResult Mpu6050::begin() {
  recoverBus();
  Wire.begin();
  Wire.setClock(100000);
  Wire.setWireTimeout(3000, true);  // Never hang the loop on a stuck bus.
  address_ = 0;
  identity_ = 0;
  bool acknowledged = false;
  const uint8_t candidates[] = {0x68, 0x69};  // AD0 low / high.
  for (uint8_t candidate : candidates) {
    address_ = candidate;
    uint8_t identity = 0;
    if (readBytes(kRegWhoAmI, &identity, 1)) {
      acknowledged = true;
      identity_ = identity;
      if (identity == 0x68) break;
    }
    address_ = 0;
  }
  if (address_ == 0) {
    if (acknowledged) return InitResult::BadIdentity;
    Wire.end();  // Releases A4/A5 and their internal pull-ups for the probe.
    sdaState_ = lineState(SDA);
    sclState_ = lineState(SCL);
    return InitResult::NoAck;
  }

  // Reset explicitly; the reset bit self-clears, so it is not read back.
  Wire.beginTransmission(address_);
  Wire.write(kRegPowerManagement1);
  Wire.write(0x80);
  if (Wire.endTransmission() != 0) return InitResult::ConfigFailed;
  delay(100);
  if (!writeChecked(kRegPowerManagement1, 0x01)) return InitResult::ConfigFailed;  // Wake, X gyro PLL.
  delay(100);
  // DLPF_CFG=4 (~20 Hz) -> 1 kHz internal rate; divider 9 -> 100 Hz.
  const bool configured =
      writeChecked(kRegPowerManagement2, 0x00) && writeChecked(kRegConfig, 0x04) &&
      writeChecked(kRegSampleRateDivider, 1000 / kRateHz - 1) &&
      writeChecked(kRegGyroConfig, 0x18) &&   // +/-2000 deg/s.
      writeChecked(kRegAccelConfig, 0x08) &&  // +/-4 g.
      writeChecked(kRegIntEnable, 0x01);      // DATA_RDY flag, polled.
  return configured ? InitResult::Ok : InitResult::ConfigFailed;
}

ReadResult Mpu6050::read(RawSample& sample) {
  uint8_t status = 0;
  if (!readBytes(kRegIntStatus, &status, 1)) return ReadResult::Error;
  if ((status & 0x01) == 0) return ReadResult::NoData;
  sample.timeUs = micros();
  uint8_t bytes[14];
  if (!readBytes(kRegAccelXHigh, bytes, sizeof(bytes))) return ReadResult::Error;
  for (int axis = 0; axis < 3; ++axis) {
    sample.accel[axis] = word(bytes + 2 * axis);
    sample.gyro[axis] = word(bytes + 8 + 2 * axis);  // Bytes 6-7: temperature.
  }
  return ReadResult::Sample;
}
