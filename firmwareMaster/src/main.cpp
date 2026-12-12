#include <Arduino.h>
#include <cJSON.h>
#include <EspNowLink.h>
#include <esp_random.h>
#include "Config.h"

#if !VENDING_DEMO
extern "C" {
#include "../web_gateway/inc/control_bridge.h"
#include "../web_gateway/inc/network.h"
#include "../web_gateway/inc/server.h"
}
#endif

using namespace vending;
const int invalidDistance = -1;

#if VENDING_DEMO
const bool demoMode = true;
const int demoDistancesMm[trayCount] = {
  VENDING_DEMO_TRAY_1_MM, VENDING_DEMO_TRAY_2_MM, VENDING_DEMO_TRAY_3_MM
};
bool slaveOnline = true;
int distancesMm[trayCount];
#else
const bool demoMode = false;
bool slaveOnline = false;
Packet slaveStock{};
unsigned long lastStockMs = 0;

struct PendingRadioRpc {
  char requestId[33]{};
  Packet packet{};
  unsigned long startedMs = 0;
  unsigned long lastSendMs = 0;
};

PendingRadioRpc pendingPayment;
PendingRadioRpc pendingServo;
#endif

char commandLine[256];
size_t commandLength = 0;
bool discardCommand = false;
unsigned long lastTelemetryMs = 0;

void addLegacyStatus(cJSON *message) {
#if !VENDING_DEMO
  const bool demoMode = false;
  int distancesMm[trayCount];
  const bool slaveOnline = control_bridge_snapshot(distancesMm);
  cJSON *radio = control_bridge_status();
  cJSON *slots = cJSON_DetachItemFromObjectCaseSensitive(radio,"slots");
  if (slots) {
    for (cJSON *slot = slots->child; slot; slot=slot->next) {
      cJSON *applied = cJSON_GetObjectItemCaseSensitive(slot,"controller_command_seq");
      if (cJSON_IsNumber(applied)) {
        cJSON_DeleteItemFromObjectCaseSensitive(slot,"command_seq");
        cJSON_AddNumberToObject(slot,"command_seq",applied->valuedouble);
      }
    }
    cJSON_AddItemToObject(message,"slots",slots);
  }
  cJSON *channel = cJSON_GetObjectItemCaseSensitive(radio,"channel");
  if (cJSON_IsNumber(channel)) cJSON_AddNumberToObject(message,"wifi_channel",channel->valuedouble);
  cJSON_AddBoolToObject(message,"radio_ready",true);
  cJSON_Delete(radio);
#endif
  cJSON_AddBoolToObject(message, "slave_online", slaveOnline);
  cJSON_AddBoolToObject(message, "demo", demoMode);
  cJSON *distances = cJSON_AddArrayToObject(message, "distances_mm");
  for (int distance : distancesMm) {
    if (slaveOnline && distance >= 0) {
      cJSON_AddItemToArray(distances, cJSON_CreateNumber(distance));
    } else {
      cJSON_AddItemToArray(distances, cJSON_CreateNull());
    }
  }
}


void addStatus(cJSON *message) {
#if !VENDING_DEMO
  if (!slaveOnline) { addLegacyStatus(message); return; }
#endif
  cJSON_AddBoolToObject(message, "slave_online", slaveOnline);
  cJSON_AddBoolToObject(message, "demo", demoMode);
  cJSON *statuses = cJSON_AddArrayToObject(message, "tray_statuses");
#if VENDING_DEMO
  cJSON *distances = cJSON_AddArrayToObject(message, "distances_mm");
  for (int distance : distancesMm) {
    if (slaveOnline && distance >= 0) {
      cJSON_AddItemToArray(distances, cJSON_CreateNumber(distance));
    } else {
      cJSON_AddItemToArray(distances, cJSON_CreateNull());
    }
    const Stock stock = distance < 0 ? Stock::SensorError :
                        (distance > 150 ? Stock::Empty : Stock::InStock);
    cJSON_AddItemToArray(statuses, cJSON_CreateString(stockName(stock)));
  }
#else
  for (Stock stock : slaveStock.stock) {
    cJSON_AddItemToArray(statuses, cJSON_CreateString(stockName(stock)));
  }
  if (slaveStock.status & servoTelemetry) {
    cJSON *servos = cJSON_AddArrayToObject(message, "servo_states");
    for (unsigned i = 0; i < trayCount; ++i) {
      const int state = (slaveStock.status & (1U << (i + 3))) ?
                          ((slaveStock.status >> i) & 1U) : -1;
      cJSON_AddItemToArray(servos, cJSON_CreateNumber(state));
    }
  }
#endif
}

