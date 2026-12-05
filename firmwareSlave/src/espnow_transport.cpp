#include "espnow_transport.h"

#include <Arduino.h>
#include <WiFi.h>
#include <esp_idf_version.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <stdio.h>
#include <string.h>

namespace {

portMUX_TYPE radioMux = portMUX_INITIALIZER_UNLOCKED;
EspNowRxFrame receiveQueue[VENDING_ESPNOW_RX_QUEUE_SIZE];
size_t receiveHead = 0;
size_t receiveTail = 0;
size_t receiveCount = 0;

volatile uint32_t sendSuccessCount = 0;
volatile uint32_t sendFailureCount = 0;
volatile uint32_t droppedFrameCount = 0;

void formatMac(const uint8_t mac[6], char out[18]) {
  snprintf(out,
           18,
           "%02X:%02X:%02X:%02X:%02X:%02X",
           mac[0],
           mac[1],
           mac[2],
           mac[3],
           mac[4],
           mac[5]);
}

void enqueueRxFrame(const uint8_t *mac, const uint8_t *data, int len) {
  if (data == nullptr || len <= 0) {
    return;
  }
  if (static_cast<size_t>(len) > VENDING_ESPNOW_MAX_PAYLOAD_LEN) {
    portENTER_CRITICAL(&radioMux);
    ++droppedFrameCount;
    portEXIT_CRITICAL(&radioMux);
    return;
  }

  portENTER_CRITICAL(&radioMux);
  if (receiveCount >= VENDING_ESPNOW_RX_QUEUE_SIZE) {
    ++droppedFrameCount;
    portEXIT_CRITICAL(&radioMux);
    return;
  }

  EspNowRxFrame &frame = receiveQueue[receiveHead];
  if (mac != nullptr) {
    memcpy(frame.senderMac, mac, sizeof(frame.senderMac));
  } else {
    memset(frame.senderMac, 0, sizeof(frame.senderMac));
  }
  frame.len = static_cast<size_t>(len);
  memcpy(frame.payload, data, frame.len);
  frame.payload[frame.len] = '\0';

  receiveHead = (receiveHead + 1U) % VENDING_ESPNOW_RX_QUEUE_SIZE;
  ++receiveCount;
  portEXIT_CRITICAL(&radioMux);
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onReceive(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  const uint8_t *senderMac = (info != nullptr) ? info->src_addr : nullptr;
  enqueueRxFrame(senderMac, data, len);
}
#else
void onReceive(const uint8_t *mac, const uint8_t *data, int len) {
  enqueueRxFrame(mac, data, len);
}
#endif

void onSend(const uint8_t *, esp_now_send_status_t status) {
  portENTER_CRITICAL(&radioMux);
  if (status == ESP_NOW_SEND_SUCCESS) {
    ++sendSuccessCount;
  } else {
    ++sendFailureCount;
  }
  portEXIT_CRITICAL(&radioMux);
}

}  // namespace

bool EspNowTransport::begin(uint8_t wifiChannel, const uint8_t peerMac[6]) {
  memcpy(peerMac_, peerMac, 6);
  formatMac(peerMac_, peerMacStr_);

  WiFi.persistent(false);
  if (!WiFi.mode(WIFI_STA)) {
    return false;
  }
  WiFi.setAutoReconnect(false);
  WiFi.disconnect();

  if (esp_wifi_set_channel(wifiChannel, WIFI_SECOND_CHAN_NONE) != ESP_OK) {
    return false;
  }

  uint8_t localMac[6] = {0};
  if (esp_wifi_get_mac(WIFI_IF_STA, localMac) == ESP_OK) {
    formatMac(localMac, localMacStr_);
  }

  if (esp_now_init() != ESP_OK) {
    ready_ = false;
    return false;
  }

  if (esp_now_register_send_cb(onSend) != ESP_OK ||
      esp_now_register_recv_cb(onReceive) != ESP_OK) {
    return false;
  }

  esp_now_peer_info_t peerInfo{};
  memcpy(peerInfo.peer_addr, peerMac_, 6);
  peerInfo.channel = wifiChannel;
  peerInfo.ifidx = WIFI_IF_STA;
  peerInfo.encrypt = false;

  if (!esp_now_is_peer_exist(peerMac_)) {
    if (esp_now_add_peer(&peerInfo) != ESP_OK) {
      ready_ = false;
      return false;
    }
  }

  ready_ = true;
  return true;
}

bool EspNowTransport::sendJson(const char *payload, size_t len) {
  if (!ready_ || payload == nullptr || len == 0 ||
      len > VENDING_ESPNOW_MAX_PAYLOAD_LEN) {
    return false;
  }
  const esp_err_t err = esp_now_send(
      peerMac_, reinterpret_cast<const uint8_t*>(payload), len);
  return err == ESP_OK;
}

bool EspNowTransport::pollReceive(EspNowRxFrame &outFrame) {
  portENTER_CRITICAL(&radioMux);
  if (receiveCount == 0) {
    portEXIT_CRITICAL(&radioMux);
    return false;
  }

  outFrame = receiveQueue[receiveTail];
  receiveTail = (receiveTail + 1U) % VENDING_ESPNOW_RX_QUEUE_SIZE;
  --receiveCount;
  portEXIT_CRITICAL(&radioMux);
  return true;
}

uint32_t EspNowTransport::txSuccessCount() const {
  portENTER_CRITICAL(&radioMux);
  const uint32_t val = sendSuccessCount;
  portEXIT_CRITICAL(&radioMux);
  return val;
}

uint32_t EspNowTransport::txFailCount() const {
  portENTER_CRITICAL(&radioMux);
  const uint32_t val = sendFailureCount;
  portEXIT_CRITICAL(&radioMux);
  return val;
}

uint32_t EspNowTransport::rxDroppedCount() const {
  portENTER_CRITICAL(&radioMux);
  const uint32_t val = droppedFrameCount;
  portEXIT_CRITICAL(&radioMux);
  return val;
}
