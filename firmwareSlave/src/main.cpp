#include <Arduino.h>
#include <Wire.h>
#include <VL53L0X.h>

#define I2C_SDA 5
#define I2C_SCL 4

VL53L0X sensor;

void setup() {
  Serial.begin(115200);
  delay(1000);

  Wire.begin(I2C_SDA, I2C_SCL);

  sensor.setTimeout(500);
  if (!sensor.init()) {
    Serial.println("Khong tim thay VL53L0X! Kiem tra lai day noi.");
    while (true) delay(1000);
  }

  sensor.startContinuous();  // do lien tuc, nhanh nhat co the
  Serial.println("VL53L0X san sang.");
}

void loop() {
  uint16_t distance = sensor.readRangeContinuousMillimeters();

  if (sensor.timeoutOccurred()) {
    Serial.println("Timeout!");
  } else if (distance >= 8190) {
    Serial.println("Ngoai tam do");
  } else {
    Serial.printf("Khoang cach: %u mm\n", distance);
  }

  delay(100);
}
