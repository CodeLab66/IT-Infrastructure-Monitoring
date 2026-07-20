"""Flask API, dashboard, chart asset, and health endpoint tests."""

from datetime import UTC, datetime, timedelta

import pytest
from flask import Flask
from sqlalchemy import create_engine

from infra_monitor.config import load_config
from infra_monitor.domain import (
    CheckType,
    CollectionResult,
    CollectorError,
    CpuMetrics,
    DiskMetrics,
    HostInfo,
    MemoryMetrics,
    NetworkCheck,
    ServiceCheck,
    ServiceState,
    SwapMetrics,
    UptimeMetrics,
)
from infra_monitor.evaluation.thresholds import evaluate_collection
from infra_monitor.persistence.database import create_session_factory, session_scope
from infra_monitor.persistence.models import Base
from infra_monitor.persistence.repositories import persist_collection
from infra_monitor.web.app import create_app


NOW = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)


@pytest.fixture
def web_app() -> Flask:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    config = load_config(environ={})
    result = CollectionResult(
        collected_at=NOW,
        host=HostInfo("server-01", "Ubuntu", "24.04", "6.17", "x86_64", NOW),
        cpu=CpuMetrics(25, 0.1, 0.2, 0.3, 4),
        memory=MemoryMetrics(1_000, 500, 500, 50),
        swap=SwapMetrics(0, 0, 0),
        uptime=UptimeMetrics(NOW - timedelta(days=1), 86_400),
        disks=(DiskMetrics("/", "/dev/vda1", 1_000, 500, 500, 50),),
        services=(ServiceCheck("ssh.service", ServiceState.ACTIVE, 2),),
        connectivity=(
            NetworkCheck("dns", "1.1.1.1", CheckType.TCP, 53, True, 4.0, 4),
        ),
    )
    assessments = evaluate_collection(result, config.thresholds)
    with session_scope(factory) as session:
        persist_collection(
            session,
            result,
            started_at=NOW,
            finished_at=NOW + timedelta(milliseconds=20),
            collector_version="0.1.0",
            assessments=assessments,
        )
    app = create_app(config, engine, factory)
    app.config["TESTING"] = True
    app.extensions["monitor_clock"] = lambda: NOW + timedelta(seconds=30)
    return app


def test_current_metrics_and_history(web_app: Flask) -> None:
    client = web_app.test_client()

    current = client.get("/api/v1/metrics/current")
    history = client.get("/api/v1/metrics/history?metric=cpu_usage_percent")

    assert current.status_code == 200
    assert current.json["data"]["cpu"]["usage_percent"] == 25
    assert current.json["data"]["stale"] is False
    assert history.status_code == 200
    assert history.json["data"][0]["value"] == 25
    assert current.headers["X-Content-Type-Options"] == "nosniff"


def test_service_and_connectivity_panels_have_current_data(web_app: Flask) -> None:
    client = web_app.test_client()

    services = client.get("/api/v1/services/current").json["data"]
    network = client.get("/api/v1/connectivity/current").json["data"]

    assert services[0]["service_name"] == "ssh.service"
    assert services[0]["is_available"] is True
    assert network[0]["target_name"] == "dns"
    assert network[0]["latency_ms"] == 4


def test_invalid_history_query_has_standard_error(web_app: Flask) -> None:
    response = web_app.test_client().get("/api/v1/metrics/history?metric=not_real")

    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_query_parameter"
    assert response.json["error"]["request_id"]


def test_dashboard_and_local_chart_asset_render(web_app: Flask) -> None:
    client = web_app.test_client()

    page = client.get("/")
    script = client.get("/static/dashboard.js")

    assert page.status_code == 200
    assert b"Linux Infrastructure Monitor" in page.data
    assert b"cpu-chart" in page.data
    assert script.status_code == 200
    assert b"drawChart" in script.data


def test_health_is_ready_for_recent_agent_data(web_app: Flask) -> None:
    response = web_app.test_client().get("/health")

    assert response.status_code == 200
    assert response.json["status"] == "ok"
    assert response.json["components"]["database"]["state"] == "ok"
    assert response.json["components"]["agent"]["state"] == "ok"


def test_health_is_critical_when_agent_data_is_too_old(web_app: Flask) -> None:
    web_app.extensions["monitor_clock"] = lambda: NOW + timedelta(seconds=181)

    response = web_app.test_client().get("/health")

    assert response.status_code == 503
    assert response.json["components"]["agent"]["state"] == "critical"


def test_no_data_is_not_reported_as_healthy() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    config = load_config(environ={})
    app = create_app(config, engine, create_session_factory(engine))
    app.config["TESTING"] = True
    client = app.test_client()

    assert client.get("/api/v1/metrics/current").status_code == 404
    assert client.get("/health").status_code == 503


def test_recent_failed_run_is_not_reported_as_healthy() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = create_session_factory(engine)
    config = load_config(environ={})
    failed = CollectionResult(
        collected_at=NOW,
        host=HostInfo("failed-host", "Ubuntu", "24.04", "6.17", "x86_64", NOW),
        errors=(CollectorError("cpu", "OSError", "procfs unavailable"),),
    )
    with session_scope(factory) as session:
        persist_collection(
            session,
            failed,
            started_at=NOW,
            finished_at=NOW,
            collector_version="0.1.0",
        )
    app = create_app(config, engine, factory)
    app.config["TESTING"] = True
    app.extensions["monitor_clock"] = lambda: NOW + timedelta(seconds=10)

    response = app.test_client().get("/health")

    assert response.status_code == 503
    assert response.json["components"]["agent"]["state"] == "critical"
    assert response.json["components"]["agent"]["last_run_status"] == "failed"
