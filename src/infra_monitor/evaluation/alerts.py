"""Persistent alert incident lifecycle and transition history."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from infra_monitor.config import AlertingConfig
from infra_monitor.domain import HealthState
from infra_monitor.evaluation.thresholds import MetricAssessment
from infra_monitor.persistence.models import AlertEventRecord, AlertRecord


ACTIVE_STATUSES = ("pending", "open", "recovering")


def process_assessments(
    session: Session,
    *,
    host_id: UUID,
    run_id: int,
    assessed_at: datetime,
    assessments: Sequence[MetricAssessment],
    policy: AlertingConfig,
) -> tuple[AlertRecord, ...]:
    """Apply breach/recovery counters and return incidents changed by this run."""

    changed: list[AlertRecord] = []
    for assessment in assessments:
        fingerprint = _fingerprint(host_id, assessment)
        alert = session.scalar(
            select(AlertRecord)
            .where(
                AlertRecord.fingerprint == fingerprint,
                AlertRecord.status.in_(ACTIVE_STATUSES),
            )
            .order_by(AlertRecord.id.desc())
            .limit(1)
        )
        if alert is not None and alert.last_run_id == run_id:
            continue

        if assessment.state in {HealthState.WARNING, HealthState.CRITICAL}:
            alert = _record_breach(
                session, alert, host_id, run_id, assessed_at, assessment, policy, fingerprint
            )
            changed.append(alert)
        elif (
            assessment.state is HealthState.OK
            and alert is not None
            and _recovery_boundary_met(assessment, policy)
        ):
            _record_recovery(session, alert, run_id, assessed_at, assessment, policy)
            changed.append(alert)
    session.flush()
    return tuple(changed)


def _record_breach(
    session: Session,
    alert: AlertRecord | None,
    host_id: UUID,
    run_id: int,
    assessed_at: datetime,
    assessment: MetricAssessment,
    policy: AlertingConfig,
    fingerprint: str,
) -> AlertRecord:
    severity = assessment.state.value
    if alert is None:
        alert = AlertRecord(
            host_id=host_id,
            last_run_id=run_id,
            fingerprint=fingerprint,
            category=assessment.category,
            subject=assessment.subject,
            severity=severity,
            status="pending",
            rule_name=assessment.metric_name,
            current_value=assessment.value,
            threshold_value=assessment.triggered_threshold,
            breach_count=1,
            recovery_count=0,
            opened_at=assessed_at,
            last_seen_at=assessed_at,
            message=assessment.message,
        )
        session.add(alert)
        session.flush()
    else:
        previous_severity = alert.severity
        alert.last_run_id = run_id
        alert.last_seen_at = assessed_at
        alert.current_value = assessment.value
        alert.threshold_value = assessment.triggered_threshold
        alert.message = assessment.message
        alert.breach_count += 1
        alert.recovery_count = 0
        if alert.status == "recovering":
            alert.status = "open"
            _event(session, alert, assessed_at, "reopened", previous_severity, severity, assessment)
        if previous_severity == "warning" and severity == "critical":
            alert.severity = "critical"
            if alert.status == "open":
                _event(session, alert, assessed_at, "escalated", "warning", "critical", assessment)

    if alert.status == "pending" and alert.breach_count >= policy.breach_cycles:
        alert.status = "open"
        _event(session, alert, assessed_at, "opened", None, alert.severity, assessment)
    return alert


def _record_recovery(
    session: Session,
    alert: AlertRecord,
    run_id: int,
    assessed_at: datetime,
    assessment: MetricAssessment,
    policy: AlertingConfig,
) -> None:
    alert.last_run_id = run_id
    alert.last_seen_at = assessed_at
    alert.current_value = assessment.value
    alert.recovery_count += 1
    if alert.status == "pending":
        alert.status = "resolved"
        alert.resolved_at = assessed_at
        return
    if alert.recovery_count >= policy.recovery_cycles:
        previous = alert.severity
        alert.status = "resolved"
        alert.resolved_at = assessed_at
        _event(session, alert, assessed_at, "resolved", previous, None, assessment)
    else:
        alert.status = "recovering"


def _event(
    session: Session,
    alert: AlertRecord,
    occurred_at: datetime,
    event_type: str,
    from_severity: str | None,
    to_severity: str | None,
    assessment: MetricAssessment,
) -> None:
    session.add(
        AlertEventRecord(
            alert_id=alert.id,
            occurred_at=occurred_at,
            event_type=event_type,
            from_severity=from_severity,
            to_severity=to_severity,
            observed_value=assessment.value,
            details={"message": assessment.message, "state": assessment.state.value},
        )
    )


def _fingerprint(host_id: UUID, assessment: MetricAssessment) -> str:
    return f"{host_id}:{assessment.category}:{assessment.metric_name}:{assessment.subject}"


def _recovery_boundary_met(
    assessment: MetricAssessment, policy: AlertingConfig
) -> bool:
    if (
        assessment.unit != "%"
        or assessment.value is None
        or assessment.warning_threshold is None
        or assessment.direction is None
    ):
        return True
    if assessment.direction == "above":
        return assessment.value < assessment.warning_threshold - policy.hysteresis_percent_points
    return assessment.value > assessment.warning_threshold + policy.hysteresis_percent_points
