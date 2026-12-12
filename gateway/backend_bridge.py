"""Local MQTT ingress for the existing backend. Never fabricates sale results."""
import json
import logging
import uuid
from queue import Queue, Full
import paho.mqtt.client as mqtt

class BackendBridge:
    def __init__(self, host, port, username, password, machine="VENDO_01", device_id=None):
        self.events = Queue(maxsize=64)
        self.machine = machine
        self.sensor_device_id = device_id or f"{machine}-SENSOR"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="vendoai-radio-" + uuid.uuid4().hex[:12])
        self.client.username_pw_set(username, password)
        self.client.reconnect_delay_set(1, 30)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.host, self.port = host, port

    def start(self):
        self.client.connect_async(self.host, self.port, 30)
        self.client.loop_start()

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()

    def on_connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            logging.error("Local backend MQTT connection rejected: %s", reason)
            return
        client.subscribe(f"vendoai/v1/{self.machine}/control/command", qos=1)
        client.subscribe(f"vendoai/v1/{self.machine}/control/result-ack", qos=1)
        logging.info("Backend MQTT connected to %s:%s", self.host, self.port)

    def send(self, kind, body):
        if not self.client.is_connected():
            return  # No stale replay: live samples only. JSONL capture is a separate tool.
        payload = {"schema_version": 1, "machine_id": self.machine,
                   "message_id": uuid.uuid4().hex, **body}
        self.client.publish(f"vendoai/v1/{self.machine}/{kind}", json.dumps(payload), qos=1, retain=False)

    def on_message(self, client, userdata, msg):
        if msg.retain:
            return
        try:
            body = json.loads(msg.payload)
        except (ValueError, UnicodeError):
            return
        if not isinstance(body, dict) or body.get("machine_id") != self.machine:
            return
        expected = f"vendoai/v1/{self.machine}/control/"
        if getattr(msg, "topic", None) == expected + "command" and body.get("action") == "DISPENSE":
            event = ("command", body)
        elif getattr(msg, "topic", None) == expected + "result-ack" and body.get("status") == "RECEIVED":
            event = ("result_ack", body)
        else:
            return
        try:
            self.events.put_nowait(event)
        except Full:
            logging.error("Backend event queue is full; no new hardware action was started")

    def forward(self, frame):
        master_online = frame is not None
        slots = frame.get("slots", []) if master_online else []
        slave_online = master_online and frame.get("slave_online") is True
        for suffix, online in (("CONTROL", slave_online), ("SENSOR", slave_online)):
            self.send("control/status", {"device_id": f"{self.machine}-{suffix}",
                                       "status": "ONLINE" if online else "OFFLINE"})
        if not slots and master_online:
            statuses = frame.get("tray_statuses")
            if statuses is not None:
                slots = [{"id": i, "online": slave_online, "distance_mm": None,
                          "sensor_status": "TIMEOUT" if status == "sensor_error" else "NOT_READY",
                          "stock": 1 if status == "in_stock" else 0 if status == "empty" else None}
                         for i, status in enumerate(statuses, 1)]
            else:
                slots = [{"id":i,"online":slave_online,"distance_mm":d,
                          "sensor_status":"OK" if d is not None else "NOT_READY"}
                         for i,d in enumerate(frame.get("distances_mm",[]),1)]
        for slot in slots:
            if not isinstance(slot, dict) or type(slot.get("id")) is not int or slot["id"] not in (1, 2, 3):
                continue
            online = slot.get("online") is True
            payload = {"device_id": self.sensor_device_id, "telemetry_type": "distance_sensor",
                       "slot_code": f"A{slot['id']:02d}", "sensor_online": online,
                       "inventory_authoritative": False, "source": "espnow_serial",
                       "demo": frame.get("demo") is True}
            if online:
                for key in ("distance_mm", "sensor_status", "stock", "servo", "angle_deg", "command_seq", "seq", "age_ms"):
                    payload[key] = slot.get(key)
            else:
                payload.update(distance_mm=None, sensor_status="OFFLINE")
            self.send("sensor/telemetry", payload)
