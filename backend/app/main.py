"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_components import router as components_router
from app.api.routes_dashboard import router as dashboard_router
from app.api.routes_executions import router as executions_router
from app.api.routes_tests import router as tests_router
from app.db.database import SessionLocal, init_db
from app.db.seed import seed_database
from app.services.prioritization_service import ensure_snapshots


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database schema, optionally seed sample data, and compute initial snapshots."""
    init_db()
    if os.getenv("AUTO_SEED_ON_STARTUP", "true").lower() == "true":
        with SessionLocal() as db:
            seed_database(db, force=False)
            ensure_snapshots(db)
    yield


app = FastAPI(
    title="Intelligent Test Case Prioritization & Risk Analysis Engine",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tests_router)
app.include_router(components_router)
app.include_router(executions_router)
app.include_router(dashboard_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Basic service health probe."""
    return {"status": "ok"}
