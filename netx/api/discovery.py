"""Discovery job endpoints."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import DiscoveryJob
from netx.services import discovery

router = APIRouter(prefix="/api/discovery", tags=["discovery"])


@router.post("/run", response_model=schemas.DiscoveryJobOut)
def run_discovery(payload: schemas.DiscoveryRequest, db: Session = Depends(get_db)):
    return discovery.run_discovery(db, payload.target, payload.method, payload.site)


@router.get("/jobs", response_model=list[schemas.DiscoveryJobOut])
def list_jobs(db: Session = Depends(get_db)):
    return db.scalars(
        select(DiscoveryJob).order_by(DiscoveryJob.started_at.desc()).limit(50)
    ).all()
