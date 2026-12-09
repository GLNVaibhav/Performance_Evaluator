from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from app.api.operator import require_operator
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes_analyses import router as analyses_router
from app.api.routes_campaigns import router as campaigns_router
from app.api.routes_comparisons import router as comparisons_router

from app.api.routes_health import router as health_router
from app.api.routes_intents import router as intents_router
from app.api.routes_runs import router as runs_router
from app.api.routes_targets import router as targets_router
from app.api.routes_external_targets import router as external_targets_router
from app.core.config import CORS_ALLOWED_ORIGINS
from app.storage.db import engine, init_db, SessionLocal
from app.storage.worker_lock import exclusive_worker
from app.storage.models import RunApprovalRecord, TestRunRecord
from app.core.config import K6_EXECUTION_TIMEOUT_S
from app.services import execution_admission
from sqlalchemy import select, update
from datetime import datetime, timezone
from time import monotonic
from app.services.campaign_service import interrupt_on_startup


@asynccontextmanager
async def lifespan(app: FastAPI):
    path = engine.url.database
    if engine.url.get_backend_name() != "sqlite" or not path or path == ":memory:":
        raise RuntimeError("The API worker requires a file-backed SQLite database")
    with exclusive_worker(path):
        init_db()
        interrupt_on_startup()
        with SessionLocal.begin() as db:
            interrupted = db.execute(update(TestRunRecord).where(
                TestRunRecord.id.in_(select(RunApprovalRecord.run_id)),
                TestRunRecord.state.in_(("QUEUED", "RUNNING")),
            ).values(state="EXECUTION_ERROR", error_message="Interrupted by backend restart",
                     finished_at=datetime.now(timezone.utc))).rowcount
        if interrupted:
            execution_admission.fenced_until = max(
                execution_admission.fenced_until, monotonic() + K6_EXECUTION_TIMEOUT_S,
            )
        yield


app = FastAPI(title="Autonomous Performance Evaluator - Backend", lifespan=lifespan)

# Required for the browser-based frontend (a different origin -- Vite's
# dev server) to call this API at all; see app/core/config.py::
# CORS_ALLOWED_ORIGINS's docstring for the confirmed root cause this
# fixes. Explicit origins, no credentialed requests (this API never
# relies on browser-managed cookies -- auth, where used, is a plain JSON
# body field, e.g. TargetConfig.auth), and only the methods/headers this
# API's routes and the frontend's fetch wrapper actually use.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.exception_handler(RequestValidationError)
async def redact_request_validation(_request: Request, exc: RequestValidationError):
    # Pydantic's input and context can contain target authentication material.
    return JSONResponse(
        status_code=422,
        content={"detail": [{"loc": error["loc"], "type": error["type"]} for error in exc.errors()]},
    )


operator_required = [Depends(require_operator)]

app.include_router(health_router, prefix="/api/v1")
app.include_router(runs_router, prefix="/api/v1", dependencies=operator_required)
app.include_router(intents_router, prefix="/api/v1", dependencies=operator_required)
app.include_router(targets_router, prefix="/api/v1", dependencies=operator_required)
app.include_router(external_targets_router, prefix="/api/v1", dependencies=operator_required)
app.include_router(comparisons_router, prefix="/api/v1", dependencies=operator_required)

app.include_router(analyses_router, prefix="/api/v1", dependencies=operator_required)
app.include_router(campaigns_router, prefix="/api/v1", dependencies=operator_required)
