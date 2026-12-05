import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.rate_limit import firmware_limiter
from app.models import OTAJob, User
from app.schemas.dto import DeployIn, FirmwareOut, OtaJobOut
from app.services import firmware_service
from fastapi import Request

router = APIRouter(prefix="/firmware", tags=["firmware"])


@router.post("/releases", response_model=FirmwareOut, status_code=201)
async def upload(
    request: Request,
    version: str = Form(...),
    device_type: str = Form(...),
    notes: str = Form(""),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> FirmwareOut:
    host = request.client.host if request.client else "unknown"
    firmware_limiter.check(host, 10, 60)
    content = await file.read()
    release = await firmware_service.register_release(
        session,
        device_type=device_type,
        version=version,
        filename=file.filename or "firmware.bin",
        content=content,
        notes=notes or None,
        actor=user.username,
        actor_user_id=user.id,
    )
    return FirmwareOut.model_validate(release)


@router.get("/releases", response_model=list[FirmwareOut])
async def releases(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[FirmwareOut]:
    rows = await firmware_service.list_releases(session)
    return [FirmwareOut.model_validate(row) for row in rows]


@router.post("/deploy", response_model=OtaJobOut, status_code=201)
async def deploy(
    body: DeployIn,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
) -> OtaJobOut:
    job = await firmware_service.deploy(
        session,
        release_id=body.release_id,
        device_id=body.device_id,
        actor=user.username,
        actor_user_id=user.id,
    )
    return OtaJobOut.model_validate(job)


@router.get("/jobs/{job_id}", response_model=OtaJobOut)
async def job(
    job_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> OtaJobOut:
    row = await session.get(OTAJob, job_id)
    if row is None:
        raise AppError("OTA_NOT_FOUND", "OTA job not found", 404)
    return OtaJobOut.model_validate(row)


@router.get("/artifacts/{release_id}/download")
async def download(
    release_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    device_token: str = Header(alias="X-Device-Token"),
) -> FileResponse:
    release, path = await firmware_service.open_artifact(session, release_id, device_token)
    return FileResponse(
        Path(path),
        media_type="application/octet-stream",
        filename=f"{release.device_type}-{release.version}.bin",
        headers={"X-Checksum-SHA256": release.checksum},
    )
