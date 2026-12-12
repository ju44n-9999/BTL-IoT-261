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
  unsigned long openedAt = 0;
  unsigned long autoCloseMs = 0;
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
  const int state = trayServoState(trayIndex);
  return state < 0 ? "không rõ" : state ? "mở" : "đóng";
}

int trayServoState(unsigned trayIndex) {
  if (trayIndex >= trayServoCount() || !servos[trayIndex].servo.attached()) return -1;
  return servos[trayIndex].open ? 1 : 0;
}

bool setTrayServoOpen(unsigned trayIndex, bool open, unsigned long autoCloseMs) {
  if (trayIndex >= trayServoCount()) {
    return false;
  }

  auto &channel = servos[trayIndex];
  if (!channel.servo.attached() || channel.cycling) {
    return false;
  }

  channel.servo.write(open ? servoOpenAngle : servoClosedAngle);
  channel.open = open;
  channel.openedAt = millis();
  channel.autoCloseMs = open ? autoCloseMs : 0;
  return true;
}

void serviceTrayServos() {
  const unsigned long now = millis();
  for (unsigned i = 0; i < trayServoCount(); ++i) {
    const auto &channel = servos[i];
    if (channel.autoCloseMs && now - channel.openedAt >= channel.autoCloseMs)
      setTrayServoOpen(i, false);
  }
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
