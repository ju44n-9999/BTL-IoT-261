import os

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.inference import ModelStore
from app.ollama_client import health as ollama_health

MODEL_PATH = os.getenv("MODEL_PATH", "/app/models/dispense_fault_rf.joblib")
store = ModelStore(MODEL_PATH)
app = FastAPI(title="VendoAI AI Service", version="1.0.0")


class AnalyzeIn(BaseModel):
    transaction_id: str | None = None
    machine_id: str | None = None
    slot_code: str | None = None
    product_sku: str | None = None
    motor_duration_ms: float | None = None
    motor_current_ma: float | None = None
    drop_detected: bool | None = None
    attempt_count: int = Field(default=1, ge=1, le=20)
    door_open: bool | None = None
    weight_g: float | None = None
    historical_fail_rate: float | None = Field(default=None, ge=0, le=1)
    fallback: str | None = None


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "model_ready": store.bundle is not None}


@app.get("/v1/models")
async def models() -> dict:
    return store.describe()


@app.post("/v1/analyze")
async def analyze(body: AnalyzeIn) -> dict:
    return store.predict(body.model_dump(), fallback=body.fallback)


@app.get("/v1/ollama/health")
async def ollama() -> dict:
    return await ollama_health()
