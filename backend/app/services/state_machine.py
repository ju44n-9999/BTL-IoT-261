"""Dispense and OTA transition rules.

A timeout never adds a new physical attempt. TIMEOUT and UNKNOWN can only move
forward when a real device result or an operator reconciliation arrives.
"""

INFLIGHT = frozenset({"PENDING", "DISPATCHED", "IN_PROGRESS"})

_DISPENSE = {
    "PENDING": {"DISPATCHED", "IN_PROGRESS", "SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"},
    "DISPATCHED": {"IN_PROGRESS", "SUCCESS", "FAILED", "TIMEOUT", "CANCELLED"},
    "IN_PROGRESS": {"SUCCESS", "FAILED", "TIMEOUT", "UNKNOWN"},
    "TIMEOUT": {"SUCCESS", "FAILED", "UNKNOWN"},
    "UNKNOWN": {"SUCCESS", "FAILED"},
    "CANCELLED": {"SUCCESS", "FAILED"},
    "FAILED": {"SUCCESS", "UNKNOWN"},
    "SIMULATED_SUCCESS": {"SUCCESS", "FAILED"},
    "SUCCESS": set(),
}

_OTA_ORDER = ["CREATED", "PENDING", "DOWNLOADING", "VERIFYING", "INSTALLING", "REBOOTING", "SUCCESS"]


def can_transition(current: str, target: str) -> bool:
    return target in _DISPENSE.get(current, set())


def can_ota_transition(current: str, target: str) -> bool:
    if current in {"SUCCESS", "FAILED"}:
        return False
    if target == "FAILED":
        return True
    if current not in _OTA_ORDER or target not in _OTA_ORDER:
        return False
    return _OTA_ORDER.index(target) > _OTA_ORDER.index(current)
