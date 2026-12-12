#pragma once

// Number of vending slots controlled simultaneously by this ESP32-S3-N16R8 MCU
#define VENDING_SLOT_COUNT 3U
#define VENDING_SLOT_IDS {1, 2, 3}

// Serial CLI (UART0 via COM/UART port on ESP32-S3-DevKitC-1 N16R8)
#define VENDING_SERIAL_BAUD 115200UL
#define VENDING_SERIAL_BOOT_GRACE_MS 1000UL
#define VENDING_SERIAL_CMD_BUF_SIZE 128U

// VL53L0X Laser Sensors (shared I2C bus + 3 XSHUT pins for dynamic addressing)
// Safe GPIOs on ESP32-S3-N16R8 (avoid GPIO 26-32 Flash, 35-37 OPI PSRAM, 0/3/45/46 strapping)
#define VENDING_I2C_SDA_PIN 8
#define VENDING_I2C_SCL_PIN 9
#define VENDING_I2C_TIMEOUT_MS 500U

#define VENDING_VL53L0X_XSHUT_PINS {15, 16, 17}
#define VENDING_VL53L0X_I2C_ADDRS {0x30, 0x31, 0x32}
#define VENDING_VL53L0X_XSHUT_SETTLE_MS 10UL

#define VENDING_VL53L0X_TIMEOUT_MS 500U
#define VENDING_VL53L0X_POLL_INTERVAL_MS 100UL
#define VENDING_VL53L0X_OUT_OF_RANGE_MM 8190U
#define VENDING_VL53L0X_MAX_CONSECUTIVE_TIMEOUTS 5U

// Stock detection rule:
// - distance >= 200 mm (or OutOfRange) continuously for 3000 ms => stock = 0 (empty)
// - valid distance < 200 mm (2 consecutive samples) => stock = 1 (in stock)
#define VENDING_STOCK_EMPTY_THRESHOLD_MM 200U
#define VENDING_STOCK_EMPTY_HOLD_MS 3000UL
#define VENDING_STOCK_PRESENT_DEBOUNCE_SAMPLES 2U

// 3x Servo SG90 (180 deg)
#define VENDING_SERVO_PINS {4, 5, 6}
#define VENDING_SERVO_PWM_FREQ_HZ 50UL
#define VENDING_SERVO_PWM_RES_BITS 14U
#define VENDING_SERVO_PERIOD_US (1000000UL / VENDING_SERVO_PWM_FREQ_HZ)
#define VENDING_SERVO_MIN_PULSE_US 500UL
#define VENDING_SERVO_MAX_PULSE_US 2400UL
#define VENDING_SERVO_MIN_ANGLE 0
#define VENDING_SERVO_MAX_ANGLE 180

// Servo angle mapping & auto-close timer:
// - 90 deg  = open   (servo = 1), automatically closes back to 180 deg after 3000 ms
// - 180 deg = closed (servo = 0), default state at boot
#define VENDING_SERVO_OPEN_ANGLE 90
#define VENDING_SERVO_CLOSED_ANGLE 180
#define VENDING_SERVO_HOME_ANGLE VENDING_SERVO_CLOSED_ANGLE
#define VENDING_SERVO_AUTO_CLOSE_MS 3000UL

// ESP-NOW Telemetry & Command configuration
#define VENDING_ESPNOW_CHANNEL 1U
#define VENDING_ESPNOW_PEER_MAC {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}
#define VENDING_ESPNOW_MAX_PAYLOAD_LEN 250U
#define VENDING_ESPNOW_RX_QUEUE_SIZE 8U
#define VENDING_TELEMETRY_INTERVAL_MS 5000UL
