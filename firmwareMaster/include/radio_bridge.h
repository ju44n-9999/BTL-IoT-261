#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#include "radio_protocol.h"
#ifdef __cplusplus
}
#endif
bool radio_begin();
bool radio_latest(unsigned slot, radio_reading_t &reading, uint32_t &age_ms);
void radio_poll();
