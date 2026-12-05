from dataclasses import dataclass


@dataclass
class CoreIOTMessage:
    machine_code: str
    channel: str
    data: dict


def to_coreiot(payload: dict) -> CoreIOTMessage:
    """Map an internal outbox event to a ThingsBoard-style payload.

    This mapping follows the public ThingsBoard gateway/device MQTT shape.
    Confirm it against the CoreIOT deployment before enabling the connector.
    """
    data = dict(payload.get("data") or {})
    data = {key: value for key, value in data.items() if value is not None}
    kind = payload.get("kind") or "telemetry"
    channel = "attributes" if kind == "attributes" else "telemetry"
    return CoreIOTMessage(
        machine_code=str(payload.get("machine_code") or ""),
        channel=channel,
        data=data,
    )
