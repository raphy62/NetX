"""NetX application entrypoint.

Run with:  uvicorn netx.main:app --reload
API docs:  http://localhost:8000/docs
Dashboard: http://localhost:8000/
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from netx import __version__
from netx.api import (
    config_mgmt,
    dashboard,
    dhcp,
    discovery,
    dns,
    inventory,
    ipam,
    monitoring,
    topology,
)
from netx.database import init_db

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="NetX",
    version=__version__,
    description=(
        "Unified network management & DDI platform: monitoring, discovery, "
        "configuration management, DNS, DHCP, IPAM, SNMP, and topology design."
    ),
)

for module in (inventory, discovery, monitoring, ipam, dns, dhcp,
               config_mgmt, topology, dashboard):
    app.include_router(module.router)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__}
