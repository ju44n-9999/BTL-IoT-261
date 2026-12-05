#pragma once

#define VENDING_SERIAL_BAUD 115200
#define VENDING_TELEMETRY_INTERVAL_MS 1000UL

#ifndef VENDING_DEMO
#define VENDING_DEMO 0
#endif

#define VENDING_DEMO_TRAY_1_MM 90
#define VENDING_DEMO_TRAY_2_MM 180
#define VENDING_DEMO_TRAY_3_MM 150

#if __has_include("Secrets.h")
#include "Secrets.h"
#endif

#define VENDING_ESPNOW_CHANNEL 1
#define VENDING_SLAVE_TIMEOUT_MS 5000UL
