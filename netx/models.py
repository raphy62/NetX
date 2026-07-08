"""SQLAlchemy models for every NetX module.

Sections:
  Inventory      — Device, Interface, Credential
  Discovery      — DiscoveryJob
  Monitoring     — Metric, AlertRule, Alert
  IPAM           — Network, IPAddress
  DNS            — DnsZone, DnsRecord
  DHCP           — DhcpScope, DhcpReservation, DhcpLease
  Config mgmt    — ConfigSnapshot, CompliancePolicy
  Topology       — TopoNode, TopoLink
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from netx.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# Inventory
# --------------------------------------------------------------------------
class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    hostname: Mapped[str] = mapped_column(String(255), index=True)
    mgmt_ip: Mapped[str] = mapped_column(String(45), unique=True, index=True)
    vendor: Mapped[str] = mapped_column(String(64), default="unknown")
    model: Mapped[str] = mapped_column(String(128), default="")
    os_version: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(32), default="unknown")  # router/switch/firewall/server/host
    site: Mapped[str] = mapped_column(String(64), default="default")
    status: Mapped[str] = mapped_column(String(16), default="unknown")  # up/down/unknown
    snmp_community: Mapped[str] = mapped_column(String(64), default="public")
    sys_object_id: Mapped[str] = mapped_column(String(128), default="")
    uptime_seconds: Mapped[int] = mapped_column(Integer, default=0)
    last_polled: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    interfaces: Mapped[list["Interface"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )
    config_snapshots: Mapped[list["ConfigSnapshot"]] = relationship(
        back_populates="device", cascade="all, delete-orphan"
    )


class Interface(Base):
    __tablename__ = "interfaces"
    __table_args__ = (UniqueConstraint("device_id", "name", name="uq_iface_device_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    ifindex: Mapped[int] = mapped_column(Integer, default=0)
    mac: Mapped[str] = mapped_column(String(17), default="")
    ip_address: Mapped[str] = mapped_column(String(45), default="")
    speed_mbps: Mapped[int] = mapped_column(Integer, default=1000)
    status: Mapped[str] = mapped_column(String(16), default="up")  # up/down/admin-down
    description: Mapped[str] = mapped_column(String(255), default="")

    device: Mapped["Device"] = relationship(back_populates="interfaces")


class Credential(Base):
    __tablename__ = "credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # snmp_v2c / snmp_v3 / ssh
    data: Mapped[str] = mapped_column(Text, default="{}")  # JSON blob (never returned raw by API)


# --------------------------------------------------------------------------
# Discovery
# --------------------------------------------------------------------------
class DiscoveryJob(Base):
    __tablename__ = "discovery_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    target: Mapped[str] = mapped_column(String(64))  # CIDR or seed IP
    method: Mapped[str] = mapped_column(String(32), default="auto")  # icmp/snmp/neighbor/auto/simulated
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/running/done/failed
    devices_found: Mapped[int] = mapped_column(Integer, default=0)
    detail: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --------------------------------------------------------------------------
# Monitoring & alerting
# --------------------------------------------------------------------------
class Metric(Base):
    __tablename__ = "metrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    name: Mapped[str] = mapped_column(String(64), index=True)  # cpu_pct, mem_pct, if_in_bps, ...
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16), default="")
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    metric: Mapped[str] = mapped_column(String(64))  # metric name, or "status" for up/down
    operator: Mapped[str] = mapped_column(String(4), default=">")  # > < >= <= ==
    threshold: Mapped[float] = mapped_column(Float, default=0.0)
    severity: Mapped[str] = mapped_column(String(16), default="warning")  # info/warning/critical
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[int | None] = mapped_column(ForeignKey("alert_rules.id"), nullable=True)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"), nullable=True)
    message: Mapped[str] = mapped_column(String(512))
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    status: Mapped[str] = mapped_column(String(16), default="active")  # active/acknowledged/cleared
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --------------------------------------------------------------------------
# IPAM
# --------------------------------------------------------------------------
class Network(Base):
    __tablename__ = "networks"

    id: Mapped[int] = mapped_column(primary_key=True)
    cidr: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    vlan_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    site: Mapped[str] = mapped_column(String(64), default="default")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("networks.id"), nullable=True)

    addresses: Mapped[list["IPAddress"]] = relationship(
        back_populates="network", cascade="all, delete-orphan"
    )


class IPAddress(Base):
    __tablename__ = "ip_addresses"
    __table_args__ = (UniqueConstraint("network_id", "address", name="uq_ip_network_address"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    network_id: Mapped[int] = mapped_column(ForeignKey("networks.id"), index=True)
    address: Mapped[str] = mapped_column(String(45), index=True)
    status: Mapped[str] = mapped_column(String(16), default="allocated")  # allocated/reserved/dhcp/conflict
    hostname: Mapped[str] = mapped_column(String(255), default="")
    mac: Mapped[str] = mapped_column(String(17), default="")
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual/discovery/dhcp
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    network: Mapped["Network"] = relationship(back_populates="addresses")


# --------------------------------------------------------------------------
# DNS
# --------------------------------------------------------------------------
class DnsZone(Base):
    __tablename__ = "dns_zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)  # example.com. / 1.168.192.in-addr.arpa.
    kind: Mapped[str] = mapped_column(String(16), default="forward")  # forward/reverse
    primary_ns: Mapped[str] = mapped_column(String(255), default="ns1.netx.local.")
    admin_email: Mapped[str] = mapped_column(String(255), default="hostmaster.netx.local.")
    serial: Mapped[int] = mapped_column(Integer, default=1)
    refresh: Mapped[int] = mapped_column(Integer, default=3600)
    retry: Mapped[int] = mapped_column(Integer, default=900)
    expire: Mapped[int] = mapped_column(Integer, default=604800)
    default_ttl: Mapped[int] = mapped_column(Integer, default=3600)

    records: Mapped[list["DnsRecord"]] = relationship(
        back_populates="zone", cascade="all, delete-orphan"
    )


class DnsRecord(Base):
    __tablename__ = "dns_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("dns_zones.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))  # relative name, "@" for apex
    rtype: Mapped[str] = mapped_column(String(10))  # A/AAAA/CNAME/MX/TXT/NS/PTR/SRV
    value: Mapped[str] = mapped_column(String(512))
    ttl: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)  # MX/SRV

    zone: Mapped["DnsZone"] = relationship(back_populates="records")


# --------------------------------------------------------------------------
# DHCP
# --------------------------------------------------------------------------
class DhcpScope(Base):
    __tablename__ = "dhcp_scopes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    network_id: Mapped[int | None] = mapped_column(ForeignKey("networks.id"), nullable=True)
    subnet: Mapped[str] = mapped_column(String(64))  # CIDR
    range_start: Mapped[str] = mapped_column(String(45))
    range_end: Mapped[str] = mapped_column(String(45))
    router: Mapped[str] = mapped_column(String(45), default="")
    dns_servers: Mapped[str] = mapped_column(String(255), default="")  # comma-separated
    domain_name: Mapped[str] = mapped_column(String(255), default="")
    lease_time: Mapped[int] = mapped_column(Integer, default=86400)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    reservations: Mapped[list["DhcpReservation"]] = relationship(
        back_populates="scope", cascade="all, delete-orphan"
    )
    leases: Mapped[list["DhcpLease"]] = relationship(
        back_populates="scope", cascade="all, delete-orphan"
    )


class DhcpReservation(Base):
    __tablename__ = "dhcp_reservations"
    __table_args__ = (UniqueConstraint("scope_id", "mac", name="uq_resv_scope_mac"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("dhcp_scopes.id"), index=True)
    mac: Mapped[str] = mapped_column(String(17))
    ip: Mapped[str] = mapped_column(String(45))
    hostname: Mapped[str] = mapped_column(String(255), default="")

    scope: Mapped["DhcpScope"] = relationship(back_populates="reservations")


class DhcpLease(Base):
    __tablename__ = "dhcp_leases"

    id: Mapped[int] = mapped_column(primary_key=True)
    scope_id: Mapped[int] = mapped_column(ForeignKey("dhcp_scopes.id"), index=True)
    ip: Mapped[str] = mapped_column(String(45), index=True)
    mac: Mapped[str] = mapped_column(String(17))
    hostname: Mapped[str] = mapped_column(String(255), default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String(16), default="active")  # active/expired/released

    scope: Mapped["DhcpScope"] = relationship(back_populates="leases")


# --------------------------------------------------------------------------
# Configuration management
# --------------------------------------------------------------------------
class ConfigSnapshot(Base):
    __tablename__ = "config_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual/ssh/simulated
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    device: Mapped["Device"] = relationship(back_populates="config_snapshots")


class CompliancePolicy(Base):
    __tablename__ = "compliance_policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    pattern: Mapped[str] = mapped_column(String(512))  # regex evaluated against config text
    must_match: Mapped[bool] = mapped_column(Boolean, default=True)
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


# --------------------------------------------------------------------------
# Topology
# --------------------------------------------------------------------------
class TopoNode(Base):
    __tablename__ = "topo_nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32), default="switch")  # router/switch/firewall/server/host/cloud
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"), nullable=True, unique=True)
    x: Mapped[float] = mapped_column(Float, default=0.0)
    y: Mapped[float] = mapped_column(Float, default=0.0)


class TopoLink(Base):
    __tablename__ = "topo_links"
    __table_args__ = (UniqueConstraint("a_node_id", "b_node_id", "a_if", "b_if", name="uq_link_ends"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    a_node_id: Mapped[int] = mapped_column(ForeignKey("topo_nodes.id"), index=True)
    b_node_id: Mapped[int] = mapped_column(ForeignKey("topo_nodes.id"), index=True)
    a_if: Mapped[str] = mapped_column(String(64), default="")
    b_if: Mapped[str] = mapped_column(String(64), default="")
    bandwidth_mbps: Mapped[int] = mapped_column(Integer, default=1000)
    status: Mapped[str] = mapped_column(String(16), default="up")
