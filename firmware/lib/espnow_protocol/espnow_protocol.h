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
  bool hasSensor = false;
  int32_t distanceMm = -1;
  uint8_t sensorStatus = 3;  // 0 OK, 1 OUT_OF_RANGE, 2 TIMEOUT, 3 NOT_READY
  uint16_t angleDeg = 180;  // PWM target, not physical position feedback
  uint32_t commandSeq = 0;  // Last command applied by this slot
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

// Serialize telemetry into compact JSON: {"id":1,"stock":1,"servo":0,"seq":1}
// Returns number of bytes written (excluding '\0'), or 0 on buffer/range error.
size_t encodeTelemetryJson(const TelemetryPacket& pkt,
                           char* outBuf,
                           size_t outBufSize);

// Parse incoming ESP-NOW JSON payload into CommandPacket.
// Pure C++, zero heap allocation, safe on non-null-terminated byte buffers.
ParseStatus parseCommandJson(const char* data,
                             size_t len,
                             CommandPacket& outCmd,
                             uint8_t minSlotId = 1,
                             uint8_t maxSlotId = 3);

const char* parseStatusToString(ParseStatus status);

class SeqDeduplicator {
 public:
  void reset();
  bool accept(uint8_t slotId, uint32_t seq);

 private:
  bool seen_[MAX_TRACKED_SLOTS] = {false};
  uint32_t lastSeq_[MAX_TRACKED_SLOTS] = {0};
};

}  // namespace espnow_protocol