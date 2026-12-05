from fastapi import APIRouter,Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_roles
from app.core.database import get_db
from app.core.config import get_settings
from app.core.rate_limit import assistant_limiter
from app.models import User
from app.schemas.recommendations import AdviceIn
from app.services.shopping_advisor import recommend,get_ollama_client
router=APIRouter(prefix="/shop/advisor",tags=["local AI shopping advisor"])

@router.get("/health")
async def health(user:User=Depends(require_roles("CUSTOMER"))):
    health=await get_ollama_client().health()
    return {"status":health.status,"model":health.model}

@router.post("")
async def advice(body:AdviceIn,session:AsyncSession=Depends(get_db),user:User=Depends(require_roles("CUSTOMER"))):
    settings=get_settings()
    assistant_limiter.check("shop:"+str(user.id),settings.assistant_rate_limit,settings.assistant_rate_window_seconds)
    return await recommend(session,body,user)
