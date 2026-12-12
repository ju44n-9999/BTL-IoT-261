#pragma once

#include <RadioProtocol.h>

void setupStockSensors();
unsigned stockSensorCount();
vending::Stock readStockStatus(unsigned trayIndex);
