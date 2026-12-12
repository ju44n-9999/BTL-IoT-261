"""Forward YoloUNO serial telemetry and RPCs through the CoreIoT Gateway API."""

import argparse
from dataclasses import dataclass
import getpass
import json
import logging
import os
import re
from queue import Empty, Full, Queue
import sys
from threading import Event, Thread
import time
import uuid
from pathlib import Path
from dotenv import load_dotenv

import paho.mqtt.client as mqtt
import serial

import config


CONNECT_TOPIC = "v1/gateway/connect"
TELEMETRY_TOPIC = "v1/gateway/telemetry"
RPC_TOPIC = "v1/gateway/rpc"
SERIAL_FRAME_LIMIT = 2048
SERIAL_COMMAND_LIMIT = 255
STOCK_STATUSES = ("in_stock", "empty", "sensor_error")
PAYMENT_STATUSES = ("paid", "failed", "cancelled")
DISPENSE_STATUSES = ("servo_cycle_completed", "simulated_success", "rejected", "unknown")
ORDER_ID = re.compile(r"[A-Za-z0-9_-]{1,32}")
DEMO_HELP = (
    "demo set <tray 1-3> <distance_mm 0-8189 | error>\n"
    "demo online <on | off>\n"
    "demo status\n"
    "demo reset"
)


def telemetry_values(frame=None):
    master_online = frame is not None
    slave_online = master_online and frame["slave_online"]
    values = {
        "master_online": master_online,
        "slave_online": slave_online,
        "demo": master_online and frame["demo"],
    }
    distances = frame.get("distances_mm", [None] * 3) if master_online else [None] * 3
    statuses = frame.get("tray_statuses") if slave_online else None
    slots = {s["id"]: s for s in frame.get("slots", [])} if master_online else {}
    servo_states = frame.get("servo_states", [-1] * 3) if slave_online else [-1] * 3
    for tray_id, distance in enumerate(distances, start=1):
        slot = slots.get(tray_id)
        online = slot.get("online") is True if slot is not None else slave_online
        if not online:
            status = "offline"
        elif statuses is not None:
            status = statuses[tray_id - 1]
        elif distance is None:
            status = "sensor_error"
        else:
            status = ("in_stock" if slot["stock"] else "empty") if slot is not None else (
                "empty" if distance >= config.EMPTY_THRESHOLD_MM else "in_stock")
        if online and status in ("empty", "in_stock") and distance is not None:
            values[f"tray{tray_id}_distance_mm"] = distance
        values[f"tray{tray_id}_status"] = status
        if slot is not None and online:
            for key in ("sensor_status", "stock", "angle_deg", "seq", "age_ms"):
                values[f"tray{tray_id}_{key}"] = slot.get(key)
        servo = servo_states[tray_id - 1]
        values[f"tray{tray_id}_servo_online"] = servo >= 0
        values[f"tray{tray_id}_servo"] = slot["servo"] if slot is not None and online else servo
    return values


def valid_status(frame):
    if type(frame.get("slave_online")) is not bool or type(frame.get("demo")) is not bool:
        return False
    if "servo_states" in frame:
        states = frame["servo_states"]
        if not isinstance(states, list) or len(states) != 3 or not all(
            type(state) is int and state in (-1, 0, 1) for state in states
        ):
            return False
    distances = frame.get("distances_mm")
    if "distances_mm" in frame and (
        not isinstance(distances, list) or len(distances) != 3
        or not all(d is None or (type(d) is int and 0 <= d < 8190) for d in distances)
    ): return False
    slots = frame.get("slots")
    if slots is not None:
        if not isinstance(slots, list) or len(slots) != 3:
            return False
        for i, slot in enumerate(slots, 1):
            if not isinstance(slot, dict) or type(slot.get("id")) is not int or slot["id"] != i or type(slot.get("online")) is not bool:
                return False
            if not slot["online"]:
                continue
            limits = {"stock": 1, "servo": 1, "angle_deg": 180, "seq": 4294967295, "command_seq": 4294967295, "age_ms": 4999}
            if any(type(slot.get(k)) is not int or not 0 <= slot[k] <= limit for k, limit in limits.items()):
                return False
            if slot.get("sensor_status") not in {"OK", "OUT_OF_RANGE", "TIMEOUT", "NOT_READY"}:
                return False
            d = slot.get("distance_mm")
            if slot["sensor_status"] == "OK":
                if type(d) is not int or not 0 <= d <= 8189: return False
            elif d is not None: return False
            if not isinstance(distances, list) or len(distances) != 3 or distances[i-1] != d: return False
    statuses = frame.get("tray_statuses")
    if "tray_statuses" in frame:
        return (isinstance(statuses, list) and len(statuses) == 3
                and all(status in STOCK_STATUSES for status in statuses))
    return (isinstance(distances, list) and len(distances) == 3
            and all(d is None or (type(d) is int and 0 <= d < 8190) for d in distances))


