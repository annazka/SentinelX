import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.actions import router as actions_router
from app.api.agent_websocket import router as agent_websocket_router
from app.api.agents import router as agents_router
from app.api.analysis import router as analysis_router
from app.api.applications import router as applications_router
from app.api.dispatch import router as dispatch_router
from app.api.dashboard_websocket import router as dashboard_websocket_router
from app.api.incidents import router as incidents_router
from app.api.reports import router as reports_router
from app.api.sandbox import router as sandbox_router
from app.api.telemetry import router as telemetry_router
from app.autopilot import autopilot_lifespan

app = FastAPI(
    title="SentinelX API",
    version="0.1.0",
    lifespan=autopilot_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv(
        "SENTINELX_ALLOWED_ORIGINS", "http://127.0.0.1:5178,http://localhost:5178,http://127.0.0.1:3000,http://localhost:3000"
    ).split(",") if origin.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(applications_router)
app.include_router(agents_router)
app.include_router(telemetry_router)
app.include_router(incidents_router)
app.include_router(analysis_router)
app.include_router(actions_router)
app.include_router(dispatch_router)
app.include_router(reports_router)
app.include_router(sandbox_router)
app.include_router(agent_websocket_router)
app.include_router(dashboard_websocket_router)


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "SentinelX API",
    }
