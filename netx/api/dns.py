"""DNS endpoints: zones, records, BIND export, auto-PTR."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import DnsRecord, DnsZone
from netx.services import dns

router = APIRouter(prefix="/api/dns", tags=["dns"])


def get_zone(zone_id: int, db: Session) -> DnsZone:
    zone = db.get(DnsZone, zone_id)
    if zone is None:
        raise HTTPException(404, f"zone {zone_id} not found")
    return zone


@router.get("/zones", response_model=list[schemas.DnsZoneOut])
def list_zones(db: Session = Depends(get_db)):
    return db.scalars(select(DnsZone).order_by(DnsZone.name)).all()


@router.post("/zones", response_model=schemas.DnsZoneOut, status_code=201)
def create_zone(payload: schemas.DnsZoneIn, db: Session = Depends(get_db)):
    name = dns.fqdn(payload.name)
    if db.scalar(select(DnsZone).where(DnsZone.name == name)):
        raise HTTPException(409, f"zone {name} already exists")
    zone = DnsZone(**{**payload.model_dump(), "name": name})
    dns.bump_serial(zone)
    db.add(zone)
    db.commit()
    return zone


@router.delete("/zones/{zone_id}", status_code=204)
def delete_zone(zone_id: int, db: Session = Depends(get_db)):
    db.delete(get_zone(zone_id, db))
    db.commit()


@router.get("/zones/{zone_id}/records", response_model=list[schemas.DnsRecordOut])
def list_records(zone_id: int, db: Session = Depends(get_db)):
    return get_zone(zone_id, db).records


@router.post("/zones/{zone_id}/records", response_model=schemas.DnsRecordOut, status_code=201)
def create_record(zone_id: int, payload: schemas.DnsRecordIn, db: Session = Depends(get_db)):
    zone = get_zone(zone_id, db)
    rtype = payload.rtype.upper()
    error = dns.validate_record(zone, payload.name, rtype, payload.value)
    if error:
        raise HTTPException(422, error)
    record = DnsRecord(
        zone_id=zone.id, name=payload.name, rtype=rtype,
        value=payload.value, ttl=payload.ttl, priority=payload.priority,
    )
    db.add(record)
    dns.bump_serial(zone)
    if rtype == "A" and payload.create_ptr:
        owner = zone.name if payload.name == "@" else f"{payload.name}.{zone.name}"
        dns.ensure_ptr(db, payload.value, owner)
    db.commit()
    return record


@router.delete("/records/{record_id}", status_code=204)
def delete_record(record_id: int, db: Session = Depends(get_db)):
    record = db.get(DnsRecord, record_id)
    if record is None:
        raise HTTPException(404, "record not found")
    dns.bump_serial(record.zone)
    db.delete(record)
    db.commit()


@router.get("/zones/{zone_id}/export", response_class=PlainTextResponse)
def export_zone(zone_id: int, db: Session = Depends(get_db)):
    return dns.export_bind(get_zone(zone_id, db))
