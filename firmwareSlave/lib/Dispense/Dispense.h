#pragma once

#include <RadioProtocol.h>

void setupDispense();
void serviceDispense();
bool dispenseActive();
void handlePayment(const vending::Packet &request);
