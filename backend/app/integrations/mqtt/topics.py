import re

PREFIX = "vendoai/v1"
_TOPIC = re.compile(
    r"^vendoai/v1/(?P<machine>[A-Za-z0-9_-]+)/"
    r"(?P<kind>sensor/telemetry|control/status|control/ack|control/result|control/ota|ai/prediction)$"
)


def command_topic(machine_code: str) -> str:
    return f"{PREFIX}/{machine_code}/control/command"


def result_ack_topic(machine_code: str) -> str:
    return f"{PREFIX}/{machine_code}/control/result-ack"


def gateway_status_topic(machine_code: str) -> str:
    return f"{PREFIX}/{machine_code}/gateway/status"


def parse_topic(topic: str) -> tuple[str, str] | None:
    match = _TOPIC.match(topic)
    if not match:
        return None
    return match.group("machine"), match.group("kind")


def enforce_retain(topic: str, retain: bool) -> bool:
    """Commands and result acknowledgements are never retained."""
    if topic.endswith("/control/command") or topic.endswith("/control/result-ack"):
        return False
    return retain
