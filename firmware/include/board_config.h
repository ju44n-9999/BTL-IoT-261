#pragma once

#include <stddef.h>
#include <stdint.h>

namespace board_config {

// Number of vending slots controlled simultaneously by this ESP32-S3-N16R8 MCU
constexpr size_t SLOT_COUNT = 3;
constexpr uint8_t SLOT_IDS[SLOT_COUNT] = {1, 2, 3};

// Serial CLI (UART0 via COM/UART port on ESP32-S3-DevKitC-1 N16R8)
constexpr uint32_t SERIAL_BAUD_RATE = 115200;
constexpr uint32_t SERIAL_BOOT_GRACE_MS = 1000;
constexpr size_t SERIAL_CMD_BUF_SIZE = 128;

// VL53L0X Laser Sensors (shared I2C bus + 3 XSHUT pins for dynamic addressing)
// Safe GPIOs on ESP32-S3-N16R8 (avoid GPIO 26-32 Flash, 35-37 OPI PSRAM, 0/3/45/46 strapping)
constexpr int I2C_SDA_PIN = 8;
constexpr int I2C_SCL_PIN = 9;
constexpr uint16_t I2C_TIMEOUT_MS = 500;

constexpr uint8_t VL53L0X_XSHUT_PINS[SLOT_COUNT] = {15, 16, 17};
constexpr uint8_t VL53L0X_I2C_ADDRS[SLOT_COUNT] = {0x30, 0x31, 0x32};
constexpr uint32_t VL53L0X_XSHUT_SETTLE_MS = 10;

constexpr uint16_t VL53L0X_TIMEOUT_MS = 500;
constexpr uint32_t VL53L0X_POLL_INTERVAL_MS = 100;
constexpr uint16_t VL53L0X_OUT_OF_RANGE_MM = 8190;
constexpr uint8_t VL53L0X_MAX_CONSECUTIVE_TIMEOUTS = 5;

// Stock detection rule:
// - distance >= 200 mm (or OutOfRange) continuously for 3000 ms => stock = 0 (empty)
// - valid distance < 200 mm (2 consecutive samples) => stock = 1 (in stock)
constexpr uint16_t STOCK_EMPTY_THRESHOLD_MM = 200;
constexpr uint32_t STOCK_EMPTY_HOLD_MS = 3000;
constexpr uint8_t STOCK_PRESENT_DEBOUNCE_SAMPLES = 2;

// 3x Servo SG90 (180 deg) on LEDC channels 0, 1, 2
constexpr uint8_t SERVO_PINS[SLOT_COUNT] = {4, 5, 6};
constexpr uint8_t SERVO_LEDC_CHANNELS[SLOT_COUNT] = {0, 1, 2};
constexpr uint32_t SERVO_PWM_FREQ_HZ = 50;
constexpr uint8_t SERVO_PWM_RES_BITS = 16;
constexpr uint32_t SERVO_PERIOD_US = 20000;
constexpr uint32_t SERVO_MIN_PULSE_US = 500;
constexpr uint32_t SERVO_MAX_PULSE_US = 2400;
constexpr int SERVO_MIN_ANGLE = 0;
constexpr int SERVO_MAX_ANGLE = 180;

// Servo angle mapping & auto-close timer:
// - 90 deg  = open   (servo = 1), automatically closes back to 180 deg after 3000 ms
// - 180 deg = closed (servo = 0), default state at boot
constexpr int SERVO_OPEN_ANGLE = 90;
constexpr int SERVO_CLOSED_ANGLE = 180;
constexpr int SERVO_HOME_ANGLE = SERVO_CLOSED_ANGLE;
constexpr uint32_t SERVO_AUTO_CLOSE_MS = 3000;

// ESP-NOW Telemetry & Command configuration
constexpr uint8_t ESPNOW_WIFI_CHANNEL = 1;
constexpr uint8_t ESPNOW_PEER_MAC[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
constexpr size_t ESPNOW_MAX_PAYLOAD_LEN = 250;
constexpr size_t ESPNOW_RX_QUEUE_SIZE = 8;
constexpr uint32_t TELEMETRY_HEARTBEAT_MS = 1000UL;  // Live web telemetry: once per second

}  // namespace board_config