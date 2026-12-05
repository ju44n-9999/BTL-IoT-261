#pragma once

#include <VL53L0X.h>
#include <stddef.h>
#include <stdint.h>

#include "slot_logic.h"

using LaserStatus = vending_core::LaserSampleStatus;

struct LaserReading {
  LaserStatus status;
  uint16_t distanceMm;

  constexpr LaserReading(LaserStatus sampleStatus = LaserStatus::NotReady, uint16_t distance = 0)
      : status(sampleStatus), distanceMm(distance) {}
};

class LaserSensor {
 public:
  void configure(uint8_t xshutPin, uint8_t i2cAddress);

  // Initialize shared I2C bus and bring up all sensors sequentially via XSHUT.
  // Returns the number of sensors that initialized successfully.
  static size_t beginAll(LaserSensor sensors[], size_t count);

  bool update(uint32_t nowMs);
  LaserReading readNow();

  bool isReady() const { return ready_; }
  uint8_t xshutPin() const { return xshutPin_; }
  uint8_t i2cAddress() const { return i2cAddress_; }
  LaserReading lastReading() const { return lastReading_; }

 private:
  bool initSingle();
  LaserReading sampleOnce();

  VL53L0X sensor_;
  uint8_t xshutPin_ = 0;
  uint8_t i2cAddress_ = 0x29;
  bool configured_ = false;
  bool ready_ = false;
  uint8_t consecutiveTimeouts_ = 0;
  uint32_t lastPollMs_ = 0;
  LaserReading lastReading_;
};
