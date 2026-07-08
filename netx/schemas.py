"""Pydantic request/response schemas for the NetX API."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Inventory --------------------------------------------------------------
class InterfaceOut(OrmModel):
    id: int
    name: str
    ifindex: int
    mac: str
    ip_address: str
    speed_mbps: int
    status: str
    description: str


class DeviceIn(BaseModel):
    hostname: str
    mgmt_ip: str
    vendor: str = "unknown"
    model: str = ""
    os_version: str = ""
    role: str = "unknown"
    site: str = "default"
    snmp_community: str = "public"


class DeviceUpdate(BaseModel):
    hostname: str | None = None
    vendor: str | None = None
    model: str | None = None
    os_version: str | None = None
    role: str | None = None
    site: str | None = None
    status: str | None = None
    snmp_community: str | None = None


class DeviceOut(OrmModel):
    id: int
    hostname: str
    mgmt_ip: str
    vendor: str
    model: str
    os_version: str
    role: str
    site: str
    status: str
    sys_object_id: str
    uptime_seconds: int
    last_polled: datetime | None
    interfaces: list[InterfaceOut] = []


# --- Discovery --------------------------------------------------------------
class DiscoveryRequest(BaseModel):
    target: str = Field(description="CIDR to sweep or seed IP for neighbor crawl")
    method: str = Field(default="auto", description="auto|icmp|snmp|simulated")
    site: str = "default"


class DiscoveryJobOut(OrmModel):
    id: int
    target: str
    method: str
    status: str
    devices_found: int
    detail: str
    started_at: datetime
    finished_at: datetime | None


# --- Monitoring & alerting --------------------------------------------------
class MetricOut(OrmModel):
    id: int
    device_id: int
    name: str
    value: float
    unit: str
    timestamp: datetime


class AlertRuleIn(BaseModel):
    name: str
    metric: str
    operator: str = ">"
    threshold: float = 0.0
    severity: str = "warning"
    enabled: bool = True


class AlertRuleOut(AlertRuleIn, OrmModel):
    id: int


class AlertOut(OrmModel):
    id: int
    rule_id: int | None
    device_id: int | None
    message: str
    severity: str
    status: str
    raised_at: datetime
    cleared_at: datetime | None


# --- IPAM -------------------------------------------------------------------
class NetworkIn(BaseModel):
    cidr: str
    description: str = ""
    vlan_id: int | None = None
    site: str = "default"
    parent_id: int | None = None


class NetworkOut(OrmModel):
    id: int
    cidr: str
    description: str
    vlan_id: int | None
    site: str
    parent_id: int | None


class NetworkUtilization(NetworkOut):
    total: int
    used: int
    utilization_pct: float


class IPAddressIn(BaseModel):
    address: str
    status: str = "allocated"
    hostname: str = ""
    mac: str = ""
    device_id: int | None = None


class IPAddressOut(OrmModel):
    id: int
    network_id: int
    address: str
    status: str
    hostname: str
    mac: str
    device_id: int | None
    source: str
    last_seen: datetime


class NextIPRequest(BaseModel):
    hostname: str = ""
    mac: str = ""
    status: str = "allocated"


class SubnetSplitRequest(BaseModel):
    new_prefix: int


# --- DNS ---------------------------------------------------------------------
class DnsZoneIn(BaseModel):
    name: str
    kind: str = "forward"
    primary_ns: str = "ns1.netx.local."
    admin_email: str = "hostmaster.netx.local."
    default_ttl: int = 3600


class DnsZoneOut(OrmModel):
    id: int
    name: str
    kind: str
    primary_ns: str
    admin_email: str
    serial: int
    refresh: int
    retry: int
    expire: int
    default_ttl: int


class DnsRecordIn(BaseModel):
    name: str
    rtype: str
    value: str
    ttl: int | None = None
    priority: int | None = None
    create_ptr: bool = Field(default=False, description="For A records: auto-create the PTR record")


class DnsRecordOut(OrmModel):
    id: int
    zone_id: int
    name: str
    rtype: str
    value: str
    ttl: int | None
    priority: int | None


# --- DHCP ---------------------------------------------------------------------
class DhcpScopeIn(BaseModel):
    name: str
    subnet: str
    range_start: str
    range_end: str
    router: str = ""
    dns_servers: str = ""
    domain_name: str = ""
    lease_time: int = 86400
    enabled: bool = True
    network_id: int | None = None


class DhcpScopeOut(DhcpScopeIn, OrmModel):
    id: int


class DhcpReservationIn(BaseModel):
    mac: str
    ip: str
    hostname: str = ""


class DhcpReservationOut(DhcpReservationIn, OrmModel):
    id: int
    scope_id: int


class DhcpLeaseIn(BaseModel):
    mac: str
    hostname: str = ""
    requested_ip: str | None = None


class DhcpLeaseOut(OrmModel):
    id: int
    scope_id: int
    ip: str
    mac: str
    hostname: str
    starts_at: datetime
    ends_at: datetime | None
    state: str


# --- Config management -------------------------------------------------------
class ConfigSnapshotIn(BaseModel):
    content: str
    source: str = "manual"


class ConfigSnapshotOut(OrmModel):
    id: int
    device_id: int
    version: int
    sha256: str
    source: str
    taken_at: datetime


class ConfigSnapshotDetail(ConfigSnapshotOut):
    content: str


class CompliancePolicyIn(BaseModel):
    name: str
    description: str = ""
    pattern: str
    must_match: bool = True
    severity: str = "warning"
    enabled: bool = True


class CompliancePolicyOut(CompliancePolicyIn, OrmModel):
    id: int


class ComplianceResult(BaseModel):
    policy_id: int
    policy_name: str
    device_id: int
    hostname: str
    compliant: bool
    severity: str
    detail: str


# --- Topology ------------------------------------------------------------------
class TopoNodeIn(BaseModel):
    label: str
    kind: str = "switch"
    device_id: int | None = None
    x: float = 0.0
    y: float = 0.0


class TopoNodeOut(TopoNodeIn, OrmModel):
    id: int


class TopoNodePosition(BaseModel):
    x: float
    y: float


class TopoLinkIn(BaseModel):
    a_node_id: int
    b_node_id: int
    a_if: str = ""
    b_if: str = ""
    bandwidth_mbps: int = 1000
    status: str = "up"


class TopoLinkOut(TopoLinkIn, OrmModel):
    id: int


class TopologyGraph(BaseModel):
    nodes: list[TopoNodeOut]
    links: list[TopoLinkOut]


class PathRequest(BaseModel):
    src_node_id: int
    dst_node_id: int


class PathResult(BaseModel):
    found: bool
    hops: list[TopoNodeOut] = []
    links: list[TopoLinkOut] = []
    total_hops: int = 0
