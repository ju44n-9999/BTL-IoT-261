#pragma once

#include <stdint.h>

#include "board_config.h"

class ServoDriver {
 public:
  void begin(uint8_t pin,
             uint8_t ledcChannel,
             int initialAngleDeg = board_config::SERVO_HOME_ANGLE);
  void setAngle(int angleDeg);

  uint8_t pin() const { return pin_; }
  uint8_t ledcChannel() const { return ledcChannel_; }
  int currentAngle() const { return currentAngle_; }
  uint32_t currentPulseUs() const { return currentPulseUs_; }

 private:
  uint8_t pin_ = 0;
  uint8_t ledcChannel_ = 0;
  bool attached_ = false;
  int currentAngle_ = board_config::SERVO_HOME_ANGLE;
  uint32_t currentPulseUs_ = 0;
};