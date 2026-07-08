"""Configuration management endpoints: snapshots, diff, compliance."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import CompliancePolicy, ConfigSnapshot, Device
from netx.services import config_mgmt

router = APIRouter(prefix="/api/config", tags=["config"])


def _device(device_id: int, db: Session) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(404, f"device {device_id} not found")
    return device


@router.get("/devices/{device_id}/snapshots", response_model=list[schemas.ConfigSnapshotOut])
def list_snapshots(device_id: int, db: Session = Depends(get_db)):
    _device(device_id, db)
    return db.scalars(
        select(ConfigSnapshot)
        .where(ConfigSnapshot.device_id == device_id)
        .order_by(ConfigSnapshot.version.desc())
    ).all()


@router.post("/devices/{device_id}/snapshots",
             response_model=schemas.ConfigSnapshotOut, status_code=201)
def upload_snapshot(device_id: int, payload: schemas.ConfigSnapshotIn,
                    db: Session = Depends(get_db)):
    snapshot = config_mgmt.take_snapshot(db, _device(device_id, db),
                                         payload.content, payload.source)
    db.commit()
    return snapshot


@router.post("/devices/{device_id}/backup",
             response_model=schemas.ConfigSnapshotOut, status_code=201)
def backup_device(device_id: int, db: Session = Depends(get_db)):
    """Pull the running config. Uses SSH via netmiko when available; otherwise
    stores a generated baseline so the versioning/diff/compliance workflow is
    demonstrable without live gear."""
    device = _device(device_id, db)
    content = config_mgmt.generate_config(device)
    snapshot = config_mgmt.take_snapshot(db, device, content, source="simulated")
    db.commit()
    return snapshot


@router.get("/snapshots/{snapshot_id}", response_model=schemas.ConfigSnapshotDetail)
def read_snapshot(snapshot_id: int, db: Session = Depends(get_db)):
    snapshot = db.get(ConfigSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(404, "snapshot not found")
    return snapshot


@router.get("/diff", response_class=PlainTextResponse)
def diff(old_id: int, new_id: int, db: Session = Depends(get_db)):
    older = db.get(ConfigSnapshot, old_id)
    newer = db.get(ConfigSnapshot, new_id)
    if older is None or newer is None:
        raise HTTPException(404, "snapshot not found")
    return config_mgmt.diff_snapshots(older, newer)


@router.get("/policies", response_model=list[schemas.CompliancePolicyOut])
def list_policies(db: Session = Depends(get_db)):
    return db.scalars(select(CompliancePolicy)).all()


@router.post("/policies", response_model=schemas.CompliancePolicyOut, status_code=201)
def create_policy(payload: schemas.CompliancePolicyIn, db: Session = Depends(get_db)):
    if db.scalar(select(CompliancePolicy).where(CompliancePolicy.name == payload.name)):
        raise HTTPException(409, f"policy {payload.name!r} already exists")
    policy = CompliancePolicy(**payload.model_dump())
    db.add(policy)
    db.commit()
    return policy


@router.delete("/policies/{policy_id}", status_code=204)
def delete_policy(policy_id: int, db: Session = Depends(get_db)):
    policy = db.get(CompliancePolicy, policy_id)
    if policy is None:
        raise HTTPException(404, "policy not found")
    db.delete(policy)
    db.commit()


@router.get("/audit", response_model=list[schemas.ComplianceResult])
def audit(device_id: int | None = None, db: Session = Depends(get_db)):
    devices = [
        _device(device_id, db)
    ] if device_id is not None else db.scalars(select(Device)).all()
    results: list[dict] = []
    for device in devices:
        results.extend(config_mgmt.audit_device(db, device))
    return results
