from contextlib import asynccontextmanager
from pathlib import Path
import uuid

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend.api.routes_auth import compat_auth_router, router as auth_router
from backend.api.routes_delta import router as delta_router
from backend.api.routes_governance import router as governance_router, system_health
from backend.api.routes_position_guard import router as position_guard_router
from backend.api.routes_strategies import router as strategies_router
from backend.api.routes_telemetry import router as telemetry_router
from backend.api.routes_trade_dna import router as trade_dna_router
from backend.api.routes_tuner import router as tuner_router
from backend.config.logging import configure_logging, get_logger
from backend.config.settings import get_settings
from backend.database.models import Base, Strategy
from backend.database.session import SessionLocal, engine, get_db
from backend.monitoring.events import event_bus

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("startup")
    Base.metadata.create_all(bind=engine)
    if settings.auto_seed_demo and not settings.database_url.endswith(":memory:"):
        db = SessionLocal()
        try:
            has_strats = db.query(Strategy.id).first() is not None
        finally:
            db.close()
        if not has_strats:
            try:
                from scripts.seed_demo import seed_demo_data

                seed_demo_data()
                log.info("Auto-seeded demo strategies and baselines on empty database.")
            except Exception as exc:
                log.warning(f"Auto-seed skipped or failed: {exc}")
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VIGIL — Trade Intelligence & Adaptive Position Protection",
        version="2.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        swagger_ui_parameters={"persistAuthorization": True},
        lifespan=lifespan,
    )

    cors_kwargs = dict(
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    if settings.effective_cors_origin_regex:
        cors_kwargs["allow_origin_regex"] = settings.effective_cors_origin_regex
    app.add_middleware(CORSMiddleware, **cors_kwargs)

    @app.middleware("http")
    async def security_and_correlation_headers(request: Request, call_next):
        corr_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = corr_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        return response

    app.include_router(auth_router)
    app.include_router(compat_auth_router)
    app.include_router(trade_dna_router)
    app.include_router(position_guard_router)
    app.include_router(strategies_router)
    app.include_router(telemetry_router)
    app.include_router(governance_router)
    app.include_router(delta_router)
    app.include_router(tuner_router)

    @app.get("/", tags=["Governance, Replay & System"])
    def root_index(request: Request):
        accept = (request.headers.get("accept") or "").lower()
        index_file = FRONTEND_DIST_DIR / "index.html"
        if "text/html" in accept and index_file.exists() and (FRONTEND_DIST_DIR / "assets").exists():
            return FileResponse(str(index_file))
        return {
            "service": "VIGIL",
            "title": "VIGIL — Trade Intelligence & Adaptive Position Protection",
            "version": "2.0.0",
            "status": "OK",
            "environment": settings.env,
            "docs_url": "/docs",
            "redoc_url": "/redoc",
            "openapi_url": "/openapi.json",
            "health_url": "/health",
        }

    @app.get("/health", tags=["Governance, Replay & System"])
    def root_health(db: Session = Depends(get_db)):
        return system_health(db)

    @app.websocket("/ws/events")
    async def websocket_events(websocket: WebSocket):
        await event_bus.connect(websocket)
        try:
            await websocket.send_json({"event_type": "CONNECTED", "recent_events": event_bus.recent_events[-10:]})
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            event_bus.disconnect(websocket)

    # Single-origin static SPA serving when frontend/dist exists
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if FRONTEND_DIST_DIR.exists() and assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if (
                full_path.startswith("api/")
                or full_path.startswith("ws/")
                or full_path in ("docs", "docs/oauth2-redirect", "redoc", "openapi.json", "health")
            ):
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="Endpoint not found")
            candidate = FRONTEND_DIST_DIR / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(str(candidate))
            index_file = FRONTEND_DIST_DIR / "index.html"
            if index_file.exists():
                return FileResponse(str(index_file))
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Frontend bundle not found")

    return app


app = create_app()
