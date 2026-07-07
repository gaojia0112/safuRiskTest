from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import Incident, new_id


def upsert_incident(
    db: Session,
    *,
    monitor_id: str,
    run_id: str,
    target_id: str | None,
    severity: str,
    title: str,
    message: str,
    dedup_key: str,
    status: str = "open",
    metadata: dict[str, Any] | None = None,
) -> Incident:
    existing = (
        db.query(Incident)
        .filter(Incident.dedup_key == dedup_key, Incident.status.in_(["open", "acknowledged"]))
        .order_by(Incident.created_at.desc())
        .first()
    )
    if existing:
        existing.run_id = run_id
        existing.target_id = target_id
        existing.severity = severity
        existing.title = title
        existing.message = _message_with_metadata(message, metadata)
        existing.updated_at = datetime.utcnow()
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    incident = Incident(
        id=new_id("incident"),
        monitor_id=monitor_id,
        run_id=run_id,
        target_id=target_id,
        severity=severity,
        status=status,
        title=title,
        message=_message_with_metadata(message, metadata),
        dedup_key=dedup_key,
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def update_incident_status(db: Session, incident: Incident, status: str) -> Incident:
    incident.status = status
    incident.updated_at = datetime.utcnow()
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def _message_with_metadata(message: str, metadata: dict[str, Any] | None) -> str:
    if not metadata:
        return message
    compact = ", ".join(f"{key}={value}" for key, value in metadata.items() if value is not None)
    if not compact:
        return message
    return f"{message} | {compact}"
