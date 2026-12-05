#include "laser_sensor.h"

#include <Arduino.h>
#include <Wire.h>

#include "board_config.h"

void LaserSensor::configure(uint8_t xshutPin, uint8_t i2cAddress) {
  xshutPin_ = xshutPin;
  i2cAddress_ = i2cAddress;
  configured_ = true;
}

size_t LaserSensor::beginAll(LaserSensor sensors[], size_t count) {
  Wire.begin(board_config::I2C_SDA_PIN, board_config::I2C_SCL_PIN);
  Wire.setTimeOut(board_config::I2C_TIMEOUT_MS);

  // Hold all sensors in hardware standby via XSHUT LOW first
  for (size_t i = 0; i < count; ++i) {
    if (sensors[i].configured_) {
      pinMode(sensors[i].xshutPin_, OUTPUT);
      digitalWrite(sensors[i].xshutPin_, LOW);
    }
  }
  delay(board_config::VL53L0X_XSHUT_SETTLE_MS);

  // Wake one sensor at a time and assign its unique 7-bit I2C address
  size_t readyCount = 0;
  for (size_t i = 0; i < count; ++i) {
    if (!sensors[i].configured_) {
      continue;
    }
    digitalWrite(sensors[i].xshutPin_, HIGH);
    delay(board_config::VL53L0X_XSHUT_SETTLE_MS);
    if (sensors[i].initSingle()) {
      ++readyCount;
    }
  }
  return readyCount;
}

bool LaserSensor::initSingle() {
  // Construct a fresh VL53L0X instance at default 0x29 before assigning target address
  sensor_ = VL53L0X();
  sensor_.setTimeout(board_config::VL53L0X_TIMEOUT_MS);
  if (!sensor_.init()) {
    ready_ = false;
    consecutiveTimeouts_ = 0;
    lastReading_ = {LaserStatus::NotReady, 0};
    return false;
  }

  sensor_.setAddress(i2cAddress_);
  sensor_.startContinuous();
  ready_ = true;
  consecutiveTimeouts_ = 0;
  lastPollMs_ = millis();
  return true;
}

bool LaserSensor::update(uint32_t nowMs) {
  if (!ready_) {
    return false;
  }
  if (nowMs - lastPollMs_ < board_config::VL53L0X_POLL_INTERVAL_MS) {
    return false;
  }
  lastPollMs_ = nowMs;
  lastReading_ = sampleOnce();
  return true;
}

LaserReading LaserSensor::readNow() {
  if (!ready_) {
    return lastReading_;
  }
  lastReading_ = sampleOnce();
  lastPollMs_ = millis();
  return lastReading_;
}

LaserReading LaserSensor::sampleOnce() {
  const uint16_t distance = sensor_.readRangeContinuousMillimeters();
  if (sensor_.timeoutOccurred()) {
    if (++consecutiveTimeouts_ >=
        board_config::VL53L0X_MAX_CONSECUTIVE_TIMEOUTS) {
      ready_ = false;
      return {LaserStatus::NotReady, 0};
    }
    return {LaserStatus::Timeout, 0};
  }
  consecutiveTimeouts_ = 0;
  if (distance >= board_config::VL53L0X_OUT_OF_RANGE_MM) {
    return {LaserStatus::OutOfRange, distance};
  }
  return {LaserStatus::Ok, distance};
}