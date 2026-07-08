"""Configuration management: versioned snapshots, diffs, compliance auditing."""
from __future__ import annotations

import difflib
import hashlib
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import CompliancePolicy, ConfigSnapshot, Device


def take_snapshot(db: Session, device: Device, content: str, source: str = "manual") -> ConfigSnapshot:
    """Store a config version; skips a new version when content is unchanged."""
    digest = hashlib.sha256(content.encode()).hexdigest()
    latest = db.scalar(
        select(ConfigSnapshot)
        .where(ConfigSnapshot.device_id == device.id)
        .order_by(ConfigSnapshot.version.desc())
    )
    if latest and latest.sha256 == digest:
        return latest
    snapshot = ConfigSnapshot(
        device_id=device.id,
        version=(latest.version + 1) if latest else 1,
        content=content,
        sha256=digest,
        source=source,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


def generate_config(device: Device) -> str:
    """Baseline device config for demo/simulated backups."""
    return "\n".join([
        f"hostname {device.hostname}",
        "!",
        "service password-encryption",
        "!",
        "interface GigabitEthernet0/0",
        f" ip address {device.mgmt_ip} 255.255.255.0",
        " no shutdown",
        "!",
        f"snmp-server community {device.snmp_community} RO",
        f"snmp-server location {device.site}",
        "!",
        "line vty 0 4",
        " transport input ssh",
        " login local",
        "!",
        "end",
        "",
    ])


def diff_snapshots(older: ConfigSnapshot, newer: ConfigSnapshot) -> str:
    return "".join(
        difflib.unified_diff(
            older.content.splitlines(keepends=True),
            newer.content.splitlines(keepends=True),
            fromfile=f"v{older.version}",
            tofile=f"v{newer.version}",
        )
    )


def audit_device(db: Session, device: Device) -> list[dict]:
    """Evaluate every enabled compliance policy against the latest config."""
    latest = db.scalar(
        select(ConfigSnapshot)
        .where(ConfigSnapshot.device_id == device.id)
        .order_by(ConfigSnapshot.version.desc())
    )
    results: list[dict] = []
    if latest is None:
        return results
    policies = db.scalars(
        select(CompliancePolicy).where(CompliancePolicy.enabled == True)  # noqa: E712
    ).all()
    for policy in policies:
        matched = re.search(policy.pattern, latest.content, re.MULTILINE) is not None
        compliant = matched if policy.must_match else not matched
        results.append({
            "policy_id": policy.id,
            "policy_name": policy.name,
            "device_id": device.id,
            "hostname": device.hostname,
            "compliant": compliant,
            "severity": policy.severity,
            "detail": (
                "pattern matched" if matched else "pattern not found"
            ) + f" (must_match={policy.must_match})",
        })
    return results
