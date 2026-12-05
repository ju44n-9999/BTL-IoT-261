#include "espnow_protocol.h"

#include <stdio.h>
#include <string.h>

namespace espnow_protocol {

namespace {

bool isJsonSpace(char c) {
  return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

void skipSpaces(const char *s, size_t len, size_t &pos) {
  while (pos < len && isJsonSpace(s[pos])) {
    ++pos;
  }
}

bool parseQuotedKey(const char *s,
                    size_t len,
                    size_t &pos,
                    char *keyOut,
                    size_t keyOutSize) {
  if (pos >= len || s[pos] != '"') {
    return false;
  }
  ++pos;  // skip opening '"'

  size_t keyLength = 0;
  while (pos < len && s[pos] != '"') {
    const char c = s[pos];
    if (c == '\\' || static_cast<unsigned char>(c) < 0x20U) {
      return false;
    }
    if (keyLength + 1 >= keyOutSize) {
      return false;
    }
    keyOut[keyLength++] = c;
    ++pos;
  }
  if (pos >= len || s[pos] != '"') {
    return false;
  }
  ++pos;  // skip closing '"'
  keyOut[keyLength] = '\0';
  return keyLength > 0;
}

bool parseUint32Value(const char *s,
                      size_t len,
                      size_t &pos,
                      uint32_t &valueOut,
                      bool &overflowOut) {
  overflowOut = false;
  if (pos >= len || s[pos] < '0' || s[pos] > '9') {
    return false;
  }

  const size_t start = pos;
  if (s[pos] == '0') {
    ++pos;
    if (pos < len && s[pos] >= '0' && s[pos] <= '9') {
      return false;  // Leading zeros are invalid in RFC 8259 JSON
    }
    valueOut = 0;
    return true;
  }

  uint64_t accumulated = 0;
  while (pos < len && s[pos] >= '0' && s[pos] <= '9') {
    accumulated = accumulated * 10ULL + static_cast<uint64_t>(s[pos] - '0');
    if (accumulated > 0xFFFFFFFFULL) {
      overflowOut = true;
      return false;
    }
    ++pos;
  }

  if (pos == start) {
    return false;
  }
  valueOut = static_cast<uint32_t>(accumulated);
  return true;
}

}  // namespace

size_t encodeTelemetryJson(const TelemetryPacket &packet,
                           char *output,
                           size_t outputSize) {
  if (output == nullptr || outputSize == 0 || packet.id == 0 || packet.stock > 1U ||
      packet.servo > 1U || packet.angleDeg > 180U || packet.sensorStatus == nullptr ||
      packet.distanceMm < -1 || packet.distanceMm > 8189) {
    return 0;
  }

  char distance[5] = "null";
  if (packet.distanceMm >= 0) {
    snprintf(distance, sizeof(distance), "%d", packet.distanceMm);
  }
  const int written = snprintf(output,
                               outputSize,
                               "{\"id\":%u,\"stock\":%u,\"servo\":%u,\"seq\":%lu,"
                               "\"angle_deg\":%u,\"command_seq\":%lu,"
                               "\"sensor_status\":\"%s\",\"distance_mm\":%s}",
                               static_cast<unsigned int>(packet.id),
                               static_cast<unsigned int>(packet.stock),
                               static_cast<unsigned int>(packet.servo),
                               static_cast<unsigned long>(packet.seq),
                               static_cast<unsigned int>(packet.angleDeg),
                               static_cast<unsigned long>(packet.commandSeq),
                               packet.sensorStatus,
                               distance);
  if (written <= 0) {
    return 0;
  }
  const size_t len = static_cast<size_t>(written);
  if (len >= outputSize || len > MAX_ESPNOW_JSON_LEN) {
    return 0;
  }
  return len;
}

ParseStatus parseCommandJson(const char *data,
                             size_t len,
                             CommandPacket &command,
                             uint8_t minSlotId,
                             uint8_t maxSlotId) {
  command = CommandPacket{};
  if (data == nullptr || len == 0) {
    return ParseStatus::NullOrEmpty;
  }

  // Trim trailing null padding if sender included '\0' at end of ESP-NOW frame
  while (len > 0 && data[len - 1] == '\0') {
    --len;
  }
  if (len == 0) {
    return ParseStatus::NullOrEmpty;
  }
  if (len > MAX_ESPNOW_JSON_LEN) {
    return ParseStatus::TooLong;
  }

  for (size_t i = 0; i < len; ++i) {
    if (data[i] == '\0') {
      return ParseStatus::MalformedJson;
    }
  }

  size_t pos = 0;
  skipSpaces(data, len, pos);
  if (pos >= len) {
    return ParseStatus::NullOrEmpty;
  }
  if (data[pos] != '{') {
    return ParseStatus::MalformedJson;
  }
  ++pos;  // skip '{'

  bool hasId = false;
  bool hasServo = false;
  bool hasSeq = false;
  bool hasStock = false;

  skipSpaces(data, len, pos);
  if (pos < len && data[pos] == '}') {
    return ParseStatus::MissingRequiredField;
  }

  while (true) {
    skipSpaces(data, len, pos);

    char key[16];
    if (!parseQuotedKey(data, len, pos, key, sizeof(key))) {
      return ParseStatus::MalformedJson;
    }

    skipSpaces(data, len, pos);
    if (pos >= len || data[pos] != ':') {
      return ParseStatus::MalformedJson;
    }
    ++pos;  // skip ':'

    skipSpaces(data, len, pos);
    uint32_t value = 0;
    bool overflow = false;
    if (!parseUint32Value(data, len, pos, value, overflow)) {
      return overflow ? ParseStatus::OutOfRangeValue
                      : ParseStatus::MalformedJson;
    }

    if (strcmp(key, "id") == 0) {
      if (hasId) {
        return ParseStatus::DuplicateKey;
      }
      if (value < static_cast<uint32_t>(minSlotId) ||
          value > static_cast<uint32_t>(maxSlotId)) {
        return ParseStatus::OutOfRangeValue;
      }
      hasId = true;
      command.id = static_cast<uint8_t>(value);
    } else if (strcmp(key, "servo") == 0) {
      if (hasServo) {
        return ParseStatus::DuplicateKey;
      }
      if (value > 1U) {
        return ParseStatus::OutOfRangeValue;
      }
      hasServo = true;
      command.servo = static_cast<uint8_t>(value);
    } else if (strcmp(key, "seq") == 0) {
      if (hasSeq) {
        return ParseStatus::DuplicateKey;
      }
      hasSeq = true;
      command.seq = value;
    } else if (strcmp(key, "stock") == 0) {
      if (hasStock) {
        return ParseStatus::DuplicateKey;
      }
      if (value > 1U) {
        return ParseStatus::OutOfRangeValue;
      }
      hasStock = true;
      command.hasStock = true;
      command.stock = static_cast<uint8_t>(value);
    } else {
      return ParseStatus::UnknownKey;
    }

    skipSpaces(data, len, pos);
    if (pos >= len) {
      return ParseStatus::MalformedJson;
    }
    if (data[pos] == ',') {
      ++pos;
      continue;
    }
    if (data[pos] == '}') {
      ++pos;
      break;
    }
    return ParseStatus::MalformedJson;
  }

  skipSpaces(data, len, pos);
  if (pos != len) {
    return ParseStatus::MalformedJson;
  }

  if (!hasId || !hasServo || !hasSeq) {
    return ParseStatus::MissingRequiredField;
  }
  return ParseStatus::Ok;
}

const char *parseStatusToString(ParseStatus status) {
  switch (status) {
    case ParseStatus::Ok:
      return "OK";
    case ParseStatus::NullOrEmpty:
      return "NullOrEmpty";
    case ParseStatus::TooLong:
      return "TooLong";
    case ParseStatus::MalformedJson:
      return "MalformedJson";
    case ParseStatus::UnknownKey:
      return "UnknownKey";
    case ParseStatus::DuplicateKey:
      return "DuplicateKey";
    case ParseStatus::MissingRequiredField:
      return "MissingRequiredField";
    case ParseStatus::OutOfRangeValue:
      return "OutOfRangeValue";
  }
  return "Unknown";
}

void SeqDeduplicator::reset() {
  for (size_t i = 0; i < MAX_TRACKED_SLOTS; ++i) {
    seen_[i] = false;
    lastSeq_[i] = 0;
  }
}

bool SeqDeduplicator::accept(uint8_t slotId, uint32_t seq) {
  if (slotId == 0 || slotId > MAX_TRACKED_SLOTS) {
    return false;
  }
  const size_t idx = static_cast<size_t>(slotId - 1U);
  if (seen_[idx] && lastSeq_[idx] == seq) {
    return false;
  }
  seen_[idx] = true;
  lastSeq_[idx] = seq;
  return true;
}

}  // namespace espnow_protocol
