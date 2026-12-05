#include "servo_driver.h"

void ServoDriver::begin(uint8_t pin, int initialAngleDeg) {
  pwm_.attachPin(pin,
                 board_config::SERVO_PWM_FREQ_HZ,
                 board_config::SERVO_PWM_RES_BITS);
  setAngle(initialAngleDeg);
}

void ServoDriver::setAngle(int angleDeg) {
  if (angleDeg < board_config::SERVO_MIN_ANGLE) {
    angleDeg = board_config::SERVO_MIN_ANGLE;
  } else if (angleDeg > board_config::SERVO_MAX_ANGLE) {
    angleDeg = board_config::SERVO_MAX_ANGLE;
  }

  const uint32_t spanUs =
      board_config::SERVO_MAX_PULSE_US - board_config::SERVO_MIN_PULSE_US;
  const uint32_t angleSpan = static_cast<uint32_t>(
      board_config::SERVO_MAX_ANGLE - board_config::SERVO_MIN_ANGLE);
  const uint32_t pulseUs =
      board_config::SERVO_MIN_PULSE_US +
      (static_cast<uint32_t>(angleDeg - board_config::SERVO_MIN_ANGLE) * spanUs) /
          angleSpan;

  const uint32_t maxDuty = (1UL << board_config::SERVO_PWM_RES_BITS) - 1UL;
  const uint32_t duty = (pulseUs * maxDuty) / board_config::SERVO_PERIOD_US;

  if (pwm_.attached()) {
    pwm_.write(duty);
  }
  currentAngle_ = angleDeg;
  currentPulseUs_ = pulseUs;
}
