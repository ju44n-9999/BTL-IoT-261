from dataclasses import dataclass

import httpx

from app.core.config import get_settings
from app.core.exceptions import AppError


@dataclass
class PredictionResult:
    transaction_id: str | None
    prediction: str
    confidence: float
    model_name: str
    model_version: str
    inference_latency_ms: float
    source: str
    features: dict | None = None


async def fetch_prediction(body: dict) -> PredictionResult:
    settings = get_settings()
    url = settings.ai_service_url.rstrip("/") + "/v1/analyze"
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.post(url, json=body)
    except httpx.TimeoutException as exc:
        raise AppError("AI_TIMEOUT", "AI service timed out", 504) from exc
    except httpx.HTTPError as exc:
        raise AppError("AI_UNAVAILABLE", "AI service is unavailable", 503) from exc
    if response.status_code >= 500:
        raise AppError("AI_UNAVAILABLE", "AI service is unavailable", 503)
    if response.status_code >= 400:
        raise AppError("AI_REJECTED", "AI service rejected the request", 502)
    data = response.json()
    return PredictionResult(
        transaction_id=data.get("transaction_id"),
        prediction=data.get("prediction") or "MODEL_UNAVAILABLE",
        confidence=float(data.get("confidence") or 0),
        model_name=data.get("model_name") or "dispense_fault_rf",
        model_version=data.get("model_version") or "0",
        inference_latency_ms=float(data.get("inference_latency_ms") or 0),
        source=data.get("source") or "unavailable",
        features=data.get("features"),
    )


async def fetch_models() -> dict:
    settings = get_settings()
    url = settings.ai_service_url.rstrip("/") + "/v1/models"
    try:
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError:
        return {
            "models": [],
            "ready": False,
            "detail": "AI service is unavailable",
            "evaluation_scope": None,
        }


async def ai_health() -> str:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(settings.ai_service_url.rstrip("/") + "/health")
            if response.status_code == 200:
                body = response.json()
                return "ready" if body.get("model_ready") else "model_unavailable"
    except httpx.HTTPError:
        return "down"
    return "down"
