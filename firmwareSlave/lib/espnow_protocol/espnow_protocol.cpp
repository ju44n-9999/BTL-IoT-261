#include "espnow_protocol.h"

#include <stdio.h>
#include <string.h>

namespace espnow_protocol {

namespace {

bool isJsonSpace(char c) {
  return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}

void skipSpaces(const char* s, size_t len, size_t& pos) {
  while (pos < len && isJsonSpace(s[pos])) {
    ++pos;
  }
}

bool parseQuotedKey(const char* s,
                    size_t len,
                    size_t& pos,
                    char* keyOut,
                    size_t keyOutSize) {
  if (pos >= len || s[pos] != '"') {
    return false;
  }
  ++pos;  // skip opening '"'

  size_t kLen = 0;
  while (pos < len && s[pos] != '"') {
    const char c = s[pos];
    if (c == '\\' || static_cast<unsigned char>(c) < 0x20U) {
      return false;
    }
    if (kLen + 1 >= keyOutSize) {
      return false;
    }
    keyOut[kLen++] = c;
    ++pos;
  }
  if (pos >= len || s[pos] != '"') {
    return false;
  }
  ++pos;  // skip closing '"'
  keyOut[kLen] = '\0';
  return kLen > 0;
}

bool parseUint32Value(const char* s,
                      size_t len,
                      size_t& pos,
                      uint32_t& valueOut,
                      bool& overflowOut) {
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

  uint64_t acc = 0;
  while (pos < len && s[pos] >= '0' && s[pos] <= '9') {
    acc = acc * 10ULL + static_cast<uint64_t>(s[pos] - '0');
    if (acc > 0xFFFFFFFFULL) {
      overflowOut = true;
      return false;
    }
    ++pos;
  }

  if (pos == start) {
    return false;
  }
  valueOut = static_cast<uint32_t>(acc);
  return true;
}

}  // namespace

size_t encodeTelemetryJson(const TelemetryPacket& pkt,
                           char* outBuf,
                           size_t outBufSize) {
  if (outBuf == nullptr || outBufSize == 0 || pkt.id == 0 || pkt.stock > 1U ||
      pkt.servo > 1U) {
    return 0;
  }

  int written = snprintf(outBuf,
                               outBufSize,
                               "{\"id\":%u,\"stock\":%u,\"servo\":%u,\"seq\":%lu}",
                               static_cast<unsigned int>(pkt.id),
                               static_cast<unsigned int>(pkt.stock),
                               static_cast<unsigned int>(pkt.servo),
                               static_cast<unsigned long>(pkt.seq));
  if (pkt.hasSensor) {
    if (pkt.sensorStatus > 3 || pkt.angleDeg > 180 ||
        (pkt.sensorStatus == 0 && (pkt.distanceMm < 0 || pkt.distanceMm >= 8190))) return 0;
    const char* statuses[] = {"OK", "OUT_OF_RANGE", "TIMEOUT", "NOT_READY"};
    char distance[16] = "null";
    if (pkt.sensorStatus == 0) snprintf(distance, sizeof(distance), "%ld", static_cast<long>(pkt.distanceMm));
    written = snprintf(outBuf, outBufSize,
      "{\"id\":%u,\"stock\":%u,\"servo\":%u,\"seq\":%lu,\"distance_mm\":%s,\"sensor_status\":\"%s\",\"angle_deg\":%u,\"command_seq\":%lu}",
      pkt.id, pkt.stock, pkt.servo, static_cast<unsigned long>(pkt.seq), distance,
      statuses[pkt.sensorStatus], pkt.angleDeg, static_cast<unsigned long>(pkt.commandSeq));
  }
  if (written <= 0) {
    return 0;
  }
  const size_t len = static_cast<size_t>(written);
  if (len >= outBufSize || len > MAX_ESPNOW_JSON_LEN) {
    return 0;
  }
  return len;
}

ParseStatus parseCommandJson(const char* data,
                             size_t len,
                             CommandPacket& outCmd,
                             uint8_t minSlotId,
                             uint8_t maxSlotId) {
  outCmd = CommandPacket{};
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
    uint32_t val = 0;
    bool overflow = false;
    if (!parseUint32Value(data, len, pos, val, overflow)) {
      return overflow ? ParseStatus::OutOfRangeValue
                      : ParseStatus::MalformedJson;
    }

    if (strcmp(key, "id") == 0) {
      if (hasId) {
        return ParseStatus::DuplicateKey;
      }
      if (val < static_cast<uint32_t>(minSlotId) ||
          val > static_cast<uint32_t>(maxSlotId)) {
        return ParseStatus::OutOfRangeValue;
      }
      hasId = true;
      outCmd.id = static_cast<uint8_t>(val);
    } else if (strcmp(key, "servo") == 0) {
      if (hasServo) {
        return ParseStatus::DuplicateKey;
      }
      if (val > 1U) {
        return ParseStatus::OutOfRangeValue;
      }
      hasServo = true;
      outCmd.servo = static_cast<uint8_t>(val);
    } else if (strcmp(key, "seq") == 0) {
      if (hasSeq) {
        return ParseStatus::DuplicateKey;
      }
      hasSeq = true;
      outCmd.seq = val;
    } else if (strcmp(key, "stock") == 0) {
      if (hasStock) {
        return ParseStatus::DuplicateKey;
      }
      if (val > 1U) {
        return ParseStatus::OutOfRangeValue;
      }
      hasStock = true;
      outCmd.hasStock = true;
      outCmd.stock = static_cast<uint8_t>(val);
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

const char* parseStatusToString(ParseStatus status) {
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