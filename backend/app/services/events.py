import asyncio


class EventBus:
    """In-process fan-out for WebSocket subscribers. Queues are bounded."""

    def __init__(self, maxsize: int = 100) -> None:
        self._maxsize = maxsize
        self._subscribers: dict[str, set[asyncio.Queue]] = {}

    def subscribe(self, machine_code: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._maxsize)
        self._subscribers.setdefault(machine_code, set()).add(queue)
        return queue

    def unsubscribe(self, machine_code: str, queue: asyncio.Queue) -> None:
        subscribers = self._subscribers.get(machine_code)
        if subscribers is not None:
            subscribers.discard(queue)
            if not subscribers:
                self._subscribers.pop(machine_code, None)

    def publish(self, machine_code: str, event: dict) -> None:
        for queue in list(self._subscribers.get(machine_code, set())):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                continue


bus = EventBus()


def emit(machine_code: str, event: str, data: dict) -> None:
    from app.utils.time import utcnow

    bus.publish(
        machine_code,
        {
            "event": event,
            "machine_id": machine_code,
            "data": data,
            "emitted_at": utcnow().isoformat(),
        },
    )
