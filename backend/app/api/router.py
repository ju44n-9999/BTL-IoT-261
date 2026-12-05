from fastapi import APIRouter

from app.api import ai, alerts, assistant, auth, dispensing, firmware, inventory, machines, payments, products, telemetry

router = APIRouter()
router.include_router(auth.router)
router.include_router(machines.router)
router.include_router(products.router)
router.include_router(inventory.router)
router.include_router(dispensing.router)
router.include_router(telemetry.router)
router.include_router(alerts.router)
router.include_router(ai.router)
router.include_router(assistant.router)
router.include_router(firmware.router)
router.include_router(payments.router)

from app.api import shop
router.include_router(shop.router)

from app.api import provisioning
router.include_router(provisioning.router)

from app.api import recommendations
router.include_router(recommendations.router)

from app.api import sandbox_mobile
router.include_router(sandbox_mobile.router)
