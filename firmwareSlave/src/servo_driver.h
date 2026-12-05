#pragma once

#include <ESP32PWM.h>

#include "board_config.h"

class ServoDriver {
 public:
  void begin(uint8_t pin, int initialAngleDeg = board_config::SERVO_HOME_ANGLE);
  void setAngle(int angleDeg);

  int currentAngle() const { return currentAngle_; }
  uint32_t currentPulseUs() const { return currentPulseUs_; }

 private:
  ESP32PWM pwm_;
  int currentAngle_ = board_config::SERVO_HOME_ANGLE;
  uint32_t currentPulseUs_ = 0;
};
