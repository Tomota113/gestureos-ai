#include "gyro_calibration.h"

namespace wand {

void GyroCalibration::reset() { *this = GyroCalibration(); }

bool GyroCalibration::add(const int16_t gyro[3]) {
  if (complete()) return true;
  for (int axis = 0; axis < 3; ++axis) {
    const int16_t value = gyro[axis];
    if (count_ == 0 || value < min_[axis]) min_[axis] = value;
    if (count_ == 0 || value > max_[axis]) max_[axis] = value;
    sum_[axis] += value;
  }
  ++count_;
  return complete();
}

bool GyroCalibration::still() const {
  for (int axis = 0; axis < 3; ++axis) {
    if (static_cast<int32_t>(max_[axis]) - min_[axis] > kMaxSpread) return false;
  }
  return true;
}

void GyroCalibration::offsets(int16_t out[3]) const {
  for (int axis = 0; axis < 3; ++axis) {
    const int32_t sum = sum_[axis];
    const int32_t half = count_ / 2;
    out[axis] = static_cast<int16_t>((sum >= 0 ? sum + half : sum - half) / count_);
  }
}

}  // namespace wand
