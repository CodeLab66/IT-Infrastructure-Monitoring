"""Transactional mapping between domain collection results and relational rows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime
import json
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from infra_monitor.domain import CollectionResult, HealthState
from infra_monitor.persistence.models import (
    CollectionRunRecord,
    DiskMetricRecord,
    HostRecord,
    NetworkCheckRecord,
    ServiceCheckRecord,
    SystemMetricRecord,
)

if TYPE_CHECKING:
    from infra_monitor.evaluation.thresholds import MetricAssessment


def persist_collection(
    session: Session,
    result: CollectionResult,
    *,
    started_at: datetime,
    finished_at: datetime,
    collector_version: str,
    assessments: Sequence[MetricAssessment] = (),
) -> CollectionRunRecord:
    """Persist one coherent run and child records in the caller's transaction."""

    host = session.scalar(select(HostRecord).where(HostRecord.hostname == result.host.hostname))
    if host is None:
        host = HostRecord(
            hostname=result.host.hostname,
            os_name=result.host.os_name,
            os_version=result.host.os_version,
            kernel_release=result.host.kernel_release,
            architecture=result.host.architecture,
            boot_time=result.host.boot_time,
            created_at=result.collected_at,
            last_seen_at=result.collected_at,
        )
        session.add(host)
        session.flush()
    else:
        host.os_name = result.host.os_name
        host.os_version = result.host.os_version
        host.kernel_release = result.host.kernel_release
        host.architecture = result.host.architecture
        host.boot_time = result.host.boot_time
        host.last_seen_at = result.collected_at

    duration_ms = max(0, int((finished_at - started_at).total_seconds() * 1000))
    run = CollectionRunRecord(
        host_id=host.id,
        sampled_at=result.collected_at,
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=duration_ms,
        status=result.status.value,
        collector_version=collector_version,
        error_summary=(
            json.dumps([asdict(error) for error in result.errors], sort_keys=True)
            if result.errors
            else None
        ),
    )
    session.add(run)
    session.flush()

    states = {(item.metric_name, item.subject): item.state.value for item in assessments}
    if any((result.cpu, result.memory, result.swap, result.uptime, result.network_counters)):
        session.add(
            SystemMetricRecord(
                run_id=run.id,
                cpu_usage_percent=result.cpu.usage_percent if result.cpu else None,
                load_1=result.cpu.load_1 if result.cpu else None,
                load_5=result.cpu.load_5 if result.cpu else None,
                load_15=result.cpu.load_15 if result.cpu else None,
                logical_cpu_count=result.cpu.logical_cpu_count if result.cpu else None,
                cpu_state=states.get(("cpu_usage_percent", "host"), HealthState.UNKNOWN.value),
                load_state=states.get(("normalized_load_5", "host"), HealthState.UNKNOWN.value),
                memory_total_bytes=result.memory.total_bytes if result.memory else None,
                memory_available_bytes=result.memory.available_bytes if result.memory else None,
                memory_used_bytes=result.memory.used_bytes if result.memory else None,
                memory_usage_percent=result.memory.usage_percent if result.memory else None,
                memory_state=states.get(("memory_usage_percent", "host"), HealthState.UNKNOWN.value),
                swap_total_bytes=result.swap.total_bytes if result.swap else None,
                swap_used_bytes=result.swap.used_bytes if result.swap else None,
                swap_usage_percent=result.swap.usage_percent if result.swap else None,
                swap_state=states.get(("swap_usage_percent", "host"), HealthState.UNKNOWN.value),
                uptime_seconds=result.uptime.uptime_seconds if result.uptime else None,
                network_bytes_sent=(result.network_counters.bytes_sent if result.network_counters else None),
                network_bytes_received=(
                    result.network_counters.bytes_received if result.network_counters else None
                ),
            )
        )

    for disk in result.disks:
        session.add(
            DiskMetricRecord(
                run_id=run.id,
                mount_point=disk.mount_point,
                device=disk.device,
                total_bytes=disk.total_bytes,
                used_bytes=disk.used_bytes,
                free_bytes=disk.free_bytes,
                usage_percent=disk.usage_percent,
                usage_state=states.get(
                    ("disk_usage_percent", disk.mount_point), HealthState.UNKNOWN.value
                ),
                free_state=states.get(
                    ("disk_free_bytes", disk.mount_point), HealthState.UNKNOWN.value
                ),
            )
        )

    for service in result.services:
        session.add(
            ServiceCheckRecord(
                run_id=run.id,
                service_name=service.service_name,
                state=service.state.value,
                is_available=service.is_available,
                duration_ms=service.duration_ms,
                error=service.error,
            )
        )

    for check in result.connectivity:
        session.add(
            NetworkCheckRecord(
                run_id=run.id,
                target_name=check.target_name,
                host=check.host,
                check_type=check.check_type.value,
                port=check.port,
                is_available=check.is_available,
                latency_ms=check.latency_ms,
                duration_ms=check.duration_ms,
                error=check.error,
            )
        )

    session.flush()
    return run