void sendMessage(cJSON *message) {
  char line[2048];
  if (cJSON_PrintPreallocated(message, line, sizeof(line), false)) {
    Serial.println(line);
  }
  cJSON_Delete(message);
}

void sendTelemetry() {
  cJSON *message = cJSON_CreateObject();
  cJSON_AddStringToObject(message, "type", "telemetry");
  addStatus(message);
  sendMessage(message);
}

#if VENDING_DEMO
void resetDemo() {
  slaveOnline = true;
  memcpy(distancesMm, demoDistancesMm, sizeof(distancesMm));
}

bool parseDemoNumber(const char *text, int minValue, int maxValue, int &value) {
  char *end;
  long parsed = strtol(text, &end, 10);
  if (end == text || *end != '\0' || parsed < minValue || parsed > maxValue) {
    return false;
  }
  value = static_cast<int>(parsed);
  return true;
}

const char *applyDemoCommand(char *text) {
  const char *separator = " \t\r";
  char *context;
  const char *action = strtok_r(text, separator, &context);
  if (!action) {
    return "invalid_command";
  }
  const char *first = strtok_r(nullptr, separator, &context);
  const char *second = strtok_r(nullptr, separator, &context);
  if (strtok_r(nullptr, separator, &context)) {
    return "invalid_command";
  }

  if (strcmp(action, "set") == 0 && first && second) {
    int tray;
    int distance = invalidDistance;
    if (!parseDemoNumber(first, 1, trayCount, tray)) {
      return "invalid_tray";
    }
    if (strcmp(second, "error") != 0 && !parseDemoNumber(second, 0, 8189, distance)) {
      return "invalid_distance";
    }
    distancesMm[tray - 1] = distance;
  } else if (strcmp(action, "online") == 0 && first && !second) {
    if (strcmp(first, "on") == 0) {
      slaveOnline = true;
    } else if (strcmp(first, "off") == 0) {
      slaveOnline = false;
    } else {
      return "invalid_command";
    }
  } else if (strcmp(action, "reset") == 0 && !first) {
    resetDemo();
  } else if (strcmp(action, "status") != 0 || first) {
    return "invalid_command";
  }
  return nullptr;
}
#endif

void handleDemoCommand(char *text) {
#if VENDING_DEMO
  const char *error = applyDemoCommand(text);
#else
  const char *error = "demo_disabled";
#endif

  cJSON *message = cJSON_CreateObject();
  cJSON_AddStringToObject(message, "type", "demo_result");
  cJSON_AddBoolToObject(message, "ok", !error);
  if (error) {
    cJSON_AddStringToObject(message, "error", error);
  } else {
    addStatus(message);
  }
  sendMessage(message);

  if (!error) {
    lastTelemetryMs = millis();
    sendTelemetry();
  }
}

void sendRpcError(const char *requestId, const char *error) {
  cJSON *message = cJSON_CreateObject();
  cJSON_AddStringToObject(message, "type", "rpc_result");
  cJSON_AddStringToObject(message, "request_id", requestId);
  cJSON *result = cJSON_AddObjectToObject(message, "result");
  cJSON_AddBoolToObject(result, "ok", false);
  cJSON_AddStringToObject(result, "error", error);
  sendMessage(message);
}

