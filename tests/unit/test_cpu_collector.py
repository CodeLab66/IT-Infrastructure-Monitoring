"""Unit tests for the Stage 5 psutil CPU collector."""

import pytest

from infra_monitor.collectors.cpu import CpuCollectionError, collect_cpu
from infra_monitor.domain import CpuMetrics


class FakeCpuProvider:
    """Deterministic stand-in for the three psutil calls used by the collector."""

    def __init__(self) -> None:
        self.cpu_percent_calls: list[tuple[float | None, bool]] = []
        self.cpu_count_calls: list[bool] = []

    def cpu_percent(self, interval: float | None = None, percpu: bool = False) -> float:
        self.cpu_percent_calls.append((interval, percpu))
        return 37.5

    def getloadavg(self) -> tuple[float, float, float]:
        return (2.0, 4.0, 6.0)

    def cpu_count(self, logical: bool = True) -> int | None:
        self.cpu_count_calls.append(logical)
        return 4


def test_collect_cpu_returns_typed_host_wide_metrics() -> None:
    provider = FakeCpuProvider()

    result = collect_cpu(0.25, provider=provider)

    assert result == CpuMetrics(37.5, 2.0, 4.0, 6.0, 4)
    assert result.normalized_load_5 == 1.0
    assert provider.cpu_percent_calls == [(0.25, False)]
    assert provider.cpu_count_calls == [True]


def test_integer_sample_interval_is_normalized_to_float() -> None:
    provider = FakeCpuProvider()

    collect_cpu(1, provider=provider)

    assert provider.cpu_percent_calls == [(1.0, False)]


@pytest.mark.parametrize("interval", [0.0, 5.1, float("inf"), float("nan")])
def test_out_of_range_sample_interval_is_rejected(interval: float) -> None:
    provider = FakeCpuProvider()

    with pytest.raises(ValueError, match="must be between"):
        collect_cpu(interval, provider=provider)

    assert provider.cpu_percent_calls == []


@pytest.mark.parametrize("interval", [True, "0.5", None])
def test_non_numeric_sample_interval_is_rejected(interval: object) -> None:
    with pytest.raises(TypeError, match="must be a number"):
        collect_cpu(interval, provider=FakeCpuProvider())  # type: ignore[arg-type]


def test_provider_exception_is_normalized_and_preserves_cause() -> None:
    class FailingProvider(FakeCpuProvider):
        def cpu_percent(self, interval: float | None = None, percpu: bool = False) -> float:
            raise PermissionError("CPU statistics are not readable")

    with pytest.raises(CpuCollectionError, match="PermissionError") as exc_info:
        collect_cpu(0.1, provider=FailingProvider())

    assert isinstance(exc_info.value.__cause__, PermissionError)
    assert exc_info.value.component == "cpu"


def test_missing_logical_cpu_count_is_a_collection_failure() -> None:
    class MissingCountProvider(FakeCpuProvider):
        def cpu_count(self, logical: bool = True) -> int | None:
            return None

    with pytest.raises(CpuCollectionError, match="could not determine the logical CPU count"):
        collect_cpu(0.1, provider=MissingCountProvider())


def test_invalid_provider_value_is_rejected_by_domain_model() -> None:
    class InvalidUsageProvider(FakeCpuProvider):
        def cpu_percent(self, interval: float | None = None, percpu: bool = False) -> float:
            return 125.0

    with pytest.raises(CpuCollectionError, match="usage_percent must be between 0 and 100"):
        collect_cpu(0.1, provider=InvalidUsageProvider())
