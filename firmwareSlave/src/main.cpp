#include <Arduino.h>
#include <string.h>
#include "Config.h"
#include "espnow_protocol.h"
#include "espnow_transport.h"
#include "laser_sensor.h"
#include "serial_cmd.h"
#include "servo_driver.h"
#include "slot_logic.h"

namespace {

constexpr uint8_t slotIds[VENDING_SLOT_COUNT] = VENDING_SLOT_IDS;

ServoDriver servos[VENDING_SLOT_COUNT];
LaserSensor lasers[VENDING_SLOT_COUNT];
vending_core::SlotStateMachine slots[VENDING_SLOT_COUNT];
EspNowTransport espNow;
espnow_protocol::SeqDeduplicator commandDeduplicator;

uint32_t txSeq = 0;
uint32_t lastCommandSeq[VENDING_SLOT_COUNT] = {};
uint32_t lastHeartbeatMs = 0;

char commandLine[VENDING_SERIAL_CMD_BUF_SIZE];
size_t commandLength = 0;
bool streamEnabled = false;

void printPrompt() {
  Serial.print("> ");
}

const char *laserStatusLabel(LaserStatus status) {
  switch (status) {
    case LaserStatus::Ok:
      return "OK";
    case LaserStatus::OutOfRange:
      return "OUT_OF_RANGE";
    case LaserStatus::Timeout:
      return "TIMEOUT";
    case LaserStatus::NotReady:
      return "NOT_READY";
  }
  return "UNKNOWN";
}

void printHelp() {
  Serial.println("=== ESP32-S3-N16R8: 3x VL53L0X + 3x SG90 + ESP-NOW JSON ===");
  Serial.println("Lenh ho tro:");
  Serial.println("  status | st                : Xem trang thai 3 ngan, MAC & seq");
  Serial.println("  open <1..3>                : Mo servo ngan (90 deg, tu dong sau 3s)");
  Serial.println("  close <1..3>               : Dong servo ngan ngay (180 deg)");
  Serial.println("  servo [1..3] <0..180>      : Quay goc servo truc tiep (test co khi)");
  Serial.println("  read [1..3] | r [1..3]     : Doc khoang cach VL53L0X ngay");
  Serial.println("  stream on | stream off     : Bat/tat in khoang cach dinh ky");
  Serial.println("  tx [1..3]                  : Gui ngay telemetry JSON qua ESP-NOW");
  Serial.println("  rx <json>                  : Gia lap nhan JSON (vd: rx {\"id\":1,\"servo\":1,\"seq\":1})");
  Serial.println("  help | ?                   : Hien thi huong dan");
}

void sendSlotTelemetry(size_t slotIndex, const char *reason) {
  if (slotIndex >= VENDING_SLOT_COUNT) {
    return;
  }

  espnow_protocol::TelemetryPacket packet;
  packet.id = slots[slotIndex].slotId();
  packet.stock = slots[slotIndex].stockState();
  packet.servo = slots[slotIndex].servoState();
  packet.seq = ++txSeq;
  packet.angleDeg = static_cast<uint8_t>(servos[slotIndex].currentAngle());
  packet.commandSeq = lastCommandSeq[slotIndex];
  const LaserReading reading = lasers[slotIndex].lastReading();
  packet.sensorStatus = laserStatusLabel(reading.status);
  if (reading.status == LaserStatus::Ok) {
    packet.distanceMm = reading.distanceMm;
  }

  char json[espnow_protocol::MAX_ESPNOW_JSON_LEN + 1];
  const size_t length = espnow_protocol::encodeTelemetryJson(packet, json, sizeof(json));
  if (length == 0) {
    return;
  }

  const bool queued = espNow.sendJson(json, length);
  if (strcmp(reason, "HEARTBEAT") != 0) {
    Serial.printf("[ESPNOW-TX][%s] %s (%s)\n",
                  reason,
                  json,
                  queued ? "queued" : "not_ready");
  }
}

void sendAllTelemetry(const char *reason) {
  for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
    sendSlotTelemetry(i, reason);
  }
}

