"""Simulated ESP32-S3 control node.

Speaks the same MQTT contract as the firmware. It acknowledges a DISPENSE
command, then publishes the scenario result. Duplicate delivery and a missing
result are explicit scenarios. The node retries a result until the gateway
publishes result-ack or the retry budget is spent.
"""

import argparse
import json
import threading
import time
import uuid

from scenarios import connect_client, delay_for, env, publish, result_for


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Simulated VendoAI control node")
    parser.add_argument("--machine", default="VENDO_01")
    parser.add_argument("--device", default=None)
    parser.add_argument("--scenario", default="success", choices=["success", "fail", "jam", "timeout", "duplicate", "delay"])
    parser.add_argument("--host", default=env("MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(env("MQTT_PORT", "1883")))
    parser.add_argument("--username", default=env("MQTT_DEVICE_USERNAME", "device"))
    parser.add_argument("--password", default=env("MQTT_DEVICE_PASSWORD", "vendoai_device_dev_password"))
    parser.add_argument("--disconnect-after", type=float, default=0)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    device = args.device or f"{args.machine}-CONTROL"
    seen_results: set[str] = set()
    stop = threading.Event()

    def on_message(_client, _userdata, message):
        if message.topic.endswith("/result-ack"):
            try:
                body = json.loads(message.payload.decode())
            except json.JSONDecodeError:
                return
            if body.get("command_id"):
                seen_results.add(body["command_id"])
            return
        try:
            command = json.loads(message.payload.decode())
        except json.JSONDecodeError:
            return
        if command.get("action") == "OTA_START":
            simulate_ota(client, args.machine, device, command)
            return
        if command.get("action") != "DISPENSE":
            return
        threading.Thread(target=handle_dispense, args=(client, args, command, seen_results), daemon=True).start()

    client = connect_client(f"sim-control-{args.machine}-{uuid.uuid4().hex[:6]}", args.host, args.port, args.username, args.password)
    client.on_message = on_message
    client.subscribe(f"vendoai/v1/{args.machine}/control/command", qos=1)
    client.subscribe(f"vendoai/v1/{args.machine}/control/result-ack", qos=1)
    print(f"control node online machine={args.machine} scenario={args.scenario}")
    started = time.time()
    try:
        while not stop.is_set():
            publish(
                client,
                f"vendoai/v1/{args.machine}/control/status",
                {
                    "schema_version": 1,
                    "machine_id": args.machine,
                    "device_id": device,
                    "firmware_version": "1.0.0",
                    "status": "ONLINE",
                    "message_id": str(uuid.uuid4()),
                },
                qos=0,
            )
            if args.disconnect_after and time.time() - started > args.disconnect_after:
                print("control node disconnecting")
                break
            time.sleep(5)
    except KeyboardInterrupt:
        print("control node stopped")
    finally:
        client.loop_stop()
        client.disconnect()


def handle_dispense(client, args, command, seen_results) -> None:
    ack = {
        "schema_version": 1,
        "command_id": command["command_id"],
        "machine_id": args.machine,
        "status": "ACK",
        "accepted": True,
        "message_id": str(uuid.uuid4()),
    }
    publish(client, f"vendoai/v1/{args.machine}/control/ack", ack, qos=1)
    time.sleep(delay_for(args.scenario))
    result = result_for(args.scenario, command)
    if result is None:
        print(f"scenario {args.scenario} leaves command {command['command_id']} without a result")
        return
    copies = 2 if args.scenario == "duplicate" else 1
    for _ in range(copies):
        publish(client, f"vendoai/v1/{args.machine}/control/result", result, qos=1)
    # Transport retry uses a new message id and the same command id.
    for _ in range(4):
        if command["command_id"] in seen_results:
            return
        time.sleep(1)
        retry = dict(result)
        retry["message_id"] = str(uuid.uuid4())
        publish(client, f"vendoai/v1/{args.machine}/control/result", retry, qos=1)


def simulate_ota(client, machine: str, device: str, command: dict) -> None:
    job_id = command.get("job_id")
    steps = [("DOWNLOADING", 25), ("VERIFYING", 50), ("INSTALLING", 75), ("REBOOTING", 90), ("SUCCESS", 100)]
    for status, progress in steps:
        publish(
            client,
            f"vendoai/v1/{machine}/control/ota",
            {
                "schema_version": 1,
                "machine_id": machine,
                "device_id": device,
                "job_id": job_id,
                "status": status,
                "progress_percent": progress,
                "message_id": str(uuid.uuid4()),
            },
            qos=1,
        )
        time.sleep(0.2)


if __name__ == "__main__":
    main()
