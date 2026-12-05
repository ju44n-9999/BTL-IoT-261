#pragma once

#include <stdint.h>

namespace vending_core {

enum class LaserSampleStatus : uint8_t {
  NotReady = 0,
  Ok,
  OutOfRange,
  Timeout
};

struct SlotConfig {
  uint8_t slotId = 1;
  uint16_t emptyThresholdMm = 200;
  uint32_t emptyHoldMs = 3000;
  uint8_t presentDebounceSamples = 2;
  int openAngleDeg = 90;
  int closedAngleDeg = 180;
  uint32_t servoAutoCloseMs = 3000;
};

class SlotStateMachine {
 public:
  void init(const SlotConfig &config);

  // Feed a new VL53L0X reading; returns true if stockState() changed (0 <-> 1).
  bool onLaserSample(LaserSampleStatus status, uint16_t distanceMm, uint32_t nowMs);

  // Command servo open (true -> 90 deg, resets 3s auto-close timer) or closed (false -> 180 deg).
  // Returns true if servoState() changed (0 <-> 1).
  bool setServoOpen(bool open, uint32_t nowMs);

  // Non-blocking periodic tick; returns true if servo automatically closed after 3000 ms.
  bool tick(uint32_t nowMs);

  uint8_t slotId() const { return config_.slotId; }
  uint8_t stockState() const { return stock_; }
  uint8_t servoState() const { return servoOpen_ ? 1U : 0U; }
  bool isServoOpen() const { return servoOpen_; }
  int targetServoAngle() const {
    return servoOpen_ ? config_.openAngleDeg : config_.closedAngleDeg;
  }

 private:
  SlotConfig config_{};
  uint8_t stock_ = 0;
  bool servoOpen_ = false;
  bool emptyTimerActive_ = false;
  uint32_t emptySinceMs_ = 0;
  uint8_t presentCount_ = 0;
  uint32_t openedAtMs_ = 0;
};

}  // namespace vending_core
