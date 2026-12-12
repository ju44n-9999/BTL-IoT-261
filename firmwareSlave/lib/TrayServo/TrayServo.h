#pragma once

void setupTrayServos();
unsigned trayServoCount();
const char *trayServoStatus(unsigned trayIndex);
bool setTrayServoOpen(unsigned trayIndex, bool open);
bool beginTrayServoCycle(unsigned trayIndex);
void finishTrayServoCycle(unsigned trayIndex);
