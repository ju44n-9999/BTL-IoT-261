"""Forward YoloUNO serial telemetry and status and payment RPCs through the CoreIoT Gateway API."""

import argparse
from dataclasses import dataclass
import getpass
import json
import logging
import os
from queue import Empty, Full, Queue
import re
import sys
from threading import Event, Thread
import time
import uuid

import paho.mqtt.client as mqtt
import serial

import config


CONNECT_TOPIC = "v1/gateway/connect"
TELEMETRY_TOPIC = "v1/gateway/telemetry"
RPC_TOPIC = "v1/gateway/rpc"
SERIAL_FRAME_LIMIT = 512
SERIAL_COMMAND_LIMIT = 255
STOCK_STATUSES = ("in_stock", "empty", "sensor_error")
PAYMENT_STATUSES = ("paid", "failed", "cancelled")
DISPENSE_STATUSES = ("servo_cycle_completed", "rejected", "unknown")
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
    for tray_id, distance in enumerate(distances, start=1):
        if not slave_online:
            status = "offline"
        elif statuses is not None:
            status = statuses[tray_id - 1]
        elif distance is None:
            status = "sensor_error"
        else:
            status = "empty" if distance > config.EMPTY_THRESHOLD_MM else "in_stock"
        if slave_online and status in ("empty", "in_stock") and distance is not None:
            values[f"tray{tray_id}_distance_mm"] = distance
        values[f"tray{tray_id}_status"] = status
    return values


def valid_status(frame):
    if type(frame.get("slave_online")) is not bool or type(frame.get("demo")) is not bool:
        return False
    distances = frame.get("distances_mm")
    statuses = frame.get("tray_statuses")
    if "distances_mm" in frame and (
        not isinstance(distances, list)
        or len(distances) != 3
        or not all(d is None or (type(d) is int and 0 <= d < 8190) for d in distances)
    ):
        return False
    if "tray_statuses" in frame:
        return (
            isinstance(statuses, list) and len(statuses) == 3
            and all(status in STOCK_STATUSES for status in statuses)
        )
    # Compatibility with older demo telemetry and offline frames.
    return distances is not None and (frame["demo"] or not frame["slave_online"])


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


class Gateway:
    def __init__(self, client, device, payments_enabled=False):
        self.client = client
        self.device = device
        self.payments_enabled = payments_enabled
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
        if self.registered:
            values = telemetry_values(self.telemetry)
            self.publish(TELEMETRY_TOPIC, {self.device: [{"values": values}]})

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
            self.publish_telemetry()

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
        if method not in ("getStatus", "paymentResult"):
            self.reply(cloud_id, {"ok": False, "error": "unsupported_method"})
            return
        payment = None
        if method == "paymentResult":
            if not self.payments_enabled:
                self.reply(cloud_id, {"ok": False, "error": "payment_requires_tls"})
                return
            payment = payment_params(request.get("params"))
            if payment is None:
                self.reply(cloud_id, {"ok": False, "error": "invalid_payment"})
                return
        if self.port is None or self.telemetry is None:
            self.reply(cloud_id, {"ok": False, "error": "master_offline"})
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
        self.pending = PendingRpc(cloud_id, serial_id, time.monotonic() + timeout, payment)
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
            if frame.get("request_id") != self.pending.serial_id or not isinstance(result, dict):
                return
            if result.get("ok") is False and isinstance(result.get("error"), str):
                self.finish_rpc({"ok": False, "error": result["error"]})
            elif result.get("ok") is True:
                payment = self.pending.payment
                if payment is None and valid_status(result):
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
            if self.port is None and now >= next_serial_attempt:
                next_serial_attempt = now + config.RETRY_INTERVAL_SECONDS
                try:
                    self.port = serial.Serial(args.serial_port, args.baud, timeout=0.05, write_timeout=0.5)
                    logging.info("Serial connected: %s", args.serial_port)
                except serial.SerialException as error:
                    logging.warning("Waiting for serial port: %s", error)
            if not mqtt_open and now >= next_mqtt_attempt:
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-port", default=config.SERIAL_PORT, help="e.g. /dev/ttyACM0 or COM3")
    parser.add_argument("--baud", type=int, default=config.SERIAL_BAUD)
    parser.add_argument("--host", default=config.MQTT_HOST)
    parser.add_argument("--mqtt-port", type=int, default=config.MQTT_PORT, help="defaults to 1883, or 8883 with --tls")
    tls_options = parser.add_mutually_exclusive_group()
    tls_options.add_argument("--tls", action="store_true")
    tls_options.add_argument("--no-tls", dest="tls", action="store_false")
    parser.set_defaults(tls=config.MQTT_TLS)
    parser.add_argument("--device", default=config.DEVICE_NAME)
    parser.add_argument("--interactive", action="store_true", help="read master demo commands from this terminal")
    args = parser.parse_args()
    if not args.serial_port:
        parser.error("Set SERIAL_PORT in config.py or pass --serial-port")
    if args.mqtt_port is None:
        args.mqtt_port = 8883 if args.tls else 1883
    token = load_token()
    if not token:
        parser.error("Set COREIOT_TOKEN in secrets_local.py or in the environment")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect_timeout = config.MQTT_CONNECT_TIMEOUT_SECONDS
    client.username_pw_set(token)
    if args.tls:
        client.tls_set()

    gateway = Gateway(client, args.device, payments_enabled=args.tls)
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
        if gateway.port is not None:
            gateway.port.close()


if __name__ == "__main__":
    main()
