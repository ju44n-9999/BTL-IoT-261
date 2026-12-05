#include <string.h>
#include <unity.h>

#include "espnow_protocol.h"
#include "serial_cmd.h"
#include "slot_logic.h"

namespace {

vending_core::SlotConfig makeDefaultConfig(uint8_t id = 1) {
  vending_core::SlotConfig cfg;
  cfg.slotId = id;
  cfg.emptyThresholdMm = 200;
  cfg.emptyHoldMs = 3000;
  cfg.presentDebounceSamples = 2;
  cfg.openAngleDeg = 90;
  cfg.closedAngleDeg = 180;
  cfg.servoAutoCloseMs = 3000;
  return cfg;
}

}  // namespace

void setUp(void) {}
void tearDown(void) {}

// --- 1. Laser Stock Detection Tests (>= 200 mm for 3s => empty, < 200 mm => in stock) ---

void test_slot_initial_state_is_empty_and_closed(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(1));

  TEST_ASSERT_EQUAL_UINT8(1, slot.slotId());
  TEST_ASSERT_EQUAL_UINT8(0, slot.stockState());
  TEST_ASSERT_EQUAL_UINT8(0, slot.servoState());
  TEST_ASSERT_FALSE(slot.isServoOpen());
  TEST_ASSERT_EQUAL_INT(180, slot.targetServoAngle());
}

void test_laser_below_200mm_transitions_to_in_stock_after_debounce(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(1));

  // Single sample < 200mm should wait for 2nd confirmation sample
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 199, 100));
  TEST_ASSERT_EQUAL_UINT8(0, slot.stockState());

  // Second consecutive sample < 200mm flips stock to 1
  TEST_ASSERT_TRUE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 120, 200));
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());
}

void test_laser_at_or_above_200mm_requires_full_3000ms_to_become_empty(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(2));

  // Put item in stock first
  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 80, 100);
  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 80, 200);
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  // Start reading >= 200mm at t = 1000 ms (exact boundary 200mm counts as >= 200mm)
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 200, 1000));
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  // At t = 3999 ms (2999 ms elapsed) -> still in stock!
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 250, 3999));
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  // At t = 4000 ms (3000 ms elapsed) -> transitions to empty (stock = 0)
  TEST_ASSERT_TRUE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 250, 4000));
  TEST_ASSERT_EQUAL_UINT8(0, slot.stockState());

  // Subsequent >= 200mm samples do not re-trigger state change
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 300, 4100));
}

void test_laser_out_of_range_counts_toward_3s_empty_window(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(3));

  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 50, 0);
  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 50, 100);
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  TEST_ASSERT_FALSE(slot.onLaserSample(
      vending_core::LaserSampleStatus::OutOfRange, 8190, 500));
  TEST_ASSERT_FALSE(slot.onLaserSample(
      vending_core::LaserSampleStatus::OutOfRange, 8190, 3400));
  TEST_ASSERT_TRUE(slot.onLaserSample(
      vending_core::LaserSampleStatus::OutOfRange, 8190, 3500));
  TEST_ASSERT_EQUAL_UINT8(0, slot.stockState());
}

void test_laser_brief_spike_resets_3s_empty_timer_when_item_still_present(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(1));

  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 60, 0);
  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 60, 100);
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  // >= 200mm for 2.5 seconds (not yet 3s)
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 220, 1000));
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 220, 3500));

  // Item detected < 200mm again -> resets empty timer
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 100, 3600));

  // Next >= 200mm at t = 4000 must count a fresh 3000 ms from 4000 -> 7000
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 240, 4000));
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 240, 6999));
  TEST_ASSERT_TRUE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 240, 7000));
  TEST_ASSERT_EQUAL_UINT8(0, slot.stockState());
}

void test_laser_timeout_or_not_ready_preserves_previous_stock_state(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(1));

  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 90, 100);
  slot.onLaserSample(vending_core::LaserSampleStatus::Ok, 90, 200);
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());

  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::Timeout, 0, 5000));
  TEST_ASSERT_FALSE(
      slot.onLaserSample(vending_core::LaserSampleStatus::NotReady, 0, 10000));
  TEST_ASSERT_EQUAL_UINT8(1, slot.stockState());
}

// --- 2. Servo Open (90 deg) / Close (180 deg) & 3s Auto-Close Tests ---

