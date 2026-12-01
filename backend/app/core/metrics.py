import threading
from statistics import mean


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}
        self._observations: dict[str, list[float]] = {}

    def incr(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + amount

    def observe(self, name: str, value: float) -> None:
        with self._lock:
            bucket = self._observations.setdefault(name, [])
            bucket.append(float(value))
            if len(bucket) > 200:
                del bucket[:-200]

    def snapshot(self) -> dict:
        with self._lock:
            counters = dict(self._counters)
            latency = list(self._observations.get("command_latency_ms", []))
        success = counters.get("dispense_success", 0)
        failed = counters.get("dispense_failed", 0)
        total = success + failed
        return {
            "counters": counters,
            "dispense_success_rate": (success / total) if total else None,
            "command_latency_ms_avg": mean(latency) if latency else None,
        }


metrics = Metrics()
