"""Tests for memory and swap collection."""

from types import SimpleNamespace

import pytest

from infra_monitor.collectors.memory import MemoryCollectionError, collect_memory


class FakeMemoryProvider:
    def virtual_memory(self) -> SimpleNamespace:
        return SimpleNamespace(total=16_000, available=6_000, used=10_000, percent=62.5)

    def swap_memory(self) -> SimpleNamespace:
        return SimpleNamespace(total=2_000, used=500, percent=25.0)


def test_collect_memory_returns_physical_and_swap_metrics() -> None:
    memory, swap = collect_memory(provider=FakeMemoryProvider())

    assert memory.total_bytes == 16_000
    assert memory.available_bytes == 6_000
    assert memory.usage_percent == 62.5
    assert swap.used_bytes == 500
    assert swap.is_configured is True


def test_zero_swap_is_not_a_collection_error() -> None:
    class ZeroSwapProvider(FakeMemoryProvider):
        def swap_memory(self) -> SimpleNamespace:
            return SimpleNamespace(total=0, used=0, percent=0.0)

    _, swap = collect_memory(provider=ZeroSwapProvider())

    assert swap.is_configured is False


def test_memory_provider_failure_is_normalized() -> None:
    class FailingProvider(FakeMemoryProvider):
        def virtual_memory(self) -> SimpleNamespace:
            raise OSError("procfs unavailable")

    with pytest.raises(MemoryCollectionError, match="procfs unavailable"):
        collect_memory(provider=FailingProvider())
