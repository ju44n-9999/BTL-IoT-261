import time

from app.core.exceptions import AppError


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}

    def check(self, key: str, limit: int, window_seconds: float) -> None:
        now = time.monotonic()
        bucket = [stamp for stamp in self._hits.get(key, []) if now - stamp < window_seconds]
        if len(bucket) >= limit:
            raise AppError(
                "RATE_LIMITED",
                "Too many requests",
                429,
                headers={"Retry-After": str(int(window_seconds))},
            )
        bucket.append(now)
        self._hits[key] = bucket
        if len(self._hits) > 5000:
            stale = [name for name, stamps in self._hits.items() if not stamps or now - stamps[-1] > window_seconds]
            for name in stale:
                self._hits.pop(name, None)


login_limiter = RateLimiter()
dispense_limiter = RateLimiter()
assistant_limiter = RateLimiter()
firmware_limiter = RateLimiter()
