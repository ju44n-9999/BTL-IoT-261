#pragma once

#include <stddef.h>
#include <stdint.h>

namespace serial_cmd {

constexpr size_t MAX_JSON_PAYLOAD_SIZE = 120;

enum class CommandType : uint8_t {
  Empty = 0,
  Invalid,
  Status,
  OpenSlot,
  CloseSlot,
  SetServoAngle,
  ReadLaser,
  SetStream,
  SendTelemetry,
  InjectRxJson,
  Help
};

struct Command {
  CommandType type = CommandType::Empty;
  uint8_t slotId = 0;  // 0 = all slots (for read/tx), 1..maxSlot = specific slot
  int angleDeg = 0;
  bool streamEnabled = false;
  char jsonPayload[MAX_JSON_PAYLOAD_SIZE] = {0};
};

// Parse a null-terminated CLI command line into a Command struct.
// Pure C++ (no Arduino dependency, no dynamic memory allocation).
Command parseCommand(const char *line,
                     int minAngle = 0,
                     int maxAngle = 180,
                     uint8_t maxSlotId = 3);

}  // namespace serial_cmd
