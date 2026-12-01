"""Deterministic safety rules.

These are not model predictions. Callers must keep source='rule'.
"""


def rule_predict(raw: dict) -> tuple[str, float]:
    duration = raw.get("motor_duration_ms")
    drop = raw.get("drop_detected")
    if duration is None or drop is None:
        return "UNKNOWN", 0.0
    if duration >= 5000 and drop is False:
        return "JAM_SUSPECTED", 0.99
    if drop is False and duration < 800:
        return "MOTOR_FAULT", 0.8
    if drop is False and (raw.get("weight_g") or 0) <= 0:
        return "EMPTY_SLOT", 0.7
    if drop is True:
        return "NORMAL", 0.9
    return "UNKNOWN", 0.0