def payment_params(params):
    if not isinstance(params, dict):
        return None
    order_id = params.get("order_id")
    tray_id = params.get("tray_id")
    status = params.get("payment_status")
    if (
        isinstance(order_id, str) and ORDER_ID.fullmatch(order_id)
        and type(tray_id) is int and 1 <= tray_id <= 3
        and status in PAYMENT_STATUSES
    ):
        return {"order_id": order_id, "tray_id": tray_id, "payment_status": status}
    return None


def json_object(raw):
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def read_demo_console(commands):
    print(DEMO_HELP)
    while True:
        try:
            command = input("demo> ").strip()
        except EOFError:
            return
        if command == "help":
            print(DEMO_HELP)
        elif command.startswith("demo ") and len(command.encode()) <= SERIAL_COMMAND_LIMIT:
            try:
                commands.put_nowait(command)
            except Full:
                logging.warning("Demo command queue is full, try again")
        elif command:
            print("Type help for demo commands. Use Ctrl+C to stop the gateway.")


@dataclass
class PendingRpc:
    cloud_id: int
    serial_id: str
    deadline: float
    payment: dict | None = None
    servo: dict | None = None


class BackendTelemetry:
    def __init__(self, client, machine_id, device_id):
        self.client = client
        self.machine_id = machine_id
        self.device_id = device_id
        self.topic = f"vendoai/v1/{machine_id}/sensor/telemetry"

    def publish(self, frame):
        if not frame or not frame["slave_online"] or not self.client.is_connected():
            return
        payload = {
            "machine_id": self.machine_id,
            "device_id": self.device_id,
            "telemetry_type": "distance",
            "demo": frame["demo"],
            "distances_mm": frame["distances_mm"],
        }
        info = self.client.publish(self.topic, json.dumps(payload))
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            logging.warning("Could not publish backend telemetry: %s", mqtt.error_string(info.rc))

    forward = publish


