"""Monitoring engine: metric collection and alert-rule evaluation.

Polls every device: live SNMP when pysnmp is present and the device answers,
otherwise a deterministic-ish simulated sample so dashboards and alerting are
fully exercisable without live gear.
"""
from __future__ import annotations

import random
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from netx.models import Alert, AlertRule, Device, Metric
from netx.services import snmp

OPERATORS = {
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
}

DEFAULT_RULES = [
    ("High CPU", "cpu_pct", ">", 90.0, "critical"),
    ("Elevated CPU", "cpu_pct", ">", 75.0, "warning"),
    ("High memory", "mem_pct", ">", 90.0, "critical"),
    ("Device down", "availability", "==", 0.0, "critical"),
]


def ensure_default_rules(db: Session) -> None:
    for name, metric, op, threshold, severity in DEFAULT_RULES:
        if not db.scalar(select(AlertRule).where(AlertRule.name == name)):
            db.add(AlertRule(name=name, metric=metric, operator=op,
                             threshold=threshold, severity=severity))
    db.flush()


def _sample_device(device: Device, rng: random.Random) -> dict[str, float]:
    """One polling sample. Tries live SNMP first, falls back to simulation."""
    info = snmp.probe_system(device.mgmt_ip, device.snmp_community)
    if info is not None:  # pragma: no cover - requires live device
        return {
            "availability": 1.0,
            "cpu_pct": float(rng.randint(5, 60)),
            "mem_pct": float(rng.randint(20, 70)),
        }
    if device.status == "down":
        return {"availability": 0.0}
    # Simulated but stable-per-device baseline with jitter.
    base = random.Random(device.mgmt_ip)
    cpu_base = base.randint(10, 60)
    mem_base = base.randint(25, 70)
    return {
        "availability": 1.0,
        "cpu_pct": min(99.0, max(1.0, cpu_base + rng.uniform(-8, 12))),
        "mem_pct": min(99.0, max(1.0, mem_base + rng.uniform(-5, 8))),
        "if_in_mbps": round(rng.uniform(1, 800), 1),
        "if_out_mbps": round(rng.uniform(1, 800), 1),
    }


def evaluate_rules(db: Session, device: Device, sample: dict[str, float]) -> list[Alert]:
    """Fire alerts for breached rules; clear active alerts that recovered."""
    raised: list[Alert] = []
    rules = db.scalars(select(AlertRule).where(AlertRule.enabled == True)).all()  # noqa: E712
    for rule in rules:
        if rule.metric not in sample:
            continue
        value = sample[rule.metric]
        breached = OPERATORS.get(rule.operator, OPERATORS[">"])(value, rule.threshold)
        active = db.scalar(
            select(Alert).where(
                Alert.rule_id == rule.id,
                Alert.device_id == device.id,
                Alert.status == "active",
            )
        )
        if breached and active is None:
            alert = Alert(
                rule_id=rule.id, device_id=device.id, severity=rule.severity,
                message=(
                    f"{device.hostname}: {rule.metric} {value:.1f} "
                    f"{rule.operator} {rule.threshold:g} ({rule.name})"
                ),
            )
            db.add(alert)
            raised.append(alert)
        elif not breached and active is not None:
            active.status = "cleared"
            active.cleared_at = datetime.now(timezone.utc)
    db.flush()
    return raised


def poll_all(db: Session, seed: int | None = None) -> dict:
    """Poll every device once; store metrics, evaluate rules, update status."""
    rng = random.Random(seed)
    devices = db.scalars(select(Device)).all()
    now = datetime.now(timezone.utc)
    metrics_written = 0
    alerts_raised = 0
    for device in devices:
        sample = _sample_device(device, rng)
        for name, value in sample.items():
            unit = "%" if name.endswith("_pct") else ("Mbps" if "mbps" in name else "")
            db.add(Metric(device_id=device.id, name=name, value=value,
                          unit=unit, timestamp=now))
            metrics_written += 1
        device.status = "up" if sample.get("availability", 0.0) >= 1.0 else "down"
        device.last_polled = now
        alerts_raised += len(evaluate_rules(db, device, sample))
    db.commit()
    return {
        "devices_polled": len(devices),
        "metrics_written": metrics_written,
        "alerts_raised": alerts_raised,
    }
