#include <Arduino.h>
#include <string.h>

#include "board_config.h"
#include "espnow_protocol.h"
#include "espnow_transport.h"
#include "laser_sensor.h"
#include "serial_cmd.h"
#include "servo_driver.h"
#include "slot_logic.h"

namespace {

using board_config::SLOT_COUNT;

ServoDriver servos[SLOT_COUNT];
LaserSensor lasers[SLOT_COUNT];
vending_core::SlotStateMachine slots[SLOT_COUNT];
EspNowTransport espNow;
espnow_protocol::SeqDeduplicator seqDedup;

uint32_t txSeq = 0;
uint32_t lastHeartbeatMs = 0;
uint32_t lastCommandSeq[SLOT_COUNT] = {0};

char cmdBuf[board_config::SERIAL_CMD_BUF_SIZE];
size_t cmdLen = 0;
bool streamEnabled = false;

void printPrompt() {
  Serial.print("> ");
}

const char* laserStatusLabel(LaserStatus status) {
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

void sendSlotTelemetry(size_t slotIdx, const char* reason) {
  if (slotIdx >= SLOT_COUNT) {
    return;
  }

  espnow_protocol::TelemetryPacket pkt;
  pkt.id = slots[slotIdx].slotId();
  pkt.stock = slots[slotIdx].stockState();
  pkt.servo = slots[slotIdx].servoState();
  pkt.seq = ++txSeq;
  const LaserReading reading = lasers[slotIdx].lastReading();
  pkt.hasSensor = true;
  pkt.distanceMm = reading.status == LaserStatus::Ok ? reading.distanceMm : -1;
  pkt.sensorStatus = reading.status == LaserStatus::Ok ? 0 :
      reading.status == LaserStatus::OutOfRange ? 1 : reading.status == LaserStatus::Timeout ? 2 : 3;
  pkt.angleDeg = servos[slotIdx].currentAngle();
  pkt.commandSeq = lastCommandSeq[slotIdx];

  char jsonBuf[espnow_protocol::MAX_ESPNOW_JSON_LEN + 1];
  const size_t len =
      espnow_protocol::encodeTelemetryJson(pkt, jsonBuf, sizeof(jsonBuf));
  if (len == 0) {
    return;
  }

  const bool queued = espNow.sendJson(jsonBuf, len);
  Serial.printf("[ESPNOW-TX][%s] %s (%s)\n",
                reason,
                jsonBuf,
                queued ? "queued" : "not_ready");
}

void sendAllTelemetry(const char* reason) {
  for (size_t i = 0; i < SLOT_COUNT; ++i) {
    sendSlotTelemetry(i, reason);
  }
}

void applySlotServoCommand(size_t slotIdx,
                           bool open,
                           uint32_t nowMs,
                           const char* source) {
  if (slotIdx >= SLOT_COUNT) {
    return;
  }

  const bool changed = slots[slotIdx].setServoOpen(open, nowMs);
  servos[slotIdx].setAngle(slots[slotIdx].targetServoAngle());

  Serial.printf("[SLOT %u] Servo -> %s (%d deg) [%s]\n",
                slots[slotIdx].slotId(),
                open ? "OPEN/1" : "CLOSED/0",
                servos[slotIdx].currentAngle(),
                source);

  // Always send updated telemetry after an explicit command or state change
  if (changed || strcmp(source, "ESPNOW-RX") == 0 ||
      strcmp(source, "CLI-RX") == 0) {
    sendSlotTelemetry(slotIdx, source);
  }
}

void handleIncomingJson(const char* data, size_t len, const char* sourceLabel) {
  espnow_protocol::CommandPacket cmd;
  const espnow_protocol::ParseStatus status =
      espnow_protocol::parseCommandJson(
          data, len, cmd, 1, static_cast<uint8_t>(SLOT_COUNT));

  if (status != espnow_protocol::ParseStatus::Ok) {
    Serial.printf("[%s] JSON khong hop le (%s)\n",
                  sourceLabel,
                  espnow_protocol::parseStatusToString(status));
    return;
  }

  if (!seqDedup.accept(cmd.id, cmd.seq)) {
    Serial.printf("[%s] Bo qua goi trung seq=%lu cho ngan %u\n",
                  sourceLabel,
                  static_cast<unsigned long>(cmd.seq),
                  cmd.id);
    sendSlotTelemetry(static_cast<size_t>(cmd.id - 1U), "COMMAND-REPLAY");
    return;
  }

  const size_t idx = static_cast<size_t>(cmd.id - 1U);
  lastCommandSeq[idx] = cmd.seq;
  applySlotServoCommand(idx, cmd.servo == 1U, millis(), sourceLabel);
}

void printSlotLaser(size_t idx, const LaserReading& reading) {
  Serial.printf(
      "[SLOT %u][0x%02X] Laser=%s",
      board_config::SLOT_IDS[idx],
      lasers[idx].i2cAddress(),
      laserStatusLabel(reading.status));
  if (reading.status == LaserStatus::Ok) {
    Serial.printf(" (%u mm)", reading.distanceMm);
  }
  Serial.printf(" | stock=%u | servo=%u (%d deg)\n",
                slots[idx].stockState(),
                slots[idx].servoState(),
                servos[idx].currentAngle());
}

void printSystemStatus() {
  Serial.println("--- TRANG THAI HE THONG 3 NGAN ---");
  Serial.printf("ESP-NOW : %s | CH=%u | Local MAC=%s | Peer=%s\n",
                espNow.isReady() ? "READY" : "OFFLINE",
                board_config::ESPNOW_WIFI_CHANNEL,
                espNow.localMacStr(),
                espNow.peerMacStr());
  Serial.printf("Counters: txSeq=%lu | txOk=%lu | txFail=%lu | rxDrop=%lu\n",
                static_cast<unsigned long>(txSeq),
                static_cast<unsigned long>(espNow.txSuccessCount()),
                static_cast<unsigned long>(espNow.txFailCount()),
                static_cast<unsigned long>(espNow.rxDroppedCount()));
  for (size_t i = 0; i < SLOT_COUNT; ++i) {
    printSlotLaser(i, lasers[i].lastReading());
  }
}

void handleCommandLine(const char* line) {
  const serial_cmd::Command cmd =
      serial_cmd::parseCommand(line,
                               board_config::SERVO_MIN_ANGLE,
                               board_config::SERVO_MAX_ANGLE,
                               static_cast<uint8_t>(SLOT_COUNT));

  switch (cmd.type) {
    case serial_cmd::CommandType::Empty:
      break;
    case serial_cmd::CommandType::Status:
      printSystemStatus();
      break;
    case serial_cmd::CommandType::OpenSlot:
      applySlotServoCommand(
          static_cast<size_t>(cmd.slotId - 1U), true, millis(), "CLI-OPEN");
      break;
    case serial_cmd::CommandType::CloseSlot:
      applySlotServoCommand(
          static_cast<size_t>(cmd.slotId - 1U), false, millis(), "CLI-CLOSE");
      break;
    case serial_cmd::CommandType::SetServoAngle: {
      const size_t idx = static_cast<size_t>(cmd.slotId - 1U);
      if (cmd.angleDeg == board_config::SERVO_OPEN_ANGLE) {
        applySlotServoCommand(idx, true, millis(), "CLI-SERVO");
      } else if (cmd.angleDeg == board_config::SERVO_CLOSED_ANGLE) {
        applySlotServoCommand(idx, false, millis(), "CLI-SERVO");
      } else {
        servos[idx].setAngle(cmd.angleDeg);
        Serial.printf("[SLOT %u] Goc thu cong -> %d deg (%lu us)\n",
                      cmd.slotId,
                      servos[idx].currentAngle(),
                      static_cast<unsigned long>(servos[idx].currentPulseUs()));
      }
      break;
    }
    case serial_cmd::CommandType::ReadLaser:
      if (cmd.slotId == 0) {
        for (size_t i = 0; i < SLOT_COUNT; ++i) {
          printSlotLaser(i, lasers[i].readNow());
        }
      } else {
        const size_t idx = static_cast<size_t>(cmd.slotId - 1U);
        printSlotLaser(idx, lasers[idx].readNow());
      }
      break;
    case serial_cmd::CommandType::SetStream:
      streamEnabled = cmd.streamEnabled;
      Serial.printf("[VL53L0X] Stream: %s\n", streamEnabled ? "ON" : "OFF");
      break;
    case serial_cmd::CommandType::SendTelemetry:
      if (cmd.slotId == 0) {
        sendAllTelemetry("CLI-TX");
      } else {
        sendSlotTelemetry(static_cast<size_t>(cmd.slotId - 1U), "CLI-TX");
      }
      break;
    case serial_cmd::CommandType::InjectRxJson:
      handleIncomingJson(
          cmd.jsonPayload, strlen(cmd.jsonPayload), "CLI-RX");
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

void pollSerialCli() {
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\r' || c == '\n') {
      if (cmdLen > 0) {
        cmdBuf[cmdLen] = '\0';
        handleCommandLine(cmdBuf);
        cmdLen = 0;
      }
    } else if (c == '\b' || c == 0x7F) {
      if (cmdLen > 0) {
        --cmdLen;
      }
    } else if (c >= 0x20 && c <= 0x7E) {
      if (cmdLen < sizeof(cmdBuf) - 1) {
        cmdBuf[cmdLen++] = c;
      }
    }
  }
}

void pollEspNowFrames() {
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

}  // namespace

void setup() {
  Serial.begin(board_config::SERIAL_BAUD_RATE);
  delay(board_config::SERIAL_BOOT_GRACE_MS);

  // 1. Initialize Slot FSMs and 3x SG90 Servos in CLOSED state (180 deg)
  for (size_t i = 0; i < SLOT_COUNT; ++i) {
    vending_core::SlotConfig cfg;
    cfg.slotId = board_config::SLOT_IDS[i];
    cfg.emptyThresholdMm = board_config::STOCK_EMPTY_THRESHOLD_MM;
    cfg.emptyHoldMs = board_config::STOCK_EMPTY_HOLD_MS;
    cfg.presentDebounceSamples = board_config::STOCK_PRESENT_DEBOUNCE_SAMPLES;
    cfg.openAngleDeg = board_config::SERVO_OPEN_ANGLE;
    cfg.closedAngleDeg = board_config::SERVO_CLOSED_ANGLE;
    cfg.servoAutoCloseMs = board_config::SERVO_AUTO_CLOSE_MS;
    slots[i].init(cfg);

    servos[i].begin(board_config::SERVO_PINS[i],
                    board_config::SERVO_LEDC_CHANNELS[i],
                    board_config::SERVO_CLOSED_ANGLE);
    Serial.printf("[SLOT %u] SG90 GPIO %u (LEDC CH %u) -> CLOSED (%d deg)\n",
                  board_config::SLOT_IDS[i],
                  servos[i].pin(),
                  servos[i].ledcChannel(),
                  servos[i].currentAngle());

    lasers[i].configure(board_config::VL53L0X_XSHUT_PINS[i],
                        board_config::VL53L0X_I2C_ADDRS[i]);
  }

  // 2. Initialize 3x VL53L0X sensors via XSHUT dynamic addressing
  const size_t readySensors = LaserSensor::beginAll(lasers, SLOT_COUNT);
  Serial.printf(
      "[VL53L0X] San sang %u/%u cam bien (SDA=GPIO %d, SCL=GPIO %d).\n",
      static_cast<unsigned int>(readySensors),
      static_cast<unsigned int>(SLOT_COUNT),
      board_config::I2C_SDA_PIN,
      board_config::I2C_SCL_PIN);
  for (size_t i = 0; i < SLOT_COUNT; ++i) {
    Serial.printf("  - Ngan %u: XSHUT=GPIO %u, Addr=0x%02X -> %s\n",
                  board_config::SLOT_IDS[i],
                  lasers[i].xshutPin(),
                  lasers[i].i2cAddress(),
                  lasers[i].isReady() ? "READY" : "NOT_READY");
  }

  // 3. Initialize ESP-NOW on Wi-Fi STA Channel 1
  if (espNow.begin(board_config::ESPNOW_WIFI_CHANNEL,
                   board_config::ESPNOW_PEER_MAC)) {
    Serial.printf("[ESPNOW] San sang CH %u | Local MAC: %s | Peer: %s\n",
                  board_config::ESPNOW_WIFI_CHANNEL,
                  espNow.localMacStr(),
                  espNow.peerMacStr());
  } else {
    Serial.println("[ESPNOW] Khoi tao that bai! Che do Serial CLI van hoat dong.");
  }

  lastHeartbeatMs = millis();
  sendAllTelemetry("BOOT");

  printHelp();
  printPrompt();
}

void loop() {
  pollSerialCli();
  pollEspNowFrames();

  const uint32_t nowMs = millis();

  for (size_t i = 0; i < SLOT_COUNT; ++i) {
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

  if (nowMs - lastHeartbeatMs >= board_config::TELEMETRY_HEARTBEAT_MS) {
    lastHeartbeatMs = nowMs;
    sendAllTelemetry("HEARTBEAT");
  }
}