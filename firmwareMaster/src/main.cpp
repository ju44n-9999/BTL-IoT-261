#include <Arduino.h>
#include <cJSON.h>
#include "Config.h"

#if !VENDING_DEMO
extern "C" {
#include "../web_gateway/inc/control_bridge.h"
#include "../web_gateway/inc/network.h"
#include "../web_gateway/inc/server.h"
}
#endif

const int trayCount = 3;
#if VENDING_DEMO
const int invalidDistance = -1;
const bool demoMode = true;
const int demoDistancesMm[trayCount] = {
  VENDING_DEMO_TRAY_1_MM, VENDING_DEMO_TRAY_2_MM, VENDING_DEMO_TRAY_3_MM
};
bool slaveOnline = true;
int distancesMm[trayCount];
#endif

char commandLine[256];
size_t commandLength = 0;
bool discardCommand = false;
unsigned long lastTelemetryMs = 0;

void addStatus(cJSON *message) {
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
  network_start();
  control_bridge_start();
  server_start();
#endif
  lastTelemetryMs = millis() - VENDING_TELEMETRY_INTERVAL_MS;
}

void loop() {
  readCommands();
  unsigned long now = millis();
  if (Serial && now - lastTelemetryMs >= VENDING_TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
  delay(1);
}
