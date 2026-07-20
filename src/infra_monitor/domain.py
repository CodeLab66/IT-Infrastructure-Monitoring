"""Immutable domain models shared by collectors and later application layers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import isfinite
from pathlib import PurePosixPath
from typing import Any


class HealthState(StrEnum):
    """Normalized status displayed by the API and dashboard."""

    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"
    UNKNOWN = "unknown"
    STALE = "stale"


class RunStatus(StrEnum):
    """Outcome of a unified collection cycle."""

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


class ServiceState(StrEnum):
    """Normalized states returned by the future Bash service checker."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    FAILED = "failed"
    ACTIVATING = "activating"
    DEACTIVATING = "deactivating"
    UNKNOWN = "unknown"


class CheckType(StrEnum):
    """Supported network availability strategies."""

    TCP = "tcp"
    DNS = "dns"
    ICMP = "icmp"


@dataclass(frozen=True, slots=True)
class HostInfo:
    """Identity and operating-system context for the monitored host."""

    hostname: str
    os_name: str
    os_version: str
    kernel_release: str
    architecture: str
    boot_time: datetime

    def __post_init__(self) -> None:
        for name in ("hostname", "os_name", "os_version", "kernel_release", "architecture"):
            _non_empty_text(getattr(self, name), name)
        _aware_datetime(self.boot_time, "boot_time")


@dataclass(frozen=True, slots=True)
class CpuMetrics:
    """CPU busy percentage, Linux load averages, and CPU-count context."""

    usage_percent: float
    load_1: float
    load_5: float
    load_15: float
    logical_cpu_count: int

    def __post_init__(self) -> None:
        _percentage(self.usage_percent, "usage_percent")
        _non_negative_number(self.load_1, "load_1")
        _non_negative_number(self.load_5, "load_5")
        _non_negative_number(self.load_15, "load_15")
        _positive_int(self.logical_cpu_count, "logical_cpu_count")

    @property
    def normalized_load_1(self) -> float:
        return self.load_1 / self.logical_cpu_count

    @property
    def normalized_load_5(self) -> float:
        return self.load_5 / self.logical_cpu_count

    @property
    def normalized_load_15(self) -> float:
        return self.load_15 / self.logical_cpu_count


@dataclass(frozen=True, slots=True)
class MemoryMetrics:
    """Physical-memory capacity and pressure information."""

    total_bytes: int
    available_bytes: int
    used_bytes: int
    usage_percent: float

    def __post_init__(self) -> None:
        _positive_int(self.total_bytes, "total_bytes")
        _non_negative_int(self.available_bytes, "available_bytes")
        _non_negative_int(self.used_bytes, "used_bytes")
        _not_above_total(self.available_bytes, self.total_bytes, "available_bytes")
        _not_above_total(self.used_bytes, self.total_bytes, "used_bytes")
        _percentage(self.usage_percent, "usage_percent")


@dataclass(frozen=True, slots=True)
class SwapMetrics:
    """Swap capacity and consumption, including valid zero-swap hosts."""

    total_bytes: int
    used_bytes: int
    usage_percent: float

    def __post_init__(self) -> None:
        _non_negative_int(self.total_bytes, "total_bytes")
        _non_negative_int(self.used_bytes, "used_bytes")
        _not_above_total(self.used_bytes, self.total_bytes, "used_bytes")
        _percentage(self.usage_percent, "usage_percent")
        if self.total_bytes == 0 and self.usage_percent != 0:
            raise ValueError("usage_percent must be zero when swap is not configured")

    @property
    def is_configured(self) -> bool:
        return self.total_bytes > 0


@dataclass(frozen=True, slots=True)
class DiskMetrics:
    """Capacity information for one configured Linux mount point."""

    mount_point: str
    device: str | None
    total_bytes: int
    used_bytes: int
    free_bytes: int
    usage_percent: float

    def __post_init__(self) -> None:
        _non_empty_text(self.mount_point, "mount_point")
        if not PurePosixPath(self.mount_point).is_absolute():
            raise ValueError("mount_point must be an absolute POSIX path")
        if self.device is not None:
            _non_empty_text(self.device, "device")
        _positive_int(self.total_bytes, "total_bytes")
        _non_negative_int(self.used_bytes, "used_bytes")
        _non_negative_int(self.free_bytes, "free_bytes")
        _not_above_total(self.used_bytes, self.total_bytes, "used_bytes")
        _not_above_total(self.free_bytes, self.total_bytes, "free_bytes")
        _percentage(self.usage_percent, "usage_percent")


@dataclass(frozen=True, slots=True)
class UptimeMetrics:
    """Timezone-aware boot time and derived elapsed uptime."""

    boot_time: datetime
    uptime_seconds: int

    def __post_init__(self) -> None:
        _aware_datetime(self.boot_time, "boot_time")
        _non_negative_int(self.uptime_seconds, "uptime_seconds")


@dataclass(frozen=True, slots=True)
class NetworkCounters:
    """Cumulative host network counters since boot."""

    bytes_sent: int
    bytes_received: int

    def __post_init__(self) -> None:
        _non_negative_int(self.bytes_sent, "bytes_sent")
        _non_negative_int(self.bytes_received, "bytes_received")


