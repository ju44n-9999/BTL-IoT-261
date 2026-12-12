from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class MqttModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1

    @field_validator("schema_version")
    @classmethod
    def supported(cls, value: int) -> int:
        if value != 1:
            raise ValueError("unsupported schema_version")
        return value


class SensorTelemetry(MqttModel):
    machine_id: str
    device_id: str
    telemetry_type: str = "sensor"
    device_timestamp: datetime | None = None
    message_id: str | None = None
    weight_g: float | None = None
    door_open: bool | None = None
    slot_code: str | None = None
    current_stock: int | None = None
    inventory_authoritative: bool = False
    image_ref: str | None = None
    distance_mm: int | None = Field(default=None, ge=0, le=8189)
    sensor_status: Literal["OK", "OUT_OF_RANGE", "TIMEOUT", "NOT_READY", "OFFLINE"] | None = None
    sensor_online: bool | None = None
    stock: int | None = Field(default=None, ge=0, le=1)
    servo: int | None = Field(default=None, ge=0, le=1)
    angle_deg: int | None = Field(default=None, ge=0, le=180)
    command_seq: int | None = Field(default=None, ge=0, le=4294967295)
    seq: int | None = Field(default=None, ge=0, le=4294967295)
    age_ms: int | None = Field(default=None, ge=0, le=5000)
    source: str | None = None
    distances_mm: list[Annotated[int, Field(strict=True, ge=0, le=8189)] | None] | None = Field(default=None, min_length=3, max_length=3)
    demo: bool = False


class ControlStatus(MqttModel):
    machine_id: str
    device_id: str
    firmware_version: str | None = None
    status: Literal["ONLINE", "OFFLINE", "ERROR"] = "ONLINE"
    message_id: str | None = None


class CommandAck(MqttModel):
    command_id: str
    machine_id: str
    status: Literal["ACK"] = "ACK"
    accepted: StrictBool
    message_id: str | None = None


class DispenseResultMessage(MqttModel):
    command_id: str
    machine_id: str
    status: Literal["SUCCESS", "FAILED", "SIMULATED_SUCCESS"]
    drop_detected: StrictBool | None = None
    duration_ms: int | None = Field(default=None, ge=0)
    motor_current_ma: float | None = None
    failure_reason: str | None = None
    message_id: str | None = None


class OtaProgressMessage(MqttModel):
    machine_id: str
    device_id: str
    job_id: str
    status: Literal["DOWNLOADING", "VERIFYING", "INSTALLING", "REBOOTING", "SUCCESS", "FAILED"]
    progress_percent: int = Field(default=0, ge=0, le=100)
    error_message: str | None = None
    message_id: str | None = None
