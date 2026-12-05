#pragma once
#include <stdbool.h>
#include "esp_err.h"
#include "cJSON.h"
void control_bridge_start(void);
esp_err_t control_bridge_configure(const char *mac, int channel);
cJSON *control_bridge_status(void);
bool control_bridge_snapshot(int distances_mm[3]);
/* Returns a stable error code, or NULL after the radio accepts the request. */
const char *control_bridge_send(int slot, int flag);
