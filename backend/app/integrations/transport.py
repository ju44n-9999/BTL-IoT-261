from app.integrations.mqtt.topics import enforce_retain


class InMemoryTransport:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def publish(self, topic: str, payload: dict, qos: int = 1, retain: bool = False) -> None:
        self.published.append(
            {"topic": topic, "payload": payload, "qos": qos, "retain": enforce_retain(topic, retain)}
        )


class FailingTransport:
    async def publish(self, topic: str, payload: dict, qos: int = 1, retain: bool = False) -> None:
        raise ConnectionError("transport unavailable")


class TransportHub:
    def __init__(self) -> None:
        self.impl: InMemoryTransport | FailingTransport | object = InMemoryTransport()


hub = TransportHub()
