"""Bounded read queries and API-ready serialization."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from infra_monitor.persistence.models import (
    AlertRecord,
    CollectionRunRecord,
    DiskMetricRecord,
    HostRecord,
    NetworkCheckRecord,
    ServiceCheckRecord,
    SystemMetricRecord,
)


SYSTEM_HISTORY_FIELDS = {
    "cpu_usage_percent": SystemMetricRecord.cpu_usage_percent,
    "load_1": SystemMetricRecord.load_1,
    "load_5": SystemMetricRecord.load_5,
    "load_15": SystemMetricRecord.load_15,
    "memory_usage_percent": SystemMetricRecord.memory_usage_percent,
    "swap_usage_percent": SystemMetricRecord.swap_usage_percent,
    "uptime_seconds": SystemMetricRecord.uptime_seconds,
    "network_bytes_sent": SystemMetricRecord.network_bytes_sent,
    "network_bytes_received": SystemMetricRecord.network_bytes_received,
}
DISK_HISTORY_FIELDS = {
    "disk_usage_percent": DiskMetricRecord.usage_percent,
    "disk_free_bytes": DiskMetricRecord.free_bytes,
}


def get_current_snapshot(session: Session) -> dict[str, Any] | None:
    run = session.scalar(select(CollectionRunRecord).order_by(CollectionRunRecord.sampled_at.desc()).limit(1))
    if run is None:
        return None
    host = session.get(HostRecord, run.host_id)
    system = session.get(SystemMetricRecord, run.id)
    disks = session.scalars(
        select(DiskMetricRecord).where(DiskMetricRecord.run_id == run.id).order_by(DiskMetricRecord.mount_point)
    ).all()
    return {
        "run_id": run.id,
        "sampled_at": _timestamp(run.sampled_at),
        "run_status": run.status,
        "collection_duration_ms": run.duration_ms,
        "collector_version": run.collector_version,
        "errors": run.error_summary,
        "host": (
            {
                "hostname": host.hostname,
                "os_name": host.os_name,
                "os_version": host.os_version,
                "kernel_release": host.kernel_release,
                "architecture": host.architecture,
                "boot_time": _timestamp(host.boot_time),
            }
            if host
            else None
        ),
        "cpu": (
            {
                "usage_percent": system.cpu_usage_percent,
                "load_1": system.load_1,
                "load_5": system.load_5,
                "load_15": system.load_15,
                "logical_cpu_count": system.logical_cpu_count,
                "normalized_load_5": (
                    system.load_5 / system.logical_cpu_count
                    if system.load_5 is not None and system.logical_cpu_count
                    else None
                ),
                "usage_state": system.cpu_state,
                "load_state": system.load_state,
            }
            if system and system.cpu_usage_percent is not None
            else None
        ),
        "memory": (
            {
                "total_bytes": system.memory_total_bytes,
                "available_bytes": system.memory_available_bytes,
                "used_bytes": system.memory_used_bytes,
                "usage_percent": system.memory_usage_percent,
                "state": system.memory_state,
            }
            if system and system.memory_total_bytes is not None
            else None
        ),
        "swap": (
            {
                "total_bytes": system.swap_total_bytes,
                "used_bytes": system.swap_used_bytes,
                "usage_percent": system.swap_usage_percent,
                "state": system.swap_state,
            }
            if system and system.swap_total_bytes is not None
            else None
        ),
        "uptime_seconds": system.uptime_seconds if system else None,
        "network_counters": (
            {
                "bytes_sent": system.network_bytes_sent,
                "bytes_received": system.network_bytes_received,
            }
            if system and system.network_bytes_sent is not None
            else None
        ),
        "disks": [
            {
                "mount_point": disk.mount_point,
                "device": disk.device,
                "total_bytes": disk.total_bytes,
                "used_bytes": disk.used_bytes,
                "free_bytes": disk.free_bytes,
                "usage_percent": disk.usage_percent,
                "usage_state": disk.usage_state,
                "free_state": disk.free_state,
            }
            for disk in disks
        ],
    }


def get_metric_history(
    session: Session,
    metric: str,
    *,
    from_time: datetime,
    to_time: datetime,
    limit: int,
    subject: str | None = None,
) -> list[dict[str, Any]]:
    _bounded_limit(limit)
    if metric == "normalized_load_5":
        rows = session.execute(
            select(CollectionRunRecord.sampled_at, SystemMetricRecord.load_5, SystemMetricRecord.logical_cpu_count)
            .join(SystemMetricRecord, SystemMetricRecord.run_id == CollectionRunRecord.id)
            .where(CollectionRunRecord.sampled_at.between(from_time, to_time))
            .order_by(CollectionRunRecord.sampled_at.desc())
            .limit(limit)
        ).all()
        return list(
            reversed(
                [
                    {"sampled_at": _timestamp(at), "value": load / count}
                    for at, load, count in rows
                    if load is not None and count
                ]
            )
        )
    if metric in SYSTEM_HISTORY_FIELDS:
        column = SYSTEM_HISTORY_FIELDS[metric]
        rows = session.execute(
            select(CollectionRunRecord.sampled_at, column)
            .join(SystemMetricRecord, SystemMetricRecord.run_id == CollectionRunRecord.id)
            .where(CollectionRunRecord.sampled_at.between(from_time, to_time), column.is_not(None))
            .order_by(CollectionRunRecord.sampled_at.desc())
            .limit(limit)
        ).all()
    elif metric in DISK_HISTORY_FIELDS:
        column = DISK_HISTORY_FIELDS[metric]
        if not subject:
            raise ValueError("subject mount point is required for disk history")
        rows = session.execute(
            select(CollectionRunRecord.sampled_at, column)
            .join(DiskMetricRecord, DiskMetricRecord.run_id == CollectionRunRecord.id)
            .where(
                CollectionRunRecord.sampled_at.between(from_time, to_time),
                DiskMetricRecord.mount_point == subject,
            )
            .order_by(CollectionRunRecord.sampled_at.desc())
            .limit(limit)
        ).all()
    else:
        raise ValueError(f"unsupported history metric: {metric}")
    return list(reversed([{"sampled_at": _timestamp(at), "value": value} for at, value in rows]))


def get_current_services(session: Session) -> list[dict[str, Any]]:
    ranked = (
        select(
            ServiceCheckRecord.service_name,
            ServiceCheckRecord.state,
            ServiceCheckRecord.is_available,
            ServiceCheckRecord.duration_ms,
            ServiceCheckRecord.error,
            CollectionRunRecord.sampled_at,
            func.row_number()
            .over(
                partition_by=ServiceCheckRecord.service_name,
                order_by=(CollectionRunRecord.sampled_at.desc(), ServiceCheckRecord.id.desc()),
            )
            .label("position"),
        )
        .join(CollectionRunRecord, CollectionRunRecord.id == ServiceCheckRecord.run_id)
        .subquery()
    )
    rows = session.execute(
        select(ranked).where(ranked.c.position == 1).order_by(ranked.c.service_name)
    ).mappings()
    return [
        {
            "service_name": row["service_name"],
            "state": row["state"],
            "is_available": row["is_available"],
            "duration_ms": row["duration_ms"],
            "error": row["error"],
            "sampled_at": _timestamp(row["sampled_at"]),
        }
        for row in rows
    ]


def get_current_connectivity(session: Session) -> list[dict[str, Any]]:
    ranked = (
        select(
            NetworkCheckRecord.target_name,
            NetworkCheckRecord.host,
            NetworkCheckRecord.check_type,
            NetworkCheckRecord.port,
            NetworkCheckRecord.is_available,
            NetworkCheckRecord.latency_ms,
            NetworkCheckRecord.duration_ms,
            NetworkCheckRecord.error,
            CollectionRunRecord.sampled_at,
            func.row_number()
            .over(
                partition_by=NetworkCheckRecord.target_name,
                order_by=(CollectionRunRecord.sampled_at.desc(), NetworkCheckRecord.id.desc()),
            )
            .label("position"),
        )
        .join(CollectionRunRecord, CollectionRunRecord.id == NetworkCheckRecord.run_id)
        .subquery()
    )
    rows = session.execute(
        select(ranked).where(ranked.c.position == 1).order_by(ranked.c.target_name)
    ).mappings()
    return [
        {
            "target_name": row["target_name"],
            "host": row["host"],
            "check_type": row["check_type"],
            "port": row["port"],
            "is_available": row["is_available"],
            "latency_ms": row["latency_ms"],
            "duration_ms": row["duration_ms"],
            "error": row["error"],
            "sampled_at": _timestamp(row["sampled_at"]),
        }
        for row in rows
    ]


def get_check_history(
    session: Session,
    kind: str,
    name: str,
    *,
    from_time: datetime,
    to_time: datetime,
    limit: int,
) -> list[dict[str, Any]]:
    _bounded_limit(limit)
    if kind == "service":
        rows = session.execute(
            select(CollectionRunRecord.sampled_at, ServiceCheckRecord.state, ServiceCheckRecord.is_available)
            .join(ServiceCheckRecord, ServiceCheckRecord.run_id == CollectionRunRecord.id)
            .where(
                CollectionRunRecord.sampled_at.between(from_time, to_time),
                ServiceCheckRecord.service_name == name,
            )
            .order_by(CollectionRunRecord.sampled_at.desc())
            .limit(limit)
        ).all()
        return list(reversed([{"sampled_at": _timestamp(at), "state": state, "is_available": available} for at, state, available in rows]))
    if kind == "network":
        rows = session.execute(
            select(CollectionRunRecord.sampled_at, NetworkCheckRecord.is_available, NetworkCheckRecord.latency_ms, NetworkCheckRecord.error)
            .join(NetworkCheckRecord, NetworkCheckRecord.run_id == CollectionRunRecord.id)
            .where(
                CollectionRunRecord.sampled_at.between(from_time, to_time),
                NetworkCheckRecord.target_name == name,
            )
            .order_by(CollectionRunRecord.sampled_at.desc())
            .limit(limit)
        ).all()
        return list(reversed([{"sampled_at": _timestamp(at), "is_available": available, "latency_ms": latency, "error": error} for at, available, latency, error in rows]))
    raise ValueError("kind must be service or network")


def get_alerts(
    session: Session,
    *,
    status: str | None = None,
    severity: str | None = None,
    category: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    _bounded_limit(limit)
    statement = select(AlertRecord)
    if status:
        statement = statement.where(AlertRecord.status == status)
    if severity:
        statement = statement.where(AlertRecord.severity == severity)
    if category:
        statement = statement.where(AlertRecord.category == category)
    rows = session.scalars(statement.order_by(AlertRecord.last_seen_at.desc()).limit(limit)).all()
    return [
        {
            "id": alert.id,
            "category": alert.category,
            "subject": alert.subject,
            "severity": alert.severity,
            "status": alert.status,
            "rule_name": alert.rule_name,
            "current_value": alert.current_value,
            "threshold_value": alert.threshold_value,
            "opened_at": _timestamp(alert.opened_at),
            "last_seen_at": _timestamp(alert.last_seen_at),
            "resolved_at": _timestamp(alert.resolved_at) if alert.resolved_at else None,
            "message": alert.message,
        }
        for alert in rows
    ]


def get_agent_observation(session: Session) -> dict[str, Any] | None:
    latest = session.execute(
        select(CollectionRunRecord.sampled_at, CollectionRunRecord.status)
        .order_by(CollectionRunRecord.sampled_at.desc())
        .limit(1)
    ).one_or_none()
    if latest is None:
        return None
    last_success = session.scalar(
        select(CollectionRunRecord.sampled_at)
        .where(CollectionRunRecord.status == "success")
        .order_by(CollectionRunRecord.sampled_at.desc())
        .limit(1)
    )
    return {
        "last_run_at": latest.sampled_at,
        "last_run_status": latest.status,
        "last_success_at": last_success,
    }


def _timestamp(value: datetime) -> str:
    aware = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _bounded_limit(limit: int) -> None:
    if not 1 <= limit <= 10_000:
        raise ValueError("limit must be between 1 and 10000")
