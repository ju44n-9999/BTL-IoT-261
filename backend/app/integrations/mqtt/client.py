import json

import paho.mqtt.client as mqtt

from app.core.config import get_settings
from app.core.logging import get_logger
from app.integrations.mqtt.topics import enforce_retain

log = get_logger("mqtt")

_SUBSCRIPTIONS = [
    ("vendoai/v1/+/sensor/telemetry", 1),
    ("vendoai/v1/+/control/status", 0),
    ("vendoai/v1/+/control/ack", 1),
    ("vendoai/v1/+/control/result", 1),
    ("vendoai/v1/+/control/ota", 1),
    ("vendoai/v1/+/ai/prediction", 1),
]


class MqttGateway:
    def __init__(self) -> None:
        settings = get_settings()
        self.connected = False
        self._loop = None
        self._queue = None
        self._task = None
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=settings.mqtt_client_id, protocol=mqtt.MQTTv311)
        if settings.mqtt_username:
            client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        self.client = client

    async def start(self) -> None:
        import asyncio

        settings = get_settings()
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue(maxsize=1000)
        self._task = asyncio.create_task(self._consume(), name="mqtt-consumer")
        self.client.connect_async(settings.mqtt_host, settings.mqtt_port, settings.mqtt_keepalive)
        self.client.loop_start()

    async def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()
        if self._task is not None:
            self._task.cancel()

    async def publish(self, topic: str, payload: dict, qos: int = 1, retain: bool = False) -> None:
        retain = enforce_retain(topic, retain)
        if not self.connected:
            raise ConnectionError("MQTT broker is not connected")
        info = self.client.publish(topic, json.dumps(payload, default=str), qos=qos, retain=retain)
        info.wait_for_publish(timeout=5)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"MQTT publish failed with rc {info.rc}")

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = str(reason_code) in {"Success", "0"}
        if not self.connected:
            log.warning("mqtt connect rejected", extra={"fields": {"event_type": "mqtt_connect_rejected", "reason": str(reason_code)}})
            return
        client.subscribe(_SUBSCRIPTIONS)
        log.info("mqtt connected", extra={"fields": {"event_type": "mqtt_connected"}})

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = False
        log.warning("mqtt disconnected", extra={"fields": {"event_type": "mqtt_disconnected", "reason": str(reason_code)}})

    def _on_message(self, client, userdata, message):
        try:
            payload = json.loads(message.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            log.warning("mqtt payload is not json", extra={"fields": {"event_type": "mqtt_invalid_payload", "topic": message.topic}})
            return
        if self._loop is None or self._queue is None:
            return
        self._loop.call_soon_threadsafe(self._enqueue, message.topic, payload)

    def _enqueue(self, topic: str, payload: dict) -> None:
        if self._queue is None:
            return
        if self._queue.full():
            log.error("mqtt ingress queue is full", extra={"fields": {"event_type": "mqtt_queue_full"}})
            return
        self._queue.put_nowait((topic, payload))

    async def _consume(self) -> None:
        from app.integrations.mqtt.handlers import process_message

        assert self._queue is not None
        while True:
            topic, payload = await self._queue.get()
            try:
                await process_message(topic, payload)
            except Exception:
                log.exception("mqtt handler failed", extra={"fields": {"event_type": "mqtt_handler_failed", "topic": topic}})
            finally:
                self._queue.task_done()
