import json
import os
from queue import Queue
import select
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import serial

from config import TELEMETRY_TIMEOUT_SECONDS
from gateway import CONNECT_TOPIC, RPC_TOPIC, TELEMETRY_TOPIC, Gateway, read_demo_console


class GatewayTest(unittest.TestCase):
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