void test_servo_open_sets_90_deg_and_auto_closes_to_180_after_3000ms(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(1));

  // Open at t = 1000 ms
  TEST_ASSERT_TRUE(slot.setServoOpen(true, 1000));
  TEST_ASSERT_EQUAL_UINT8(1, slot.servoState());
  TEST_ASSERT_EQUAL_INT(90, slot.targetServoAngle());

  // Still open at t = 3999 ms
  TEST_ASSERT_FALSE(slot.tick(3999));
  TEST_ASSERT_EQUAL_UINT8(1, slot.servoState());
  TEST_ASSERT_EQUAL_INT(90, slot.targetServoAngle());

  // Auto-closes at t = 4000 ms
  TEST_ASSERT_TRUE(slot.tick(4000));
  TEST_ASSERT_EQUAL_UINT8(0, slot.servoState());
  TEST_ASSERT_EQUAL_INT(180, slot.targetServoAngle());

  // Subsequent ticks do not re-fire
  TEST_ASSERT_FALSE(slot.tick(5000));
}

void test_servo_reopen_extends_auto_close_deadline_and_manual_close_works(void) {
  vending_core::SlotStateMachine slot;
  slot.init(makeDefaultConfig(2));

  TEST_ASSERT_TRUE(slot.setServoOpen(true, 1000));
  // Re-command open at t = 2500 ms -> state didn't flip, but deadline extends to 5500 ms
  TEST_ASSERT_FALSE(slot.setServoOpen(true, 2500));
  TEST_ASSERT_FALSE(slot.tick(4500));
  TEST_ASSERT_EQUAL_UINT8(1, slot.servoState());

  // Manual close at t = 4600 ms
  TEST_ASSERT_TRUE(slot.setServoOpen(false, 4600));
  TEST_ASSERT_EQUAL_UINT8(0, slot.servoState());
  TEST_ASSERT_EQUAL_INT(180, slot.targetServoAngle());
  TEST_ASSERT_FALSE(slot.tick(6000));
}

// --- 3. ESP-NOW JSON Codec & Sequence Deduplication Tests ---

void test_encode_telemetry_json_produces_expected_compact_payload(void) {
  espnow_protocol::TelemetryPacket pkt;
  pkt.id = 2;
  pkt.stock = 1;
  pkt.servo = 0;
  pkt.seq = 42;
  pkt.sensorStatus = "OK";
  pkt.distanceMm = 135;

  char buf[espnow_protocol::MAX_ESPNOW_JSON_LEN + 1];
  size_t len = espnow_protocol::encodeTelemetryJson(pkt, buf, sizeof(buf));
  TEST_ASSERT_GREATER_THAN_UINT32(0, len);
  TEST_ASSERT_EQUAL_STRING(
      "{\"id\":2,\"stock\":1,\"servo\":0,\"seq\":42,\"angle_deg\":180,"
      "\"command_seq\":0,\"sensor_status\":\"OK\",\"distance_mm\":135}", buf);
  TEST_ASSERT_EQUAL_UINT32(strlen(buf), len);

  pkt.sensorStatus = "TIMEOUT";
  pkt.distanceMm = -1;
  len = espnow_protocol::encodeTelemetryJson(pkt, buf, sizeof(buf));
  TEST_ASSERT_EQUAL_STRING(
      "{\"id\":2,\"stock\":1,\"servo\":0,\"seq\":42,\"angle_deg\":180,"
      "\"command_seq\":0,\"sensor_status\":\"TIMEOUT\",\"distance_mm\":null}", buf);
  TEST_ASSERT_EQUAL_UINT32(strlen(buf), len);
}

void test_parse_command_json_accepts_command_and_full_telemetry_shapes(void) {
  const char* cmdJson = "{\"id\":1,\"servo\":1,\"seq\":10}";
  espnow_protocol::CommandPacket out;
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::Ok,
      espnow_protocol::parseCommandJson(cmdJson, strlen(cmdJson), out, 1, 3));
  TEST_ASSERT_EQUAL_UINT8(1, out.id);
  TEST_ASSERT_EQUAL_UINT8(1, out.servo);
  TEST_ASSERT_EQUAL_UINT32(10, out.seq);
  TEST_ASSERT_FALSE(out.hasStock);

  // Reordered keys + whitespace + optional stock field
  const char* fullJson = " { \"seq\" : 99 , \"stock\" : 0 , \"servo\" : 0 , \"id\" : 3 } ";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::Ok,
      espnow_protocol::parseCommandJson(fullJson, strlen(fullJson), out, 1, 3));
  TEST_ASSERT_EQUAL_UINT8(3, out.id);
  TEST_ASSERT_EQUAL_UINT8(0, out.servo);
  TEST_ASSERT_EQUAL_UINT32(99, out.seq);
  TEST_ASSERT_TRUE(out.hasStock);
  TEST_ASSERT_EQUAL_UINT8(0, out.stock);
}

