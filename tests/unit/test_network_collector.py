"""Tests for connectivity and optional network-counter collection."""

from types import SimpleNamespace

import pytest

from infra_monitor.collectors.network import (
    NetworkCollectionError,
    collect_network_counters,
    collect_network_target,
)
from infra_monitor.config import NetworkTargetConfig


class FakeConnection:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def tcp_target() -> NetworkTargetConfig:
    return NetworkTargetConfig("database", "127.0.0.1", "tcp", 5432, 1.0)


def test_successful_tcp_connection_records_latency() -> None:
    connection = FakeConnection()
    values = iter((1.0, 1.025))

    result = collect_network_target(
        tcp_target(),
        tcp_connector=lambda address, timeout: connection,
        clock=lambda: next(values),
    )

    assert result.is_available is True
    assert result.duration_ms == 24
    assert result.latency_ms == 24.0
    assert connection.closed is True


def test_refused_tcp_connection_is_unavailable_data() -> None:
    values = iter((1.0, 1.01))

    def refuse(address: tuple[str, int], timeout: float) -> FakeConnection:
        raise ConnectionRefusedError("connection refused")

    result = collect_network_target(tcp_target(), tcp_connector=refuse, clock=lambda: next(values))

    assert result.is_available is False
    assert "ConnectionRefusedError" in (result.error or "")


def test_network_counters_are_cumulative_bytes() -> None:
    provider = SimpleNamespace(
        net_io_counters=lambda: SimpleNamespace(bytes_sent=1_000, bytes_recv=2_000)
    )

    result = collect_network_counters(provider=provider)

    assert result.bytes_sent == 1_000
    assert result.bytes_received == 2_000


def test_missing_network_counter_data_is_normalized() -> None:
    provider = SimpleNamespace(net_io_counters=lambda: None)

    with pytest.raises(NetworkCollectionError, match="returned no network counters"):
        collect_network_counters(provider=provider)