@dataclass(frozen=True, slots=True)
class ServiceCheck:
    """Normalized result from one Bash/systemd service check."""

    service_name: str
    state: ServiceState
    duration_ms: int
    error: str | None = None

    def __post_init__(self) -> None:
        _non_empty_text(self.service_name, "service_name")
        if not isinstance(self.state, ServiceState):
            raise TypeError("state must be a ServiceState")
        _non_negative_int(self.duration_ms, "duration_ms")
        if self.error is not None:
            _non_empty_text(self.error, "error")

    @property
    def is_available(self) -> bool:
        return self.state is ServiceState.ACTIVE


@dataclass(frozen=True, slots=True)
class NetworkCheck:
    """Availability and latency result for one configured network target."""

    target_name: str
    host: str
    check_type: CheckType
    port: int | None
    is_available: bool
    latency_ms: float | None
    duration_ms: int
    error: str | None = None

    def __post_init__(self) -> None:
        _non_empty_text(self.target_name, "target_name")
        _non_empty_text(self.host, "host")
        if not isinstance(self.check_type, CheckType):
            raise TypeError("check_type must be a CheckType")
        if self.check_type is CheckType.TCP:
            if self.port is None:
                raise ValueError("port is required for a TCP check")
            _port(self.port)
        elif self.port is not None:
            raise ValueError("port is only valid for a TCP check")
        if type(self.is_available) is not bool:
            raise TypeError("is_available must be a boolean")
        if self.latency_ms is not None:
            _non_negative_number(self.latency_ms, "latency_ms")
        _non_negative_int(self.duration_ms, "duration_ms")
        if self.error is not None:
            _non_empty_text(self.error, "error")
        if not self.is_available and self.error is None:
            raise ValueError("an unavailable network check must explain its error")


@dataclass(frozen=True, slots=True)
class CollectorError:
    """Sanitized failure from one isolated collection component."""

    component: str
    error_type: str
    message: str

    def __post_init__(self) -> None:
        _non_empty_text(self.component, "component")
        _non_empty_text(self.error_type, "error_type")
        _non_empty_text(self.message, "message")


@dataclass(frozen=True, slots=True)
class CollectionResult:
    """One coherent timestamped collection result, including partial failures."""

    collected_at: datetime
    host: HostInfo
    cpu: CpuMetrics | None = None
    memory: MemoryMetrics | None = None
    swap: SwapMetrics | None = None
    uptime: UptimeMetrics | None = None
    network_counters: NetworkCounters | None = None
    disks: tuple[DiskMetrics, ...] = ()
    services: tuple[ServiceCheck, ...] = ()
    connectivity: tuple[NetworkCheck, ...] = ()
    errors: tuple[CollectorError, ...] = ()

    def __post_init__(self) -> None:
        _aware_datetime(self.collected_at, "collected_at")
        if not isinstance(self.host, HostInfo):
            raise TypeError("host must be HostInfo")
        _optional_instance(self.cpu, CpuMetrics, "cpu")
        _optional_instance(self.memory, MemoryMetrics, "memory")
        _optional_instance(self.swap, SwapMetrics, "swap")
        _optional_instance(self.uptime, UptimeMetrics, "uptime")
        _optional_instance(self.network_counters, NetworkCounters, "network_counters")
        _tuple_of(self.disks, DiskMetrics, "disks")
        _tuple_of(self.services, ServiceCheck, "services")
        _tuple_of(self.connectivity, NetworkCheck, "connectivity")
        _tuple_of(self.errors, CollectorError, "errors")
        if not self.has_measurements and not self.errors:
            raise ValueError("a collection result must contain measurements or errors")

    @property
    def has_measurements(self) -> bool:
        return any(
            value is not None
            for value in (self.cpu, self.memory, self.swap, self.uptime, self.network_counters)
        ) or any((self.disks, self.services, self.connectivity))

    @property
    def status(self) -> RunStatus:
        if self.errors:
            return RunStatus.PARTIAL if self.has_measurements else RunStatus.FAILED
        return RunStatus.SUCCESS


def _non_empty_text(value: Any, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _non_negative_number(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")
    if not isfinite(float(value)) or value < 0:
        raise ValueError(f"{name} must be a finite non-negative number")


def _percentage(value: Any, name: str) -> None:
    _non_negative_number(value, name)
    if value > 100:
        raise ValueError(f"{name} must be between 0 and 100")


def _non_negative_int(value: Any, name: str) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if value < 0:
        raise ValueError(f"{name} must be non-negative")


def _positive_int(value: Any, name: str) -> None:
    _non_negative_int(value, name)
    if value == 0:
        raise ValueError(f"{name} must be positive")


def _not_above_total(value: int, total: int, name: str) -> None:
    if value > total:
        raise ValueError(f"{name} cannot exceed total_bytes")


def _aware_datetime(value: Any, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def _port(value: Any) -> None:
    if type(value) is not int:
        raise TypeError("port must be an integer")
    if not 1 <= value <= 65535:
        raise ValueError("port must be between 1 and 65535")


def _tuple_of(value: Any, item_type: type[Any], name: str) -> None:
    if not isinstance(value, tuple):
        raise TypeError(f"{name} must be a tuple")
    if any(not isinstance(item, item_type) for item in value):
        raise TypeError(f"{name} must contain only {item_type.__name__} values")


def _optional_instance(value: Any, item_type: type[Any], name: str) -> None:
    if value is not None and not isinstance(value, item_type):
        raise TypeError(f"{name} must be {item_type.__name__} or None")
