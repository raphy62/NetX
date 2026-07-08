"""Monitoring & alerting endpoints."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from netx import schemas
from netx.database import get_db
from netx.models import Alert, AlertRule, Metric
from netx.services import monitoring

router = APIRouter(prefix="/api/monitoring", tags=["monitoring"])


@router.post("/poll")
def poll_now(db: Session = Depends(get_db)):
    monitoring.ensure_default_rules(db)
    return monitoring.poll_all(db)


@router.get("/metrics", response_model=list[schemas.MetricOut])
def list_metrics(device_id: int | None = None, name: str | None = None,
                 limit: int = 200, db: Session = Depends(get_db)):
    query = select(Metric).order_by(Metric.timestamp.desc()).limit(min(limit, 1000))
    if device_id is not None:
        query = query.where(Metric.device_id == device_id)
    if name:
        query = query.where(Metric.name == name)
    return db.scalars(query).all()


@router.get("/rules", response_model=list[schemas.AlertRuleOut])
def list_rules(db: Session = Depends(get_db)):
    monitoring.ensure_default_rules(db)
    db.commit()
    return db.scalars(select(AlertRule)).all()


@router.post("/rules", response_model=schemas.AlertRuleOut, status_code=201)
def create_rule(payload: schemas.AlertRuleIn, db: Session = Depends(get_db)):
    if db.scalar(select(AlertRule).where(AlertRule.name == payload.name)):
        raise HTTPException(409, f"rule {payload.name!r} already exists")
    rule = AlertRule(**payload.model_dump())
    db.add(rule)
    db.commit()
    return rule


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(404, "rule not found")
    db.delete(rule)
    db.commit()


@router.get("/alerts", response_model=list[schemas.AlertOut])
def list_alerts(status: str | None = None, db: Session = Depends(get_db)):
    query = select(Alert).order_by(Alert.raised_at.desc()).limit(500)
    if status:
        query = query.where(Alert.status == status)
    return db.scalars(query).all()


@router.post("/alerts/{alert_id}/ack", response_model=schemas.AlertOut)
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "alert not found")
    if alert.status == "active":
        alert.status = "acknowledged"
        db.commit()
    return alert


@router.post("/alerts/{alert_id}/clear", response_model=schemas.AlertOut)
def clear_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "alert not found")
    if alert.status != "cleared":
        alert.status = "cleared"
        alert.cleared_at = datetime.now(timezone.utc)
        db.commit()
    return alert
