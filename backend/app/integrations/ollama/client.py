from dataclasses import dataclass

import httpx

from app.core.config import Settings


class OllamaDisabled(Exception):
    pass


class OllamaUnavailable(Exception):
    pass


class OllamaTimeout(Exception):
    pass


@dataclass
class OllamaHealth:
    status: str
    model: str | None = None
    detail: str | None = None


class OllamaClient:
    def __init__(self, settings: Settings) -> None:
        self.enabled = settings.ollama_enabled
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_model
        self.timeout = settings.ollama_timeout_seconds

    async def complete(self, messages: list[dict], *, schema: dict | None = None) -> str:
        if not self.enabled:
            raise OllamaDisabled("Ollama integration is disabled")
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": self.model,
                        "messages": messages,
                        "stream": False,
                        # Qwen3 thinks by default and can return an empty answer.
                        "think": False,
                        **({"format": schema, "options": {"temperature": 0, "num_predict": 256}} if schema else {}),
                    },
                )
        except httpx.TimeoutException as exc:
            raise OllamaTimeout("Ollama timed out") from exc
        except httpx.HTTPError as exc:
            raise OllamaUnavailable("Ollama is unavailable") from exc
        if response.status_code >= 400:
            raise OllamaUnavailable("Ollama rejected the request")
        try:
            body = response.json()
            content = body["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise OllamaUnavailable("Ollama returned an invalid response") from exc
        if not isinstance(content, str):
            raise OllamaUnavailable("Ollama returned an empty response")
        visible = content.replace("<think>", "").replace("</think>", "").strip()
        if not visible:
            raise OllamaUnavailable("Ollama returned an empty response")
        return visible

    async def health(self) -> OllamaHealth:
        if not self.enabled:
            return OllamaHealth(status="disabled", model=self.model, detail="Set OLLAMA_ENABLED=true after the model is pulled")
        try:
            async with httpx.AsyncClient(timeout=min(self.timeout, 3.0)) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                installed = response.json()["models"]
                if not isinstance(installed, list):
                    raise ValueError("Invalid model list")
                configured = self.model if ":" in self.model.rsplit("/", 1)[-1] else f"{self.model}:latest"

                def matches(item: dict) -> bool:
                    name = item.get("name") or item.get("model")
                    if not isinstance(name, str):
                        return False
                    normalized = name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"
                    return normalized == configured

                if not any(matches(item) for item in installed):
                    return OllamaHealth(status="model_missing", model=self.model, detail="Configured model is not installed")
                response = await client.get(f"{self.base_url}/api/ps")
                response.raise_for_status()
                running = response.json()["models"]
                if not isinstance(running, list):
                    raise ValueError("Invalid running model list")
                loaded = any(matches(item) for item in running)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            return OllamaHealth(status="unavailable", model=self.model, detail=type(exc).__name__)
        return OllamaHealth(status="up" if loaded else "idle", model=self.model)


_client: OllamaClient | None = None


def set_ollama_client(client: OllamaClient) -> None:
    global _client
    _client = client


def get_ollama_client() -> OllamaClient:
    if _client is None:
        from app.core.config import get_settings

        set_ollama_client(OllamaClient(get_settings()))
    assert _client is not None
    return _client
