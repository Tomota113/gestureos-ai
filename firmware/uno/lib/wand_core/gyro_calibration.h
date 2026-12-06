#pragma once
// Gyroscope zero-rate offset estimation while the wand rests still.
#include <stdint.h>

namespace wand {

class GyroCalibration {
 public:
  static constexpr uint16_t kSamples = 200;    // 2 s at 100 Hz.
  // Max peak-to-peak per axis accepted as "still": 64 LSB = 3.9 deg/s at
  // +/-2000 deg/s (16.4 LSB per deg/s).
  static constexpr int16_t kMaxSpread = 64;

  void reset();
  // Returns true once kSamples have been accumulated.
  bool add(const int16_t gyro[3]);
  bool complete() const { return count_ >= kSamples; }
  // True if every axis stayed within kMaxSpread. Valid once complete().
  bool still() const;
  // Rounded mean per axis. Valid once complete().
  void offsets(int16_t out[3]) const;

 private:
  int32_t sum_[3] = {};
  int16_t min_[3] = {};
  int16_t max_[3] = {};
  uint16_t count_ = 0;
};

}  // namespace wand
