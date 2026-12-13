import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.router import router as api_router
from app.api.websocket import router as ws_router
from app.core.config import get_settings
from app.core.database import get_sessionmaker
from app.core.exceptions import AppError
from app.core.logging import correlation_id, get_logger, setup_logging
from app.core.metrics import metrics
from app.integrations.coreiot.connector import build_connector, get_connector, set_connector
from app.integrations.mqtt.client import MqttGateway
from app.integrations.ollama.client import OllamaClient, set_ollama_client
from app.integrations.serial.transport import SerialTransport
from app.integrations.transport import hub
from app.services.ai_client import ai_health
from app.workers.runner import start_workers, stop_workers

STATIC_DIR = Path(__file__).resolve().parent / "static"
log = get_logger("api")


class CorrelationMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.decode().lower(): value.decode() for key, value in scope.get("headers", [])}
        cid = headers.get("x-request-id") or str(uuid.uuid4())
        token = correlation_id.set(cid)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                raw = list(message.get("headers", []))
                if scope.get("path", "").startswith("/api/v1/sandbox-payment/"):
                    raw = [(k,v) for k,v in raw if k.lower() != b"cache-control"]
                    raw.append((b"cache-control", b"no-store"))
                policy = b"default-src 'self'"
                if scope.get("path") == "/docs":
                    # Swagger creates inline styles; scripts and API calls stay local.
                    policy = (
                        b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                        b"img-src 'self' data:; connect-src 'self'; object-src 'none'; "
                        b"base-uri 'self'; frame-ancestors 'self'"
                    )
                raw.extend(
                    [
                        (b"x-request-id", cid.encode()),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"SAMEORIGIN"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"content-security-policy", policy),
                    ]
                )
                message["headers"] = raw
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            correlation_id.reset(token)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    set_ollama_client(OllamaClient(settings))
    connector = build_connector()
    set_connector(connector)
    app.state.tasks = []
    app.state.mqtt = None
    if settings.device_transport == "serial":
        hub.impl = SerialTransport()
    elif settings.mqtt_enabled and settings.device_transport in {"mqtt", "both"}:
        gateway = MqttGateway()
        await gateway.start()
        hub.impl = gateway
        app.state.mqtt = gateway
    if settings.coreiot_enabled:
        await connector.start()
    if settings.workers_enabled:
        app.state.tasks = start_workers()
    log.info("gateway started", extra={"fields": {"event_type": "gateway_started", "environment": settings.environment}})
    yield
    await stop_workers(app.state.tasks)
    if app.state.mqtt is not None:
        await app.state.mqtt.stop()
    await connector.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VendoAI Gateway",
        docs_url=None,
        version="1.0.0",
        summary="Local gateway for the VendoAI vending machines.",
        description=(
            "Machine operations do not require Ollama or CoreIOT. "
            "Set OLLAMA_ENABLED and COREIOT_ENABLED when those services are ready. "
            "See README.md for CoreIOT and local AI setup."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Device-Token"],
    )
    app.add_middleware(CorrelationMiddleware)
    app.include_router(api_router, prefix="/api/v1")
    app.include_router(ws_router)

    @app.get("/docs", include_in_schema=False)
    async def swagger_docs() -> FileResponse:
        return FileResponse(STATIC_DIR / "swagger.html")

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/monitor", include_in_schema=False)
    async def monitor() -> FileResponse:
        return FileResponse(STATIC_DIR / "monitor.html")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/health/live", tags=["health"])
    async def live() -> dict:
        return {"status": "live"}

    @app.get("/health/ready", tags=["health"])
    async def ready() -> JSONResponse:
        database = "down"
        try:
            async with get_sessionmaker()() as session:
                await session.execute(text("SELECT 1"))
            database = "up"
        except Exception:
            database = "down"
        mqtt_state = "disabled"
        if settings.mqtt_enabled:
            mqtt_gateway = getattr(app.state, "mqtt", None)
            mqtt_state = "up" if mqtt_gateway is not None and mqtt_gateway.connected else "down"
        ollama = await get_connector_safe_ollama()
        body = {
            "status": "ok" if database == "up" else "down",
            "components": {
                "database": database,
                "mqtt": mqtt_state,
                "coreiot": get_connector().status(),
                "ollama": ollama,
                "ai_service": await ai_health(),
            },
            "metrics": metrics.snapshot(),
        }
        if mqtt_state == "down" or body["components"]["ai_service"] == "down":
            if database == "up":
                body["status"] = "degraded"
        return JSONResponse(status_code=200 if database == "up" else 503, content=body)

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "correlation_id": correlation_id.get()}},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = []
        for item in exc.errors():
            details.append({key: value for key, value in item.items() if key not in {"input", "ctx"}})
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed",
                    "details": details,
                    "correlation_id": correlation_id.get(),
                }
            },
        )

    return app


async def get_connector_safe_ollama() -> str:
    from app.integrations.ollama.client import get_ollama_client

    report = await get_ollama_client().health()
    return report.status


app = create_app()
