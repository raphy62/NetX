"""IPAM logic: utilization, next-free-IP, overlap detection, subnet math."""
import ipaddress

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import IPAddress, Network


def parse_cidr(cidr: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    return ipaddress.ip_network(cidr, strict=True)


def find_overlap(db: Session, cidr: str, exclude_id: int | None = None) -> Network | None:
    """Return an existing network that overlaps `cidr` (parent/child links excluded)."""
    candidate = parse_cidr(cidr)
    for net in db.scalars(select(Network)).all():
        if exclude_id is not None and net.id == exclude_id:
            continue
        existing = parse_cidr(net.cidr)
        if candidate.version == existing.version and candidate.overlaps(existing):
            return net
    return None


def usable_hosts(cidr: str) -> int:
    net = parse_cidr(cidr)
    if net.version == 4 and net.prefixlen >= 31:
        return net.num_addresses
    return max(net.num_addresses - 2, 0)


def utilization(db: Session, network: Network) -> dict:
    total = usable_hosts(network.cidr)
    used = len(
        db.scalars(select(IPAddress.id).where(IPAddress.network_id == network.id)).all()
    )
    pct = round(used / total * 100, 2) if total else 0.0
    return {"total": total, "used": used, "utilization_pct": pct}


def next_free_ip(db: Session, network: Network) -> str | None:
    """First unassigned usable address in the network, or None if exhausted."""
    net = parse_cidr(network.cidr)
    taken = {
        row.address
        for row in db.scalars(
            select(IPAddress).where(IPAddress.network_id == network.id)
        ).all()
    }
    hosts = net.hosts() if not (net.version == 4 and net.prefixlen >= 31) else iter(net)
    for host in hosts:
        if str(host) not in taken:
            return str(host)
    return None


def address_in_network(address: str, cidr: str) -> bool:
    return ipaddress.ip_address(address) in parse_cidr(cidr)


def split_network(cidr: str, new_prefix: int) -> list[str]:
    net = parse_cidr(cidr)
    if new_prefix <= net.prefixlen:
        raise ValueError(f"new prefix /{new_prefix} must be longer than /{net.prefixlen}")
    return [str(sub) for sub in net.subnets(new_prefix=new_prefix)]


def register_ip(
    db: Session,
    address: str,
    *,
    status: str = "allocated",
    hostname: str = "",
    mac: str = "",
    device_id: int | None = None,
    source: str = "manual",
) -> IPAddress | None:
    """Upsert an IP into whichever managed network contains it.

    Returns None when no managed network contains the address. Used by
    discovery and DHCP so every observed address lands in IPAM automatically.
    """
    container: Network | None = None
    best_prefix = -1
    for net in db.scalars(select(Network)).all():
        try:
            if address_in_network(address, net.cidr):
                prefix = parse_cidr(net.cidr).prefixlen
                if prefix > best_prefix:  # most-specific network wins
                    container, best_prefix = net, prefix
        except ValueError:
            continue
    if container is None:
        return None

    existing = db.scalar(
        select(IPAddress).where(
            IPAddress.network_id == container.id, IPAddress.address == address
        )
    )
    if existing:
        # Same IP seen with a different MAC from a different source => conflict.
        if mac and existing.mac and existing.mac != mac:
            existing.status = "conflict"
        else:
            existing.status = status
        existing.hostname = hostname or existing.hostname
        existing.mac = mac or existing.mac
        existing.device_id = device_id if device_id is not None else existing.device_id
        existing.source = source
        db.flush()
        return existing

    ip = IPAddress(
        network_id=container.id,
        address=address,
        status=status,
        hostname=hostname,
        mac=mac,
        device_id=device_id,
        source=source,
    )
    db.add(ip)
    db.flush()
    return ip
