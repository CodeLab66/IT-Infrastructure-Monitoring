"""Opt-in PostgreSQL schema and timestamp integration test."""

from datetime import UTC, datetime
import os

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from infra_monitor.domain import CollectionResult, CpuMetrics, HostInfo
from infra_monitor.persistence.database import create_database_engine
from infra_monitor.persistence.models import Base, CollectionRunRecord
from infra_monitor.persistence.repositories import persist_collection


TEST_URL = os.environ.get("INFRA_MONITOR_TEST_DATABASE_URL")
ALLOW_RESET = os.environ.get("INFRA_MONITOR_ALLOW_TEST_SCHEMA_RESET") == "yes"


@pytest.mark.integration
@pytest.mark.skipif(
    not TEST_URL or not ALLOW_RESET,
    reason="set a dedicated test URL and INFRA_MONITOR_ALLOW_TEST_SCHEMA_RESET=yes",
)
def test_postgresql_round_trip_preserves_timezone() -> None:
    assert TEST_URL is not None
    if "test" not in TEST_URL.lower():
        pytest.fail("refusing schema reset because PostgreSQL URL does not contain 'test'")
    engine = create_database_engine(TEST_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    now = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)
    result = CollectionResult(
        collected_at=now,
        host=HostInfo("integration-host", "Linux", "test", "test", "x86_64", now),
        cpu=CpuMetrics(10, 0.1, 0.2, 0.3, 2),
    )
    with Session(engine) as session:
        persist_collection(
            session,
            result,
            started_at=now,
            finished_at=now,
            collector_version="test",
        )
        session.commit()
        stored = session.scalar(select(CollectionRunRecord))
        assert stored is not None
        assert stored.sampled_at == now
        assert stored.sampled_at.tzinfo is not None
    Base.metadata.drop_all(engine)
