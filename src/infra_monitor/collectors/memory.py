"""Physical-memory and swap collection through psutil."""

from __future__ import annotations

from typing import Any, Protocol

import psutil

from infra_monitor.domain import MemoryMetrics, SwapMetrics


class MemoryStatsProvider(Protocol):
    def virtual_memory(self) -> Any: ...

    def swap_memory(self) -> Any: ...


class MemoryCollectionError(RuntimeError):
    """Raised when memory or swap data cannot be collected safely."""

    component = "memory"


def collect_memory(
    *, provider: MemoryStatsProvider = psutil
) -> tuple[MemoryMetrics, SwapMetrics]:
    """Collect physical-memory and swap measurements from one logical sample."""

    try:
        memory = provider.virtual_memory()
        swap = provider.swap_memory()
        return (
            MemoryMetrics(
                total_bytes=memory.total,
                available_bytes=memory.available,
                used_bytes=memory.used,
                usage_percent=memory.percent,
            ),
            SwapMetrics(
                total_bytes=swap.total,
                used_bytes=swap.used,
                usage_percent=swap.percent,
            ),
        )
    except Exception as exc:
        raise MemoryCollectionError(
            f"memory collection failed ({type(exc).__name__}): {exc}"
        ) from exc
