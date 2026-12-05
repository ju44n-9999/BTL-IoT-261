from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    demo: bool | None = None
    distances_mm: list[Annotated[int, Field(ge=0, lt=8190)] | None] | None = Field(
        default=None, min_length=3, max_length=3
    )


class ControlStatus(MqttModel):
    machine_id: str
    device_id: str
    firmware_version: str | None = None
    status: str = "ONLINE"
    message_id: str | None = None


class CommandAck(MqttModel):
    command_id: str
    machine_id: str
    status: Literal["ACK"] = "ACK"
    accepted: bool = True
    message_id: str | None = None


class DispenseResultMessage(MqttModel):
    command_id: str
    machine_id: str
    status: Literal["SUCCESS", "FAILED"]
    drop_detected: bool | None = None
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
