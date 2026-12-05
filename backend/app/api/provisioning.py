"""Offline Wi-Fi provisioning authorized by a backend admin."""
import hashlib,hmac,json,re
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from app.api.deps import require_admin
from app.models import User
from app.core.config import get_settings
from app.core.exceptions import AppError
router=APIRouter(prefix="/provisioning",tags=["admin device provisioning"])
class ConfigIn(BaseModel):
    nonce:str=Field(pattern="^[0-9a-f]{16}$")
    ssid:str=Field(min_length=1,max_length=32)
    password:str=Field(default="",max_length=63)
    backend_url:str=Field(max_length=191)
    @field_validator("ssid")
    @classmethod
    def ssid_bytes(cls,value):
        if len(value.encode())>32:raise ValueError("SSID exceeds 32 bytes")
        return value
    @field_validator("password")
    @classmethod
    def password_bytes(cls,value):
        if value and not 8<=len(value.encode())<=63:raise ValueError("Invalid Wi-Fi password length")
        return value
    @field_validator("backend_url")
    @classmethod
    def origin(cls,value):
        u=urlsplit(value)
        if u.scheme not in {"http","https"} or not u.hostname or u.username or u.password or u.path not in {"","/"} or u.query or u.fragment or any(ord(c)<=32 or ord(c)>=127 for c in value):raise ValueError("Use a backend HTTP(S) origin")
        return value.rstrip("/")
@router.post("/authorize")
async def authorize(body:ConfigIn,user:User=Depends(require_admin)):
    key=get_settings().provisioning_secret
    if len(key)<32:raise AppError("PROVISIONING_NOT_CONFIGURED","Provisioning key is not configured",503)
    payload=json.dumps({**body.model_dump(),"role":"ADMIN","actor":str(user.id)},ensure_ascii=False,separators=(",",":"))
    signature=hmac.new(key.encode(),payload.encode(),hashlib.sha256).hexdigest()
    return {"payload":payload,"signature":signature}