void applySlotServoCommand(size_t slotIndex, bool open, uint32_t nowMs, const char *source) {
  if (slotIndex >= VENDING_SLOT_COUNT) {
    return;
  }

  const bool changed = slots[slotIndex].setServoOpen(open, nowMs);
  servos[slotIndex].setAngle(slots[slotIndex].targetServoAngle());

  Serial.printf("[SLOT %u] Servo -> %s (%d deg) [%s]\n",
                slots[slotIndex].slotId(),
                open ? "OPEN/1" : "CLOSED/0",
                servos[slotIndex].currentAngle(),
                source);

  // Always send updated telemetry after an explicit command or state change
  if (changed || strcmp(source, "ESPNOW-RX") == 0 ||
      strcmp(source, "CLI-RX") == 0) {
    sendSlotTelemetry(slotIndex, source);
  }
}

void handleIncomingJson(const char *data, size_t length, const char *sourceLabel) {
  espnow_protocol::CommandPacket command;
  const espnow_protocol::ParseStatus status =
      espnow_protocol::parseCommandJson(data, length, command, 1, static_cast<uint8_t>(VENDING_SLOT_COUNT));

  if (status != espnow_protocol::ParseStatus::Ok) {
    Serial.printf("[%s] JSON khong hop le (%s)\n",
                  sourceLabel,
                  espnow_protocol::parseStatusToString(status));
    return;
  }

  if (!commandDeduplicator.accept(command.id, command.seq)) {
    Serial.printf("[%s] Bo qua goi trung seq=%lu cho ngan %u\n",
                  sourceLabel,
                  static_cast<unsigned long>(command.seq),
                  command.id);
    return;
  }

  const size_t slotIndex = static_cast<size_t>(command.id - 1U);
  if (strcmp(sourceLabel, "ESPNOW-RX") == 0) {
    lastCommandSeq[slotIndex] = command.seq;
  }
  applySlotServoCommand(slotIndex, command.servo == 1U, millis(), sourceLabel);
}

void printSlotLaser(size_t slotIndex, const LaserReading &reading) {
  Serial.printf(
      "[SLOT %u][0x%02X] Laser=%s",
      slotIds[slotIndex],
      lasers[slotIndex].i2cAddress(),
      laserStatusLabel(reading.status));
  if (reading.status == LaserStatus::Ok) {
    Serial.printf(" (%u mm)", reading.distanceMm);
  }
  Serial.printf(" | stock=%u | servo=%u (%d deg)\n",
                slots[slotIndex].stockState(),
                slots[slotIndex].servoState(),
                servos[slotIndex].currentAngle());
}

void printSystemStatus() {
  Serial.println("--- TRANG THAI HE THONG 3 NGAN ---");
  Serial.printf("ESP-NOW : %s | CH=%u | Local MAC=%s | Peer=%s\n",
                espNow.isReady() ? "READY" : "OFFLINE",
                VENDING_ESPNOW_CHANNEL,
                espNow.localMacStr(),
                espNow.peerMacStr());
  Serial.printf("Counters: txSeq=%lu | txOk=%lu | txFail=%lu | rxDrop=%lu\n",
                static_cast<unsigned long>(txSeq),
                static_cast<unsigned long>(espNow.txSuccessCount()),
                static_cast<unsigned long>(espNow.txFailCount()),
                static_cast<unsigned long>(espNow.rxDroppedCount()));
  for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
    printSlotLaser(i, lasers[i].lastReading());
  }
}

