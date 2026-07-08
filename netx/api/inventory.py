"""Device inventory endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import Device

router = APIRouter(prefix="/api/devices", tags=["inventory"])


def get_device(device_id: int, db: Session) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(404, f"device {device_id} not found")
    return device


@router.get("", response_model=list[schemas.DeviceOut])
def list_devices(site: str | None = None, role: str | None = None,
                 status: str | None = None, db: Session = Depends(get_db)):
    query = select(Device)
    if site:
        query = query.where(Device.site == site)
    if role:
        query = query.where(Device.role == role)
    if status:
        query = query.where(Device.status == status)
    return db.scalars(query.order_by(Device.hostname)).all()


@router.post("", response_model=schemas.DeviceOut, status_code=201)
def create_device(payload: schemas.DeviceIn, db: Session = Depends(get_db)):
    if db.scalar(select(Device).where(Device.mgmt_ip == payload.mgmt_ip)):
        raise HTTPException(409, f"device with mgmt_ip {payload.mgmt_ip} already exists")
    device = Device(**payload.model_dump())
    db.add(device)
    db.commit()
    return device


@router.get("/{device_id}", response_model=schemas.DeviceOut)
def read_device(device_id: int, db: Session = Depends(get_db)):
    return get_device(device_id, db)


@router.patch("/{device_id}", response_model=schemas.DeviceOut)
def update_device(device_id: int, payload: schemas.DeviceUpdate, db: Session = Depends(get_db)):
    device = get_device(device_id, db)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(device, key, value)
    db.commit()
    return device


@router.delete("/{device_id}", status_code=204)
def delete_device(device_id: int, db: Session = Depends(get_db)):
    db.delete(get_device(device_id, db))
    db.commit()