#if !VENDING_DEMO
void sendDispenseResult(const Packet &packet) {
  const auto status = static_cast<Dispense>(packet.status);
  const char *reason = nullptr;
  const char *outcome = "rejected";
  switch (status) {
    case Dispense::Unknown: outcome = "unknown"; break;
    case Dispense::ServoCycleCompleted: outcome = "servo_cycle_completed"; break;
    case Dispense::SimulatedSuccess: outcome = "simulated_success"; break;
    case Dispense::Empty: reason = "empty"; break;
    case Dispense::SensorError: reason = "sensor_error"; break;
    case Dispense::ServoUnavailable: reason = "servo_unavailable"; break;
    case Dispense::PaymentFailed: reason = "payment_failed"; break;
    case Dispense::PaymentCancelled: reason = "payment_cancelled"; break;
    case Dispense::StorageError: reason = "storage_error"; break;
    case Dispense::OrderConflict: reason = "order_conflict"; break;
    case Dispense::Busy: reason = "busy"; break;
    default: return;
  }

  cJSON *message = cJSON_CreateObject();
  cJSON_AddStringToObject(message, "type", "rpc_result");
  cJSON_AddStringToObject(message, "request_id", pendingPayment.requestId);
  cJSON *result = cJSON_AddObjectToObject(message, "result");
  cJSON_AddBoolToObject(result, "ok", true);
  cJSON_AddStringToObject(result, "order_id", packet.orderId);
  cJSON_AddNumberToObject(result, "tray_id", packet.tray);
  cJSON_AddStringToObject(result, "dispense_status", outcome);
  if (reason) cJSON_AddStringToObject(result, "reason", reason);
  sendMessage(message);
  pendingPayment = PendingRadioRpc{};
}

void finishServoRpc(const Packet &packet) {
  const char *requestId = pendingServo.requestId;
  const auto status = static_cast<ServoResult>(packet.status);
  if (status == ServoResult::Busy) {
    sendRpcError(requestId, "busy");
  } else if (status == ServoResult::Unavailable) {
    sendRpcError(requestId, "servo_unavailable");
  } else if (packet.status == pendingServo.packet.status) {
    cJSON *message = cJSON_CreateObject();
    cJSON_AddStringToObject(message, "type", "rpc_result");
    cJSON_AddStringToObject(message, "request_id", requestId);
    cJSON *result = cJSON_AddObjectToObject(message, "result");
    cJSON_AddBoolToObject(result, "ok", true);
    cJSON_AddNumberToObject(result, "tray_id", packet.tray);
    cJSON_AddBoolToObject(result, "open", status == ServoResult::Open);
    sendMessage(message);
  } else {
    return;
  }
  pendingServo = PendingRadioRpc{};
}

