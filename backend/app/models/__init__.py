"""ORM models. Importing this module registers every table on Base.metadata."""

from app.models.entities import (
    AIPrediction,
    Alert,
    AuditLog,
    Base,
    Device,
    DeviceCommand,
    DispenseTransaction,
    FirmwareRelease,
    Machine,
    OTAJob,
    ProcessedMessage,
    Product,
    RefreshToken,
    Slot,
    SyncOutbox,
    Telemetry,
    User,
)

from app.models.payments import OrderDisplayMessage, PurchaseOrder, SandboxTransfer
from app.models.chat import ChatMessage, ChatSession

__all__ = [
    "ChatMessage", "ChatSession",
    "OrderDisplayMessage", "PurchaseOrder", "SandboxTransfer",
    "AIPrediction",
    "Alert",
    "AuditLog",
    "Base",
    "Device",
    "DeviceCommand",
    "DispenseTransaction",
    "FirmwareRelease",
    "Machine",
    "OTAJob",
    "ProcessedMessage",
    "Product",
    "RefreshToken",
    "Slot",
    "SyncOutbox",
    "Telemetry",
    "User",
]
