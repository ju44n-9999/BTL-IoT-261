import hashlib
import re
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import hash_secret
from app.integrations.mqtt.topics import command_topic
from app.integrations.transport import hub
from app.models import Device, FirmwareRelease, Machine, OTAJob
from app.repositories.store import get_machine
from app.services.audit_service import write_audit
from app.services.events import emit
from app.services.outbox_service import enqueue_sync
from app.services.state_machine import can_ota_transition
from app.utils.time import utcnow

_VERSION = re.compile(r"^\d+\.\d+\.\d+([.-][A-Za-z0-9]+)?$")
_DEVICE_TYPES = {"SENSOR_NODE", "CONTROL_NODE"}


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_version(version: str) -> tuple[int, ...]:
    match = _VERSION.match(version)
    if not match:
        raise AppError("FIRMWARE_INVALID", "Version must look like 1.2.3", 400)
    core = version.split("-")[0].split("+")[0]
    parts = []
    for item in core.split("."):
        if not item.isdigit():
            break
        parts.append(int(item))
    return tuple(parts)


def _storage_dir() -> Path:
    path = Path(get_settings().firmware_storage_dir).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


async def register_release(
    session: AsyncSession,
    *,
    device_type: str,
    version: str,
    filename: str,
    content: bytes,
    notes: str | None,
    actor: str,
    actor_user_id=None,
) -> FirmwareRelease:
    if device_type not in _DEVICE_TYPES:
        raise AppError("FIRMWARE_INVALID", "device_type must be SENSOR_NODE or CONTROL_NODE", 400)
    parse_version(version)
    if not filename.lower().endswith(".bin"):
        raise AppError("FIRMWARE_INVALID", "Firmware file must use a .bin extension", 400)
    if not content:
        raise AppError("FIRMWARE_INVALID", "Firmware file is empty", 400)
    if len(content) > get_settings().firmware_max_bytes:
        raise AppError("FIRMWARE_INVALID", "Firmware file exceeds the size limit", 400)
    existing = await session.scalar(
        select(FirmwareRelease).where(FirmwareRelease.device_type == device_type, FirmwareRelease.version == version)
    )
    if existing is not None:
        raise AppError("FIRMWARE_EXISTS", "This device type and version is already registered", 409)
    release_id = uuid.uuid4()
    destination = _storage_dir() / f"{release_id}.bin"
    destination.write_bytes(content)
    release = FirmwareRelease(
        id=release_id,
        device_type=device_type,
        version=version,
        checksum=sha256_bytes(content),
        storage_path=str(destination),
        file_size=len(content),
        notes=notes,
        is_revoked=False,
    )
    session.add(release)
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="FIRMWARE_REGISTERED",
        entity_type="firmware_release",
        entity_id=str(release.id),
        detail={"device_type": device_type, "version": version, "checksum": release.checksum},
    )
    await session.flush()
    return release


async def list_releases(session: AsyncSession) -> list[FirmwareRelease]:
    rows = (await session.scalars(select(FirmwareRelease).order_by(FirmwareRelease.created_at.desc()))).all()
    return list(rows)


async def deploy(
    session: AsyncSession,
    *,
    release_id: uuid.UUID,
    device_id: uuid.UUID,
    actor: str,
    actor_user_id=None,
) -> OTAJob:
    release = await session.get(FirmwareRelease, release_id)
    if release is None or release.is_revoked:
        raise AppError("FIRMWARE_NOT_FOUND", "Firmware release is not available", 404)
    device = await session.get(Device, device_id)
    if device is None:
        raise AppError("DEVICE_NOT_FOUND", "Device not found", 404)
    if device.device_type != release.device_type:
        raise AppError("DEVICE_INCOMPATIBLE", "Firmware device type does not match the device", 409)
    if device.firmware_version and not get_settings().allow_firmware_downgrade:
        if parse_version(release.version) < parse_version(device.firmware_version):
            raise AppError("DOWNGRADE_FORBIDDEN", "Firmware downgrade is not allowed", 409)
    machine = await session.get(Machine, device.machine_id)
    if machine is None:
        raise AppError("MACHINE_NOT_FOUND", "Machine not found", 404)
    job = OTAJob(release_id=release.id, device_id=device.id, status="CREATED", progress_percent=0)
    session.add(job)
    await session.flush()
    download_url = (
        f"{get_settings().firmware_public_base_url.rstrip('/')}/api/v1/firmware/artifacts/{release.id}/download"
    )
    payload = {
        "schema_version": 1,
        "command_id": f"ota_{job.id.hex[:16]}",
        "machine_id": machine.machine_code,
        "slot_code": "",
        "action": "OTA_START",
        "issued_at": utcnow().isoformat(),
        "job_id": str(job.id),
        "version": release.version,
        "checksum": release.checksum,
        "download_url": download_url,
        "device_id": device.device_code,
    }
    try:
        await hub.impl.publish(command_topic(machine.machine_code), payload, qos=1, retain=False)
    except Exception as exc:
        job.status = "FAILED"
        job.error_message = "PUBLISH_FAILED"
        job.completed_at = utcnow()
        await session.flush()
        raise AppError("OTA_PUBLISH_FAILED", "OTA command could not be published", 502) from exc
    job.status = "PENDING"
    job.started_at = utcnow()
    await write_audit(
        session,
        actor_label=actor,
        actor_user_id=actor_user_id,
        action="OTA_DEPLOYED",
        entity_type="ota_job",
        entity_id=str(job.id),
        detail={"device_code": device.device_code, "version": release.version},
    )
    emit(machine.machine_code, "ota.progress", {"job_id": str(job.id), "status": job.status, "progress_percent": 0})
    return job