class Gateway:
    def __init__(self, client, device, backend=None, payments_enabled=False, servo_enabled=False):
        self.client = client
        self.backend = backend
        self.backend_dispense = None
        self.device = device
        self.payments_enabled = payments_enabled
        self.servo_enabled = servo_enabled
        self.port = None
        self.partial_line = b""
        self.discard_line = False
        self.telemetry = None
        self.last_telemetry = None
        self.registration_id = None
        self.pending = None
        self.registered = False

    def publish(self, topic, payload, qos=0):
        info = self.client.publish(topic, json.dumps(payload), qos=qos)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            logging.warning("Could not publish %s: %s", topic, mqtt.error_string(info.rc))
        return info

    def publish_telemetry(self):
        if self.backend is not None:
            self.backend.forward(self.telemetry)
        self.publish_coreiot_telemetry()

    def publish_coreiot_telemetry(self):
        if self.registered:
            values = telemetry_values(self.telemetry)
            self.publish(TELEMETRY_TOPIC, {self.device: [{"ts": time.time_ns() // 1_000_000, "values": values}]})

    def on_connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.error("CoreIoT rejected MQTT connection: %s", reason)
            return
        client.subscribe(RPC_TOPIC, qos=1)
        info = self.publish(CONNECT_TOPIC, {"device": self.device}, qos=1)
        if info.rc == mqtt.MQTT_ERR_SUCCESS:
            self.registration_id = info.mid
        logging.info("MQTT connected, registering %s", self.device)

    def on_publish(self, client, userdata, mid, reason, properties):
        if mid == self.registration_id:
            self.registration_id = None
            self.registered = not reason.is_failure
            if self.registered:
                logging.info("CoreIoT acknowledged registration publish for %s", self.device)
            else:
                logging.warning("CoreIoT rejected registration publish for %s: %s", self.device, reason)
            self.publish_coreiot_telemetry()

    def on_disconnect(self, client, userdata, flags, reason, properties):
        logging.warning("MQTT disconnected: %s", reason)
        self.clear_mqtt_state()

    def clear_mqtt_state(self):
        self.registered = False
        self.registration_id = None
        self.pending = None

    def reply(self, cloud_id, result):
        if self.registered:
            self.publish(RPC_TOPIC, {"device": self.device, "id": cloud_id, "data": result})

    def finish_rpc(self, result):
        if self.pending is not None:
            pending = self.pending
            self.pending = None
            if pending.payment is not None:
                result.update({key: pending.payment[key] for key in ("order_id", "tray_id")})
            self.reply(pending.cloud_id, result)

    def on_message(self, client, userdata, message):
        if not self.registered or message.retain:
            return
        payload = json_object(message.payload)
        request = payload.get("data")
        if payload.get("device") != self.device or not isinstance(request, dict):
            return
        cloud_id = request.get("id")
        if type(cloud_id) is not int:
            return
        method = request.get("method")
        if method not in ("getStatus", "paymentResult", "setServo"):
            self.reply(cloud_id, {"ok": False, "error": "unsupported_method"})
            return
        payment = None
        servo = None
        if method == "paymentResult":
            if not self.payments_enabled:
                self.reply(cloud_id, {"ok": False, "error": "payment_requires_tls"})
                return
            payment = payment_params(request.get("params"))
            if payment is None:
                self.reply(cloud_id, {"ok": False, "error": "invalid_payment"})
                return
        elif method == "setServo":
            if not self.servo_enabled:
                self.reply(cloud_id, {"ok": False, "error": "servo_requires_tls"})
                return
            params = request.get("params")
            tray = params.get("tray_id") if isinstance(params, dict) else None
            if type(tray) is not int or not 1 <= tray <= 3 or type(params.get("open")) is not bool:
                self.reply(cloud_id, {"ok": False, "error": "invalid_servo"})
                return
            servo = {"tray_id": tray, "open": params["open"]}
        if self.port is None or self.telemetry is None:
            self.reply(cloud_id, {"ok": False, "error": "master_offline"})
            return
        if self.backend_dispense is not None and self.backend_dispense.busy:
            self.reply(cloud_id, {"ok": False, "error": "busy"})
            return
        if self.pending is not None:
            if self.pending.cloud_id != cloud_id:
                self.reply(cloud_id, {"ok": False, "error": "busy"})
            return

        serial_id = uuid.uuid4().hex
        command = {"type": "rpc", "request_id": serial_id, "method": method}
        timeout = config.RPC_TIMEOUT_SECONDS
        if payment is not None:
            command["params"] = payment
            timeout = config.PAYMENT_TIMEOUT_SECONDS
        elif servo is not None:
            command["params"] = servo
        self.pending = PendingRpc(cloud_id, serial_id, time.monotonic() + timeout, payment, servo)
        self.write_serial(json.dumps(command))

    def write_serial(self, command):
        try:
            raw = (command + "\n").encode()
            if self.port.write(raw) != len(raw):
                raise serial.SerialTimeoutException("Incomplete serial write")
            return True
        except serial.SerialException as error:
            self.close_serial(error)
            return False

    def handle_line(self, line):
        frame = json_object(line)
        if self.backend_dispense is not None and self.backend_dispense.handle_result(frame):
            return
        if frame.get("type") == "telemetry" and valid_status(frame):
            self.telemetry = frame
            self.last_telemetry = time.monotonic()
            self.publish_telemetry()
        elif frame.get("type") == "demo_result":
            if frame.get("ok") is True and valid_status(frame):
                logging.info("Master demo status: %s", telemetry_values(frame))
            elif frame.get("ok") is False and isinstance(frame.get("error"), str):
                logging.warning("Master rejected demo command: %s", frame["error"])
        elif frame.get("type") == "rpc_result" and self.pending is not None:
            if time.monotonic() >= self.pending.deadline:
                self.finish_rpc({"ok": False, "error": "master_timeout"})
                return
            result = frame.get("result")
            if frame.get("request_id") != self.pending.serial_id or not isinstance(result, dict):
                return
            if result.get("ok") is False and isinstance(result.get("error"), str):
                self.finish_rpc({"ok": False, "error": result["error"]})
            elif result.get("ok") is True:
                payment = self.pending.payment
                servo = self.pending.servo
                if servo is not None:
                    if (type(result.get("tray_id")) is int and result["tray_id"] == servo["tray_id"]
                        and result.get("open") is servo["open"]):
                        self.finish_rpc({"ok": True, **servo})
                elif payment is None and valid_status(result):
                    self.finish_rpc({"ok": True, **telemetry_values(result)})
                elif (
                    payment is not None
                    and result.get("order_id") == payment["order_id"]
                    and type(result.get("tray_id")) is int and result["tray_id"] == payment["tray_id"]
                    and result.get("dispense_status") in DISPENSE_STATUSES
                ):
                    reply = {"ok": True, "dispense_status": result["dispense_status"]}
                    if isinstance(result.get("reason"), str):
                        reply["reason"] = result["reason"]
                    self.finish_rpc(reply)

    def read_serial(self):
        try:
            chunk = self.port.read(min(self.port.in_waiting or 1, SERIAL_FRAME_LIMIT))
        except serial.SerialException as error:
            self.close_serial(error)
            return

        parts = chunk.split(b"\n")
        for part in parts[:-1]:
            if not self.discard_line and len(self.partial_line) + len(part) <= SERIAL_FRAME_LIMIT:
                self.handle_line(self.partial_line + part)
            self.partial_line = b""
            self.discard_line = False
        if not self.discard_line:
            self.partial_line += parts[-1]
            if len(self.partial_line) > SERIAL_FRAME_LIMIT:
                self.partial_line = b""
                self.discard_line = True

    def close_serial(self, error):
        logging.warning("Serial disconnected: %s", error)
        self.port.close()
        self.port = None
        self.partial_line = b""
        self.discard_line = False
        self.mark_offline()

    def mark_offline(self):
        self.last_telemetry = None
        if self.telemetry is not None:
            self.telemetry = None
            self.publish_telemetry()
        self.finish_rpc({"ok": False, "error": "master_offline"})

    def check_timeouts(self, now):
        if self.last_telemetry is not None and now - self.last_telemetry >= config.TELEMETRY_TIMEOUT_SECONDS:
            self.mark_offline()
        if self.pending is not None and now >= self.pending.deadline:
            self.finish_rpc({"ok": False, "error": "master_timeout"})

    def run(self, args, demo_commands=None, stop_event=None):
        next_serial_attempt = next_mqtt_attempt = 0
        mqtt_open = False
        while stop_event is None or not stop_event.is_set():
            now = time.monotonic()
            self.check_timeouts(now)
            if self.backend_dispense is not None:
                self.backend_dispense.tick()
            if self.port is None and now >= next_serial_attempt:
                next_serial_attempt = now + config.RETRY_INTERVAL_SECONDS
                try:
                    self.port = serial.Serial(args.serial_port, args.baud, timeout=0.05, write_timeout=0.5)
                    logging.info("Serial connected: %s", args.serial_port)
                except serial.SerialException as error:
                    logging.warning("Waiting for serial port: %s", error)
            if not getattr(args, "no_coreiot", False) and not mqtt_open and now >= next_mqtt_attempt:
                try:
                    mqtt_open = self.client.connect(args.host, args.mqtt_port) == mqtt.MQTT_ERR_SUCCESS
                except OSError as error:
                    logging.warning("Waiting for CoreIoT: %s", error)
                next_mqtt_attempt = time.monotonic() + config.RETRY_INTERVAL_SECONDS
            if mqtt_open:
                self.check_timeouts(time.monotonic())
                mqtt_open = self.client.loop(timeout=0.05) == mqtt.MQTT_ERR_SUCCESS
                if not mqtt_open:
                    self.clear_mqtt_state()
            if self.port is not None:
                self.read_serial()
            elif not mqtt_open:
                time.sleep(0.1)
            if demo_commands is not None:
                try:
                    command = demo_commands.get_nowait()
                except Empty:
                    continue
                if self.port is None:
                    logging.warning("Master serial port is closed, re-enter the demo command after it reconnects")
                else:
                    self.write_serial(command)


def load_token():
    token = os.environ.get("COREIOT_TOKEN", "").strip()
    if not token:
        try:
            from secrets_local import COREIOT_TOKEN
        except ModuleNotFoundError as error:
            if error.name != "secrets_local":
                raise
        else:
            token = COREIOT_TOKEN.strip()
    if not token and sys.stdin.isatty():
        token = getpass.getpass("CoreIoT gateway access token: ").strip()
    return token


def parse_args(settings, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)

    def enabled(key, default):
        value = settings.get(key)
        if value is None:
            return default
        value = value.strip().lower()
        if value in {"true", "1", "yes", "on"}:
            return True
        if value in {"false", "0", "no", "off"}:
            return False
        parser.error(f"{key} must be true or false")

    parser.add_argument("--serial-port", default=settings.get("SERIAL_PORT") or config.SERIAL_PORT,
                        help="e.g. /dev/ttyACM0 or COM3")
    parser.add_argument("--baud", type=int, default=settings.get("SERIAL_BAUD") or config.SERIAL_BAUD)
    parser.add_argument("--coreiot", action=argparse.BooleanOptionalAction,
                        default=enabled("COREIOT_ENABLED", True))
    parser.add_argument("--host", default=settings.get("COREIOT_HOST") or config.MQTT_HOST)
    parser.add_argument("--mqtt-port", type=int, default=settings.get("COREIOT_PORT") or config.MQTT_PORT,
                        help="CoreIoT port, defaults to 1883 or 8883 with --tls")
    tls_options = parser.add_mutually_exclusive_group()
    tls_options.add_argument("--tls", action="store_true")
    tls_options.add_argument("--no-tls", dest="tls", action="store_false")
    parser.set_defaults(tls=enabled("COREIOT_TLS", config.MQTT_TLS))
    parser.add_argument("--device", default=settings.get("COREIOT_DEVICE_NAME") or config.DEVICE_NAME)
    parser.add_argument("--backend-mqtt", action=argparse.BooleanOptionalAction,
                        default=enabled("BACKEND_MQTT_ENABLED", False))
    parser.add_argument("--backend-host", default=settings.get("BACKEND_MQTT_HOST"))
    parser.add_argument("--backend-port", type=int, default=settings.get("BACKEND_MQTT_PORT") or 1883)
    parser.add_argument("--backend-machine-id", default=settings.get("BACKEND_MACHINE_ID"))
    parser.add_argument("--backend-device-id", default=settings.get("BACKEND_DEVICE_ID"))
    parser.add_argument("--interactive", action="store_true", help="read master demo commands from this terminal")
    args = parser.parse_args(argv)
    if not args.serial_port:
        parser.error("Set SERIAL_PORT in gateway/.env or pass --serial-port")
    if not args.coreiot and not args.backend_mqtt:
        parser.error("Enable CoreIoT or backend MQTT")
    if args.backend_mqtt:
        if not args.backend_host:
            parser.error("Set BACKEND_MQTT_HOST or pass --backend-host")
        if not args.backend_machine_id or not re.fullmatch(r"[A-Za-z0-9_-]+", args.backend_machine_id):
            parser.error("Set BACKEND_MACHINE_ID to a valid machine code")
        if not args.backend_device_id:
            args.backend_device_id = f"{args.backend_machine_id}-SENSOR"
    if args.mqtt_port is None:
        args.mqtt_port = 8883 if args.tls else 1883
    for name, active, port in (
        ("CoreIoT", args.coreiot, args.mqtt_port),
        ("Backend MQTT", args.backend_mqtt, args.backend_port),
    ):
        if active and not 1 <= port <= 65535:
            parser.error(f"{name} port is out of range")
    return parser, args


def main():
    load_dotenv(Path(__file__).resolve().with_name(".env"), override=False)
    parser, args = parse_args(os.environ)
    args.no_coreiot = not args.coreiot
    token = "" if args.no_coreiot else load_token()
    if not args.no_coreiot and not token:
        parser.error("Set COREIOT_TOKEN in secrets_local.py or in the environment")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect_timeout = config.MQTT_CONNECT_TIMEOUT_SECONDS
    if token:
        client.username_pw_set(token)
    if args.tls and not args.no_coreiot:
        client.tls_set()

    backend = None
    if args.backend_mqtt:
        from backend_bridge import BackendBridge
        backend = BackendBridge(
            args.backend_host,
            args.backend_port,
            os.environ.get("BACKEND_MQTT_USERNAME", "device"),
            os.environ.get("BACKEND_MQTT_PASSWORD", "vendoai_device_dev_password"),
            args.backend_machine_id,
            args.backend_device_id,
        )
        backend.start()
    secure_coreiot = args.tls and args.coreiot
    gateway = Gateway(client, args.device, backend, payments_enabled=secure_coreiot,
                      servo_enabled=secure_coreiot)
    if backend is not None:
        from backend_dispense import BackendDispense
        gateway.backend_dispense = BackendDispense(backend, gateway,
            Path(__file__).resolve().parent / ".state" / "backend_dispense.sqlite3")
    client.on_connect = gateway.on_connect
    client.on_publish = gateway.on_publish
    client.on_disconnect = gateway.on_disconnect
    client.on_message = gateway.on_message
    try:
        if args.interactive:
            demo_commands = Queue(maxsize=16)
            stop_event = Event()
            worker = Thread(target=gateway.run, args=(args, demo_commands, stop_event))
            worker.start()
            try:
                read_demo_console(demo_commands)
            finally:
                stop_event.set()
                worker.join()
        else:
            gateway.run(args)
    except KeyboardInterrupt:
        pass
    finally:
        client.disconnect()
        if backend is not None:
            backend.stop()
        if gateway.backend_dispense is not None:
            gateway.backend_dispense.close()
        if gateway.port is not None:
            gateway.port.close()


if __name__ == "__main__":
    main()
