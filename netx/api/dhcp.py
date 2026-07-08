"""DHCP endpoints: scopes, reservations, leases, ISC/Kea export."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import DhcpLease, DhcpReservation, DhcpScope
from netx.services import dhcp

router = APIRouter(prefix="/api/dhcp", tags=["dhcp"])


def get_scope(scope_id: int, db: Session) -> DhcpScope:
    scope = db.get(DhcpScope, scope_id)
    if scope is None:
        raise HTTPException(404, f"scope {scope_id} not found")
    return scope


@router.get("/scopes", response_model=list[schemas.DhcpScopeOut])
def list_scopes(db: Session = Depends(get_db)):
    return db.scalars(select(DhcpScope).order_by(DhcpScope.name)).all()


@router.post("/scopes", response_model=schemas.DhcpScopeOut, status_code=201)
def create_scope(payload: schemas.DhcpScopeIn, db: Session = Depends(get_db)):
    error = dhcp.validate_scope(payload)
    if error:
        raise HTTPException(422, error)
    if db.scalar(select(DhcpScope).where(DhcpScope.name == payload.name)):
        raise HTTPException(409, f"scope {payload.name!r} already exists")
    scope = DhcpScope(**payload.model_dump())
    db.add(scope)
    db.commit()
    return scope


@router.delete("/scopes/{scope_id}", status_code=204)
def delete_scope(scope_id: int, db: Session = Depends(get_db)):
    db.delete(get_scope(scope_id, db))
    db.commit()


@router.get("/scopes/{scope_id}/reservations", response_model=list[schemas.DhcpReservationOut])
def list_reservations(scope_id: int, db: Session = Depends(get_db)):
    return get_scope(scope_id, db).reservations


@router.post("/scopes/{scope_id}/reservations",
             response_model=schemas.DhcpReservationOut, status_code=201)
def create_reservation(scope_id: int, payload: schemas.DhcpReservationIn,
                       db: Session = Depends(get_db)):
    scope = get_scope(scope_id, db)
    mac = payload.mac.lower()
    if db.scalar(select(DhcpReservation).where(
        DhcpReservation.scope_id == scope.id, DhcpReservation.mac == mac
    )):
        raise HTTPException(409, f"reservation for {mac} already exists in this scope")
    resv = DhcpReservation(scope_id=scope.id, mac=mac, ip=payload.ip,
                           hostname=payload.hostname)
    db.add(resv)
    db.commit()
    return resv


@router.get("/scopes/{scope_id}/leases", response_model=list[schemas.DhcpLeaseOut])
def list_leases(scope_id: int, db: Session = Depends(get_db)):
    scope = get_scope(scope_id, db)
    dhcp.expire_leases(db, scope)
    db.commit()
    return scope.leases


@router.post("/scopes/{scope_id}/leases", response_model=schemas.DhcpLeaseOut, status_code=201)
def request_lease(scope_id: int, payload: schemas.DhcpLeaseIn, db: Session = Depends(get_db)):
    scope = get_scope(scope_id, db)
    try:
        lease = dhcp.allocate_lease(
            db, scope, payload.mac, payload.hostname, payload.requested_ip
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return lease


@router.post("/leases/{lease_id}/release", response_model=schemas.DhcpLeaseOut)
def release_lease(lease_id: int, db: Session = Depends(get_db)):
    lease = db.get(DhcpLease, lease_id)
    if lease is None:
        raise HTTPException(404, "lease not found")
    dhcp.release_lease(db, lease)
    db.commit()
    return lease


@router.get("/export", response_class=PlainTextResponse)
def export_config(format: str = "isc", db: Session = Depends(get_db)):
    scopes = db.scalars(select(DhcpScope)).all()
    if format == "isc":
        return dhcp.export_isc(scopes)
    if format == "kea":
        return dhcp.export_kea(scopes)
    raise HTTPException(422, "format must be 'isc' or 'kea'")
