from datetime import datetime, timezone
import json
import os
from pathlib import Path
from queue import Queue
import select
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import serial

from config import TELEMETRY_TIMEOUT_SECONDS
from gateway import (
    CONNECT_TOPIC,
    RPC_TOPIC,
    TELEMETRY_TOPIC,
    BackendTelemetry,
    Gateway,
    parse_args,
    read_demo_console,
)


class GatewayTest(unittest.TestCase):
    def test_same_serial_sample_reaches_both_brokers_in_their_own_formats(self):
        coreiot = Mock()
        backend = Mock()
        coreiot.publish.return_value = backend.publish.return_value = SimpleNamespace(rc=0)
        gateway = Gateway(coreiot, "cloud-01", BackendTelemetry(backend, "VENDO_01", "VENDO_01-SENSOR"))
        gateway.registered = True
        sample = {"type": "telemetry", "slave_online": True, "demo": False, "distances_mm": [90, 151, None]}

        gateway.handle_line(json.dumps(sample))

        topic, payload = coreiot.publish.call_args.args
        self.assertEqual(topic, TELEMETRY_TOPIC)
        cloud_sample = json.loads(payload)["cloud-01"][0]
        self.assertLess(abs(cloud_sample["ts"] - time.time_ns() // 1_000_000), 5_000)
        self.assertEqual(cloud_sample["values"]["tray1_distance_mm"], 90)
        topic, payload = backend.publish.call_args.args
        self.assertEqual(topic, "vendoai/v1/VENDO_01/sensor/telemetry")
        self.assertEqual(json.loads(payload), {
            "machine_id": "VENDO_01",
            "device_id": "VENDO_01-SENSOR",
            "telemetry_type": "distance",
            "demo": False,
            "distances_mm": [90, 151, None],
        })

        gateway.registered = False
        coreiot.publish.reset_mock()
        gateway.handle_line(json.dumps(sample))
        coreiot.publish.assert_not_called()
        self.assertEqual(backend.publish.call_count, 2)

        backend.is_connected.return_value = False
        gateway.registered = True
        gateway.handle_line(json.dumps(sample))
        coreiot.publish.assert_called_once()
        self.assertEqual(backend.publish.call_count, 2)

        backend.is_connected.return_value = True
        gateway.mark_offline()
        self.assertFalse(json.loads(coreiot.publish.call_args.args[1])["cloud-01"][0]["values"]["master_online"])
        self.assertEqual(backend.publish.call_count, 2)

    @patch("config.MQTT_PORT", None)
    def test_flags_override_environment_and_enable_both_brokers(self):
        _, args = parse_args({
            "SERIAL_PORT": "COM16",
            "BACKEND_MQTT_ENABLED": "true",
            "BACKEND_MQTT_HOST": "192.168.2.167",
            "BACKEND_MQTT_PORT": "11883",
            "BACKEND_MACHINE_ID": "VENDO_01",
            "COREIOT_ENABLED": "false",
            "COREIOT_HOST": "app.coreiot.io",
            "COREIOT_TLS": "false",
        }, ["--serial-port", "/dev/ttyACM0", "--coreiot"])
        self.assertTrue(args.coreiot and args.backend_mqtt)
        self.assertEqual(args.serial_port, "/dev/ttyACM0")
        self.assertEqual((args.backend_host, args.backend_port), ("192.168.2.167", 11883))
        self.assertEqual((args.host, args.mqtt_port), ("app.coreiot.io", 1883))
        self.assertEqual(args.backend_device_id, "VENDO_01-SENSOR")

    @unittest.skipUnless(hasattr(os, "openpty"), "requires a Unix pseudo-terminal")
    @patch("config.EMPTY_THRESHOLD_MM", 151)
    def test_serial_telemetry_and_cloud_rpc(self):
        master, tty = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, tty)
        with serial.Serial(os.ttyname(tty), 115200, timeout=0.1) as port:
            mqtt = Mock()
            mqtt.publish.return_value = SimpleNamespace(rc=0, mid=1)
            gateway = Gateway(mqtt, "vending-machine-01")
            gateway.port = port
            accepted = SimpleNamespace(is_failure=False)

            def last_publish(topic):
                actual_topic, payload = mqtt.publish.call_args.args
                self.assertEqual(actual_topic, topic)
                return json.loads(payload)

            def send_serial(raw):
                os.write(master, raw)
                self.assertTrue(select.select([port], [], [], 1)[0])
                gateway.read_serial()

            gateway.on_connect(mqtt, None, None, accepted, None)
            self.assertEqual(last_publish(CONNECT_TOPIC), {"device": gateway.device})

            sample = {"slave_online": True, "demo": True, "distances_mm": [150, 151, None]}
            frame = (json.dumps({"type": "telemetry", **sample}) + "\r\n").encode()
            send_serial(frame[:20])
            self.assertIsNone(gateway.telemetry)
            self.assertEqual(gateway.partial_line, frame[:20])
            send_serial(frame[20:])
            self.assertEqual(last_publish(CONNECT_TOPIC), {"device": gateway.device})

            gateway.on_publish(mqtt, None, 1, accepted, None)
            values = last_publish(TELEMETRY_TOPIC)[gateway.device][0]["values"]
            self.assertTrue(values["master_online"])
            self.assertTrue(values["demo"])
            self.assertEqual(values["tray1_status"], "in_stock")
            self.assertEqual(values["tray2_status"], "empty")
            self.assertEqual(values["tray3_status"], "sensor_error")
            self.assertNotIn("tray3_distance_mm", values)

            request = {"device": gateway.device, "data": {"id": 42, "method": "getStatus"}}
            gateway.on_message(mqtt, None, SimpleNamespace(payload=json.dumps(request), retain=False))
            self.assertTrue(select.select([master], [], [], 1)[0])
            serial_command = json.loads(os.read(master, 512))
            self.assertEqual(serial_command["method"], "getStatus")
            response = {"type": "rpc_result", "result": {"ok": True, **sample}}
            send_serial((json.dumps({**response, "request_id": "wrong"}) + "\n").encode())
            self.assertIsNotNone(gateway.pending)
            response["request_id"] = serial_command["request_id"]
            send_serial((json.dumps(response) + "\n").encode())
            self.assertEqual(last_publish(RPC_TOPIC), {"device": gateway.device, "id": 42, "data": {"ok": True, **values}})

            gateway.check_timeouts(gateway.last_telemetry + TELEMETRY_TIMEOUT_SECONDS)
            values = last_publish(TELEMETRY_TOPIC)[gateway.device][0]["values"]
            self.assertFalse(values["master_online"])
            self.assertEqual(values["tray2_status"], "offline")

            gateway.on_disconnect(mqtt, None, None, accepted, None)
            gateway.on_connect(mqtt, None, None, accepted, None)
            self.assertEqual(last_publish(CONNECT_TOPIC), {"device": gateway.device})
            self.assertFalse(gateway.registered)
            gateway.on_publish(mqtt, None, 1, accepted, None)
            self.assertFalse(last_publish(TELEMETRY_TOPIC)[gateway.device][0]["values"]["master_online"])

    def test_demo_console_relays_command_and_mqtt_uses_master_telemetry(self):
        commands = Queue()
        with patch("builtins.input", side_effect=[" demo set 2 149 ", EOFError]), patch("builtins.print"):
            read_demo_console(commands)
        command = commands.get_nowait()

        mqtt = Mock()
        mqtt.publish.return_value = SimpleNamespace(rc=0)
        gateway = Gateway(mqtt, "vending-machine-01")
        gateway.registered = True
        gateway.port = Mock()
        gateway.port.write.side_effect = len
        gateway.write_serial(command)
        gateway.port.write.assert_called_once_with(b"demo set 2 149\n")

        sample = {"demo": True, "slave_online": True, "distances_mm": [90, 149, 150]}
        with self.assertLogs(level="INFO") as logs:
            gateway.handle_line(json.dumps({"type": "demo_result", "ok": True, **sample}))
        self.assertIn("Master demo status", logs.output[0])
        mqtt.publish.assert_not_called()
        gateway.handle_line(json.dumps({"type": "telemetry", **sample}))
        topic, payload = mqtt.publish.call_args.args
        self.assertEqual(topic, TELEMETRY_TOPIC)
        values = json.loads(payload)[gateway.device][0]["values"]
        self.assertTrue(values["demo"])
        self.assertEqual(values["tray2_distance_mm"], 149)
        self.assertEqual(values["tray2_status"], "in_stock")

    def test_live_status_uses_slave_classification(self):
        mqtt = Mock()
        mqtt.publish.return_value = SimpleNamespace(rc=0)
        gateway = Gateway(mqtt, "vending-machine-01")
        gateway.registered = True

        frame = {
            "type": "telemetry", "demo": False, "slave_online": True,
            "tray_statuses": ["in_stock", "empty", "sensor_error"],
            "distances_mm": [151, 100, None],
        }
        for slave_online, expected in (
            (True, ["in_stock", "empty", "sensor_error"]),
            (False, ["offline", "offline", "offline"]),
        ):
            gateway.handle_line(json.dumps({**frame, "slave_online": slave_online}))
            payload = json.loads(mqtt.publish.call_args.args[1])
            values = payload[gateway.device][0]["values"]
            self.assertEqual([values[f"tray{i}_status"] for i in range(1, 4)], expected)

        mqtt.publish.reset_mock()
        gateway.handle_line(json.dumps({**frame, "tray_statuses": ["in_stock"]}))
        mqtt.publish.assert_not_called()

    def test_servo_rpc_requires_tls_and_confirms_requested_tray_and_state(self):
        mqtt = Mock()
        mqtt.publish.return_value = SimpleNamespace(rc=0)
        gateway = Gateway(mqtt, "cloud-01")
        gateway.registered = True
        gateway.port = Mock()
        gateway.port.write.side_effect = len
        frame = {"type": "telemetry", "demo": False, "slave_online": True,
                 "tray_statuses": ["in_stock", "empty", "in_stock"], "servo_states": [0, 0, 0]}
        gateway.handle_line(json.dumps(frame))
        params = {"tray_id": 2, "open": True}

        def deliver(rpc_params):
            payload = {"device": gateway.device, "data": {"id": 42, "method": "setServo", "params": rpc_params}}
            gateway.on_message(mqtt, None, SimpleNamespace(payload=json.dumps(payload), retain=False))

        def last_data():
            return json.loads(mqtt.publish.call_args.args[1])["data"]

        deliver(params)
        self.assertEqual(last_data()["error"], "servo_requires_tls")
        gateway.servo_enabled = True
        deliver({"tray_id": 2, "open": 1})
        self.assertEqual(last_data()["error"], "invalid_servo")
        gateway.port.write.assert_not_called()

        deliver(params)
        command = json.loads(gateway.port.write.call_args.args[0])
        self.assertEqual((command["method"], command["params"]), ("setServo", params))
        response = {"type": "rpc_result", "request_id": command["request_id"]}
        gateway.handle_line(json.dumps({**response, "result": {"ok": True, **params, "tray_id": 1}}))
        self.assertIsNotNone(gateway.pending)
        gateway.handle_line(json.dumps({**response, "result": {"ok": True, **params}}))
        self.assertEqual(last_data(), {"ok": True, **params})

        for frame_update, expected in (({"servo_states": [0, 1, 0]}, 1),
                                       ({"servo_states": [0, 0, 0]}, 0),
                                       ({"slave_online": False}, -1)):
            gateway.handle_line(json.dumps({**frame, **frame_update}))
            values = json.loads(mqtt.publish.call_args.args[1])[gateway.device][0]["values"]
            self.assertEqual(values["tray2_servo"], expected)
            self.assertEqual(values["tray2_servo_online"], expected >= 0)

    def test_payment_rpc_relays_params_and_matches_order(self):
        mqtt = Mock()
        mqtt.publish.return_value = SimpleNamespace(rc=0)
        gateway = Gateway(mqtt, "vending-machine-01")
        gateway.registered = True
        gateway.port = Mock()
        gateway.port.write.side_effect = len
        gateway.telemetry = {"slave_online": True, "demo": False}
        params = {"order_id": "ORD-42", "tray_id": 2, "payment_status": "paid"}
        request = {"device": gateway.device, "data": {"id": 42, "method": "paymentResult", "params": params}}

        def deliver():
            gateway.on_message(mqtt, None, SimpleNamespace(payload=json.dumps(request), retain=False))

        deliver()
        gateway.port.write.assert_not_called()
        self.assertEqual(json.loads(mqtt.publish.call_args.args[1])["data"]["error"], "payment_requires_tls")

        gateway.payments_enabled = True
        request["data"]["params"] = {**params, "tray_id": True}
        deliver()
        gateway.port.write.assert_not_called()
        self.assertEqual(json.loads(mqtt.publish.call_args.args[1])["data"]["error"], "invalid_payment")

        request["data"]["params"] = params
        deliver()
        command = json.loads(gateway.port.write.call_args.args[0])
        self.assertEqual(command["method"], "paymentResult")
        self.assertEqual(command["params"], params)
        result = {"ok": True, "order_id": "ORD-42", "tray_id": 2, "dispense_status": "servo_cycle_completed"}
        frame = {"type": "rpc_result", "request_id": command["request_id"], "result": result}
        gateway.handle_line(json.dumps({**frame, "result": {**result, "order_id": "wrong"}}))
        self.assertIsNotNone(gateway.pending)
        gateway.handle_line(json.dumps(frame))
        self.assertEqual(
            json.loads(mqtt.publish.call_args.args[1]), {"device": gateway.device, "id": 42, "data": result}
        )
        self.assertIsNone(gateway.pending)

        deliver()
        command = json.loads(gateway.port.write.call_args.args[0])
        simulated = {**result, "dispense_status": "simulated_success"}
        gateway.handle_line(json.dumps({**frame, "request_id": command["request_id"], "result": simulated}))
        self.assertEqual(json.loads(mqtt.publish.call_args.args[1])["data"], simulated)

        deliver()
        gateway.check_timeouts(gateway.pending.deadline)
        self.assertEqual(json.loads(mqtt.publish.call_args.args[1])["data"], {
            "ok": False, "error": "master_timeout", "order_id": "ORD-42", "tray_id": 2,
        })

    def test_backend_dispense_never_publishes_unverified_success(self):
        from backend_dispense import BackendDispense

        bridge = SimpleNamespace(machine="VENDO_01", events=Queue(), send=Mock())
        gateway = SimpleNamespace(port=object(), write_serial=Mock())
        with TemporaryDirectory() as directory:
            state = Path(directory) / "dispense.sqlite3"
            adapter = BackendDispense(bridge, gateway, state)
            adapter.db.execute(
                "INSERT INTO commands VALUES (?,?,?,?,?,?,?,?)",
                (bridge.machine, "current", "A01", "req1", "STARTED", None, 0, time.time()),
            )
            legacy = {"command_id": "legacy", "status": "SUCCESS"}
            adapter.db.execute(
                "INSERT INTO commands VALUES (?,?,?,?,?,?,?,?)",
                (bridge.machine, "legacy", "A01", "req2", "DONE", json.dumps(legacy), 0, time.time()),
            )
            adapter.pending = ("current", time.monotonic() + 6)
            frame = {"type": "rpc_result", "request_id": "req1",
                     "result": {"ok": True, "order_id": "current", "tray_id": 1,
                                "dispense_status": "servo_cycle_completed"}}
            self.assertTrue(adapter.handle_result(frame))
            self.assertEqual(adapter.row("current")["stage"], "UNKNOWN")
            self.assertFalse(adapter.busy)
            bridge.send.assert_not_called()
            adapter.close()

            adapter = BackendDispense(bridge, gateway, state)
            self.addCleanup(adapter.close)
            self.assertEqual(adapter.row("legacy")["stage"], "UNKNOWN")
            self.assertEqual(json.loads(adapter.row("legacy")["result"]), legacy)
            adapter.tick()
            bridge.send.assert_not_called()
            adapter.command({"command_id": "legacy", "slot_code": "A01"})
            bridge.send.assert_called_once_with("control/ack", {"command_id": "legacy", "accepted": True})
            gateway.write_serial.assert_not_called()

            frame["result"].update(dispense_status="rejected", reason="empty")
            self.assertTrue(adapter.handle_result(frame))
            kind, payload = bridge.send.call_args.args
            self.assertEqual((kind, payload["status"], payload["failure_reason"]),
                             ("control/result", "FAILED", "empty"))


    def test_simulated_result_retries_without_moving_servo_again(self):
        from backend_dispense import BackendDispense

        bridge = SimpleNamespace(machine="VENDO_01", events=Queue(), send=Mock())
        gateway = SimpleNamespace(port=object(), pending=None, write_serial=Mock(return_value=True),
                                  telemetry={"demo": False, "slave_online": True}, last_telemetry=time.monotonic())
        with TemporaryDirectory() as directory:
            path = Path(directory) / "commands.db"
            adapter = BackendDispense(bridge, gateway, path)
            body = {"command_id": "cmd_2", "slot_code": "A02", "issued_at": datetime.now(timezone.utc).isoformat()}
            adapter.command(body)
            request = json.loads(gateway.write_serial.call_args.args[0])
            frame = {"type": "rpc_result", "request_id": request["request_id"],
                     "result": {"ok": True, "order_id": "cmd_2", "tray_id": 1, "dispense_status": "simulated_success"}}
            bridge.send.reset_mock()
            adapter.handle_result(frame)
            bridge.send.assert_not_called()
            frame["result"]["tray_id"] = 2
            adapter.handle_result(frame)
            self.assertFalse(adapter.busy)
            topic, result = bridge.send.call_args.args
            self.assertEqual(topic, "control/result")
            self.assertEqual(result, {"command_id": "cmd_2", "status": "SIMULATED_SUCCESS",
                                      "duration_ms": result["duration_ms"]})
            adapter.close()
            adapter = BackendDispense(bridge, gateway, path)
            bridge.send.reset_mock()
            adapter.tick()
            bridge.send.assert_called_once_with(topic, result)
            adapter.command(body)
            gateway.write_serial.assert_called_once()
            bridge.events.put(("result_ack", {"command_id": "cmd_2"}))
            bridge.send.reset_mock()
            adapter.last_publish = 0
            adapter.tick()
            bridge.send.assert_not_called()
            adapter.close()

    def test_stock_only_frame_reaches_backend_without_inventing_distance(self):
        from backend_bridge import BackendBridge
        bridge = BackendBridge("127.0.0.1", 11883, "device", "unused")
        bridge.send = Mock()
        gateway = Gateway(Mock(), "cloud-01", bridge)
        gateway.handle_line(json.dumps({"type": "telemetry", "slave_online": True,
            "demo": False, "tray_statuses": ["in_stock", "empty", "sensor_error"]}))
        payloads = [call.args[1] for call in bridge.send.call_args_list if call.args[0] == "sensor/telemetry"]
        self.assertEqual([p["stock"] for p in payloads], [1, 0, None])
        self.assertTrue(all(p["distance_mm"] is None for p in payloads))
        self.assertTrue(all(p["inventory_authoritative"] is False for p in payloads))
        self.assertNotIn("current_stock", payloads[0])

    def test_rich_json_slot_validation_survives_binary_merge(self):
        from gateway import valid_status
        slot = {"id": 1, "online": True, "stock": 1, "servo": 0,
                "angle_deg": 180, "seq": 9, "command_seq": 0, "age_ms": 5,
                "sensor_status": "OK", "distance_mm": 40}
        frame = {"type": "telemetry", "slave_online": True, "demo": False,
                 "slots": [slot, {"id": 2, "online": False}, {"id": 3, "online": False}],
                 "distances_mm": [40, None, None]}
        self.assertTrue(valid_status(frame))
        frame["slots"][0]["distance_mm"] = 41
        self.assertFalse(valid_status(frame))
