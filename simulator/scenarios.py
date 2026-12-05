"""Shared MQTT helpers and scenario definitions for the ESP32 stand-in."""

import json
import os
import time
import uuid

import paho.mqtt.client as mqtt

SCENARIOS = ("success", "fail", "jam", "timeout", "duplicate", "delay", "door")


def result_for(scenario: str, command: dict) -> dict | None:
    base = {
        "schema_version": 1,
        "command_id": command["command_id"],
        "machine_id": command["machine_id"],
        "message_id": str(uuid.uuid4()),
    }
    if scenario == "timeout":
        return None
    if scenario == "fail":
        return {**base, "status": "FAILED", "drop_detected": False, "duration_ms": 900, "failure_reason": "MOTOR_FAULT"}
    if scenario == "jam":
        return {
            **base,
            "status": "FAILED",
            "drop_detected": False,
            "duration_ms": 8200,
            "motor_current_ma": 740,
            "failure_reason": "JAM",
        }
    return {**base, "status": "SUCCESS", "drop_detected": True, "duration_ms": 1800, "motor_current_ma": 220}


def delay_for(scenario: str) -> float:
    if scenario == "delay":
        return 2.5
    if scenario == "jam":
        return 1.0
    return 0.3


def connect_client(client_id: str, host: str, port: int, username: str, password: str) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, protocol=mqtt.MQTTv311)
    client.username_pw_set(username, password)
    client.reconnect_delay_set(min_delay=1, max_delay=15)
    client.connect(host, port, keepalive=30)
    client.loop_start()
    deadline = time.time() + 10
    while not client.is_connected() and time.time() < deadline:
        time.sleep(0.1)
    if not client.is_connected():
        raise RuntimeError(f"Could not connect to MQTT broker at {host}:{port}")
    return client


def publish(client: mqtt.Client, topic: str, payload: dict, qos: int = 1) -> None:
    body = json.dumps(payload)
    info = client.publish(topic, body, qos=qos, retain=False)
    info.wait_for_publish(timeout=5)


def env(name: str, default: str) -> str:
    return os.getenv(name, default)
