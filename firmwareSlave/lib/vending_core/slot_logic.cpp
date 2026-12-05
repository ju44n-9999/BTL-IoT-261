#include "slot_logic.h"

namespace vending_core {

void SlotStateMachine::init(const SlotConfig &config) {
  config_ = config;
  stock_ = 0;
  servoOpen_ = false;
  emptyTimerActive_ = false;
  emptySinceMs_ = 0;
  presentCount_ = 0;
  openedAtMs_ = 0;
}

bool SlotStateMachine::onLaserSample(LaserSampleStatus status,
                                     uint16_t distanceMm,
                                     uint32_t nowMs) {
  if (status == LaserSampleStatus::Ok && distanceMm < config_.emptyThresholdMm) {
    emptyTimerActive_ = false;
    if (presentCount_ < 255U) {
      ++presentCount_;
    }
    const uint8_t required =
        (config_.presentDebounceSamples == 0U) ? 1U : config_.presentDebounceSamples;
    if (presentCount_ >= required && stock_ == 0U) {
      stock_ = 1U;
      return true;
    }
    return false;
  }

  if ((status == LaserSampleStatus::Ok && distanceMm >= config_.emptyThresholdMm) ||
      status == LaserSampleStatus::OutOfRange) {
    presentCount_ = 0;
    if (!emptyTimerActive_) {
      emptyTimerActive_ = true;
      emptySinceMs_ = nowMs;
    }
    if ((nowMs - emptySinceMs_) >= config_.emptyHoldMs) {
      if (stock_ != 0U) {
        stock_ = 0U;
        return true;
      }
    }
    return false;
  }

  // Timeout or NotReady: fault-safe hold of current stock state.
  return false;
}

bool SlotStateMachine::setServoOpen(bool open, uint32_t nowMs) {
  if (open) {
    openedAtMs_ = nowMs;
    const bool changed = !servoOpen_;
    servoOpen_ = true;
    return changed;
  }

  const bool changed = servoOpen_;
  servoOpen_ = false;
  return changed;
}

bool SlotStateMachine::tick(uint32_t nowMs) {
  if (servoOpen_ && (nowMs - openedAtMs_) >= config_.servoAutoCloseMs) {
    servoOpen_ = false;
    return true;
  }
  return false;
}

}  // namespace vending_core
