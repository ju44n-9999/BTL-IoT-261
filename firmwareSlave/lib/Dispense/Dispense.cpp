#include "Dispense.h"

#include <Arduino.h>
#include <EspNowLink.h>
#include <StockSensor.h>
#include <TrayServo.h>
#include <mbedtls/md.h>
#include <nvs.h>

namespace {

using namespace vending;

#if defined(VENDING_SIMULATED_DISPENSE) && VENDING_SIMULATED_DISPENSE
constexpr unsigned servoOpenMs = 2000;
constexpr auto cycleResult = Dispense::SimulatedSuccess;
#else
constexpr unsigned servoOpenMs = 900;
constexpr auto cycleResult = Dispense::ServoCycleCompleted;
#endif

struct OrderRecord {
  char id[orderIdSize]{};
  uint8_t tray = 0;
  Dispense result = Dispense::Unknown;
};

nvs_handle_t ledger;
bool ledgerReady = false;
bool cycling = false;
unsigned long openedAt = 0;
Packet activeOrder{};

bool orderKey(const char *id, char (&key)[15]) {
  uint8_t hash[32];
  if (mbedtls_md(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                 reinterpret_cast<const uint8_t *>(id), strlen(id), hash) != 0) return false;
  for (unsigned i = 0; i < 7; ++i) {
    snprintf(key + i * 2, 3, "%02x", static_cast<unsigned>(hash[i]));
  }
  return true;
}

bool save(const char *key, const OrderRecord &record) {
  return nvs_set_blob(ledger, key, &record, sizeof(record)) == ESP_OK &&
         nvs_commit(ledger) == ESP_OK;
}

void reply(Packet packet, Dispense result) {
  packet.message = Message::Dispense;
  packet.status = static_cast<uint8_t>(result);
  sendEspNow(packet);
}

OrderRecord orderRecord(const Packet &request, Dispense result) {
  OrderRecord record{};
  memcpy(record.id, request.orderId, sizeof(record.id));
  record.tray = request.tray;
  record.result = result;
  return record;
}

}  // namespace

void setupDispense() {
  ledgerReady = nvs_open("vending_orders", NVS_READWRITE, &ledger) == ESP_OK;
}

void serviceDispense() {
  if (!cycling || millis() - openedAt < servoOpenMs) return;
  finishTrayServoCycle(activeOrder.tray - 1);
  cycling = false;
  char key[15];
  const bool saved = orderKey(activeOrder.orderId, key) &&
                    save(key, orderRecord(activeOrder, cycleResult));
  reply(activeOrder, saved ? cycleResult : Dispense::Unknown);
}

bool dispenseActive() {
  return cycling;
}

void handlePayment(const Packet &request) {
  if (!validOrderId(request.orderId) || request.tray < 1 || request.tray > trayCount) return;
  const auto payment = static_cast<Payment>(request.status);
  if (payment != Payment::Paid && payment != Payment::Failed && payment != Payment::Cancelled) return;

  if (cycling && strcmp(activeOrder.orderId, request.orderId) == 0) {
    if (activeOrder.tray != request.tray) reply(request, Dispense::OrderConflict);
    return;
  }

  char key[15];
  if (!ledgerReady || !orderKey(request.orderId, key)) {
    reply(request, Dispense::StorageError);
    return;
  }

  OrderRecord previous{};
  size_t size = sizeof(previous);
  const esp_err_t result = nvs_get_blob(ledger, key, &previous, &size);
  if (result == ESP_OK && size == sizeof(previous)) {
    const bool sameOrder = memcmp(previous.id, request.orderId, sizeof(previous.id)) == 0 &&
                           previous.tray == request.tray;
    reply(request, sameOrder ? previous.result : Dispense::OrderConflict);
    return;
  }
  if (result != ESP_ERR_NVS_NOT_FOUND) {
    reply(request, Dispense::StorageError);
    return;
  }

  if (payment != Payment::Paid) {
    const auto rejected = payment == Payment::Failed ? Dispense::PaymentFailed : Dispense::PaymentCancelled;
    reply(request, save(key, orderRecord(request, rejected)) ? rejected : Dispense::StorageError);
    return;
  }
  if (cycling) {
    reply(request, Dispense::Busy);
    return;
  }

  const unsigned trayIndex = request.tray - 1;
  const Stock stock = readStockStatus(trayIndex);
  if (stock != Stock::InStock) {
    const auto rejected = stock == Stock::Empty ? Dispense::Empty : Dispense::SensorError;
    reply(request, save(key, orderRecord(request, rejected)) ? rejected : Dispense::StorageError);
    return;
  }

  // Reserve the order before moving the servo. Interrupted cycles remain unknown on reboot.
  if (!save(key, orderRecord(request, Dispense::Unknown))) {
    reply(request, Dispense::StorageError);
    return;
  }
  if (!beginTrayServoCycle(trayIndex)) {
    const auto rejected = Dispense::ServoUnavailable;
    reply(request, save(key, orderRecord(request, rejected)) ? rejected : Dispense::Unknown);
    return;
  }

  activeOrder = request;
  openedAt = millis();
  cycling = true;
}
