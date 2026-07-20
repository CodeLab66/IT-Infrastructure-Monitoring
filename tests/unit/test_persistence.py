"""Tests for database helpers, models, persistence, and alert lifecycle."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from infra_monitor.config import load_config
from infra_monitor.domain import (
    CollectionResult,
    CpuMetrics,
    HostInfo,
    MemoryMetrics,
    SwapMetrics,
)
from infra_monitor.evaluation.alerts import _recovery_boundary_met, process_assessments
from infra_monitor.evaluation.thresholds import MetricAssessment, evaluate_collection
from infra_monitor.domain import HealthState
from infra_monitor.persistence.database import (
    check_database,
    create_database_engine,
    create_session_factory,
    session_scope,
)
from infra_monitor.persistence.models import (
    AlertEventRecord,
    AlertRecord,
    Base,
    CollectionRunRecord,
    HostRecord,
    SystemMetricRecord,
)
from infra_monitor.persistence.repositories import persist_collection


NOW = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)
HOST = HostInfo("server-01", "Ubuntu", "24.04", "6.17", "x86_64", NOW)


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as database_session:
        yield database_session


def result(cpu_percent: float = 25.0) -> CollectionResult:
    return CollectionResult(
        collected_at=NOW,
        host=HOST,
        cpu=CpuMetrics(cpu_percent, 0.1, 0.2, 0.3, 4),
        memory=MemoryMetrics(1_000, 500, 500, 50),
        swap=SwapMetrics(0, 0, 0),
    )


def test_database_health_uses_select_one() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")

    health = check_database(engine)

    assert health.available is True
    assert health.error is None


def test_production_engine_rejects_non_postgresql_url() -> None:
    with pytest.raises(ValueError, match="must use PostgreSQL"):
        create_database_engine("sqlite:///monitor.db")


def test_session_scope_rolls_back_on_failure() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)

    with pytest.raises(RuntimeError):
        with session_scope(factory) as database_session:
            database_session.add(
                HostRecord(
                    hostname="rolled-back",
                    os_name="Linux",
                    os_version="1",
                    kernel_release="1",
                    architecture="x86_64",
                    boot_time=NOW,
                    created_at=NOW,
                    last_seen_at=NOW,
                )
            )
            raise RuntimeError("deliberate rollback")

    with Session(engine) as database_session:
        assert database_session.scalar(select(func.count()).select_from(HostRecord)) == 0


def test_persist_collection_writes_timestamped_coherent_rows(session: Session) -> None:
    collection = result(91)
    assessments = evaluate_collection(collection, load_config(environ={}).thresholds)

    run = persist_collection(
        session,
        collection,
        started_at=NOW,
        finished_at=NOW + timedelta(milliseconds=250),
        collector_version="0.1.0",
        assessments=assessments,
    )
    session.commit()

    stored = session.get(CollectionRunRecord, run.id)
    system = session.get(SystemMetricRecord, run.id)
    assert stored is not None
    # SQLite drops timezone metadata; production PostgreSQL uses TIMESTAMPTZ.
    assert stored.sampled_at.replace(tzinfo=UTC) == NOW
    assert stored.duration_ms == 250
    assert system is not None
    assert system.cpu_usage_percent == 91
    assert system.cpu_state == "critical"


def test_alert_opens_after_two_breaches_and_resolves_after_two_healthy_cycles(
    session: Session,
) -> None:
    policy = load_config(environ={}).alerting
    collection = result()
    run1 = persist_collection(
        session, collection, started_at=NOW, finished_at=NOW, collector_version="0.1.0"
    )
    session.flush()
    critical = MetricAssessment(
        "cpu_usage_percent", "host", "resource", 95.0, "%", HealthState.CRITICAL, 75, 90, "high CPU"
    )
    healthy = MetricAssessment(
        "cpu_usage_percent", "host", "resource", 10.0, "%", HealthState.OK, 75, 90, "CPU healthy"
    )

    process_assessments(
        session,
        host_id=run1.host_id,
        run_id=run1.id,
        assessed_at=NOW,
        assessments=(critical,),
        policy=policy,
    )
    alert = session.scalar(select(AlertRecord))
    assert alert is not None and alert.status == "pending"

    for index, assessment in enumerate((critical, healthy, healthy), start=2):
        at = NOW + timedelta(minutes=index)
        next_result = CollectionResult(
            collected_at=at,
            host=HOST,
            cpu=collection.cpu,
        )
        run = persist_collection(
            session, next_result, started_at=at, finished_at=at, collector_version="0.1.0"
        )
        process_assessments(
            session,
            host_id=run.host_id,
            run_id=run.id,
            assessed_at=at,
            assessments=(assessment,),
            policy=policy,
        )
        if index == 2:
            assert alert.status == "open"
        elif index == 3:
            assert alert.status == "recovering"

    assert alert.status == "resolved"
    event_types = session.scalars(select(AlertEventRecord.event_type).order_by(AlertEventRecord.id)).all()
    assert event_types == ["opened", "resolved"]


def test_percentage_recovery_requires_configured_hysteresis() -> None:
    policy = load_config(environ={}).alerting
    assessment = MetricAssessment(
        "cpu_usage_percent",
        "host",
        "resource",
        72.0,
        "%",
        HealthState.OK,
        75,
        90,
        "below warning but inside hysteresis band",
        "above",
    )

    assert _recovery_boundary_met(assessment, policy) is False
