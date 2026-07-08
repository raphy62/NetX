"""Aggregated dashboard summary endpoint."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from netx.database import get_db
from netx.models import (
    Alert,
    Device,
    DhcpLease,
    DhcpScope,
    DnsRecord,
    DnsZone,
    IPAddress,
    Network,
    TopoLink,
    TopoNode,
)

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _count(db: Session, model, *where) -> int:
    query = select(func.count()).select_from(model)
    for clause in where:
        query = query.where(clause)
    return db.scalar(query) or 0


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    return {
        "devices": {
            "total": _count(db, Device),
            "up": _count(db, Device, Device.status == "up"),
            "down": _count(db, Device, Device.status == "down"),
        },
        "alerts": {
            "active": _count(db, Alert, Alert.status == "active"),
            "critical": _count(db, Alert, Alert.status == "active",
                               Alert.severity == "critical"),
        },
        "ipam": {
            "networks": _count(db, Network),
            "addresses": _count(db, IPAddress),
            "conflicts": _count(db, IPAddress, IPAddress.status == "conflict"),
        },
        "dns": {
            "zones": _count(db, DnsZone),
            "records": _count(db, DnsRecord),
        },
        "dhcp": {
            "scopes": _count(db, DhcpScope),
            "active_leases": _count(db, DhcpLease, DhcpLease.state == "active"),
        },
        "topology": {
            "nodes": _count(db, TopoNode),
            "links": _count(db, TopoLink),
        },
    }
