#include "serial_cmd.h"

#include <ctype.h>
#include <stdlib.h>
#include <string.h>

namespace serial_cmd {

namespace {

bool equalsIgnoreCase(const char *a, const char *b) {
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

bool parseIntRange(const char *token, int minValue, int maxValue, int &parsedValue) {
  if (token == nullptr || *token == '\0') {
    return false;
  }
  char *end = nullptr;
  const long value = strtol(token, &end, 10);
  if (end == token || *end != '\0') {
    return false;
  }
  if (value < static_cast<long>(minValue) || value > static_cast<long>(maxValue)) {
    return false;
  }
  parsedValue = static_cast<int>(value);
  return true;
}

}  // namespace

Command parseCommand(const char *line,
                     int minAngle,
                     int maxAngle,
                     uint8_t maxSlotId) {
  Command command;
  if (line == nullptr) {
    command.type = CommandType::Empty;
    return command;
  }

  char buffer[128];
  size_t len = 0;
  const char *p = line;

  while (*p != '\0' && isspace(static_cast<unsigned char>(*p))) {
    ++p;
  }
  while (*p != '\0') {
    if (len >= sizeof(buffer) - 1) {
      command.type = CommandType::Invalid;
      return command;
    }
    buffer[len++] = *p++;
  }
  while (len > 0 && isspace(static_cast<unsigned char>(buffer[len - 1]))) {
    --len;
  }
  buffer[len] = '\0';

  if (len == 0) {
    command.type = CommandType::Empty;
    return command;
  }

  // Extract first token; keep pointer to untrimmed remainder for `rx <json>`
  char *action = buffer;
  char *rest = buffer;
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
  if (equalsIgnoreCase(action, "rx")) {
    const size_t jsonLen = strlen(rest);
    if (jsonLen == 0 || jsonLen >= sizeof(command.jsonPayload)) {
      command.type = CommandType::Invalid;
      return command;
    }
    memcpy(command.jsonPayload, rest, jsonLen + 1);
    command.type = CommandType::InjectRxJson;
    return command;
  }

  // Split the remaining text into up to two arguments.
  char *first = (*rest != '\0') ? rest : nullptr;
  char *second = nullptr;
  if (first != nullptr) {
    char *scan = first;
    while (*scan != '\0' && !isspace(static_cast<unsigned char>(*scan))) {
      ++scan;
    }
    if (*scan != '\0') {
      *scan++ = '\0';
      while (*scan != '\0' && isspace(static_cast<unsigned char>(*scan))) {
        ++scan;
      }
      if (*scan != '\0') {
        second = scan;
        while (*scan != '\0' && !isspace(static_cast<unsigned char>(*scan))) {
          ++scan;
        }
        if (*scan != '\0') {
          command.type = CommandType::Invalid;
          return command;
        }
      }
    }
  }

  // Single-token commands
  if (first == nullptr) {
    int angle = 0;
    if (parseIntRange(action, minAngle, maxAngle, angle)) {
      command.type = CommandType::SetServoAngle;
      command.slotId = 1;
      command.angleDeg = angle;
      return command;
    }
    if (equalsIgnoreCase(action, "status") || equalsIgnoreCase(action, "st")) {
      command.type = CommandType::Status;
      return command;
    }
    if (equalsIgnoreCase(action, "read") || equalsIgnoreCase(action, "r")) {
      command.type = CommandType::ReadLaser;
      command.slotId = 0;
      return command;
    }
    if (equalsIgnoreCase(action, "tx")) {
      command.type = CommandType::SendTelemetry;
      command.slotId = 0;
      return command;
    }
    if (equalsIgnoreCase(action, "help") || equalsIgnoreCase(action, "?")) {
      command.type = CommandType::Help;
      return command;
    }
    command.type = CommandType::Invalid;
    return command;
  }

  // Two-token commands
  if (second == nullptr) {
    int slot = 0;
    if (equalsIgnoreCase(action, "open")) {
      if (parseIntRange(first, 1, static_cast<int>(maxSlotId), slot)) {
        command.type = CommandType::OpenSlot;
        command.slotId = static_cast<uint8_t>(slot);
        return command;
      }
    } else if (equalsIgnoreCase(action, "close")) {
      if (parseIntRange(first, 1, static_cast<int>(maxSlotId), slot)) {
        command.type = CommandType::CloseSlot;
        command.slotId = static_cast<uint8_t>(slot);
        return command;
      }
    } else if (equalsIgnoreCase(action, "read") || equalsIgnoreCase(action, "r")) {
      if (parseIntRange(first, 1, static_cast<int>(maxSlotId), slot)) {
        command.type = CommandType::ReadLaser;
        command.slotId = static_cast<uint8_t>(slot);
        return command;
      }
    } else if (equalsIgnoreCase(action, "tx")) {
      if (parseIntRange(first, 1, static_cast<int>(maxSlotId), slot)) {
        command.type = CommandType::SendTelemetry;
        command.slotId = static_cast<uint8_t>(slot);
        return command;
      }
    } else if (equalsIgnoreCase(action, "servo") || equalsIgnoreCase(action, "s")) {
      int angle = 0;
      if (parseIntRange(first, minAngle, maxAngle, angle)) {
        command.type = CommandType::SetServoAngle;
        command.slotId = 1;
        command.angleDeg = angle;
        return command;
      }
    } else if (equalsIgnoreCase(action, "stream")) {
      if (equalsIgnoreCase(first, "on") || equalsIgnoreCase(first, "1")) {
        command.type = CommandType::SetStream;
        command.streamEnabled = true;
        return command;
      }
      if (equalsIgnoreCase(first, "off") || equalsIgnoreCase(first, "0")) {
        command.type = CommandType::SetStream;
        command.streamEnabled = false;
        return command;
      }
    }

    command.type = CommandType::Invalid;
    return command;
  }

  // Three-token command: `servo <slot 1..3> <angle 0..180>`
  if (equalsIgnoreCase(action, "servo") || equalsIgnoreCase(action, "s")) {
    int slot = 0;
    int angle = 0;
    if (parseIntRange(first, 1, static_cast<int>(maxSlotId), slot) &&
        parseIntRange(second, minAngle, maxAngle, angle)) {
      command.type = CommandType::SetServoAngle;
      command.slotId = static_cast<uint8_t>(slot);
      command.angleDeg = angle;
      return command;
    }
  }

  command.type = CommandType::Invalid;
  return command;
}

}  // namespace serial_cmd