async def apply_ota_progress(session: AsyncSession, payload: dict) -> None:
    try:
        job_id = uuid.UUID(str(payload["job_id"]))
    except (ValueError, KeyError):
        return
    job = await session.get(OTAJob, job_id)
    if job is None:
        return
    target = str(payload["status"])
    if not can_ota_transition(job.status, target):
        return
    job.status = target
    job.progress_percent = int(payload.get("progress_percent") or job.progress_percent)
    if target in {"SUCCESS", "FAILED"}:
        job.completed_at = utcnow()
        job.progress_percent = 100 if target == "SUCCESS" else job.progress_percent
        if payload.get("error_message"):
            job.error_message = str(payload["error_message"])[:500]
    device = await session.get(Device, job.device_id)
    machine = await session.get(Machine, device.machine_id) if device else None
    if target == "SUCCESS" and device is not None:
        release = await session.get(FirmwareRelease, job.release_id)
        if release is not None:
            device.firmware_version = release.version
            if machine is not None and device.device_type == "CONTROL_NODE":
                machine.firmware_version = release.version
    if machine is not None:
        emit(
            machine.machine_code,
            "ota.progress",
            {"job_id": str(job.id), "status": job.status, "progress_percent": job.progress_percent},
        )
        if target in {"SUCCESS", "FAILED"}:
            await enqueue_sync(
                session,
                aggregate_type="ota",
                aggregate_id=str(job.id),
                machine_code=machine.machine_code,
                kind="attributes",
                data={"firmware_version": device.firmware_version if device else None, "ota_status": target},
            )


async def open_artifact(session: AsyncSession, release_id: uuid.UUID, device_token: str) -> tuple[FirmwareRelease, Path]:
    release = await session.get(FirmwareRelease, release_id)
    if release is None or release.is_revoked:
        raise AppError("FIRMWARE_NOT_FOUND", "Firmware release is not available", 404)
    token_hash = hash_secret(device_token)
    device = await session.scalar(
        select(Device).where(Device.auth_token_hash == token_hash, Device.device_type == release.device_type)
    )
    if device is None:
        raise AppError("DEVICE_AUTH_FAILED", "Device authentication failed", 401)
    job = await session.scalar(
        select(OTAJob).where(OTAJob.release_id == release.id, OTAJob.device_id == device.id, OTAJob.status != "FAILED")
    )
    if job is None:
        raise AppError("OTA_NOT_AUTHORIZED", "This device has no active deployment for the artifact", 403)
    path = Path(release.storage_path).resolve()
    root = _storage_dir()
    if root not in path.parents and path.parent != root:
        raise AppError("FIRMWARE_INVALID", "Stored firmware path is not allowed", 500)
    if not path.is_file():
        raise AppError("FIRMWARE_NOT_FOUND", "Firmware file is missing", 404)
    digest = sha256_bytes(path.read_bytes())
    if digest != release.checksum:
        raise AppError("CHECKSUM_MISMATCH", "Firmware checksum does not match the registered release", 409)
    return release, path


async def machine_for_device(session: AsyncSession, device: Device) -> Machine | None:
    return await get_machine(session, str(device.machine_id))