void handleCommand(const char *line) {
  const serial_cmd::Command command = serial_cmd::parseCommand(
      line, VENDING_SERVO_MIN_ANGLE, VENDING_SERVO_MAX_ANGLE,
      static_cast<uint8_t>(VENDING_SLOT_COUNT));

  switch (command.type) {
    case serial_cmd::CommandType::Empty:
      break;
    case serial_cmd::CommandType::Status:
      printSystemStatus();
      break;
    case serial_cmd::CommandType::OpenSlot:
      applySlotServoCommand(
          static_cast<size_t>(command.slotId - 1U), true, millis(), "CLI-OPEN");
      break;
    case serial_cmd::CommandType::CloseSlot:
      applySlotServoCommand(
          static_cast<size_t>(command.slotId - 1U), false, millis(), "CLI-CLOSE");
      break;
    case serial_cmd::CommandType::SetServoAngle: {
      const size_t slotIndex = static_cast<size_t>(command.slotId - 1U);
      if (command.angleDeg == VENDING_SERVO_OPEN_ANGLE) {
        applySlotServoCommand(slotIndex, true, millis(), "CLI-SERVO");
      } else if (command.angleDeg == VENDING_SERVO_CLOSED_ANGLE) {
        applySlotServoCommand(slotIndex, false, millis(), "CLI-SERVO");
      } else {
        servos[slotIndex].setAngle(command.angleDeg);
        Serial.printf("[SLOT %u] Goc thu cong -> %d deg (%lu us)\n",
                      command.slotId,
                      servos[slotIndex].currentAngle(),
                      static_cast<unsigned long>(servos[slotIndex].currentPulseUs()));
      }
      break;
    }
    case serial_cmd::CommandType::ReadLaser:
      if (command.slotId == 0) {
        for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
          printSlotLaser(i, lasers[i].readNow());
        }
      } else {
        const size_t slotIndex = static_cast<size_t>(command.slotId - 1U);
        printSlotLaser(slotIndex, lasers[slotIndex].readNow());
      }
      break;
    case serial_cmd::CommandType::SetStream:
      streamEnabled = command.streamEnabled;
      Serial.printf("[VL53L0X] Stream: %s\n", streamEnabled ? "ON" : "OFF");
      break;
    case serial_cmd::CommandType::SendTelemetry:
      if (command.slotId == 0) {
        sendAllTelemetry("CLI-TX");
      } else {
        sendSlotTelemetry(static_cast<size_t>(command.slotId - 1U), "CLI-TX");
      }
      break;
    case serial_cmd::CommandType::InjectRxJson:
      handleIncomingJson(
          command.jsonPayload, strlen(command.jsonPayload), "CLI-RX");
      break;
    case serial_cmd::CommandType::Help:
      printHelp();
      break;
    case serial_cmd::CommandType::Invalid:
      Serial.printf("[CLI] Lenh khong hop le: '%s' (go 'help' de xem lenh)\n",
                    line);
      break;
  }
  printPrompt();
}

void readCommands() {
  while (Serial.available() > 0) {
    const char next = static_cast<char>(Serial.read());
    if (next == '\r' || next == '\n') {
      if (commandLength > 0) {
        commandLine[commandLength] = '\0';
        handleCommand(commandLine);
        commandLength = 0;
      }
    } else if (next == '\b' || next == 0x7F) {
      if (commandLength > 0) {
        --commandLength;
      }
    } else if (next >= 0x20 && next <= 0x7E) {
      if (commandLength < sizeof(commandLine) - 1) {
        commandLine[commandLength++] = next;
      }
    }
  }
}

void readRadio() {
  EspNowRxFrame frame;
  while (espNow.pollReceive(frame)) {
    Serial.printf(
        "[ESPNOW-RX][%02X:%02X:%02X:%02X:%02X:%02X] %s\n",
        frame.senderMac[0],
        frame.senderMac[1],
        frame.senderMac[2],
        frame.senderMac[3],
        frame.senderMac[4],
        frame.senderMac[5],
        frame.payload);
    handleIncomingJson(frame.payload, frame.len, "ESPNOW-RX");
  }
}

