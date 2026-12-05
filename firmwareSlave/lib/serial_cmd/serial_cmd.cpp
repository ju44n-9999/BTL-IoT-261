#include "serial_cmd.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

namespace serial_cmd {

namespace {

bool equalsIgnoreCase(const char* a, const char* b) {
  if (a == nullptr || b == nullptr) {
    return false;
  }
  while (*a != '\0' && *b != '\0') {
    if (tolower(static_cast<unsigned char>(*a)) !=
        tolower(static_cast<unsigned char>(*b))) {
      return false;
    }
    ++a;
    ++b;
  }
  return *a == '\0' && *b == '\0';
}

bool parseIntRange(const char* token, int minVal, int maxVal, int& outVal) {
  if (token == nullptr || *token == '\0') {
    return false;
  }
  char* endPtr = nullptr;
  const long value = strtol(token, &endPtr, 10);
  if (endPtr == token || *endPtr != '\0') {
    return false;
  }
  if (value < static_cast<long>(minVal) || value > static_cast<long>(maxVal)) {
    return false;
  }
  outVal = static_cast<int>(value);
  return true;
}

}  // namespace

Command parseCommand(const char* line,
                     int minAngle,
                     int maxAngle,
                     uint8_t maxSlotId) {
  Command cmd;
  if (line == nullptr) {
    cmd.type = CommandType::Empty;
    return cmd;
  }

  char buf[128];
  size_t len = 0;
  const char* p = line;

  while (*p != '\0' && isspace(static_cast<unsigned char>(*p))) {
    ++p;
  }
  while (*p != '\0') {
    if (len >= sizeof(buf) - 1) {
      cmd.type = CommandType::Invalid;
      return cmd;
    }
    buf[len++] = *p++;
  }
  while (len > 0 && isspace(static_cast<unsigned char>(buf[len - 1]))) {
    --len;
  }
  buf[len] = '\0';

  if (len == 0) {
    cmd.type = CommandType::Empty;
    return cmd;
  }

  // Extract first token; keep pointer to untrimmed remainder for `rx <json>`
  char* tok1 = buf;
  char* rest = buf;
  while (*rest != '\0' && !isspace(static_cast<unsigned char>(*rest))) {
    ++rest;
  }
  if (*rest != '\0') {
    *rest++ = '\0';
    while (*rest != '\0' && isspace(static_cast<unsigned char>(*rest))) {
      ++rest;
    }
  }

  // Special case: `rx <raw json payload>`
  if (equalsIgnoreCase(tok1, "rx")) {
    const size_t jsonLen = strlen(rest);
    if (jsonLen == 0 || jsonLen >= sizeof(cmd.jsonPayload)) {
      cmd.type = CommandType::Invalid;
      return cmd;
    }
    memcpy(cmd.jsonPayload, rest, jsonLen + 1);
    cmd.type = CommandType::InjectRxJson;
    return cmd;
  }

  // Split remaining text into up to tok2 and tok3
  char* tok2 = (*rest != '\0') ? rest : nullptr;
  char* tok3 = nullptr;
  if (tok2 != nullptr) {
    char* scan = tok2;
    while (*scan != '\0' && !isspace(static_cast<unsigned char>(*scan))) {
      ++scan;
    }
    if (*scan != '\0') {
      *scan++ = '\0';
      while (*scan != '\0' && isspace(static_cast<unsigned char>(*scan))) {
        ++scan;
      }
      if (*scan != '\0') {
        tok3 = scan;
        while (*scan != '\0' && !isspace(static_cast<unsigned char>(*scan))) {
          ++scan;
        }
        if (*scan != '\0') {
          cmd.type = CommandType::Invalid;
          return cmd;
        }
      }
    }
  }

  // Single-token commands
  if (tok2 == nullptr) {
    int angle = 0;
    if (parseIntRange(tok1, minAngle, maxAngle, angle)) {
      cmd.type = CommandType::SetServoAngle;
      cmd.slotId = 1;
      cmd.angleDeg = angle;
      return cmd;
    }
    if (equalsIgnoreCase(tok1, "status") || equalsIgnoreCase(tok1, "st")) {
      cmd.type = CommandType::Status;
      return cmd;
    }
    if (equalsIgnoreCase(tok1, "read") || equalsIgnoreCase(tok1, "r")) {
      cmd.type = CommandType::ReadLaser;
      cmd.slotId = 0;
      return cmd;
    }
    if (equalsIgnoreCase(tok1, "tx")) {
      cmd.type = CommandType::SendTelemetry;
      cmd.slotId = 0;
      return cmd;
    }
    if (equalsIgnoreCase(tok1, "help") || equalsIgnoreCase(tok1, "?")) {
      cmd.type = CommandType::Help;
      return cmd;
    }
    cmd.type = CommandType::Invalid;
    return cmd;
  }

  // Two-token commands
  if (tok3 == nullptr) {
    int slot = 0;
    if (equalsIgnoreCase(tok1, "open")) {
      if (parseIntRange(tok2, 1, static_cast<int>(maxSlotId), slot)) {
        cmd.type = CommandType::OpenSlot;
        cmd.slotId = static_cast<uint8_t>(slot);
        return cmd;
      }
    } else if (equalsIgnoreCase(tok1, "close")) {
      if (parseIntRange(tok2, 1, static_cast<int>(maxSlotId), slot)) {
        cmd.type = CommandType::CloseSlot;
        cmd.slotId = static_cast<uint8_t>(slot);
        return cmd;
      }
    } else if (equalsIgnoreCase(tok1, "read") || equalsIgnoreCase(tok1, "r")) {
      if (parseIntRange(tok2, 1, static_cast<int>(maxSlotId), slot)) {
        cmd.type = CommandType::ReadLaser;
        cmd.slotId = static_cast<uint8_t>(slot);
        return cmd;
      }
    } else if (equalsIgnoreCase(tok1, "tx")) {
      if (parseIntRange(tok2, 1, static_cast<int>(maxSlotId), slot)) {
        cmd.type = CommandType::SendTelemetry;
        cmd.slotId = static_cast<uint8_t>(slot);
        return cmd;
      }
    } else if (equalsIgnoreCase(tok1, "servo") || equalsIgnoreCase(tok1, "s")) {
      int angle = 0;
      if (parseIntRange(tok2, minAngle, maxAngle, angle)) {
        cmd.type = CommandType::SetServoAngle;
        cmd.slotId = 1;
        cmd.angleDeg = angle;
        return cmd;
      }
    } else if (equalsIgnoreCase(tok1, "stream")) {
      if (equalsIgnoreCase(tok2, "on") || equalsIgnoreCase(tok2, "1")) {
        cmd.type = CommandType::SetStream;
        cmd.streamEnabled = true;
        return cmd;
      }
      if (equalsIgnoreCase(tok2, "off") || equalsIgnoreCase(tok2, "0")) {
        cmd.type = CommandType::SetStream;
        cmd.streamEnabled = false;
        return cmd;
      }
    }

    cmd.type = CommandType::Invalid;
    return cmd;
  }

  // Three-token command: `servo <slot 1..3> <angle 0..180>`
  if (equalsIgnoreCase(tok1, "servo") || equalsIgnoreCase(tok1, "s")) {
    int slot = 0;
    int angle = 0;
    if (parseIntRange(tok2, 1, static_cast<int>(maxSlotId), slot) &&
        parseIntRange(tok3, minAngle, maxAngle, angle)) {
      cmd.type = CommandType::SetServoAngle;
      cmd.slotId = static_cast<uint8_t>(slot);
      cmd.angleDeg = angle;
      return cmd;
    }
  }

  cmd.type = CommandType::Invalid;
  return cmd;
}

}  // namespace serial_cmd