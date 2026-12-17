from contextlib import asynccontextmanager
from pathlib import Path
import uuid

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes_auth import compat_auth_router, router as auth_router
from backend.api.routes_delta import router as delta_router
from backend.api.routes_governance import router as governance_router
from backend.api.routes_position_guard import router as position_guard_router
from backend.api.routes_strategies import router as strategies_router
from backend.api.routes_telemetry import router as telemetry_router
from backend.api.routes_trade_dna import router as trade_dna_router
from backend.api.routes_tuner import router as tuner_router
from backend.config.logging import configure_logging
from backend.config.settings import get_settings
from backend.database.models import Base
from backend.database.session import engine
from backend.monitoring.events import event_bus

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    Base.metadata.create_all(bind=engine)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VIGIL — Trade Intelligence & Adaptive Position Protection",
        version="2.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
            if full_path.startswith("api/") or full_path.startswith("ws/"):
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
