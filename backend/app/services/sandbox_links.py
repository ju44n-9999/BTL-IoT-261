"""Signed, order-scoped sandbox links. Never valid as login tokens."""
import uuid
from urllib.parse import urlsplit
import jwt
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.utils.time import ensure_utc

def payment_link(order_id, expires_at):
    settings=get_settings()
    base=settings.sandbox_public_base_url.rstrip('/')
    parsed=urlsplit(base)
    if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'','/'}:
        raise AppError('PAYMENT_URL_INVALID','Configure a valid public payment website origin',503)
    token=jwt.encode({'purpose':'sandbox-payment','order':str(order_id),'exp':int(ensure_utc(expires_at).timestamp())},settings.jwt_secret,algorithm='HS256')
    return base+'/sandbox/pay#'+token

def order_from_token(token, *, require_active=False):
    try:
        claims=jwt.decode(token,get_settings().jwt_secret,algorithms=['HS256'],options={'require':['purpose','order','exp'],'verify_exp':require_active})
        if claims['purpose']!='sandbox-payment' or type(claims['exp']) is not int:raise ValueError()
        return uuid.UUID(claims['order'])
    except jwt.ExpiredSignatureError:
        raise AppError('PAYMENT_LINK_INACTIVE','Payment link expired',409)
    except (jwt.InvalidTokenError,ValueError,TypeError,KeyError):
        raise AppError('PAYMENT_LINK_INVALID','Invalid payment link',404)
