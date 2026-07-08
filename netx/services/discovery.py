"""Network discovery engine.

Methods:
  icmp       — ping sweep of a CIDR (system ping, run concurrently)
  snmp       — ICMP sweep + SNMP system probe of responders (needs pysnmp)
  simulated  — deterministic multi-tier lab network; exercises the whole
               platform (inventory, IPAM, topology) with zero live gear
  auto       — snmp when pysnmp is available, else icmp

Everything discovered is integrated: devices land in inventory, their
addresses are registered in IPAM, and neighbor adjacencies become topology
nodes/links (the NetBrain-style auto-map).
"""
from __future__ import annotations

import asyncio
import ipaddress
import platform
import random
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import Device, DiscoveryJob, Interface, Network, TopoLink, TopoNode
from netx.services import ipam, snmp

PING_CONCURRENCY = 64


async def _ping(host: str, timeout: float = 1.0) -> bool:
    flag = "-n" if platform.system().lower() == "windows" else "-c"
    proc = await asyncio.create_subprocess_exec(
        "ping", flag, "1", "-W", "1", host,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        return await asyncio.wait_for(proc.wait(), timeout=timeout + 1.5) == 0
    except asyncio.TimeoutError:
        proc.kill()
        return False


async def ping_sweep(cidr: str) -> list[str]:
    """Return the list of responding addresses in the CIDR."""
    net = ipaddress.ip_network(cidr, strict=False)
    hosts = [str(h) for h in net.hosts()][:1024]  # safety cap
    sem = asyncio.Semaphore(PING_CONCURRENCY)

    async def probe(host: str) -> str | None:
        async with sem:
            return host if await _ping(host) else None

    results = await asyncio.gather(*(probe(h) for h in hosts))
    return [r for r in results if r]


def upsert_device(db: Session, mgmt_ip: str, **fields) -> Device:
    device = db.scalar(select(Device).where(Device.mgmt_ip == mgmt_ip))
    if device is None:
        device = Device(mgmt_ip=mgmt_ip, hostname=fields.pop("hostname", mgmt_ip), **fields)
        db.add(device)
    else:
        for key, value in fields.items():
            if value:
                setattr(device, key, value)
    db.flush()
    return device


def ensure_topo_node(db: Session, device: Device, x: float = 0.0, y: float = 0.0) -> TopoNode:
    node = db.scalar(select(TopoNode).where(TopoNode.device_id == device.id))
    if node is None:
        node = TopoNode(label=device.hostname, kind=device.role, device_id=device.id, x=x, y=y)
        db.add(node)
        db.flush()
    return node


def ensure_topo_link(
    db: Session, a: TopoNode, b: TopoNode, a_if: str = "", b_if: str = "",
    bandwidth_mbps: int = 1000,
) -> TopoLink:
    existing = db.scalar(
        select(TopoLink).where(
            ((TopoLink.a_node_id == a.id) & (TopoLink.b_node_id == b.id))
            | ((TopoLink.a_node_id == b.id) & (TopoLink.b_node_id == a.id))
        )
    )
    if existing:
        return existing
    link = TopoLink(
        a_node_id=a.id, b_node_id=b.id, a_if=a_if, b_if=b_if,
        bandwidth_mbps=bandwidth_mbps,
    )
    db.add(link)
    db.flush()
    return link


# ---------------------------------------------------------------------------
# Simulated lab network — deterministic three-tier topology
# ---------------------------------------------------------------------------
_SIM_VENDORS = [
    ("Cisco", "ISR4451", "IOS-XE 17.9"),
    ("Cisco", "Catalyst 9300", "IOS-XE 17.6"),
    ("Juniper", "MX204", "Junos 22.4"),
    ("Arista", "7050X3", "EOS 4.30"),
]


def run_simulated(db: Session, target: str, site: str, rng: random.Random) -> int:
    """Build a core/distribution/access lab inside `target` and wire it up."""
    net = ipaddress.ip_network(target, strict=False)
    hosts = list(net.hosts())
    if len(hosts) < 12:
        raise ValueError("simulated discovery needs at least a /28")

    # Make sure the swept prefix is under IPAM management.
    if not db.scalar(select(Network).where(Network.cidr == str(net))):
        if ipam.find_overlap(db, str(net)) is None:
            db.add(Network(cidr=str(net), description=f"Discovered by NetX sweep", site=site))
            db.flush()

    idx = iter(hosts)
    found = 0

    def make(role: str, name: str, x: float, y: float) -> tuple[Device, TopoNode]:
        nonlocal found
        ip = str(next(idx))
        vendor, model, os_ver = rng.choice(_SIM_VENDORS)
        device = upsert_device(
            db, ip, hostname=name, vendor=vendor, model=model, os_version=os_ver,
            role=role, site=site, status="up",
            sys_object_id="1.3.6.1.4.1.9.1.1", uptime_seconds=rng.randint(3600, 86400 * 90),
        )
        device.last_polled = datetime.now(timezone.utc)
        ipam.register_ip(
            db, ip, status="allocated", hostname=name, device_id=device.id, source="discovery"
        )
        found += 1
        return device, ensure_topo_node(db, device, x=x, y=y)

    core1_d, core1 = make("router", f"{site}-core-r1", 300, 60)
    core2_d, core2 = make("router", f"{site}-core-r2", 500, 60)
    dist1_d, dist1 = make("switch", f"{site}-dist-sw1", 250, 180)
    dist2_d, dist2 = make("switch", f"{site}-dist-sw2", 550, 180)
    fw_d, fw = make("firewall", f"{site}-edge-fw1", 400, 20)
    access_nodes = []
    for i in range(1, 5):
        _, node = make("switch", f"{site}-acc-sw{i}", 120 + i * 130, 300)
        access_nodes.append(node)
    for i in range(1, 4):
        make("server", f"{site}-srv{i}", 200 + i * 140, 420)

    ensure_topo_link(db, fw, core1, "ge-0/0/0", "Gi0/0/0", 10000)
    ensure_topo_link(db, fw, core2, "ge-0/0/1", "Gi0/0/0", 10000)
    ensure_topo_link(db, core1, core2, "Gi0/0/1", "Gi0/0/1", 40000)
    ensure_topo_link(db, core1, dist1, "Gi0/0/2", "Te1/1/1", 10000)
    ensure_topo_link(db, core2, dist2, "Gi0/0/2", "Te1/1/1", 10000)
    ensure_topo_link(db, core1, dist2, "Gi0/0/3", "Te1/1/2", 10000)
    ensure_topo_link(db, core2, dist1, "Gi0/0/3", "Te1/1/2", 10000)
    for i, node in enumerate(access_nodes):
        ensure_topo_link(db, dist1 if i % 2 == 0 else dist2, node, f"Gi1/0/{i+1}", "Gi0/1", 1000)

    # Give network devices a couple of interfaces each.
    for device in db.scalars(select(Device).where(Device.site == site)).all():
        if not device.interfaces and device.role in ("router", "switch", "firewall"):
            for n in range(2):
                db.add(Interface(
                    device_id=device.id, name=f"Gi0/{n}", ifindex=n + 1,
                    mac=f"02:00:{rng.randint(0,255):02x}:{rng.randint(0,255):02x}:{rng.randint(0,255):02x}:{n:02x}",
                    ip_address=device.mgmt_ip if n == 0 else "",
                    speed_mbps=1000, status="up",
                ))
    db.flush()
    return found


def run_live(db: Session, target: str, site: str, use_snmp: bool) -> int:
    """ICMP sweep (optionally + SNMP probe) of a real CIDR."""
    responders = asyncio.run(ping_sweep(target))
    found = 0
    for ip in responders:
        fields: dict = {"status": "up", "site": site}
        if use_snmp:
            info = snmp.probe_system(ip)
            if info:
                fields.update(
                    hostname=info["hostname"],
                    sys_object_id=info["sys_object_id"],
                    os_version=info["sys_descr"][:120],
                )
        device = upsert_device(db, ip, **fields)
        ipam.register_ip(
            db, ip, status="allocated", hostname=device.hostname,
            device_id=device.id, source="discovery",
        )
        ensure_topo_node(db, device)
        found += 1
    return found


def run_discovery(db: Session, target: str, method: str = "auto", site: str = "default") -> DiscoveryJob:
    job = DiscoveryJob(target=target, method=method, status="running")
    db.add(job)
    db.flush()
    try:
        if method == "simulated":
            found = run_simulated(db, target, site, random.Random(target))
        elif method in ("icmp", "snmp", "auto"):
            use_snmp = method == "snmp" or (method == "auto" and snmp.HAS_PYSNMP)
            found = run_live(db, target, site, use_snmp)
        else:
            raise ValueError(f"unknown discovery method {method!r}")
        job.status = "done"
        job.devices_found = found
        job.detail = f"{found} devices discovered in {target}"
    except Exception as exc:
        job.status = "failed"
        job.detail = str(exc)
    job.finished_at = datetime.now(timezone.utc)
    db.commit()
    return job
