#pragma once
// Minimal MPU6050 (GY-521) driver, ported from the ESP32 imu.cpp.
#include <Arduino.h>

struct RawSample {
  uint32_t timeUs;  // micros() when DATA_RDY was seen (not a hardware timestamp).
  int16_t accel[3];
  int16_t gyro[3];
};

enum class ReadResult { NoData, Sample, Error };

// Why begin() failed, reported to the PC for wiring diagnosis.
enum class InitResult { Ok, NoAck, BadIdentity, ConfigFailed };

class Mpu6050 {
 public:
  // Accelerometer +/-4 g (8192 LSB/g), gyroscope +/-2000 deg/s (16.4 LSB per
  // deg/s), DLPF ~20 Hz, 100 Hz output data rate.
  static constexpr uint16_t kRateHz = 100;
  static constexpr uint16_t kAccelLsbPerG = 8192;
  static constexpr uint16_t kGyroLsbPerDpsX10 = 164;

  InitResult begin();
  ReadResult read(RawSample& sample);
  uint8_t address() const { return address_; }
  // Last WHO_AM_I value read (0 if no device acknowledged).
  uint8_t identity() const { return identity_; }
  // After NoAck, state of SDA (A4) / SCL (A5): 'l' held low, '1' external
  // pull-up (module connected on that line), '0' floating (not connected).
  char sdaState() const { return sdaState_; }
  char sclState() const { return sclState_; }

 private:
  uint8_t address_ = 0;
  uint8_t identity_ = 0;
  char sdaState_ = '0';
  char sclState_ = '0';
  bool readBytes(uint8_t reg, uint8_t* data, uint8_t size);
  bool writeChecked(uint8_t reg, uint8_t value);
};
