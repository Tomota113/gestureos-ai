#include "wand_protocol.h"

#include <stdio.h>
#include <string.h>

namespace wand {
namespace {
const char kHex[] = "0123456789abcdef";

bool parseId(const char* begin, const char* end, uint16_t& id) {
  if (begin == end || end - begin > 5) return false;
  uint32_t value = 0;
  for (const char* p = begin; p < end; ++p) {
    if (*p < '0' || *p > '9') return false;
    value = value * 10 + static_cast<uint32_t>(*p - '0');
  }
  if (value > 65535u) return false;
  id = static_cast<uint16_t>(value);
  return true;
}
}  // namespace

uint32_t crc32(const char* data, size_t size, uint32_t previous) {
  uint32_t crc = previous ^ 0xFFFFFFFFu;
  for (size_t i = 0; i < size; ++i) {
    crc ^= static_cast<uint8_t>(data[i]);
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));
  }
  return crc ^ 0xFFFFFFFFu;
}

size_t seal(char* buffer, size_t length, size_t capacity) {
  if (length + 11 > capacity) return 0;  // '*' + 8 hex + '\n' + NUL.
  const uint32_t crc = crc32(buffer, length);
  buffer[length] = '*';
  for (int i = 0; i < 8; ++i) buffer[length + 1 + i] = kHex[(crc >> (28 - 4 * i)) & 0xF];
  buffer[length + 9] = '\n';
  buffer[length + 10] = '\0';
  return length + 10;
}

size_t formatData(char* buffer, size_t capacity, uint16_t seq, uint32_t timeUs,
                  const int16_t accel[3], const int32_t gyro[3],
                  uint8_t saturation) {
  const int length = snprintf(buffer, capacity, "D,%u,%lu,%d,%d,%d,%ld,%ld,%ld,%u",
                              static_cast<unsigned>(seq),
                              static_cast<unsigned long>(timeUs),
                              static_cast<int>(accel[0]), static_cast<int>(accel[1]),
                              static_cast<int>(accel[2]), static_cast<long>(gyro[0]),
                              static_cast<long>(gyro[1]), static_cast<long>(gyro[2]),
                              static_cast<unsigned>(saturation));
  if (length <= 0 || static_cast<size_t>(length) >= capacity) return 0;
  return seal(buffer, static_cast<size_t>(length), capacity);
}

Command parseCommand(const char* line) {
  Command command;
  const size_t length = strlen(line);
  if (length == 1 && line[0] == 'C') {
    command.type = CommandType::Calibrate;
    return command;
  }
  if (length < 3 || line[1] != ',') return command;
  const char* idBegin = line + 2;
  const char* idEnd = strchr(idBegin, ',');
  if (line[0] == 'P') {
    if (idEnd == nullptr && parseId(idBegin, line + length, command.id))
      command.type = CommandType::Ping;
    return command;
  }
  if (line[0] != 'G' || idEnd == nullptr || !parseId(idBegin, idEnd, command.id))
    return command;
  const char* text = idEnd + 1;
  const size_t textLength = strlen(text);
  if (textLength == 0 || textLength > kMaxTextLength) return command;
  for (size_t i = 0; i < textLength; ++i) {
    if (text[i] < 32 || text[i] > 126) return command;
    command.text[i] = text[i];
  }
  command.text[textLength] = '\0';
  command.type = CommandType::Show;
  return command;
}

bool LineReader::feed(char c) {
  if (c == '\r') return false;
  if (c == '\n') {
    buffer_[length_] = '\0';
    lastOverflowed_ = overflow_;
    length_ = 0;
    overflow_ = false;
    return true;
  }
  if (overflow_) return false;
  if (length_ >= kMaxCommandLength || c < 32 || c > 126) {
    overflow_ = true;
    return false;
  }
  buffer_[length_++] = c;
  return false;
}

}  // namespace wand
