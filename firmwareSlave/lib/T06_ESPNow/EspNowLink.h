#pragma once

#include "RadioProtocol.h"

bool setupEspNow();
bool sendEspNow(vending::Packet packet);
bool readEspNow(vending::Packet &packet);
