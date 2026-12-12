#pragma once

#include "RadioProtocol.h"

bool setupEspNow(bool sharedRadio = false);
bool sendEspNow(vending::Packet packet);
bool readEspNow(vending::Packet &packet);
