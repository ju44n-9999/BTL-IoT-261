#include "EspNowLink.h"

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <mbedtls/md.h>

#if __has_include("../../include/RadioKey.h")
#include "../../include/RadioKey.h"
#endif

namespace {

using vending::Packet;
constexpr uint8_t broadcastAddress[] = {255, 255, 255, 255, 255, 255};
QueueHandle_t incoming = nullptr;

bool sign(const Packet &packet, uint8_t (&digest)[32]) {
#ifdef VENDING_RADIO_KEY
  static constexpr char key[] = VENDING_RADIO_KEY;
  static_assert(sizeof(key) >= 33, "Set a random radio key of at least 32 characters");
  return mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                         reinterpret_cast<const uint8_t *>(key), sizeof(key) - 1,
                         reinterpret_cast<const uint8_t *>(&packet), offsetof(Packet, tag), digest) == 0;
#else
  return false;
#endif
}

void receive(const esp_now_recv_info_t *, const uint8_t *data, int size) {
  if (size == sizeof(Packet)) {
    xQueueSend(incoming, data, 0);
  }
}

}  // namespace

bool setupEspNow() {
  if (!WiFi.mode(WIFI_STA) ||
      esp_wifi_set_channel(vending::radioChannel, WIFI_SECOND_CHAN_NONE) != ESP_OK ||
      esp_now_init() != ESP_OK) return false;

  esp_now_peer_info_t peer{};
  memcpy(peer.peer_addr, broadcastAddress, sizeof(broadcastAddress));
  peer.channel = vending::radioChannel;
  peer.ifidx = WIFI_IF_STA;
  if (esp_now_add_peer(&peer) == ESP_OK) {
    incoming = xQueueCreate(8, sizeof(Packet));
    if (incoming && esp_now_register_recv_cb(receive) == ESP_OK) return true;
  }
  if (incoming) {
    vQueueDelete(incoming);
    incoming = nullptr;
  }
  esp_now_deinit();
  return false;
}

bool sendEspNow(Packet packet) {
  uint8_t digest[32];
  if (!incoming || !sign(packet, digest)) return false;
  memcpy(packet.tag, digest, sizeof(packet.tag));
  return esp_now_send(broadcastAddress, reinterpret_cast<const uint8_t *>(&packet), sizeof(packet)) == ESP_OK;
}

bool readEspNow(Packet &packet) {
  if (!incoming || xQueueReceive(incoming, &packet, 0) != pdTRUE || packet.version != 1) return false;
  uint8_t digest[32];
  if (!sign(packet, digest)) return false;
  unsigned difference = 0;
  for (unsigned i = 0; i < sizeof(packet.tag); ++i) difference |= packet.tag[i] ^ digest[i];
  return difference == 0;
}
