"""Simulated ESP32-S3 sensor node."""

import argparse
import time
import uuid

from scenarios import connect_client, env, publish


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated VendoAI sensor node")
    parser.add_argument("--machine", default="VENDO_01")
    parser.add_argument("--device", default=None)
    parser.add_argument("--host", default=env("MQTT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(env("MQTT_PORT", "1883")))
    parser.add_argument("--username", default=env("MQTT_DEVICE_USERNAME", "device"))
    parser.add_argument("--password", default=env("MQTT_DEVICE_PASSWORD", "vendoai_device_dev_password"))
    parser.add_argument("--door-open", action="store_true")
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--count", type=int, default=0, help="Stop after N publications. 0 runs until interrupted.")
    args = parser.parse_args()
    device = args.device or f"{args.machine}-SENSOR"
    client = connect_client(
        f"sim-sensor-{args.machine}-{uuid.uuid4().hex[:6]}",
        args.host,
        args.port,
        args.username,
        args.password,
    )
    sent = 0
    print(f"sensor node online machine={args.machine} door_open={args.door_open}")
    try:
        while args.count == 0 or sent < args.count:
            publish(
                client,
                f"vendoai/v1/{args.machine}/sensor/telemetry",
                {
                    "schema_version": 1,
                    "machine_id": args.machine,
                    "device_id": device,
                    "telemetry_type": "sensor",
                    "weight_g": 180.0,
                    "door_open": args.door_open,
                    "message_id": str(uuid.uuid4()),
                },
                qos=1,
            )
            sent += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("sensor node stopped")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
