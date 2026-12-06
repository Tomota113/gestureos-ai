// Runs the UNMODIFIED reference code of third_party/magic_wand natively.
// The test extracts the anonymous namespace of magic_wand.ino into
// ino_core.inc; BLE, TFLM and the LSM9DS1 IMU are replaced by stubs.
//
//   stroke mode (default): stdin lines "ax ay az gx gy gz" (g, deg/s, 119 Hz)
//     -> prints "DONE <sample_index> <n> x0 y0 x1 y1 ..." for each finished stroke
//   raster mode ("raster"): stdin lines "n x0 y0 ..." (int8 points)
//     -> prints the 32*32*3 int8 raster of each line
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "rasterize_stroke.h"

#define BLE_SENSE_UUID(val) ("4798e0f2-" val "-4d68-af64-8a8f5258404e")
enum { BLERead = 1 };
struct BLEService {
  explicit BLEService(const char*) {}
};
struct BLECharacteristic {
  BLECharacteristic(const char*, int, int) {}
};
struct String {};
namespace tflite {
struct Model;
struct MicroInterpreter;
}  // namespace tflite
static void MicroPrintf(const char*, ...) {}

struct FakeImu {
  float sample[6] = {};
  bool pending = false;
  void setContinuousMode() {}
  float accelerationSampleRate() { return 119.0f; }  // Arduino_LSM9DS1 value.
  float gyroscopeSampleRate() { return 119.0f; }
  bool accelerationAvailable() { return pending; }
  bool readGyroscope(float& x, float& y, float& z) {
    x = sample[3], y = sample[4], z = sample[5];
    return true;
  }
  bool readAcceleration(float& x, float& y, float& z) {
    x = sample[0], y = sample[1], z = sample[2];
    pending = false;
    return true;
  }
};
static FakeImu IMU;

namespace {
#include "ino_core.inc"
}  // namespace

static int runStrokes() {
  SetupIMU();
  std::string line;
  long index = 0;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    for (float& v : IMU.sample) in >> v;
    IMU.pending = true;
    // Same sequence as loop() in magic_wand.ino.
    int accelerometer_samples_read;
    int gyroscope_samples_read;
    ReadAccelerometerAndGyroscope(&accelerometer_samples_read, &gyroscope_samples_read);
    bool done_just_triggered = false;
    if (gyroscope_samples_read > 0) {
      EstimateGyroscopeDrift(current_gyroscope_drift);
      UpdateOrientation(gyroscope_samples_read, current_gravity, current_gyroscope_drift);
      UpdateStroke(gyroscope_samples_read, &done_just_triggered);
    }
    if (accelerometer_samples_read > 0) {
      EstimateGravityDirection(current_gravity);
      UpdateVelocity(accelerometer_samples_read, current_gravity);
    }
    if (done_just_triggered) {
      printf("DONE %ld %d", index, *stroke_transmit_length);
      for (int i = 0; i < *stroke_transmit_length * 2; ++i) printf(" %d", stroke_points[i]);
      printf("\n");
    }
    ++index;
  }
  return 0;
}

static int runRaster() {
  std::string line;
  while (std::getline(std::cin, line)) {
    std::istringstream in(line);
    int count = 0;
    in >> count;
    std::vector<int8_t> points(count * 2);
    for (auto& p : points) {
      int value;
      in >> value;
      p = static_cast<int8_t>(value);
    }
    int8_t raster[32 * 32 * 3];
    RasterizeStroke(points.data(), count, 0.6f, 0.6f, 32, 32, raster);
    for (int i = 0; i < 32 * 32 * 3; ++i) printf(i ? " %d" : "%d", raster[i]);
    printf("\n");
  }
  return 0;
}

int main(int argc, char** argv) {
  if (argc > 1 && std::strcmp(argv[1], "raster") == 0) return runRaster();
  return runStrokes();
}
