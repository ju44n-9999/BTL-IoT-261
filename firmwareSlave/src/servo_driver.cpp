#include "servo_driver.h"

void ServoDriver::begin(uint8_t pin, int initialAngleDeg) {
  pwm_.attachPin(pin,
                 VENDING_SERVO_PWM_FREQ_HZ,
                 VENDING_SERVO_PWM_RES_BITS);
  setAngle(initialAngleDeg);
}

void ServoDriver::setAngle(int angleDeg) {
  if (angleDeg < VENDING_SERVO_MIN_ANGLE) {
    angleDeg = VENDING_SERVO_MIN_ANGLE;
  } else if (angleDeg > VENDING_SERVO_MAX_ANGLE) {
    angleDeg = VENDING_SERVO_MAX_ANGLE;
  }

  const uint32_t spanUs =
      VENDING_SERVO_MAX_PULSE_US - VENDING_SERVO_MIN_PULSE_US;
  const uint32_t angleSpan = static_cast<uint32_t>(
      VENDING_SERVO_MAX_ANGLE - VENDING_SERVO_MIN_ANGLE);
  const uint32_t pulseUs =
      VENDING_SERVO_MIN_PULSE_US +
      (static_cast<uint32_t>(angleDeg - VENDING_SERVO_MIN_ANGLE) * spanUs) /
          angleSpan;

  const uint32_t maxDuty = (1UL << VENDING_SERVO_PWM_RES_BITS) - 1UL;
  const uint32_t duty = (pulseUs * maxDuty) / VENDING_SERVO_PERIOD_US;

  if (pwm_.attached()) {
    pwm_.write(duty);
  }
  currentAngle_ = angleDeg;
  currentPulseUs_ = pulseUs;
}
