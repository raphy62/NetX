"""Thin SNMP wrapper. Uses pysnmp when installed; degrades gracefully otherwise.

Live SNMP is optional so NetX runs (with simulated discovery/polling) in
environments without network access or pysnmp installed.
"""
from __future__ import annotations

try:
    from pysnmp.hlapi import (  # type: ignore
        CommunityData,
        ContextData,
        ObjectIdentity,
        ObjectType,
        SnmpEngine,
        UdpTransportTarget,
        getCmd,
    )

    HAS_PYSNMP = True
except ImportError:  # pragma: no cover - depends on optional package
    HAS_PYSNMP = False

# Standard MIB-II OIDs
OID_SYS_DESCR = "1.3.6.1.2.1.1.1.0"
OID_SYS_OBJECT_ID = "1.3.6.1.2.1.1.2.0"
OID_SYS_UPTIME = "1.3.6.1.2.1.1.3.0"
OID_SYS_NAME = "1.3.6.1.2.1.1.5.0"


def snmp_get(host: str, community: str, oid: str, timeout: float = 2.0) -> str | None:
    """Single SNMPv2c GET. Returns the value as a string, or None on failure."""
    if not HAS_PYSNMP:
        return None
    iterator = getCmd(  # pragma: no cover - requires live device
        SnmpEngine(),
        CommunityData(community, mpModel=1),
        UdpTransportTarget((host, 161), timeout=timeout, retries=1),
        ContextData(),
        ObjectType(ObjectIdentity(oid)),
    )
    error_indication, error_status, _, var_binds = next(iterator)
    if error_indication or error_status:
        return None
    return str(var_binds[0][1])


def probe_system(host: str, community: str = "public") -> dict | None:
    """Fetch basic sysDescr/sysName/sysObjectID from a live device."""
    if not HAS_PYSNMP:
        return None
    name = snmp_get(host, community, OID_SYS_NAME)  # pragma: no cover
    if name is None:  # pragma: no cover
        return None
    return {  # pragma: no cover
        "hostname": name,
        "sys_descr": snmp_get(host, community, OID_SYS_DESCR) or "",
        "sys_object_id": snmp_get(host, community, OID_SYS_OBJECT_ID) or "",
        "uptime": snmp_get(host, community, OID_SYS_UPTIME) or "0",
    }
