#pragma once
#include <stdbool.h>
#include <stddef.h>
#include "esp_err.h"
#include "cJSON.h"
void network_start(void);
bool network_online(void);
void network_backend(char *out, size_t size);
cJSON *network_status(void);
esp_err_t network_save(const char *ssid, const char *password, const char *backend);
void network_apply_saved(void);
const char *network_setup_key(void);

void network_rotate_setup_key(void);