void serviceRadio() {
  const unsigned long now = millis();
  Packet packet;
  if (readEspNow(packet)) {
    if (packet.message == Message::Stock) {
      bool valid = true;
      for (Stock stock : packet.stock) {
        if (stock != Stock::SensorError && stock != Stock::InStock && stock != Stock::Empty) valid = false;
      }
      if (valid) {
        slaveStock = packet;
        lastStockMs = now;
        slaveOnline = true;
      }
    } else if (packet.message == Message::Dispense && pendingPayment.requestId[0] &&
               packet.tray == pendingPayment.packet.tray &&
               memcmp(packet.attempt, pendingPayment.packet.attempt, sizeof(packet.attempt)) == 0 &&
               memcmp(packet.orderId, pendingPayment.packet.orderId, sizeof(packet.orderId)) == 0 &&
               memcmp(packet.session, pendingPayment.packet.session, sizeof(packet.session)) == 0) {
      sendDispenseResult(packet);
    } else if (packet.message == Message::ServoResult && pendingServo.requestId[0] &&
               now - pendingServo.startedMs < servoTimeoutMs &&
               packet.tray == pendingServo.packet.tray &&
               memcmp(packet.attempt, pendingServo.packet.attempt, sizeof(packet.attempt)) == 0 &&
               memcmp(packet.session, pendingServo.packet.session, sizeof(packet.session)) == 0) {
      finishServoRpc(packet);
    }
  }

  if (slaveOnline && now - lastStockMs >= radioTimeoutMs) slaveOnline = false;
  if (pendingServo.requestId[0] &&
      (!slaveOnline || now - pendingServo.startedMs >= servoTimeoutMs ||
       memcmp(slaveStock.session, pendingServo.packet.session, sizeof(slaveStock.session)) != 0)) {
    sendRpcError(pendingServo.requestId, "servo_unconfirmed");
    pendingServo = PendingRadioRpc{};
  }
  if (!pendingPayment.requestId[0]) return;
  if (now - pendingPayment.startedMs >= paymentTimeoutMs || !slaveOnline ||
      memcmp(slaveStock.session, pendingPayment.packet.session, sizeof(slaveStock.session)) != 0) {
    Packet unknown = pendingPayment.packet;
    unknown.status = static_cast<uint8_t>(Dispense::Unknown);
    sendDispenseResult(unknown);
  } else if (now - pendingPayment.lastSendMs >= 400) {
    sendEspNow(pendingPayment.packet);
    pendingPayment.lastSendMs = now;
  }
}
#endif

void handleServoRpc(const char *requestId, const cJSON *params) {
#if VENDING_DEMO
  sendRpcError(requestId, "servo_disabled_in_demo");
#else
  const auto *tray = cJSON_GetObjectItemCaseSensitive(params, "tray_id");
  const auto *open = cJSON_GetObjectItemCaseSensitive(params, "open");
  if (!cJSON_IsNumber(tray) || tray->valuedouble < 1 || tray->valuedouble > trayCount ||
      tray->valuedouble != tray->valueint || !cJSON_IsBool(open)) {
    sendRpcError(requestId, "invalid_servo");
    return;
  }
  if (!slaveOnline) {
    sendRpcError(requestId, "slave_offline");
    return;
  }
  if (!(slaveStock.status & servoTelemetry) || !(slaveStock.status & (1U << (tray->valueint + 2)))) {
    sendRpcError(requestId, "servo_unavailable");
    return;
  }
  if (pendingPayment.requestId[0] || pendingServo.requestId[0]) {
    sendRpcError(requestId, "busy");
    return;
  }
  Packet packet{};
  packet.message = Message::ServoSet;
  esp_fill_random(packet.attempt, sizeof(packet.attempt));
  memcpy(packet.session, slaveStock.session, sizeof(packet.session));
  packet.tray = static_cast<uint8_t>(tray->valueint);
  packet.status = cJSON_IsTrue(open) ? 1 : 0;
  if (!sendEspNow(packet)) {
    sendRpcError(requestId, "radio_unavailable");
    return;
  }
  memcpy(pendingServo.requestId, requestId, sizeof(pendingServo.requestId));
  pendingServo.packet = packet;
  pendingServo.startedMs = millis();
#endif
}

