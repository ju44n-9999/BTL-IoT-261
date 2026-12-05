"""Optional Ollama probe for the AI service.

Fault detection does not call this client. The operations assistant lives in
the gateway and stays disabled until OLLAMA_ENABLED is set.
"""

import os

import httpx


async def health() -> dict:
    if os.getenv("OLLAMA_ENABLED", "false").lower() != "true":
        return {"status": "disabled", "model": os.getenv("OLLAMA_MODEL", "llama3.2")}
    base = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "llama3.2")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{base}/api/tags")
            response.raise_for_status()
    except httpx.HTTPError as exc:
        return {"status": "unavailable", "model": model, "detail": type(exc).__name__}
    return {"status": "reachable", "model": model}
