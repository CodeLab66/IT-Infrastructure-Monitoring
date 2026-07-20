"""Tests for unified collection and non-overlapping scheduling."""

from datetime import UTC, datetime

import pytest

import infra_monitor.agent as agent
from infra_monitor.config import load_config
from infra_monitor.domain import (
    CheckType,
    CpuMetrics,
    DiskMetrics,
    HostInfo,
    MemoryMetrics,
    NetworkCheck,
    NetworkCounters,
    RunStatus,
    ServiceCheck,
    ServiceState,
    SwapMetrics,
    UptimeMetrics,
)


NOW = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)
HOST = HostInfo("server-01", "Ubuntu", "24.04", "6.17", "x86_64", NOW)


def _patch_successful_collectors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent, "collect_host_info", lambda: HOST)
    monkeypatch.setattr(agent, "collect_cpu", lambda interval: CpuMetrics(10.0, 0.1, 0.2, 0.3, 4))
    monkeypatch.setattr(
        agent,
        "collect_memory",
        lambda: (MemoryMetrics(1_000, 500, 500, 50.0), SwapMetrics(0, 0, 0.0)),
    )
    monkeypatch.setattr(agent, "collect_uptime", lambda: UptimeMetrics(NOW, 100))
    monkeypatch.setattr(agent, "collect_disk", lambda mount: DiskMetrics(mount, None, 1_000, 500, 500, 50.0))
    monkeypatch.setattr(agent, "collect_service", lambda name: ServiceCheck(name, ServiceState.ACTIVE, 1))
    monkeypatch.setattr(agent, "collect_network_target", lambda target: NetworkCheck(target.name, target.host, CheckType(target.check_type), target.port, True, 1.0, 1))
    monkeypatch.setattr(agent, "collect_network_counters", lambda: NetworkCounters(100, 200))


def test_collect_once_returns_successful_typed_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_successful_collectors(monkeypatch)
    config = load_config(environ={})

    result = agent.collect_once(config, clock=lambda: NOW)

    assert result.status is RunStatus.SUCCESS
    assert result.collected_at == NOW
    assert result.cpu is not None
    assert len(result.disks) == 1
    assert len(result.services) == 2
    assert len(result.connectivity) == 1


def test_one_collector_failure_produces_partial_cycle(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_successful_collectors(monkeypatch)
    monkeypatch.setattr(agent, "collect_disk", lambda mount: (_ for _ in ()).throw(PermissionError(mount)))
    config = load_config(environ={})

    result = agent.collect_once(config, clock=lambda: NOW)

    assert result.status is RunStatus.PARTIAL
    assert result.cpu is not None
    assert result.disks == ()
    assert result.errors[0].component == "disk:/"
    assert result.errors[0].error_type == "PermissionError"


def test_missing_host_identity_is_fatal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent, "collect_host_info", lambda: (_ for _ in ()).throw(OSError("no hostname")))

    with pytest.raises(agent.AgentCollectionError, match="host identity"):
        agent.collect_once(load_config(environ={}), clock=lambda: NOW)


def test_loop_waits_only_for_remaining_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    config = load_config(environ={"INFRA_MONITOR_COLLECTION_INTERVAL_SECONDS": "10"})
    _patch_successful_collectors(monkeypatch)
    monotonic_values = iter((100.0, 103.5))
    sleeps: list[float] = []
    stop_values = iter((False, False, True))

    agent.run_collection_loop(
        config,
        lambda result: None,
        should_stop=lambda: next(stop_values),
        sleeper=sleeps.append,
        monotonic=lambda: next(monotonic_values),
    )

    assert sleeps == [6.5]
