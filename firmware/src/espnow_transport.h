#pragma once

#include <stddef.h>
#include <stdint.h>

#include "board_config.h"

struct EspNowRxFrame {
  uint8_t senderMac[6] = {0};
  size_t len = 0;
  char payload[board_config::ESPNOW_MAX_PAYLOAD_LEN + 1] = {0};
};

class EspNowTransport {
 public:
  bool begin(uint8_t wifiChannel, const uint8_t peerMac[6]);
  bool sendJson(const char* payload, size_t len);
  bool pollReceive(EspNowRxFrame& outFrame);

  bool isReady() const { return ready_; }
  const char* localMacStr() const { return localMacStr_; }
  const char* peerMacStr() const { return peerMacStr_; }

  uint32_t txSuccessCount() const;
  uint32_t txFailCount() const;
  uint32_t rxDroppedCount() const;

 private:
  bool ready_ = false;
  uint8_t peerMac_[6] = {0};
  char localMacStr_[18] = "00:00:00:00:00:00";
  char peerMacStr_[18] = "FF:FF:FF:FF:FF:FF";
};