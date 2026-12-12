#include "StockSensor.h"

#include <Wire.h>
#include <VL53L0X.h>

namespace {

constexpr uint16_t emptyThresholdMm = 150;
constexpr uint16_t outOfRangeMm = 8190;

struct SensorChannel {
  int sda;
  int scl;
  TwoWire &bus;
  VL53L0X sensor;
  bool ready = false;
};

SensorChannel channels[] = {
  {13, 12, Wire, {}},
  {11, 10, Wire1, {}},
  {16, 15, Wire1, {}},
};

bool connectBus(const SensorChannel &channel) {
  // Wire1 is shared by two independent sets of pins.
  if (&channel.bus == &Wire1 && !channel.bus.end()) {
    return false;
  }
  return channel.bus.begin(channel.sda, channel.scl);
}

}  // namespace

void setupStockSensors() {
  for (auto &channel : channels) {
    if (!connectBus(channel)) {
      continue;
    }

    channel.sensor.setBus(&channel.bus);
    channel.sensor.setTimeout(500);
    if (!channel.sensor.init()) {
      continue;
    }

    channel.sensor.startContinuous();
    channel.ready = true;
  }
}

unsigned stockSensorCount() {
  return sizeof(channels) / sizeof(channels[0]);
}

vending::Stock readStockStatus(unsigned trayIndex) {
  using vending::Stock;
  if (trayIndex >= stockSensorCount()) {
    return Stock::SensorError;
  }
  auto &channel = channels[trayIndex];
  if (!channel.ready) {
    return Stock::SensorError;
  }
  if (&channel.bus == &Wire1 && !connectBus(channel)) {
    return Stock::SensorError;
  }

  const uint16_t distance = channel.sensor.readRangeContinuousMillimeters();
  if (channel.sensor.timeoutOccurred() || distance >= outOfRangeMm) {
    return Stock::SensorError;
  }
  return distance > emptyThresholdMm ? Stock::Empty : Stock::InStock;
}
