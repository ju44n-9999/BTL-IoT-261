import contextvars
import json
import logging
import sys
from datetime import datetime, timezone

correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")
machine_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("machine_id", default="-")
device_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("device_id", default="-")
transaction_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("transaction_id", default="-")
command_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("command_id", default="-")

_CONTEXT = {
    "correlation_id": correlation_id,
    "machine_id": machine_id_var,
    "device_id": device_id_var,
    "transaction_id": transaction_id_var,
    "command_id": command_id_var,
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "service": "vendoai-gateway",
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, var in _CONTEXT.items():
            fields[key] = var.get()
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key in {"password", "token", "access_token", "refresh_token", "authorization", "device_token"}:
                    continue
                fields[key] = value
        if record.exc_info:
            fields["exception"] = self.formatException(record.exc_info)
        return json.dumps(fields, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("vendoai")
    logger.handlers = [handler]
    logger.setLevel(level.upper())
    logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"vendoai.{name}")
