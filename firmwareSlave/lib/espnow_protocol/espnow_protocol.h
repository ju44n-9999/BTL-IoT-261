#pragma once

#include <stddef.h>
#include <stdint.h>

namespace espnow_protocol {

constexpr size_t MAX_ESPNOW_JSON_LEN = 250;
constexpr size_t MAX_TRACKED_SLOTS = 8;

struct TelemetryPacket {
  uint8_t id = 1;
  uint8_t stock = 0;
  uint8_t servo = 0;
  uint32_t seq = 0;
  uint8_t angleDeg = 180;
  uint32_t commandSeq = 0;
  const char *sensorStatus = "NOT_READY";
  int distanceMm = -1;
};

struct CommandPacket {
  uint8_t id = 0;
  uint8_t servo = 0;
  uint32_t seq = 0;
  bool hasStock = false;
  uint8_t stock = 0;
};

enum class ParseStatus : uint8_t {
  Ok = 0,
  NullOrEmpty,
  TooLong,
  MalformedJson,
  UnknownKey,
  DuplicateKey,
  MissingRequiredField,
  OutOfRangeValue
};

// Serialize slot state and its latest distance (null if unavailable).
// Returns number of bytes written (excluding '\0'), or 0 on buffer/range error.
size_t encodeTelemetryJson(const TelemetryPacket &packet,
                           char *output,
                           size_t outputSize);

// Parse incoming ESP-NOW JSON payload into CommandPacket.
// Pure C++, zero heap allocation, safe on non-null-terminated byte buffers.
ParseStatus parseCommandJson(const char *data,
                             size_t len,
                             CommandPacket &command,
                             uint8_t minSlotId = 1,
                             uint8_t maxSlotId = 3);

const char *parseStatusToString(ParseStatus status);

class SeqDeduplicator {
 public:
  void reset();
  bool accept(uint8_t slotId, uint32_t seq);

 private:
  bool seen_[MAX_TRACKED_SLOTS] = {false};
  uint32_t lastSeq_[MAX_TRACKED_SLOTS] = {0};
};

}  // namespace espnow_protocol
