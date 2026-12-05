"""Forward YoloUNO telemetry to the VendoAI backend and CoreIoT."""

import argparse
from dataclasses import dataclass
import getpass
import json
import logging
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import sys
from threading import Event, Thread
import time
import uuid

import paho.mqtt.client as mqtt
import serial
from dotenv import dotenv_values

import config


CONNECT_TOPIC = "v1/gateway/connect"
TELEMETRY_TOPIC = "v1/gateway/telemetry"
RPC_TOPIC = "v1/gateway/rpc"
ENV_FILE = Path(__file__).with_name(".env")
SERIAL_FRAME_LIMIT = 512
SERIAL_COMMAND_LIMIT = 255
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
    distances = frame["distances_mm"] if master_online else [None] * 3
    for tray_id, distance in enumerate(distances, start=1):
        if not slave_online:
            status = "offline"
        elif distance is None:
            status = "sensor_error"
        else:
            status = "empty" if distance > config.EMPTY_THRESHOLD_MM else "in_stock"
            values[f"tray{tray_id}_distance_mm"] = distance
        values[f"tray{tray_id}_status"] = status
    return values


def valid_status(frame):
    distances = frame.get("distances_mm")
    return (
        type(frame.get("slave_online")) is bool
        and type(frame.get("demo")) is bool
        and isinstance(distances, list)
        and len(distances) == 3
        and all(d is None or (type(d) is int and 0 <= d < 8190) for d in distances)
    )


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


class Gateway:
    def __init__(self, client, device, backend=None):
        self.client = client
        self.device = device
        self.backend = backend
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

    def publish_coreiot_telemetry(self):
        if self.registered:
            values = telemetry_values(self.telemetry)
            self.publish(TELEMETRY_TOPIC, {self.device: [{"values": values}]})

    def publish_telemetry(self):
        self.publish_coreiot_telemetry()
        if self.backend is not None:
            self.backend.publish(self.telemetry)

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
            cloud_id = self.pending.cloud_id
            self.pending = None
            self.reply(cloud_id, result)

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
        if request.get("method") != "getStatus":
            self.reply(cloud_id, {"ok": False, "error": "unsupported_method"})
            return
        if self.port is None or self.telemetry is None:
            self.reply(cloud_id, {"ok": False, "error": "master_offline"})
            return
        if self.pending is not None:
            if self.pending.cloud_id != cloud_id:
                self.reply(cloud_id, {"ok": False, "error": "busy"})
            return

        # ponytail: one RPC at a time is enough for dashboard status queries.
        serial_id = uuid.uuid4().hex
        command = {"type": "rpc", "request_id": serial_id, "method": "getStatus"}
        self.pending = PendingRpc(cloud_id, serial_id, time.monotonic() + config.RPC_TIMEOUT_SECONDS)
        self.write_serial(json.dumps(command))

    def write_serial(self, command):
        try:
            raw = (command + "\n").encode()
            if self.port.write(raw) != len(raw):
                raise serial.SerialTimeoutException("Incomplete serial write")
        except serial.SerialException as error:
            self.close_serial(error)

    def handle_line(self, line):
        frame = json_object(line)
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
            if (
                frame.get("request_id") == self.pending.serial_id
                and isinstance(result, dict)
                and result.get("ok") is True
                and valid_status(result)
            ):
                self.finish_rpc({"ok": True, **telemetry_values(result)})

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
            if self.port is None and now >= next_serial_attempt:
                next_serial_attempt = now + config.RETRY_INTERVAL_SECONDS
                try:
                    self.port = serial.Serial(args.serial_port, args.baud, timeout=0.05, write_timeout=0.5)
                    logging.info("Serial connected: %s", args.serial_port)
                except serial.SerialException as error:
                    logging.warning("Waiting for serial port: %s", error)
            if self.client is not None and not mqtt_open and now >= next_mqtt_attempt:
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


def load_token(token):
    token = (token or "").strip()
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


def connect_backend(args, settings):
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect_timeout = config.MQTT_CONNECT_TIMEOUT_SECONDS
    username = settings.get("BACKEND_MQTT_USERNAME")
    if username:
        client.username_pw_set(username, settings.get("BACKEND_MQTT_PASSWORD"))

    def on_connect(client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.error("Backend rejected MQTT connection: %s", reason)
        else:
            logging.info("Backend MQTT connected to %s:%s", args.backend_host, args.backend_port)

    client.on_connect = on_connect
    client.on_connect_fail = lambda client, userdata: logging.warning(
        "Waiting for backend MQTT at %s:%s", args.backend_host, args.backend_port
    )
    client.connect_async(args.backend_host, args.backend_port)
    client.loop_start()
    return BackendTelemetry(client, args.backend_machine_id, args.backend_device_id)


def main():
    settings = {**dotenv_values(ENV_FILE), **os.environ}
    parser, args = parse_args(settings)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = None
    if args.coreiot:
        token = load_token(settings.get("COREIOT_TOKEN"))
        if not token:
            parser.error("Set COREIOT_TOKEN in gateway/.env, the environment or secrets_local.py")
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        client.connect_timeout = config.MQTT_CONNECT_TIMEOUT_SECONDS
        client.username_pw_set(token)
        if args.tls:
            client.tls_set()

    backend = connect_backend(args, settings) if args.backend_mqtt else None
    gateway = Gateway(client, args.device, backend)
    if client is not None:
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
        if client is not None:
            client.disconnect()
        if backend is not None:
            backend.client.disconnect()
            backend.client.loop_stop()
        if gateway.port is not None:
            gateway.port.close()


if __name__ == "__main__":
    main()