void beginSlots() {
  constexpr uint8_t servoPins[VENDING_SLOT_COUNT] = VENDING_SERVO_PINS;
  constexpr uint8_t xshutPins[VENDING_SLOT_COUNT] = VENDING_VL53L0X_XSHUT_PINS;
  constexpr uint8_t i2cAddresses[VENDING_SLOT_COUNT] = VENDING_VL53L0X_I2C_ADDRS;

  for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
    vending_core::SlotConfig config;
    config.slotId = slotIds[i];
    config.emptyThresholdMm = VENDING_STOCK_EMPTY_THRESHOLD_MM;
    config.emptyHoldMs = VENDING_STOCK_EMPTY_HOLD_MS;
    config.presentDebounceSamples = VENDING_STOCK_PRESENT_DEBOUNCE_SAMPLES;
    config.openAngleDeg = VENDING_SERVO_OPEN_ANGLE;
    config.closedAngleDeg = VENDING_SERVO_CLOSED_ANGLE;
    config.servoAutoCloseMs = VENDING_SERVO_AUTO_CLOSE_MS;
    slots[i].init(config);

    servos[i].begin(servoPins[i], VENDING_SERVO_CLOSED_ANGLE);
    Serial.printf("[SLOT %u] SG90 GPIO %u -> CLOSED (%d deg)\n",
                  slotIds[i],
                  servoPins[i],
                  servos[i].currentAngle());

    lasers[i].configure(xshutPins[i],
                        i2cAddresses[i]);
  }

  const size_t readySensors = LaserSensor::beginAll(lasers, VENDING_SLOT_COUNT);
  Serial.printf(
      "[VL53L0X] San sang %u/%u cam bien (SDA=GPIO %d, SCL=GPIO %d).\n",
      static_cast<unsigned int>(readySensors),
      static_cast<unsigned int>(VENDING_SLOT_COUNT),
      VENDING_I2C_SDA_PIN,
      VENDING_I2C_SCL_PIN);
  for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
    Serial.printf("  - Ngan %u: XSHUT=GPIO %u, Addr=0x%02X -> %s\n",
                  slotIds[i],
                  lasers[i].xshutPin(),
                  lasers[i].i2cAddress(),
                  lasers[i].isReady() ? "READY" : "NOT_READY");
  }
}

void beginRadio() {
  constexpr uint8_t peerMac[6] = VENDING_ESPNOW_PEER_MAC;
  if (espNow.begin(VENDING_ESPNOW_CHANNEL, peerMac)) {
    Serial.printf("[ESPNOW] San sang CH %u | Local MAC: %s | Peer: %s\n",
                  VENDING_ESPNOW_CHANNEL,
                  espNow.localMacStr(),
                  espNow.peerMacStr());
  } else {
    Serial.println("[ESPNOW] Khoi tao that bai! Che do Serial CLI van hoat dong.");
  }
}

void updateSlots(uint32_t nowMs) {
  for (size_t i = 0; i < VENDING_SLOT_COUNT; ++i) {
    if (lasers[i].update(nowMs)) {
      const LaserReading reading = lasers[i].lastReading();
      if (slots[i].onLaserSample(reading.status, reading.distanceMm, nowMs)) {
        Serial.printf("[SLOT %u] Trang thai hang thay doi -> %s (stock=%u)\n",
                      slots[i].slotId(),
                      slots[i].stockState() ? "CON_HANG" : "KHAY_TRONG",
                      slots[i].stockState());
        sendSlotTelemetry(i, "STOCK");
      }
      if (streamEnabled) {
        printSlotLaser(i, reading);
      }
    }

    if (slots[i].tick(nowMs)) {
      servos[i].setAngle(slots[i].targetServoAngle());
      Serial.printf("[SLOT %u] Tu dong dong servo sau 3s -> CLOSED (%d deg)\n",
                    slots[i].slotId(),
                    servos[i].currentAngle());
      sendSlotTelemetry(i, "AUTO-CLOSE");
    }
  }
}

}  // namespace

void setup() {
  Serial.begin(VENDING_SERIAL_BAUD);
  delay(VENDING_SERIAL_BOOT_GRACE_MS);

  beginSlots();
  beginRadio();

  lastHeartbeatMs = millis();
  sendAllTelemetry("BOOT");
  printHelp();
  printPrompt();
}

void loop() {
  readCommands();
  readRadio();

  const uint32_t nowMs = millis();
  updateSlots(nowMs);
  if (nowMs - lastHeartbeatMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastHeartbeatMs = nowMs;
    sendAllTelemetry("HEARTBEAT");
  }
}
