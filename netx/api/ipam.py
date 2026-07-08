"""IPAM endpoints: networks, addresses, next-free-IP, subnet split."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import IPAddress, Network
from netx.services import ipam

router = APIRouter(prefix="/api/ipam", tags=["ipam"])


def get_network(network_id: int, db: Session) -> Network:
    network = db.get(Network, network_id)
    if network is None:
        raise HTTPException(404, f"network {network_id} not found")
    return network


@router.get("/networks", response_model=list[schemas.NetworkUtilization])
def list_networks(db: Session = Depends(get_db)):
    out = []
    for network in db.scalars(select(Network).order_by(Network.cidr)).all():
        stats = ipam.utilization(db, network)
        out.append(schemas.NetworkUtilization(
            **schemas.NetworkOut.model_validate(network).model_dump(), **stats
        ))
    return out


@router.post("/networks", response_model=schemas.NetworkOut, status_code=201)
def create_network(payload: schemas.NetworkIn, db: Session = Depends(get_db)):
    try:
        ipam.parse_cidr(payload.cidr)
    except ValueError as exc:
        raise HTTPException(422, f"invalid CIDR: {exc}")
    overlap = ipam.find_overlap(db, payload.cidr)
    if overlap and overlap.id != payload.parent_id:
        raise HTTPException(409, f"overlaps existing network {overlap.cidr} (id={overlap.id})")
    network = Network(**payload.model_dump())
    db.add(network)
    db.commit()
    return network


@router.delete("/networks/{network_id}", status_code=204)
def delete_network(network_id: int, db: Session = Depends(get_db)):
    db.delete(get_network(network_id, db))
    db.commit()


@router.get("/networks/{network_id}/ips", response_model=list[schemas.IPAddressOut])
def list_ips(network_id: int, db: Session = Depends(get_db)):
    get_network(network_id, db)
    return db.scalars(
        select(IPAddress).where(IPAddress.network_id == network_id)
    ).all()


@router.post("/networks/{network_id}/ips", response_model=schemas.IPAddressOut, status_code=201)
def create_ip(network_id: int, payload: schemas.IPAddressIn, db: Session = Depends(get_db)):
    network = get_network(network_id, db)
    if not ipam.address_in_network(payload.address, network.cidr):
        raise HTTPException(422, f"{payload.address} is not inside {network.cidr}")
    if db.scalar(select(IPAddress).where(
        IPAddress.network_id == network_id, IPAddress.address == payload.address
    )):
        raise HTTPException(409, f"{payload.address} already recorded in this network")
    ip = IPAddress(network_id=network_id, **payload.model_dump())
    db.add(ip)
    db.commit()
    return ip


@router.post("/networks/{network_id}/next-ip", response_model=schemas.IPAddressOut, status_code=201)
def allocate_next_ip(network_id: int, payload: schemas.NextIPRequest,
                     db: Session = Depends(get_db)):
    network = get_network(network_id, db)
    address = ipam.next_free_ip(db, network)
    if address is None:
        raise HTTPException(409, f"network {network.cidr} has no free addresses")
    ip = IPAddress(
        network_id=network_id, address=address, status=payload.status,
        hostname=payload.hostname, mac=payload.mac,
    )
    db.add(ip)
    db.commit()
    return ip


@router.post("/networks/{network_id}/split", response_model=list[schemas.NetworkOut])
def split_network(network_id: int, payload: schemas.SubnetSplitRequest,
                  db: Session = Depends(get_db)):
    network = get_network(network_id, db)
    if network.addresses:
        raise HTTPException(409, "cannot split a network that has recorded addresses")
    try:
        subnets = ipam.split_network(network.cidr, payload.new_prefix)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    children = []
    for cidr in subnets:
        child = Network(cidr=cidr, description=f"split of {network.cidr}",
                        site=network.site, parent_id=network.id)
        db.add(child)
        children.append(child)
    db.commit()
    return children


@router.delete("/ips/{ip_id}", status_code=204)
def delete_ip(ip_id: int, db: Session = Depends(get_db)):
    ip = db.get(IPAddress, ip_id)
    if ip is None:
        raise HTTPException(404, "ip not found")
    db.delete(ip)
    db.commit()
