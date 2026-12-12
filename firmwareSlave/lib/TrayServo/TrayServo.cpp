#include "TrayServo.h"

#include <Arduino.h>
#include <ESP32Servo.h>

namespace {

constexpr int servoClosedAngle = 180;
constexpr int servoOpenAngle = 0;
constexpr int servoMinPulseUs = 1000;
constexpr int servoMaxPulseUs = 2000;
constexpr unsigned long servoSetupIntervalMs = 1000;

struct ServoChannel {
  unsigned pin;
  Servo servo;
  bool open = false;
  bool cycling = false;
};

ServoChannel servos[] = {{4, {}}, {5, {}}, {6, {}}};

}  // namespace

void setupTrayServos() {
  for (auto &channel : servos) {
    if (&channel != &servos[0]) {
      delay(servoSetupIntervalMs);
    }
    channel.servo.attach(channel.pin, servoMinPulseUs, servoMaxPulseUs);
    if (channel.servo.attached()) {
      channel.servo.write(servoClosedAngle);
      channel.open = false;
    }
  }
}

unsigned trayServoCount() {
  return sizeof(servos) / sizeof(servos[0]);
}

const char *trayServoStatus(unsigned trayIndex) {
  if (trayIndex >= trayServoCount()) {
    return "không rõ";
  }

  auto &channel = servos[trayIndex];
  if (!channel.servo.attached()) {
    return "không rõ";
  }
  return channel.open ? "mở" : "đóng";
}

bool setTrayServoOpen(unsigned trayIndex, bool open) {
  if (trayIndex >= trayServoCount()) {
    return false;
  }

  auto &channel = servos[trayIndex];
  if (!channel.servo.attached() || channel.cycling) {
    return false;
  }

  channel.servo.write(open ? servoOpenAngle : servoClosedAngle);
  channel.open = open;
  return true;
}

bool beginTrayServoCycle(unsigned trayIndex) {
  if (trayIndex >= trayServoCount() || servos[trayIndex].open ||
      !setTrayServoOpen(trayIndex, true)) return false;
  servos[trayIndex].cycling = true;
  return true;
}

void finishTrayServoCycle(unsigned trayIndex) {
  auto &channel = servos[trayIndex];
  channel.cycling = false;
  setTrayServoOpen(trayIndex, false);
}
