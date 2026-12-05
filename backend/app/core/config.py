import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_JWT_SECRETS = {"", "change-me", "dev-only-change-me-use-a-long-random-string"}
_DEV_PASSWORDS = {
    "admin123",
    "customer123",
    "admin-dev-password",
    "operator-dev-password",
    "viewer-dev-password",
    "vendoai_dev_password",
    "vendoai_gateway_dev_password",
    "vendoai_device_dev_password",
}
_DEV_DEVICE_TOKENS = {"dev-control-token", "dev-sensor-token"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    provisioning_secret: str = ""

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://vendoai:vendoai_dev_password@localhost:5432/vendoai"

    jwt_secret: str = "dev-only-change-me-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    mqtt_enabled: bool = True
    mqtt_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    mqtt_username: str = "gateway"
    mqtt_password: str = "vendoai_gateway_dev_password"
    mqtt_device_username: str = "device"
    mqtt_device_password: str = "vendoai_device_dev_password"
    mqtt_client_id: str = "vendoai-gateway"
    mqtt_keepalive: int = 30

    device_transport: Literal["mqtt", "serial", "both"] = "mqtt"
    serial_port: str | None = None
    serial_baud: int = 115200

    coreiot_enabled: bool = False
    coreiot_mode: Literal["gateway", "device"] = "gateway"
    coreiot_mqtt_host: str = ""
    coreiot_mqtt_port: int = 1883
    coreiot_gateway_token: str = ""
    coreiot_device_tokens: str = "{}"

    ollama_enabled: bool = False
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_model: str = "llama3.2"
    ollama_timeout_seconds: float = 30.0

    shop_advisor_model: str = "qwen3:0.6b"
    shop_advisor_timeout_seconds: float = Field(default=25.0, ge=1, le=60)

    ai_service_url: str = "http://127.0.0.1:8100"
    ai_timeout_seconds: float = 5.0
    ai_auto_analyze: bool = True
    ai_jam_confidence_threshold: float = 0.75
    rule_jam_duration_ms: int = 5000

    seed_demo: bool = False
    admin_username: str = "admin"
    admin_password: str = "admin123"
    admin_email: str = "admin@vendoai.local"
    customer_username: str = "customer"
    customer_password: str = "customer123"
    customer_email: str = "customer@vendoai.local"

    device_token_control: str = "dev-control-token"
    device_token_sensor: str = "dev-sensor-token"

    firmware_storage_dir: str = "./data/firmware"
    firmware_public_base_url: str = "http://127.0.0.1:8000"
    firmware_max_bytes: int = 4_194_304
    allow_firmware_downgrade: bool = False

    workers_enabled: bool = True
    payment_mode: Literal["disabled", "sandbox"] = "disabled"
    sandbox_public_base_url: str = "http://127.0.0.1:8080"
    payment_order_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    allow_device_auto_register: bool = False
    dispense_ack_timeout_seconds: int = 8
    dispense_result_timeout_seconds: int = 20
    heartbeat_timeout_seconds: int = 30
    alert_cooldown_seconds: int = 300
    outbox_batch_size: int = 50
    outbox_max_attempts: int = 10

    login_rate_limit: int = 10
    login_rate_window_seconds: int = 60
    dispense_rate_limit: int = 30
    dispense_rate_window_seconds: int = 60
    assistant_rate_limit: int = 20
    assistant_rate_window_seconds: int = 60

    @field_validator("serial_port", mode="before")
    @classmethod
    def empty_port(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @model_validator(mode="after")
    def production_secrets(self) -> "Settings":
        if self.environment != "production":
            return self
        if self.jwt_secret in _DEV_JWT_SECRETS or len(self.jwt_secret) < 32:
            raise ValueError("JWT_SECRET is not safe for production")
        if self.admin_password in _DEV_PASSWORDS or self.mqtt_password in _DEV_PASSWORDS:
            raise ValueError("Development passwords are not allowed in production")
        if self.device_token_control in _DEV_DEVICE_TOKENS or self.device_token_sensor in _DEV_DEVICE_TOKENS:
            raise ValueError("Development device tokens are not allowed in production")
        if self.coreiot_enabled and not self.coreiot_mqtt_host:
            raise ValueError("COREIOT_ENABLED requires COREIOT_MQTT_HOST")
        if self.coreiot_enabled and self.coreiot_mode == "gateway" and not self.coreiot_gateway_token:
            raise ValueError("COREIOT gateway mode requires COREIOT_GATEWAY_TOKEN")
        if self.coreiot_enabled and self.coreiot_mode == "device" and not self.parsed_coreiot_tokens():
            raise ValueError("COREIOT device mode requires COREIOT_DEVICE_TOKENS")
        return self

    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def parsed_coreiot_tokens(self) -> dict[str, str]:
        raw = (self.coreiot_device_tokens or "").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("COREIOT_DEVICE_TOKENS must be a JSON object")
        return {str(key): str(value) for key, value in data.items()}

    @property
    def sync_database_url(self) -> str:
        url = self.database_url
        if url.startswith("postgresql+psycopg_async://"):
            return "postgresql+psycopg://" + url.split("://", 1)[1]
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
