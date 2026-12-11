"""
=====================================================================
SECTION: FASTAPI - APPLICATION ENTRY POINT
=====================================================================
Run locally (from the backend/ folder):
    uvicorn app.main:app --reload --port 8000
Then open http://localhost:8000/docs  -> interactive Swagger UI to test
every endpoint without writing any frontend code.

create_app(service=None) is an app FACTORY (triage reference pattern):
  * production: `app = create_app()` builds the real StyleForgeService
  * tests:      create_app(service=StyleForgeService(settings, llm=FakeLLM()))

What happens at startup (lifespan):
  1. logging is configured
  2. database tables are created if missing
  3. the agent graph + checkpointer are built ONCE (not per request)
"""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.agents.service import StyleForgeService
from app.api import agent, approvals, products, reports
from app.config import get_settings
from app.database import init_db
from app.logging_config import setup_logging
from app.schemas import HealthResponse

log = logging.getLogger("app")


def create_app(service: StyleForgeService | None = None) -> FastAPI:
    settings = get_settings()
    setup_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        app.state.styleforge_service = service or StyleForgeService(settings)
        log.info("%s %s started (env=%s, llm=%s, checkpointer=%s)", settings.app_name, __version__,
                 settings.environment, settings.llm_provider, app.state.styleforge_service.checkpointer_kind)
        yield
        if service is None:                  # we built it, so we close it
            app.state.styleforge_service.close()
        log.info("%s stopped", settings.app_name)

    app = FastAPI(
        title="StyleForge AI API",
        description="Agentic AI-powered apparel product development: products, BOM, routing, "
                    "validation, approvals, Google Sheets and Drive.",
        version=__version__,
        lifespan=lifespan,
    )

    # Streamlit runs on another port, so allow cross-origin calls in development.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.environment == "development" else ["http://localhost:8501"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_logger(request: Request, call_next):
        """Logs every request with its duration and a request id (also sent back as X-Request-ID)."""
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - last line of defence: never leak a stack trace
            log.exception("unhandled error", extra={"request_id": request_id, "path": request.url.path})
            response = JSONResponse({"detail": "Internal server error. See the backend log.",
                                     "request_id": request_id}, status_code=500)
        latency = round((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = request_id
        log.info("%s %s -> %s (%s ms)", request.method, request.url.path, response.status_code, latency,
                 extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                        "status_code": response.status_code, "latency_ms": latency})
        return response

    # ---- routers (each file in app/api is one section of the API)
    app.include_router(products.router)
    app.include_router(agent.router)
    app.include_router(approvals.router)
    app.include_router(reports.router)

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def health(request: Request):
        """Liveness probe for Docker HEALTHCHECK / compose / load balancers."""
        svc = getattr(request.app.state, "styleforge_service", None)
        return HealthResponse(
            status="ok",
            app=settings.app_name,
            version=__version__,
            llm_provider=settings.llm_provider,
            checkpointer=svc.checkpointer_kind if svc else "starting",
            langsmith_tracing=settings.langsmith_tracing,
        )

    return app


app = create_app()
