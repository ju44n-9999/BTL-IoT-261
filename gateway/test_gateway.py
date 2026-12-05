import json
import os
from queue import Queue
import select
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
        self.assertEqual(json.loads(payload)["cloud-01"][0]["values"]["tray1_distance_mm"], 90)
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

    def test_flags_override_environment_and_enable_both_brokers(self):
        _, args = parse_args({
            "SERIAL_PORT": "COM16",
            "BACKEND_MQTT_ENABLED": "true",
            "BACKEND_MQTT_HOST": "192.168.2.167",
            "BACKEND_MQTT_PORT": "11883",
            "BACKEND_MACHINE_ID": "VENDO_01",
            "COREIOT_ENABLED": "false",
            "COREIOT_HOST": "app.coreiot.io",
        }, ["--serial-port", "/dev/ttyACM0", "--coreiot"])
        self.assertTrue(args.coreiot and args.backend_mqtt)
        self.assertEqual(args.serial_port, "/dev/ttyACM0")
        self.assertEqual((args.backend_host, args.backend_port), ("192.168.2.167", 11883))
        self.assertEqual((args.host, args.mqtt_port), ("app.coreiot.io", 1883))
        self.assertEqual(args.backend_device_id, "VENDO_01-SENSOR")

    @unittest.skipUnless(hasattr(os, "openpty"), "requires a Unix pseudo-terminal")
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
