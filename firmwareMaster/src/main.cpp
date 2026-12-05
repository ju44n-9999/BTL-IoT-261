#include <Arduino.h>
#include <cJSON.h>
#include <esp_wifi.h>
#include "Config.h"
#include "radio_bridge.h"

const int trayCount = 3;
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
int distancesMm[trayCount] = {invalidDistance, invalidDistance, invalidDistance};
#endif

char commandLine[256];
size_t commandLength = 0;
bool discardCommand = false;
unsigned long lastTelemetryMs = 0;
bool radioReady = false;

void addStatus(cJSON *message) {
#if !VENDING_DEMO
  uint8_t primary = 0;
  wifi_second_chan_t secondary = WIFI_SECOND_CHAN_NONE;
  cJSON_AddBoolToObject(message, "radio_ready", radioReady);
  if (radioReady && esp_wifi_get_channel(&primary, &secondary) == ESP_OK) {
    cJSON_AddNumberToObject(message, "wifi_channel", primary);
  } else {
    cJSON_AddNullToObject(message, "wifi_channel");
  }
#endif
#if !VENDING_DEMO
  slaveOnline = false;
  for (unsigned i = 0; i < 3; ++i) {
    radio_reading_t reading; uint32_t age;
    bool online = radio_latest(i, reading, age);
    if (online) slaveOnline = true;
    distancesMm[i] = online ? reading.distance_mm : invalidDistance;
  }
#endif
  cJSON_AddBoolToObject(message, "slave_online", slaveOnline);
  cJSON_AddBoolToObject(message, "demo", demoMode);
#if !VENDING_DEMO
  cJSON *slots = cJSON_AddArrayToObject(message, "slots");
  for (unsigned i = 0; i < 3; ++i) {
    radio_reading_t reading; uint32_t age = 0;
    bool online = radio_latest(i, reading, age);
    cJSON *slot = cJSON_CreateObject(); cJSON_AddItemToArray(slots, slot);
    cJSON_AddNumberToObject(slot, "id", i + 1);
    cJSON_AddBoolToObject(slot, "online", online);
    if (!online) continue;
    cJSON_AddNumberToObject(slot, "age_ms", age);
    cJSON_AddNumberToObject(slot, "seq", reading.seq);
    cJSON_AddNumberToObject(slot, "stock", reading.stock);
    cJSON_AddNumberToObject(slot, "servo", reading.servo);
    cJSON_AddNumberToObject(slot, "angle_deg", reading.angle_deg);
    cJSON_AddNumberToObject(slot, "command_seq", reading.command_seq);
    cJSON_AddStringToObject(slot, "sensor_status", reading.sensor_status);
    if (reading.distance_mm >= 0) cJSON_AddNumberToObject(slot, "distance_mm", reading.distance_mm);
    else cJSON_AddNullToObject(slot, "distance_mm");
  }
#endif
  cJSON *distances = cJSON_AddArrayToObject(message, "distances_mm");
  for (int distance : distancesMm) {
    if (slaveOnline && distance >= 0) {
      cJSON_AddItemToArray(distances, cJSON_CreateNumber(distance));
    } else {
      cJSON_AddItemToArray(distances, cJSON_CreateNull());
    }
  }
}

void sendMessage(cJSON *message) {
  char line[1800];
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

void handleCommand() {
  if (strncmp(commandLine, "demo ", 5) == 0) {
    handleDemoCommand(commandLine + 5);
    return;
  }

  cJSON *command = cJSON_ParseWithOpts(commandLine, nullptr, true);
  const char *type = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "type"));
  const char *requestId = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "request_id"));
  const char *method = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(command, "method"));

  if (type && strcmp(type, "rpc") == 0 && requestId && strlen(requestId) == 32 && method) {
    cJSON *message = cJSON_CreateObject();
    cJSON_AddStringToObject(message, "type", "rpc_result");
    cJSON_AddStringToObject(message, "request_id", requestId);
    cJSON *result = cJSON_AddObjectToObject(message, "result");
    bool supported = strcmp(method, "getStatus") == 0;
    cJSON_AddBoolToObject(result, "ok", supported);
    if (supported) {
      addStatus(result);
    } else {
      cJSON_AddStringToObject(result, "error", "unsupported_method");
    }
    sendMessage(message);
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
  radioReady = radio_begin();
  if (!radioReady) Serial.println("{\"type\":\"radio_error\"}");
#endif
  lastTelemetryMs = millis() - VENDING_TELEMETRY_INTERVAL_MS;
}

void loop() {
#if !VENDING_DEMO
  radio_poll();
#endif
  readCommands();
  unsigned long now = millis();
  if (Serial && now - lastTelemetryMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
  delay(1);
}
