#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef struct {
    int id, stock, servo, angle_deg, distance_mm;
    char sensor_status[16];
    uint32_t seq, command_seq;
} radio_reading_t;
/* Strict parser for controller telemetry. Invalid distances never become zero mm. */
bool radio_parse(const char *data, size_t length, radio_reading_t *reading);
