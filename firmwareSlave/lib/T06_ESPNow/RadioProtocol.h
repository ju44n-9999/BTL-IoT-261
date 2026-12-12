#pragma once

#include <stdint.h>
#include <string.h>

namespace vending {

constexpr uint8_t radioChannel = 6;
constexpr unsigned trayCount = 3;
constexpr unsigned orderIdSize = 33;
constexpr unsigned radioTimeoutMs = 5000;
constexpr unsigned paymentTimeoutMs = 4500;

enum class Message : uint8_t { Stock = 1, Payment, Dispense };
enum class Stock : uint8_t { SensorError, InStock, Empty };
enum class Payment : uint8_t { Paid = 1, Failed, Cancelled };
enum class Dispense : uint8_t {
  Unknown, ServoCycleCompleted, Empty, SensorError, ServoUnavailable,
  PaymentFailed, PaymentCancelled, StorageError, OrderConflict, Busy
};

// Byte-sized fields keep the packet layout the same on both firmwares.
struct Packet {
  uint8_t version = 1;
  Message message{};
  uint8_t session[8]{};
  uint8_t attempt[8]{};
  Stock stock[trayCount]{};
  uint8_t tray = 0;  // User-facing tray number, 1–3.
  uint8_t status = 0;
  char orderId[orderIdSize]{};
  uint8_t tag[16]{};
};
static_assert(sizeof(Packet) == 72, "ESP-NOW packet layout changed");

inline bool validOrderId(const char *id) {
  if (!id) return false;
  const size_t size = strnlen(id, orderIdSize);
  if (size == 0 || size == orderIdSize) return false;
  for (size_t i = 0; i < size; ++i) {
    const char c = id[i];
    if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
          (c >= '0' && c <= '9') || c == '_' || c == '-')) return false;
  }
  return true;
}

inline const char *stockName(Stock stock) {
  switch (stock) {
    case Stock::InStock: return "in_stock";
    case Stock::Empty: return "empty";
    default: return "sensor_error";
  }
}

}  // namespace vending
