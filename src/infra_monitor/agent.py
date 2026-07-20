"""Unified one-shot and scheduled monitoring collection cycles."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import time

from infra_monitor.collectors.cpu import collect_cpu
from infra_monitor.collectors.disk import collect_disk
from infra_monitor.collectors.memory import collect_memory
from infra_monitor.collectors.network import collect_network_counters, collect_network_target
from infra_monitor.collectors.service import collect_service
from infra_monitor.collectors.uptime import collect_host_info, collect_uptime
from infra_monitor.config import AppConfig
from infra_monitor.domain import (
    CollectionResult,
    CollectorError,
    CpuMetrics,
    DiskMetrics,
    HostInfo,
    MemoryMetrics,
    NetworkCheck,
    NetworkCounters,
    ServiceCheck,
    SwapMetrics,
    UptimeMetrics,
)


class AgentCollectionError(RuntimeError):
    """Raised when a cycle cannot establish its required host identity."""


def collect_once(
    config: AppConfig,
    *,
    clock: Callable[[], datetime] | None = None,
) -> CollectionResult:
    """Collect all configured signals while preserving partial successes."""

    collected_at = datetime.now(UTC) if clock is None else clock()
    try:
        host = collect_host_info()
    except Exception as exc:
        raise AgentCollectionError(f"host identity collection failed: {exc}") from exc

    errors: list[CollectorError] = []
    cpu: CpuMetrics | None = None
    memory: MemoryMetrics | None = None
    swap: SwapMetrics | None = None
    uptime: UptimeMetrics | None = None
    network_counters: NetworkCounters | None = None
    disks: list[DiskMetrics] = []
    services: list[ServiceCheck] = []
    connectivity: list[NetworkCheck] = []

    try:
        cpu = collect_cpu(config.collector.cpu_sample_interval_seconds)
    except Exception as exc:
        errors.append(_collector_error("cpu", exc))

    try:
        memory, swap = collect_memory()
    except Exception as exc:
        errors.append(_collector_error("memory", exc))

    try:
        uptime = collect_uptime()
    except Exception as exc:
        errors.append(_collector_error("uptime", exc))

    for mount_point in config.collector.filesystems:
        try:
            disks.append(collect_disk(mount_point))
        except Exception as exc:
            errors.append(_collector_error(f"disk:{mount_point}", exc))

    for service_name in config.collector.services:
        try:
            services.append(collect_service(service_name))
        except Exception as exc:
            errors.append(_collector_error(f"service:{service_name}", exc))

    for target in config.collector.network_targets:
        try:
            connectivity.append(collect_network_target(target))
        except Exception as exc:
            errors.append(_collector_error(f"network:{target.name}", exc))

    if config.collector.include_network_counters:
        try:
            network_counters = collect_network_counters()
        except Exception as exc:
            errors.append(_collector_error("network_counters", exc))

    return CollectionResult(
        collected_at=collected_at,
        host=host,
        cpu=cpu,
        memory=memory,
        swap=swap,
        uptime=uptime,
        network_counters=network_counters,
        disks=tuple(disks),
        services=tuple(services),
        connectivity=tuple(connectivity),
        errors=tuple(errors),
    )


def run_collection_loop(
    config: AppConfig,
    handle_result: Callable[[CollectionResult], None],
    *,
    should_stop: Callable[[], bool] = lambda: False,
    sleeper: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> None:
    """Run non-overlapping cycles, measuring delay from each cycle's start."""

    while not should_stop():
        started = monotonic()
        result = collect_once(config)
        handle_result(result)
        elapsed = max(0.0, monotonic() - started)
        if should_stop():
            break
        sleeper(max(0.0, config.collector.interval_seconds - elapsed))


def _collector_error(component: str, exc: Exception) -> CollectorError:
    return CollectorError(
        component=component,
        error_type=type(exc).__name__,
        message=str(exc) or "collector failed without an error message",
    )
