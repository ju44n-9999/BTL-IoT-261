import json
import logging

import paho.mqtt.client as mqtt

from app.core.config import Settings, get_settings
from app.core.database import get_sessionmaker
from app.integrations.coreiot.mapping import CoreIOTMessage
from app.integrations.coreiot.rpc import handle_rpc, parse_device_rpc, parse_gateway_rpc

log = logging.getLogger("vendoai.coreiot")


class DisabledCoreIOTConnector:
    """Keeps the outbox pending until CoreIOT credentials are configured."""

    enabled = False

    def status(self) -> str:
        return "disabled"

    async def start(self) -> None:
        log.info("CoreIOT connector is disabled. Outbox rows stay pending until COREIOT_ENABLED=true.")

    async def stop(self) -> None:
        return None

    async def publish(self, message: CoreIOTMessage) -> None:
        raise RuntimeError("CoreIOT connector is disabled")


class ThingsBoardMqttConnector:
    """ThingsBoard-compatible MQTT connector.

    Gateway mode uses v1/gateway/*. Device mode opens one connection per
    machine access token. Neither mode has been verified against a live
    CoreIOT tenant; enable it only after checking the repository README.md.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.enabled = True
        self.connected = False
        self._clients: list[mqtt.Client] = []
        self._device_clients: dict[str, mqtt.Client] = {}
        self._loop = None

    def status(self) -> str:
        if not self.settings.coreiot_mqtt_host:
            return "misconfigured"
        if self.settings.coreiot_mode == "gateway" and not self.settings.coreiot_gateway_token:
            return "misconfigured"
        if self.settings.coreiot_mode == "device" and not self.settings.parsed_coreiot_tokens():
            return "misconfigured"
        return "connected" if self.connected else "disconnected"

    async def start(self) -> None:
        import asyncio

        self._loop = asyncio.get_running_loop()
        if self.status() == "misconfigured":
            log.error("CoreIOT is enabled but host or token configuration is incomplete")
            return
        if self.settings.coreiot_mode == "gateway":
            client = self._new_client(f"{self.settings.mqtt_client_id}-coreiot", self.settings.coreiot_gateway_token)
            client.on_message = self._on_gateway_message
            client.connect_async(self.settings.coreiot_mqtt_host, self.settings.coreiot_mqtt_port, 30)
            client.loop_start()
            self._clients.append(client)
            return
        for machine_code, token in self.settings.parsed_coreiot_tokens().items():
            client = self._new_client(f"{self.settings.mqtt_client_id}-{machine_code}", token)
            client.user_data_set({"machine_code": machine_code})
            client.on_message = self._on_device_message
            client.connect_async(self.settings.coreiot_mqtt_host, self.settings.coreiot_mqtt_port, 30)
            client.loop_start()
            self._clients.append(client)
            self._device_clients[machine_code] = client

    async def stop(self) -> None:
        for client in self._clients:
            client.loop_stop()
            client.disconnect()
        self._clients.clear()
        self._device_clients.clear()
        self.connected = False

    async def publish(self, message: CoreIOTMessage) -> None:
        if not self.connected:
            raise ConnectionError("CoreIOT is not connected")
        if self.settings.coreiot_mode == "gateway":
            client = self._clients[0]
            if message.channel == "attributes":
                topic = "v1/gateway/attributes"
                body = {message.machine_code: message.data}
            else:
                topic = "v1/gateway/telemetry"
                body = {message.machine_code: [{"values": message.data}]}
            self._publish(client, topic, body)
            return
        client = self._device_clients.get(message.machine_code)
        if client is None:
            raise ConnectionError(f"No CoreIOT connection for {message.machine_code}")
        topic = "v1/devices/me/attributes" if message.channel == "attributes" else "v1/devices/me/telemetry"
        self._publish(client, topic, message.data)

    def _new_client(self, client_id: str, token: str) -> mqtt.Client:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, protocol=mqtt.MQTTv311)
        client.username_pw_set(token, "")
        client.reconnect_delay_set(min_delay=1, max_delay=30)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        return client

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = True
        if self.settings.coreiot_mode == "gateway":
            client.subscribe("v1/gateway/rpc", qos=1)
            return
        client.subscribe("v1/devices/me/rpc/request/+", qos=1)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected = any(item.is_connected() for item in self._clients)

    def _publish(self, client: mqtt.Client, topic: str, body: dict) -> None:
        info = client.publish(topic, json.dumps(body, default=str), qos=1, retain=False)
        info.wait_for_publish(timeout=5)

    def _on_gateway_message(self, client, userdata, message):
        self._schedule(self._handle_gateway(message.payload))

    def _on_device_message(self, client, userdata, message):
        machine_code = (userdata or {}).get("machine_code", "")
        request_id = message.topic.rsplit("/", 1)[-1]
        self._schedule(self._handle_device(machine_code, request_id, message.payload))

    def _schedule(self, coro) -> None:
        if self._loop is None:
            coro.close()
            return
        future = asyncio_run(self._loop, coro)
        future.add_done_callback(_consume_future)

    async def _handle_gateway(self, raw: bytes) -> None:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        parsed = parse_gateway_rpc(payload)
        if parsed is None:
            log.warning("ignored malformed CoreIOT gateway RPC")
            return
        device, method, params, request_id = parsed
        async with get_sessionmaker()() as session:
            try:
                result = await handle_rpc(session, device, method, params)
                await session.commit()
            except Exception:
                await session.rollback()
                log.exception("CoreIOT RPC failed")
                result = {"success": False, "error": "INTERNAL"}
        if self._clients:
            self._publish(
                self._clients[0],
                "v1/gateway/rpc",
                {"device": device, "id": request_id, "data": result},
            )

    async def _handle_device(self, machine_code: str, request_id: str, raw: bytes) -> None:
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        parsed = parse_device_rpc(payload)
        if parsed is None:
            return
        method, params, body_id = parsed
        async with get_sessionmaker()() as session:
            try:
                result = await handle_rpc(session, machine_code, method, params)
                await session.commit()
            except Exception:
                await session.rollback()
                result = {"success": False, "error": "INTERNAL"}
        client = self._device_clients.get(machine_code)
        if client is not None:
            self._publish(client, f"v1/devices/me/rpc/response/{body_id or request_id}", result)


def asyncio_run(loop, coro):
    import asyncio

    return asyncio.run_coroutine_threadsafe(coro, loop)


def _consume_future(future) -> None:
    try:
        future.result()
    except Exception:
        log.exception("CoreIOT background task failed")


_connector: DisabledCoreIOTConnector | ThingsBoardMqttConnector | None = None


def build_connector() -> DisabledCoreIOTConnector | ThingsBoardMqttConnector:
    settings = get_settings()
    if not settings.coreiot_enabled:
        return DisabledCoreIOTConnector()
    return ThingsBoardMqttConnector(settings)


def set_connector(connector) -> None:
    global _connector
    _connector = connector


def get_connector():
    global _connector
    if _connector is None:
        _connector = build_connector()
    return _connector
