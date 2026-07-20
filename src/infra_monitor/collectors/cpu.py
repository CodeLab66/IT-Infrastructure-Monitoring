"""CPU usage and Linux load-average collection through psutil."""

from __future__ import annotations

from math import isfinite
from typing import Protocol

import psutil

from infra_monitor.domain import CpuMetrics


MIN_SAMPLE_INTERVAL_SECONDS = 0.1
MAX_SAMPLE_INTERVAL_SECONDS = 5.0


class CpuStatsProvider(Protocol):
    """The small psutil surface used by the CPU collector."""

    def cpu_percent(self, interval: float | None = None, percpu: bool = False) -> float: ...

    def getloadavg(self) -> tuple[float, float, float]: ...

    def cpu_count(self, logical: bool = True) -> int | None: ...


class CpuCollectionError(RuntimeError):
    """Raised when the operating system cannot provide trustworthy CPU data."""

    component = "cpu"


def collect_cpu(
    sample_interval_seconds: float,
    *,
    provider: CpuStatsProvider = psutil,
) -> CpuMetrics:
    """Collect one host-wide CPU sample and its 1/5/15-minute load context."""

    interval = _validated_sample_interval(sample_interval_seconds)

    try:
        usage_percent = provider.cpu_percent(interval=interval, percpu=False)
        load_1, load_5, load_15 = provider.getloadavg()
        logical_cpu_count = provider.cpu_count(logical=True)

        if logical_cpu_count is None:
            raise ValueError("psutil could not determine the logical CPU count")

        return CpuMetrics(
            usage_percent=usage_percent,
            load_1=load_1,
            load_5=load_5,
            load_15=load_15,
            logical_cpu_count=logical_cpu_count,
        )
    except CpuCollectionError:
        raise
    except Exception as exc:
        raise CpuCollectionError(
            f"CPU collection failed ({type(exc).__name__}): {exc}"
        ) from exc


def _validated_sample_interval(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("sample_interval_seconds must be a number")

    interval = float(value)
    if not isfinite(interval) or not MIN_SAMPLE_INTERVAL_SECONDS <= interval <= MAX_SAMPLE_INTERVAL_SECONDS:
        raise ValueError(
            "sample_interval_seconds must be between "
            f"{MIN_SAMPLE_INTERVAL_SECONDS} and {MAX_SAMPLE_INTERVAL_SECONDS}"
        )
    return interval
