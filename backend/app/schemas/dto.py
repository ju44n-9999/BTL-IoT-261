import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=72)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=512)


class UserOut(OrmModel):
    id: uuid.UUID
    username: str
    email: str
    role: str
    is_active: bool
    created_at: datetime


class MachineIn(BaseModel):
    machine_code: str = Field(pattern=r"^[A-Za-z0-9_-]{2,64}$")
    name: str = Field(min_length=1, max_length=120)
    location_label: str = Field(default="", max_length=200)
    status: str = Field(default="OFFLINE", pattern="^(ONLINE|OFFLINE|MAINTENANCE|ERROR)$")
    maintenance_mode: bool = False
    firmware_version: str | None = Field(default=None, max_length=32)


class MachinePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    location_label: str | None = Field(default=None, max_length=200)
    status: str | None = Field(default=None, pattern="^(ONLINE|OFFLINE|MAINTENANCE|ERROR)$")
    maintenance_mode: bool | None = None
    firmware_version: str | None = Field(default=None, max_length=32)


class MachineOut(OrmModel):
    id: uuid.UUID
    machine_code: str
    name: str
    location_label: str
    status: str
    maintenance_mode: bool
    last_seen_at: datetime | None
    firmware_version: str | None
    created_at: datetime
    updated_at: datetime


class DeviceIn(BaseModel):
    device_code: str = Field(pattern=r"^[A-Za-z0-9_-]{2,64}$")
    device_type: str = Field(pattern="^(SENSOR_NODE|CONTROL_NODE)$")
    connection_type: str = Field(default="MQTT", pattern="^(MQTT|SERIAL)$")
    firmware_version: str | None = None
    device_token: str | None = Field(default=None, min_length=8, max_length=128)


class DeviceOut(OrmModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    device_code: str
    device_type: str
    connection_type: str
    firmware_version: str | None
    status: str
    last_seen_at: datetime | None


class DeviceStatusOut(DeviceOut):
    heartbeat_age_seconds: float | None = None


class MachineStatusOut(BaseModel):
    machine: MachineOut
    devices: list[DeviceStatusOut]
    open_alerts: int
    slots_low_stock: int


class ProductFacts(BaseModel):
    category: Literal["water", "coffee", "tea", "soft_drink", "energy_drink", "snack", "other"] | None = None
    volume_ml: int | None = Field(default=None, ge=1, le=10000)
    sugar_g: float | None = Field(default=None, ge=0, le=1000, multiple_of=0.01)
    caffeine_mg: float | None = Field(default=None, ge=0, le=10000, multiple_of=0.01)
    ingredients: str | None = Field(default=None, max_length=2000)
    attributes_source: str | None = Field(default=None, max_length=300)
    attributes_verified: bool = False


class ProductIn(ProductFacts):
    sku: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    price: float = Field(ge=0, le=1_000_000)
    image_url: str | None = Field(default=None, max_length=500)


class ProductPatch(ProductFacts):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = None
    price: float | None = Field(default=None, ge=0, le=1_000_000)
    image_url: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class ProductOut(OrmModel, ProductFacts):
    id: uuid.UUID
    sku: str
    name: str
    description: str | None
    price: float
    image_url: str | None
    is_active: bool


class SlotIn(BaseModel):
    slot_code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,16}$")
    product_id: uuid.UUID | None = None
    capacity: int = Field(gt=0, le=1000)
    current_stock: int = Field(ge=0, le=1000)
    low_stock_threshold: int = Field(ge=0, le=1000)
    is_enabled: bool = True


class SlotPatch(BaseModel):
    expected_product_id: uuid.UUID | None = None
    expected_current_stock: int | None = Field(default=None, ge=0, le=1000)
    product_id: uuid.UUID | None = None
    capacity: int | None = Field(default=None, gt=0, le=1000)
    current_stock: int | None = Field(default=None, ge=0, le=1000)
    low_stock_threshold: int | None = Field(default=None, ge=0, le=1000)
    is_enabled: bool | None = None
    locked: bool | None = None

    @model_validator(mode="after")
    def non_null_patch_values(self):
        for field in ("capacity","current_stock","low_stock_threshold","is_enabled","locked"):
            if field in self.model_fields_set and getattr(self,field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class SlotOut(OrmModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    slot_code: str
    product_id: uuid.UUID | None
    capacity: int
    current_stock: int
    low_stock_threshold: int
    is_enabled: bool
    locked: bool


class LowStockOut(SlotOut):
    machine_code: str


class DispenseIn(BaseModel):
    machine_id: str = Field(min_length=2, max_length=64)
    slot_code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,16}$")
    request_id: str = Field(min_length=8, max_length=64)


class DispenseOut(BaseModel):
    transaction_id: uuid.UUID
    transaction_code: str
    command_id: str
    status: str
    machine_id: uuid.UUID
    machine_code: str
    slot_code: str
    request_id: str
    failure_reason: str | None = None
    stock_decremented: bool
    requested_at: datetime
    completed_at: datetime | None = None


class ReconcileIn(BaseModel):
    outcome: str = Field(pattern="^(SUCCESS|FAILED)$")
    reason: str = Field(min_length=3, max_length=255)


class TelemetryIn(BaseModel):
    machine_id: str
    device_id: str
    telemetry_type: str = "sensor"
    payload: dict
    device_timestamp: datetime | None = None


class TelemetryOut(OrmModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    device_id: uuid.UUID | None
    telemetry_type: str
    payload: dict
    device_timestamp: datetime | None
    received_at: datetime


class AlertOut(OrmModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    slot_id: uuid.UUID | None
    alert_type: str
    severity: str
    message: str
    status: str
    source: str
    created_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class AnalyzeIn(BaseModel):
    machine_id: str
    slot_code: str = ""
    transaction_id: uuid.UUID | None = None
    motor_duration_ms: float | None = None
    motor_current_ma: float | None = None
    drop_detected: bool | None = None
    attempt_count: int = Field(default=1, ge=1, le=20)
    historical_fail_rate: float | None = Field(default=None, ge=0, le=1)


class PredictionOut(OrmModel):
    id: uuid.UUID
    machine_id: uuid.UUID
    transaction_id: uuid.UUID | None
    model_name: str
    model_version: str
    prediction: str
    confidence: float
    inference_latency_ms: float
    source: str
    created_at: datetime


class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=2000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    machine_id: str | None = None
    history: list[ChatTurn] = Field(default_factory=list, max_length=8)
    tools: list[str] | None = None
    language: Literal["vi", "en"] | None = None
    session_id: uuid.UUID | None = None


class ChatOut(BaseModel):
    answer: str
    grounded: bool
    ollama_status: str
    tools_used: list[str]
    data: dict
    advisory_only: bool = True
    session_id: uuid.UUID | None = None


class FirmwareOut(OrmModel):
    id: uuid.UUID
    device_type: str
    version: str
    checksum: str
    file_size: int
    notes: str | None
    is_revoked: bool
    created_at: datetime


class DeployIn(BaseModel):
    release_id: uuid.UUID
    device_id: uuid.UUID


class OtaJobOut(OrmModel):
    id: uuid.UUID
    release_id: uuid.UUID
    device_id: uuid.UUID
    status: str
    progress_percent: int
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
