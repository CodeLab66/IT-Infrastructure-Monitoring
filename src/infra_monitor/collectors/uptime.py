"""Host identity, operating-system information, and uptime collection."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
import platform
import socket
from typing import Any

import psutil

from infra_monitor.domain import HostInfo, UptimeMetrics


class UptimeCollectionError(RuntimeError):
    """Raised when boot time or uptime cannot be determined."""

    component = "uptime"


class HostInfoCollectionError(RuntimeError):
    """Raised when stable host identity cannot be collected."""

    component = "host"


def collect_uptime(
    *,
    boot_time_provider: Callable[[], float] = psutil.boot_time,
    clock: Callable[[], datetime] | None = None,
) -> UptimeMetrics:
    """Collect UTC boot time and whole elapsed seconds."""

    now = datetime.now(UTC) if clock is None else clock()
    try:
        boot_timestamp = boot_time_provider()
        boot_time = datetime.fromtimestamp(boot_timestamp, tz=UTC)
        uptime_seconds = int((now - boot_time).total_seconds())
        return UptimeMetrics(boot_time=boot_time, uptime_seconds=uptime_seconds)
    except Exception as exc:
        raise UptimeCollectionError(
            f"uptime collection failed ({type(exc).__name__}): {exc}"
        ) from exc


def collect_host_info(
    *,
    boot_time_provider: Callable[[], float] = psutil.boot_time,
    hostname_provider: Callable[[], str] = socket.gethostname,
    os_release_provider: Callable[[], Mapping[str, str]] = platform.freedesktop_os_release,
    uname_provider: Callable[[], Any] = platform.uname,
) -> HostInfo:
    """Collect stable hostname and Linux operating-system context."""

    try:
        release = os_release_provider()
        uname = uname_provider()
        return HostInfo(
            hostname=hostname_provider(),
            os_name=release.get("NAME", "Linux"),
            os_version=release.get("VERSION_ID", release.get("VERSION", "unknown")),
            kernel_release=uname.release,
            architecture=uname.machine,
            boot_time=datetime.fromtimestamp(boot_time_provider(), tz=UTC),
        )
    except Exception as exc:
        raise HostInfoCollectionError(
            f"host information collection failed ({type(exc).__name__}): {exc}"
        ) from exc
