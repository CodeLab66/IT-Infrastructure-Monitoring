"""TCP, DNS, ICMP, and cumulative network-counter collection."""

from __future__ import annotations

from collections.abc import Callable
from math import ceil
import socket
import subprocess
import time
from typing import Any, Protocol

import psutil

from infra_monitor.config import NetworkTargetConfig
from infra_monitor.domain import CheckType, NetworkCheck, NetworkCounters


class NetworkStatsProvider(Protocol):
    def net_io_counters(self) -> Any: ...


class NetworkCollectionError(RuntimeError):
    """Raised when the checking mechanism itself cannot operate."""

    component = "network"


def collect_network_counters(*, provider: NetworkStatsProvider = psutil) -> NetworkCounters:
    """Collect cumulative host bytes sent and received since boot."""

    try:
        counters = provider.net_io_counters()
        if counters is None:
            raise ValueError("psutil returned no network counters")
        return NetworkCounters(bytes_sent=counters.bytes_sent, bytes_received=counters.bytes_recv)
    except Exception as exc:
        raise NetworkCollectionError(
            f"network counter collection failed ({type(exc).__name__}): {exc}"
        ) from exc


def collect_network_target(
    target: NetworkTargetConfig,
    *,
    tcp_connector: Callable[..., Any] = socket.create_connection,
    runner: Callable[..., Any] = subprocess.run,
    clock: Callable[[], float] = time.perf_counter,
) -> NetworkCheck:
    """Execute one configured, timeout-bounded availability check."""

    started = clock()
    try:
        if target.check_type == CheckType.TCP.value:
            connection = tcp_connector((target.host, target.port), timeout=target.timeout_seconds)
            connection.close()
        elif target.check_type == CheckType.DNS.value:
            completed = runner(
                ["getent", "ahosts", "--", target.host],
                capture_output=True,
                text=True,
                timeout=target.timeout_seconds,
                check=False,
            )
            if completed.returncode != 0:
                detail = completed.stderr.strip() or "DNS name was not resolved"
                return _network_result(target, False, started, clock, error=detail)
        elif target.check_type == CheckType.ICMP.value:
            completed = runner(
                ["ping", "-n", "-c", "1", "-W", str(ceil(target.timeout_seconds)), "--", target.host],
                capture_output=True,
                text=True,
                timeout=target.timeout_seconds + 1.0,
                check=False,
            )
            if completed.returncode != 0:
                detail = completed.stderr.strip() or completed.stdout.strip() or "no ping response"
                return _network_result(target, False, started, clock, error=detail)
        else:
            raise ValueError(f"unsupported network check type: {target.check_type}")
        return _network_result(target, True, started, clock)
    except FileNotFoundError as exc:
        raise NetworkCollectionError(
            f"network checker executable is unavailable ({type(exc).__name__}): {exc}"
        ) from exc
    except (TimeoutError, socket.timeout, socket.gaierror, ConnectionError, OSError) as exc:
        return _network_result(
            target,
            False,
            started,
            clock,
            error=f"{type(exc).__name__}: {exc}",
        )
    except subprocess.TimeoutExpired:
        return _network_result(target, False, started, clock, error="ICMP check timed out")
    except Exception as exc:
        raise NetworkCollectionError(
            f"network check failed for {target.name!r} ({type(exc).__name__}): {exc}"
        ) from exc


def _network_result(
    target: NetworkTargetConfig,
    available: bool,
    started: float,
    clock: Callable[[], float],
    *,
    error: str | None = None,
) -> NetworkCheck:
    duration_ms = max(0, int((clock() - started) * 1000))
    return NetworkCheck(
        target_name=target.name,
        host=target.host,
        check_type=CheckType(target.check_type),
        port=target.port,
        is_available=available,
        latency_ms=float(duration_ms) if available else None,
        duration_ms=duration_ms,
        error=error,
    )
