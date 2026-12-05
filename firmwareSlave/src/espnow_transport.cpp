#include "espnow_transport.h"

#include <Arduino.h>
#include <WiFi.h>
#include <esp_idf_version.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <stdio.h>
#include <string.h>

namespace {

portMUX_TYPE g_espnowMux = portMUX_INITIALIZER_UNLOCKED;
EspNowRxFrame g_rxRing[board_config::ESPNOW_RX_QUEUE_SIZE];
size_t g_rxHead = 0;
size_t g_rxTail = 0;
size_t g_rxCount = 0;

volatile uint32_t g_txOk = 0;
volatile uint32_t g_txFail = 0;
volatile uint32_t g_rxDropped = 0;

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

void enqueueRxFrame(const uint8_t* mac, const uint8_t* data, int len) {
  if (data == nullptr || len <= 0) {
    return;
  }
  if (static_cast<size_t>(len) > board_config::ESPNOW_MAX_PAYLOAD_LEN) {
    portENTER_CRITICAL(&g_espnowMux);
    ++g_rxDropped;
    portEXIT_CRITICAL(&g_espnowMux);
    return;
  }

  portENTER_CRITICAL(&g_espnowMux);
  if (g_rxCount >= board_config::ESPNOW_RX_QUEUE_SIZE) {
    ++g_rxDropped;
    portEXIT_CRITICAL(&g_espnowMux);
    return;
  }

  EspNowRxFrame& slot = g_rxRing[g_rxHead];
  if (mac != nullptr) {
    memcpy(slot.senderMac, mac, 6);
  } else {
    memset(slot.senderMac, 0, 6);
  }
  slot.len = static_cast<size_t>(len);
  memcpy(slot.payload, data, slot.len);
  slot.payload[slot.len] = '\0';

  g_rxHead = (g_rxHead + 1U) % board_config::ESPNOW_RX_QUEUE_SIZE;
  ++g_rxCount;
  portEXIT_CRITICAL(&g_espnowMux);
}

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
void onDataRecv(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
  const uint8_t* srcMac = (info != nullptr) ? info->src_addr : nullptr;
  enqueueRxFrame(srcMac, data, len);
}
#else
void onDataRecv(const uint8_t* mac, const uint8_t* data, int len) {
  enqueueRxFrame(mac, data, len);
}
#endif

void onDataSent(const uint8_t* /*mac_addr*/, esp_now_send_status_t status) {
  portENTER_CRITICAL(&g_espnowMux);
  if (status == ESP_NOW_SEND_SUCCESS) {
    ++g_txOk;
  } else {
    ++g_txFail;
  }
  portEXIT_CRITICAL(&g_espnowMux);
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

  if (esp_now_register_send_cb(onDataSent) != ESP_OK ||
      esp_now_register_recv_cb(onDataRecv) != ESP_OK) {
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

bool EspNowTransport::sendJson(const char* payload, size_t len) {
  if (!ready_ || payload == nullptr || len == 0 ||
      len > board_config::ESPNOW_MAX_PAYLOAD_LEN) {
    return false;
  }
  const esp_err_t err = esp_now_send(
      peerMac_, reinterpret_cast<const uint8_t*>(payload), len);
  return err == ESP_OK;
}

bool EspNowTransport::pollReceive(EspNowRxFrame& outFrame) {
  portENTER_CRITICAL(&g_espnowMux);
  if (g_rxCount == 0) {
    portEXIT_CRITICAL(&g_espnowMux);
    return false;
  }

  outFrame = g_rxRing[g_rxTail];
  g_rxTail = (g_rxTail + 1U) % board_config::ESPNOW_RX_QUEUE_SIZE;
  --g_rxCount;
  portEXIT_CRITICAL(&g_espnowMux);
  return true;
}

uint32_t EspNowTransport::txSuccessCount() const {
  portENTER_CRITICAL(&g_espnowMux);
  const uint32_t val = g_txOk;
  portEXIT_CRITICAL(&g_espnowMux);
  return val;
}

uint32_t EspNowTransport::txFailCount() const {
  portENTER_CRITICAL(&g_espnowMux);
  const uint32_t val = g_txFail;
  portEXIT_CRITICAL(&g_espnowMux);
  return val;
}

uint32_t EspNowTransport::rxDroppedCount() const {
  portENTER_CRITICAL(&g_espnowMux);
  const uint32_t val = g_rxDropped;
  portEXIT_CRITICAL(&g_espnowMux);
  return val;
}
