FEATURE_NAMES = [
    "motor_duration_ms",
    "motor_current_ma",
    "drop_detected",
    "attempt_count",
    "door_open",
    "weight_g",
    "historical_fail_rate",
    "duration_missing",
    "current_missing",
    "slot_code_hash",
    "product_hash",
]


def _hash_unit(value: str | None) -> float:
    if not value:
        return 0.0
    return (sum(ord(char) for char in value) % 1000) / 1000.0


def extract_features(raw: dict) -> dict:
    duration = raw.get("motor_duration_ms")
    current = raw.get("motor_current_ma")
    drop = raw.get("drop_detected")
    door = raw.get("door_open")
    weight = raw.get("weight_g")
    fail_rate = raw.get("historical_fail_rate")
    attempts = raw.get("attempt_count") or 1
    return {
        "motor_duration_ms": float(duration) if duration is not None else 0.0,
        "motor_current_ma": float(current) if current is not None else 0.0,
        "drop_detected": 1.0 if drop is True else 0.0,
        "attempt_count": float(attempts),
        "door_open": 1.0 if door is True else 0.0,
        "weight_g": float(weight) if weight is not None else 0.0,
        "historical_fail_rate": float(fail_rate) if fail_rate is not None else 0.0,
        "duration_missing": 1.0 if duration is None else 0.0,
        "current_missing": 1.0 if current is None else 0.0,
        "slot_code_hash": _hash_unit(raw.get("slot_code")),
        "product_hash": _hash_unit(raw.get("product_sku")),
    }


def vector(features: dict) -> list[float]:
    return [float(features[name]) for name in FEATURE_NAMES]
