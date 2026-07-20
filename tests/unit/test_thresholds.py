"""Tests for pure warning/critical and availability evaluation."""

from datetime import UTC, datetime

from infra_monitor.config import ThresholdRuleConfig, load_config
from infra_monitor.domain import (
    CheckType,
    CollectionResult,
    CpuMetrics,
    DiskMetrics,
    HealthState,
    HostInfo,
    MemoryMetrics,
    NetworkCheck,
    ServiceCheck,
    ServiceState,
    SwapMetrics,
)
from infra_monitor.evaluation.thresholds import evaluate_collection, evaluate_threshold


NOW = datetime(2026, 7, 20, tzinfo=UTC)
HOST = HostInfo("server", "Ubuntu", "24.04", "6.17", "x86_64", NOW)


def test_above_threshold_boundaries_are_inclusive() -> None:
    rule = ThresholdRuleConfig(75, 90, "above")

    assert evaluate_threshold(74.9, rule) is HealthState.OK
    assert evaluate_threshold(75, rule) is HealthState.WARNING
    assert evaluate_threshold(90, rule) is HealthState.CRITICAL


def test_below_threshold_boundaries_are_inclusive() -> None:
    rule = ThresholdRuleConfig(10, 5, "below")

    assert evaluate_threshold(11, rule) is HealthState.OK
    assert evaluate_threshold(10, rule) is HealthState.WARNING
    assert evaluate_threshold(5, rule) is HealthState.CRITICAL


def test_collection_evaluates_resources_services_and_network() -> None:
    result = CollectionResult(
        collected_at=NOW,
        host=HOST,
        cpu=CpuMetrics(91, 1, 4, 2, 4),
        memory=MemoryMetrics(1_000, 100, 900, 90),
        swap=SwapMetrics(0, 0, 0),
        disks=(DiskMetrics("/", None, 100, 91, 4, 91),),
        services=(ServiceCheck("ssh.service", ServiceState.FAILED, 1),),
        connectivity=(
            NetworkCheck("dns", "1.1.1.1", CheckType.TCP, 53, False, None, 10, "timeout"),
        ),
    )

    items = evaluate_collection(result, load_config(environ={}).thresholds)
    states = {(item.metric_name, item.subject): item.state for item in items}

    assert states[("cpu_usage_percent", "host")] is HealthState.CRITICAL
    assert states[("normalized_load_5", "host")] is HealthState.WARNING
    assert states[("swap_usage_percent", "host")] is HealthState.UNKNOWN
    assert states[("disk_usage_percent", "/")] is HealthState.CRITICAL
    assert states[("disk_free_bytes", "/")] is HealthState.CRITICAL
    assert states[("service_available", "ssh.service")] is HealthState.CRITICAL
    assert states[("network_available", "dns")] is HealthState.CRITICAL
