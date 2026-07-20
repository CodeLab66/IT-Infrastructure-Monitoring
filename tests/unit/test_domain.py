"""Unit tests for immutable Stage 4 metric and check models."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime

import pytest

from infra_monitor.domain import (
    CheckType,
    CollectionResult,
    CollectorError,
    CpuMetrics,
    DiskMetrics,
    HealthState,
    HostInfo,
    MemoryMetrics,
    NetworkCheck,
    RunStatus,
    ServiceCheck,
    ServiceState,
    SwapMetrics,
    UptimeMetrics,
)


NOW = datetime(2026, 7, 20, 12, 0, tzinfo=UTC)
BOOT_TIME = datetime(2026, 7, 16, 12, 0, tzinfo=UTC)


@pytest.fixture
def host() -> HostInfo:
    return HostInfo(
        hostname="server-01",
        os_name="Ubuntu",
        os_version="24.04",
        kernel_release="6.17.0",
        architecture="x86_64",
        boot_time=BOOT_TIME,
    )


@pytest.fixture
def cpu() -> CpuMetrics:
    return CpuMetrics(
        usage_percent=25.0,
        load_1=2.0,
        load_5=4.0,
        load_15=6.0,
        logical_cpu_count=4,
    )


def test_cpu_load_is_normalized_by_logical_cpu_count(cpu: CpuMetrics) -> None:
    assert cpu.normalized_load_1 == 0.5
    assert cpu.normalized_load_5 == 1.0
    assert cpu.normalized_load_15 == 1.5


@pytest.mark.parametrize("usage_percent", [-0.1, 100.1, float("inf"), float("nan")])
def test_invalid_cpu_percentage_is_rejected(usage_percent: float) -> None:
    with pytest.raises(ValueError, match="usage_percent"):
        CpuMetrics(usage_percent, 0.1, 0.1, 0.1, 4)


def test_memory_values_cannot_exceed_total_capacity() -> None:
    with pytest.raises(ValueError, match="used_bytes cannot exceed total_bytes"):
        MemoryMetrics(
            total_bytes=1_000,
            available_bytes=100,
            used_bytes=1_001,
            usage_percent=90.0,
        )


def test_zero_swap_is_valid_and_explicitly_not_configured() -> None:
    swap = SwapMetrics(total_bytes=0, used_bytes=0, usage_percent=0.0)

    assert swap.is_configured is False


def test_zero_swap_cannot_report_nonzero_usage() -> None:
    with pytest.raises(ValueError, match="must be zero when swap is not configured"):
        SwapMetrics(total_bytes=0, used_bytes=0, usage_percent=5.0)


def test_disk_mount_point_must_be_absolute() -> None:
    with pytest.raises(ValueError, match="absolute POSIX path"):
        DiskMetrics("relative/path", "/dev/sda1", 1_000, 500, 500, 50.0)


def test_timestamps_must_be_timezone_aware() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        UptimeMetrics(boot_time=datetime(2026, 7, 20, 12, 0), uptime_seconds=60)


def test_active_service_is_derived_as_available() -> None:
    active = ServiceCheck("ssh.service", ServiceState.ACTIVE, duration_ms=4)
    failed = ServiceCheck("postgresql.service", ServiceState.FAILED, duration_ms=7)

    assert active.is_available is True
    assert failed.is_available is False


def test_unavailable_network_check_requires_failure_detail() -> None:
    with pytest.raises(ValueError, match="must explain its error"):
        NetworkCheck(
            target_name="database",
            host="db.example.test",
            check_type=CheckType.TCP,
            port=5432,
            is_available=False,
            latency_ms=None,
            duration_ms=2_000,
        )


def test_tcp_network_check_requires_a_valid_port() -> None:
    with pytest.raises(ValueError, match="port is required"):
        NetworkCheck(
            target_name="database",
            host="db.example.test",
            check_type=CheckType.TCP,
            port=None,
            is_available=True,
            latency_ms=3.2,
            duration_ms=4,
        )


def test_collection_status_is_derived_from_measurements_and_errors(
    host: HostInfo, cpu: CpuMetrics
) -> None:
    error = CollectorError("disk", "PermissionError", "mount point is not readable")

    successful = CollectionResult(collected_at=NOW, host=host, cpu=cpu)
    partial = CollectionResult(collected_at=NOW, host=host, cpu=cpu, errors=(error,))
    failed = CollectionResult(collected_at=NOW, host=host, errors=(error,))

    assert successful.status is RunStatus.SUCCESS
    assert partial.status is RunStatus.PARTIAL
    assert failed.status is RunStatus.FAILED


def test_empty_collection_result_is_rejected(host: HostInfo) -> None:
    with pytest.raises(ValueError, match="must contain measurements or errors"):
        CollectionResult(collected_at=NOW, host=host)


def test_collection_children_must_be_immutable_tuples(host: HostInfo) -> None:
    with pytest.raises(TypeError, match="disks must be a tuple"):
        CollectionResult(collected_at=NOW, host=host, disks=[])  # type: ignore[arg-type]


def test_metric_models_are_immutable(cpu: CpuMetrics) -> None:
    with pytest.raises(FrozenInstanceError):
        cpu.usage_percent = 90.0  # type: ignore[misc]


def test_health_state_includes_unknown_and_stale() -> None:
    assert HealthState.UNKNOWN.value == "unknown"
    assert HealthState.STALE.value == "stale"