void test_parse_command_json_rejects_invalid_or_out_of_bounds_packets(void) {
  espnow_protocol::CommandPacket out;

  // Invalid slot id = 4
  const char* badId = "{\"id\":4,\"servo\":1,\"seq\":1}";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::OutOfRangeValue,
      espnow_protocol::parseCommandJson(badId, strlen(badId), out, 1, 3));

  // Invalid servo = 2
  const char* badServo = "{\"id\":1,\"servo\":2,\"seq\":1}";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::OutOfRangeValue,
      espnow_protocol::parseCommandJson(badServo, strlen(badServo), out, 1, 3));

  // Missing seq
  const char* noSeq = "{\"id\":1,\"servo\":1}";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::MissingRequiredField,
      espnow_protocol::parseCommandJson(noSeq, strlen(noSeq), out, 1, 3));

  // Unknown key
  const char* unknownKey = "{\"id\":1,\"servo\":1,\"seq\":1,\"hack\":1}";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::UnknownKey,
      espnow_protocol::parseCommandJson(unknownKey, strlen(unknownKey), out, 1, 3));

  // Malformed syntax
  const char* broken = "{\"id\":1,\"servo\":1,\"seq\":}";
  TEST_ASSERT_EQUAL(
      espnow_protocol::ParseStatus::MalformedJson,
      espnow_protocol::parseCommandJson(broken, strlen(broken), out, 1, 3));
}

void test_seq_deduplicator_filters_retried_packets_per_slot(void) {
  espnow_protocol::SeqDeduplicator dedup;

  TEST_ASSERT_TRUE(dedup.accept(1, 10));
  TEST_ASSERT_FALSE(dedup.accept(1, 10));  // Duplicate retry on slot 1 rejected
  TEST_ASSERT_TRUE(dedup.accept(2, 10));   // Slot 2 with seq 10 still accepted
  TEST_ASSERT_TRUE(dedup.accept(1, 11));   // Next seq on slot 1 accepted
}

// --- 4. Extended Serial CLI Parser Tests ---

void test_serial_cmd_supports_multi_slot_and_json_simulation(void) {
  serial_cmd::Command cmd = serial_cmd::parseCommand("open 2");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::OpenSlot, cmd.type);
  TEST_ASSERT_EQUAL_UINT8(2, cmd.slotId);

  cmd = serial_cmd::parseCommand("close 3");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::CloseSlot, cmd.type);
  TEST_ASSERT_EQUAL_UINT8(3, cmd.slotId);

  cmd = serial_cmd::parseCommand("status");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::Status, cmd.type);

  cmd = serial_cmd::parseCommand("tx 1");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::SendTelemetry, cmd.type);
  TEST_ASSERT_EQUAL_UINT8(1, cmd.slotId);

  cmd = serial_cmd::parseCommand("tx");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::SendTelemetry, cmd.type);
  TEST_ASSERT_EQUAL_UINT8(0, cmd.slotId);

  cmd = serial_cmd::parseCommand("rx {\"id\":2,\"servo\":1,\"seq\":7}");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::InjectRxJson, cmd.type);
  TEST_ASSERT_EQUAL_STRING("{\"id\":2,\"servo\":1,\"seq\":7}", cmd.jsonPayload);

  cmd = serial_cmd::parseCommand("servo 3 180");
  TEST_ASSERT_EQUAL(serial_cmd::CommandType::SetServoAngle, cmd.type);
  TEST_ASSERT_EQUAL_UINT8(3, cmd.slotId);
  TEST_ASSERT_EQUAL_INT(180, cmd.angleDeg);
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_slot_initial_state_is_empty_and_closed);
  RUN_TEST(test_laser_below_200mm_transitions_to_in_stock_after_debounce);
  RUN_TEST(test_laser_at_or_above_200mm_requires_full_3000ms_to_become_empty);
  RUN_TEST(test_laser_out_of_range_counts_toward_3s_empty_window);
  RUN_TEST(test_laser_brief_spike_resets_3s_empty_timer_when_item_still_present);
  RUN_TEST(test_laser_timeout_or_not_ready_preserves_previous_stock_state);
  RUN_TEST(test_servo_open_sets_90_deg_and_auto_closes_to_180_after_3000ms);
  RUN_TEST(test_servo_reopen_extends_auto_close_deadline_and_manual_close_works);
  RUN_TEST(test_encode_telemetry_json_produces_expected_compact_payload);
  RUN_TEST(test_parse_command_json_accepts_command_and_full_telemetry_shapes);
  RUN_TEST(test_parse_command_json_rejects_invalid_or_out_of_bounds_packets);
  RUN_TEST(test_seq_deduplicator_filters_retried_packets_per_slot);
  RUN_TEST(test_serial_cmd_supports_multi_slot_and_json_simulation);
  return UNITY_END();
}
