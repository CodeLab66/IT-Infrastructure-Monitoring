"""Filesystem-capacity collection through psutil."""

from __future__ import annotations

from typing import Any, Protocol

import psutil

from infra_monitor.domain import DiskMetrics


class DiskStatsProvider(Protocol):
    def disk_usage(self, path: str) -> Any: ...

    def disk_partitions(self, all: bool = False) -> list[Any]: ...


class DiskCollectionError(RuntimeError):
    """Raised when a configured filesystem cannot be measured."""

    component = "disk"


def collect_disk(mount_point: str, *, provider: DiskStatsProvider = psutil) -> DiskMetrics:
    """Collect capacity for one configured absolute mount point."""

    try:
        usage = provider.disk_usage(mount_point)
        device = _find_device(mount_point, provider)
        return DiskMetrics(
            mount_point=mount_point,
            device=device,
            total_bytes=usage.total,
            used_bytes=usage.used,
            free_bytes=usage.free,
            usage_percent=usage.percent,
        )
    except Exception as exc:
        raise DiskCollectionError(
            f"disk collection failed for {mount_point!r} ({type(exc).__name__}): {exc}"
        ) from exc


def _find_device(mount_point: str, provider: DiskStatsProvider) -> str | None:
    try:
        partitions = provider.disk_partitions(all=True)
    except (OSError, RuntimeError):
        return None
    return next(
        (partition.device for partition in partitions if partition.mountpoint == mount_point),
        None,
    )
