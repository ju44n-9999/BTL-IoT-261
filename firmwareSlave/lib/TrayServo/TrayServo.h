#pragma once

void setupTrayServos();
unsigned trayServoCount();
const char *trayServoStatus(unsigned trayIndex);
int trayServoState(unsigned trayIndex);
bool setTrayServoOpen(unsigned trayIndex, bool open, unsigned long autoCloseMs = 0);
void serviceTrayServos();
bool beginTrayServoCycle(unsigned trayIndex);
void finishTrayServoCycle(unsigned trayIndex);
