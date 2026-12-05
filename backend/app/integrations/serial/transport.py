"""Optional USB serial transport.

ESP-NOW stays on the ESP32 nodes. The gateway only uses serial when
DEVICE_TRANSPORT is serial or both and SERIAL_PORT is set.
"""

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger("serial")


class SerialTransport:
    def __init__(self) -> None:
        settings = get_settings()
        self.port = settings.serial_port
        self.baud = settings.serial_baud

    async def publish(self, topic: str, payload: dict, qos: int = 1, retain: bool = False) -> None:
        if not self.port:
            raise ConnectionError("Serial transport is not configured. Set SERIAL_PORT or use DEVICE_TRANSPORT=mqtt.")
        try:
            import serial  # type: ignore
        except ImportError as exc:
            raise ConnectionError("pyserial is not installed. Install the backend serial extra.") from exc
        line = __import__("json").dumps({"topic": topic, "payload": payload}) + "\n"
        with serial.Serial(self.port, self.baud, timeout=1) as handle:
            handle.write(line.encode("utf-8"))
        log.info("serial command written", extra={"fields": {"event_type": "serial_write", "topic": topic}})
