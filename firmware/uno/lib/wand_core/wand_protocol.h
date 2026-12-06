#pragma once
// Serial protocol "mw1" between the Arduino Uno and the PC (see docs/protocol.md).
// Hardware independent: compiled by PlatformIO and by the native tests.
#include <stddef.h>
#include <stdint.h>

namespace wand {

constexpr size_t kMaxTextLength = 16;     // One LCD row.
constexpr size_t kMaxCommandLength = 31;  // Bytes before '\n'.
constexpr size_t kMaxFrameLength = 96;    // Longest Uno->PC line, '\n' included.

// CRC-32 (IEEE, zlib compatible). Reused from the ESP32 capture protocol.
uint32_t crc32(const char* data, size_t size, uint32_t previous = 0);

// Appends "*xxxxxxxx\n" (CRC-32 of the body) after a body of `length` bytes.
// Returns the full frame length, or 0 if the buffer is too small.
size_t seal(char* buffer, size_t length, size_t capacity);

// Builds and seals "D,seq,t_us,ax,ay,az,gx,gy,gz,sat". Returns 0 on overflow.
size_t formatData(char* buffer, size_t capacity, uint16_t seq, uint32_t timeUs,
                  const int16_t accel[3], const int32_t gyro[3],
                  uint8_t saturation);

enum class CommandType { Show, Ping, Calibrate, Invalid };

struct Command {
  CommandType type = CommandType::Invalid;
  uint16_t id = 0;
  char text[kMaxTextLength + 1] = {};
};

// Parses one command line without its '\n':
//   G,<id>,<text>   show text (1..16 printable ASCII chars) on the LCD
//   P,<id>          ping
//   C               recalibrate the gyroscope
Command parseCommand(const char* line);

// Accumulates bytes into lines. Lines longer than kMaxCommandLength or with
// non-printable bytes are reported as overflowed and must be rejected.
class LineReader {
 public:
  // Returns true when a full line is available in line().
  bool feed(char c);
  const char* line() const { return buffer_; }
  bool overflowed() const { return lastOverflowed_; }

 private:
  char buffer_[kMaxCommandLength + 1] = {};
  size_t length_ = 0;
  bool overflow_ = false;
  bool lastOverflowed_ = false;
};

}  // namespace wand
