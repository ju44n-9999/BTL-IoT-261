#include <Arduino.h>
#include <cJSON.h>
#include "Config.h"

#if !VENDING_DEMO
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/queue.h>
#endif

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

#if !VENDING_DEMO
namespace {

struct RadioFrame {
  uint8_t sender[6];
  char json[ESP_NOW_MAX_DATA_LEN + 1];
};

QueueHandle_t radioQueue = nullptr;
uint8_t slaveMac[6] = {};
uint32_t lastSlaveSeenMs = 0;
uint32_t lastTraySeenMs[trayCount] = {};

void onReceive(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (!info || !data || len <= 0 || len > ESP_NOW_MAX_DATA_LEN ||
      memchr(data, '\0', len)) {
    return;
  }
  RadioFrame frame;
  memcpy(frame.sender, info->src_addr, sizeof(frame.sender));
  memcpy(frame.json, data, len);
  frame.json[len] = '\0';
  xQueueSend(radioQueue, &frame, 0);
}

bool beginRadio() {
  radioQueue = xQueueCreate(8, sizeof(RadioFrame));
  if (!radioQueue || !WiFi.mode(WIFI_STA)) {
    return false;
  }
  WiFi.setAutoReconnect(false);
  WiFi.disconnect();
  return esp_wifi_set_channel(VENDING_ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE) == ESP_OK &&
         esp_now_init() == ESP_OK &&
         esp_now_register_recv_cb(onReceive) == ESP_OK;
}

void readRadio() {
  if (!radioQueue) {
    return;
  }
  const uint32_t now = millis();
  if (now - lastSlaveSeenMs >= VENDING_SLAVE_TIMEOUT_MS) {
    slaveOnline = false;
  }
  for (int i = 0; i < trayCount; ++i) {
    if (now - lastTraySeenMs[i] >= VENDING_SLAVE_TIMEOUT_MS) {
      distancesMm[i] = invalidDistance;
    }
  }

  RadioFrame frame;
  while (xQueueReceive(radioQueue, &frame, 0) == pdTRUE) {
    if (slaveOnline && memcmp(frame.sender, slaveMac, sizeof(slaveMac)) != 0) {
      continue;
    }
    cJSON *packet = cJSON_ParseWithOpts(frame.json, nullptr, true);
    const cJSON *id = cJSON_GetObjectItemCaseSensitive(packet, "id");
    const cJSON *distance = cJSON_GetObjectItemCaseSensitive(packet, "distance_mm");
    const bool validId = cJSON_IsNumber(id) && id->valueint >= 1 &&
                         id->valueint <= trayCount && id->valuedouble == id->valueint;
    const bool validDistance = cJSON_IsNumber(distance) && distance->valueint >= 0 &&
                               distance->valueint <= 8189 &&
                               distance->valuedouble == distance->valueint;
    if (validId && (validDistance || cJSON_IsNull(distance))) {
      if (!slaveOnline) {
        memcpy(slaveMac, frame.sender, sizeof(slaveMac));
      }
      const int index = id->valueint - 1;
      distancesMm[index] = validDistance ? distance->valueint : invalidDistance;
      lastTraySeenMs[index] = now;
      lastSlaveSeenMs = now;
      slaveOnline = true;
    }
    cJSON_Delete(packet);
  }
}

}  // namespace
#endif

void addStatus(cJSON *message) {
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

void sendMessage(cJSON *message) {
  char line[256];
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
  if (!beginRadio()) {
    Serial.println("{\"type\":\"radio_error\",\"error\":\"espnow_init_failed\"}");
  }
#endif
  lastTelemetryMs = millis() - VENDING_TELEMETRY_INTERVAL_MS;
}

void loop() {
#if !VENDING_DEMO
  readRadio();
#endif
  readCommands();
  unsigned long now = millis();
  if (Serial && now - lastTelemetryMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
  delay(1);
}
