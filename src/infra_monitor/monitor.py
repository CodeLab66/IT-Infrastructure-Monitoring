"""Application service that collects, evaluates, alerts, logs, and persists."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import logging
import time

from sqlalchemy.orm import Session, sessionmaker

from infra_monitor import __version__
from infra_monitor.agent import collect_once
from infra_monitor.config import AppConfig
from infra_monitor.domain import CollectionResult
from infra_monitor.evaluation.alerts import process_assessments
from infra_monitor.evaluation.thresholds import MetricAssessment, evaluate_collection
from infra_monitor.persistence.database import session_scope
from infra_monitor.persistence.repositories import persist_collection


LOGGER = logging.getLogger("infra_monitor.agent")


@dataclass(frozen=True, slots=True)
class CycleOutcome:
    run_id: int
    result: CollectionResult
    assessments: tuple[MetricAssessment, ...]
    changed_alert_ids: tuple[int, ...]


def run_persisted_cycle(
    config: AppConfig,
    session_factory: sessionmaker[Session],
) -> CycleOutcome:
    """Execute and atomically store one complete monitoring decision cycle."""

    started_at = datetime.now(UTC)
    LOGGER.info("collection cycle started", extra={"event": "collection_started"})
    result = collect_once(config)
    assessments = evaluate_collection(result, config.thresholds)
    finished_at = datetime.now(UTC)

    try:
        with session_scope(session_factory) as session:
            run = persist_collection(
                session,
                result,
                started_at=started_at,
                finished_at=finished_at,
                collector_version=__version__,
                assessments=assessments,
            )
            changed_alerts = process_assessments(
                session,
                host_id=run.host_id,
                run_id=run.id,
                assessed_at=result.collected_at,
                assessments=assessments,
                policy=config.alerting,
            )
            changed_ids = tuple(alert.id for alert in changed_alerts)
            run_id = run.id
    except Exception:
        LOGGER.exception("collection persistence failed", extra={"event": "persistence_failed"})
        raise

    for error in result.errors:
        LOGGER.error(
            error.message,
            extra={
                "event": "collector_failed",
                "run_id": run_id,
                "host": result.host.hostname,
                "component": error.component,
                "error_type": error.error_type,
            },
        )
    for alert in changed_alerts:
        LOGGER.log(
            logging.CRITICAL if alert.severity == "critical" else logging.WARNING,
            alert.message,
            extra={
                "event": f"alert_{alert.status}",
                "run_id": run_id,
                "host": result.host.hostname,
                "alert_id": alert.id,
                "category": alert.category,
                "subject": alert.subject,
                "severity": alert.severity,
                "alert_status": alert.status,
                "value": alert.current_value,
                "threshold": alert.threshold_value,
            },
        )
    LOGGER.info(
        "collection cycle completed",
        extra={
            "event": "collection_completed",
            "run_id": run_id,
            "host": result.host.hostname,
            "run_status": result.status.value,
            "duration_ms": max(0, int((finished_at - started_at).total_seconds() * 1000)),
            "changed_alert_ids": changed_ids,
        },
    )
    return CycleOutcome(run_id, result, assessments, changed_ids)


def run_monitoring_loop(
    config: AppConfig,
    session_factory: sessionmaker[Session],
) -> None:
    """Run forever without overlapping cycles; failures retry next interval."""

    while True:
        started = time.monotonic()
        try:
            run_persisted_cycle(config, session_factory)
        except Exception as exc:
            LOGGER.error(
                "monitoring cycle failed and will retry",
                extra={"event": "cycle_failed", "error_type": type(exc).__name__},
            )
        elapsed = max(0.0, time.monotonic() - started)
        time.sleep(max(0.0, config.collector.interval_seconds - elapsed))
