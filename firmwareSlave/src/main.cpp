#include <Arduino.h>
#include <Dispense.h>
#include <EspNowLink.h>
#include <ServoWeb.h>
#include <StockSensor.h>
#include <TrayServo.h>
#include <esp_random.h>
#include "Config.h"

namespace {

constexpr unsigned long sampleIntervalMs = 500;
unsigned long lastSampleMs = 0;
unsigned trayIndex = 0;
vending::Packet stockPacket{};
unsigned long lastStockMs = 0;
bool stockDirty = true;
vending::Packet lastServoReply[vending::trayCount]{};

static_assert(VENDING_TELEMETRY_INTERVAL_MS == vending::stockHeartbeatMs,
              "Keep the ESP-NOW heartbeat aligned with the shared protocol");

void publishStock() {
  uint8_t state = vending::servoTelemetry;
  for (unsigned i = 0; i < vending::trayCount; ++i) {
    const int servo = trayServoState(i);
    if (servo >= 0) state |= 1U << (i + 3);
    if (servo == 1) state |= 1U << i;
  }
  if (state != stockPacket.status) stockDirty = true;
  stockPacket.status = state;
  const unsigned long now = millis();
  if (stockDirty || now - lastStockMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastStockMs = now;
    stockDirty = false;
    sendEspNow(stockPacket);
  }
}

void handleServo(vending::Packet packet) {
  using namespace vending;
  if (packet.tray < 1 || packet.tray > trayCount || packet.status > 1) return;
  const unsigned tray = packet.tray - 1;
  Packet &previous = lastServoReply[tray];
  if (previous.message == Message::ServoResult &&
      memcmp(previous.attempt, packet.attempt, sizeof(packet.attempt)) == 0) {
    sendEspNow(previous);
    return;
  }
  const bool open = packet.status == 1;
  const ServoResult result = dispenseActive() ? ServoResult::Busy :
      setTrayServoOpen(tray, open, VENDING_SERVO_AUTO_CLOSE_MS) ?
        (open ? ServoResult::Open : ServoResult::Closed) : ServoResult::Unavailable;
  packet.message = Message::ServoResult;
  packet.status = static_cast<uint8_t>(result);
  previous = packet;
  sendEspNow(packet);
}

}  // namespace

void setup() {
  Serial.begin(115200);
  delay(1000);
  setupEspNow();
  esp_fill_random(stockPacket.session, sizeof(stockPacket.session));
  stockPacket.message = vending::Message::Stock;
  setupTrayServos();
  setupStockSensors();
  setupDispense();
  setupServoWeb();
  lastSampleMs = millis() - sampleIntervalMs;
}

void loop() {
  serviceDispense();
  serviceTrayServos();
  vending::Packet incoming;
  if (readEspNow(incoming) &&
      memcmp(incoming.session, stockPacket.session, sizeof(stockPacket.session)) == 0) {
    if (incoming.message == vending::Message::Payment) handlePayment(incoming);
    else if (incoming.message == vending::Message::ServoSet) handleServo(incoming);
  }
  publishStock();
  // Finish an automatic cycle before a blocking sensor or HTTP read.
  if (dispenseActive()) {
    delay(1);
    return;
  }

  handleServoWeb();
  if (millis() - lastSampleMs >= sampleIntervalMs) {
    const auto stock = readStockStatus(trayIndex);
    if (stockPacket.stock[trayIndex] != stock) stockDirty = true;
    stockPacket.stock[trayIndex] = stock;
    Serial.printf("Khay %u | stock=%s | servo=%s\n",
                  trayIndex + 1, vending::stockName(stock), trayServoStatus(trayIndex));
    trayIndex = (trayIndex + 1) % stockSensorCount();
    lastSampleMs = millis();
  }
  delay(1);
}