void handlePaymentRpc(const char *requestId, const cJSON *params) {
#if VENDING_DEMO
  sendRpcError(requestId, "payment_disabled_in_demo");
#else
  const char *id = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(params, "order_id"));
  const auto *tray = cJSON_GetObjectItemCaseSensitive(params, "tray_id");
  const char *status = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(params, "payment_status"));
  if (!validOrderId(id) || !cJSON_IsNumber(tray) ||
      tray->valuedouble < 1 || tray->valuedouble > trayCount ||
      tray->valuedouble != tray->valueint || !status) {
    sendRpcError(requestId, "invalid_payment");
    return;
  }
  Payment payment;
  if (strcmp(status, "paid") == 0) payment = Payment::Paid;
  else if (strcmp(status, "failed") == 0) payment = Payment::Failed;
  else if (strcmp(status, "cancelled") == 0) payment = Payment::Cancelled;
  else {
    sendRpcError(requestId, "invalid_payment");
    return;
  }
  if (!slaveOnline) {
    sendRpcError(requestId, "slave_offline");
    return;
  }
  if (pendingPayment.requestId[0] || pendingServo.requestId[0]) {
    sendRpcError(requestId, "busy");
    return;
  }

  Packet packet{};
  packet.message = Message::Payment;
  esp_fill_random(packet.attempt, sizeof(packet.attempt));
  memcpy(packet.session, slaveStock.session, sizeof(packet.session));
  strcpy(packet.orderId, id);
  packet.tray = static_cast<uint8_t>(tray->valueint);
  packet.status = static_cast<uint8_t>(payment);
  if (!sendEspNow(packet)) {
    sendRpcError(requestId, "radio_unavailable");
    return;
  }
  memcpy(pendingPayment.requestId, requestId, sizeof(pendingPayment.requestId));
  pendingPayment.packet = packet;
  pendingPayment.startedMs = pendingPayment.lastSendMs = millis();
#endif
}

void handleCommand() {
#if !VENDING_DEMO
  if (strcmp(commandLine, "web key") == 0 || strcmp(commandLine, "web key\r") == 0) {
    cJSON *message = cJSON_CreateObject();
    cJSON_AddStringToObject(message, "type", "web_setup");
    cJSON_AddStringToObject(message, "url", "http://192.168.4.1/hardware");
    cJSON_AddStringToObject(message, "setup_key", network_setup_key());
    sendMessage(message);
    return;
  }
#endif
  if (strncmp(commandLine, "demo ", 5) == 0) {
    handleDemoCommand(commandLine + 5);
    return;
  }

  cJSON *command = cJSON_ParseWithOpts(commandLine, nullptr, true);
  const char *type = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "type"));
  const char *requestId = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "request_id"));
  const char *method = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "method"));

  if (type && strcmp(type, "rpc") == 0 && requestId && strlen(requestId) == 32 && method) {
    if (strcmp(method, "paymentResult") == 0) {
      handlePaymentRpc(requestId, cJSON_GetObjectItemCaseSensitive(command, "params"));
    } else if (strcmp(method, "setServo") == 0) {
      handleServoRpc(requestId, cJSON_GetObjectItemCaseSensitive(command, "params"));
    } else if (strcmp(method, "getStatus") == 0) {
      cJSON *message = cJSON_CreateObject();
      cJSON_AddStringToObject(message, "type", "rpc_result");
      cJSON_AddStringToObject(message, "request_id", requestId);
      cJSON *result = cJSON_AddObjectToObject(message, "result");
      cJSON_AddBoolToObject(result, "ok", true);
      addStatus(result);
      sendMessage(message);
    } else {
      sendRpcError(requestId, "unsupported_method");
    }
  }

  cJSON_Delete(command);
}

void readCommands() {
  while (Serial.available() > 0) {
    char next = Serial.read();
    if (next == '\n') {
      if (!discardCommand && commandLength > 0) {
        commandLine[commandLength] = '\0';
        handleCommand();
      }
      commandLength = 0;
      discardCommand = false;
    } else if (!discardCommand) {
      if (commandLength == sizeof(commandLine) - 1 || next == '\0') {
        discardCommand = true;
      } else {
        commandLine[commandLength++] = next;
      }
    }
  }
}

void setup() {
  Serial.begin(VENDING_SERIAL_BAUD);
#if VENDING_DEMO
  resetDemo();
#else
  network_start();
  control_bridge_start();
  if (!setupEspNow(true)) Serial.println("ESP-NOW binary transport unavailable");
  server_start();
#endif
  lastTelemetryMs = millis() - VENDING_TELEMETRY_INTERVAL_MS;
}

void loop() {
#if !VENDING_DEMO
  serviceRadio();
#endif
  readCommands();
  unsigned long now = millis();
  if (Serial && now - lastTelemetryMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
  delay(1);
}
