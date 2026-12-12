#include <Arduino.h>
#include <Dispense.h>
#include <EspNowLink.h>
#include <ServoWeb.h>
#include <StockSensor.h>
#include <TrayServo.h>
#include <esp_random.h>

namespace {

constexpr unsigned long sampleIntervalMs = 500;
unsigned long lastSampleMs = 0;
unsigned trayIndex = 0;
vending::Packet stockPacket{};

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
  vending::Packet incoming;
  if (readEspNow(incoming) && incoming.message == vending::Message::Payment &&
      memcmp(incoming.session, stockPacket.session, sizeof(stockPacket.session)) == 0) {
    handlePayment(incoming);
  }
  // Finish an automatic cycle before a blocking sensor or HTTP read.
  if (dispenseActive()) {
    delay(1);
    return;
  }

  handleServoWeb();
  if (millis() - lastSampleMs >= sampleIntervalMs) {
    const auto stock = readStockStatus(trayIndex);
    stockPacket.stock[trayIndex] = stock;
    Serial.printf("Khay %u | stock=%s | servo=%s\n",
                  trayIndex + 1, vending::stockName(stock), trayServoStatus(trayIndex));
    trayIndex = (trayIndex + 1) % stockSensorCount();
    if (trayIndex == 0) sendEspNow(stockPacket);
    lastSampleMs = millis();
  }
  delay(1);
}
