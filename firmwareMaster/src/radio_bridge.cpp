#include "radio_bridge.h"
#include "Config.h"
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <string.h>
namespace {
struct Frame { uint8_t mac[6]; uint16_t len; char data[250]; };
QueueHandle_t queue;
radio_reading_t readings[3];
uint32_t received[3];
bool seen[3] = {};
uint8_t controller[6];
bool paired = false;
void receive(const uint8_t *mac, const uint8_t *data, int len) {
  if (!queue || !mac || !data || len <= 0 || len > 250) return;
  Frame f; memcpy(f.mac, mac, 6); memcpy(f.data, data, len); f.len = len;
  xQueueSend(queue, &f, 0);
}
}
bool radio_begin() {
  queue = xQueueCreate(12, sizeof(Frame));
  if (!queue) return false;
  WiFi.persistent(false); WiFi.mode(WIFI_STA); WiFi.disconnect();
  if (esp_wifi_set_channel(VENDING_ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE) != ESP_OK ||
      esp_now_init() != ESP_OK) return false;
  return esp_now_register_recv_cb(receive) == ESP_OK;
}
void radio_poll() {
  Frame f;
  while (queue && xQueueReceive(queue, &f, 0) == pdTRUE) {
    radio_reading_t reading;
    if (!radio_parse(f.data, f.len, &reading)) continue;
    // Lock to one valid controller per boot; never mix slots from two machines.
    if (paired && memcmp(controller, f.mac, 6)) continue;
    if (!paired) { memcpy(controller, f.mac, 6); paired = true; }
    unsigned i = reading.id - 1;
    uint32_t now = millis();
    if (seen[i] && now - received[i] < VENDING_SLAVE_TIMEOUT_MS &&
        static_cast<int32_t>(reading.seq - readings[i].seq) <= 0) continue;
    readings[i] = reading; received[i] = now; seen[i] = true;
  }
}
bool radio_latest(unsigned slot, radio_reading_t &reading, uint32_t &age_ms) {
  if (slot >= 3 || !seen[slot]) return false;
  age_ms = millis() - received[slot]; reading = readings[slot];
  return age_ms < VENDING_SLAVE_TIMEOUT_MS;
}
