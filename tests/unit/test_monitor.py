"""Tests for the collect/evaluate/persist application service."""

from datetime import UTC, datetime

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

import infra_monitor.monitor as monitor
from infra_monitor.config import load_config
from infra_monitor.domain import CollectionResult, CpuMetrics, HostInfo
from infra_monitor.persistence.database import create_session_factory
from infra_monitor.persistence.models import Base, CollectionRunRecord


NOW = datetime(2026, 7, 20, tzinfo=UTC)


def test_run_persisted_cycle_writes_one_run(monkeypatch) -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    result = CollectionResult(
        collected_at=NOW,
        host=HostInfo("server", "Ubuntu", "24.04", "6.17", "x86_64", NOW),
        cpu=CpuMetrics(25, 0.1, 0.2, 0.3, 4),
    )
    monkeypatch.setattr(monitor, "collect_once", lambda config: result)

    outcome = monitor.run_persisted_cycle(load_config(environ={}), factory)

    assert outcome.run_id == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(CollectionRunRecord)) == 1
