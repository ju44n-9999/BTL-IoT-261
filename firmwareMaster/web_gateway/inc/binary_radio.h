#pragma once
#include <stdint.h>
/* Optional Arduino binary transport; absent in the standalone C web gateway. */
void vending_radio_receive(const uint8_t *data, int size) __attribute__((weak));
