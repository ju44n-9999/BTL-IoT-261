#pragma once

/* Fixed development AP credentials. Change here, then rebuild and upload. */
#define GATEWAY_AP_SSID "VendoAI-Gateway"
#define GATEWAY_AP_PASSWORD "VendoAI123"
#define GATEWAY_AP_CHANNEL 1
#define GATEWAY_AP_MAX_CLIENTS 4

_Static_assert(sizeof(GATEWAY_AP_SSID) > 1 && sizeof(GATEWAY_AP_SSID) <= 33,
               "AP SSID must contain 1..32 bytes");
_Static_assert(sizeof(GATEWAY_AP_PASSWORD) >= 9 && sizeof(GATEWAY_AP_PASSWORD) <= 64,
               "WPA2 password must contain 8..63 bytes");
_Static_assert(GATEWAY_AP_CHANNEL >= 1 && GATEWAY_AP_CHANNEL <= 13,
               "AP channel must be 1..13");
