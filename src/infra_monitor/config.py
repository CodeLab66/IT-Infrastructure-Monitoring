"""Validated configuration loading for the monitoring application."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import isfinite
from pathlib import Path, PurePosixPath
import os
import re
from typing import Any

import yaml


DEFAULT_CONFIG_PATH = Path("config/monitoring.example.yaml")
SERVICE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.@:-]+\.service$")
TARGET_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigError(ValueError):
    """Raised when configuration cannot be loaded or validated safely."""


@dataclass(frozen=True, slots=True, repr=False)
class SecretValue:
    """Wrap a secret so normal string conversion and repr redact its value."""

    _value: str

    def __post_init__(self) -> None:
        if not self._value:
            raise ConfigError("secret environment values cannot be empty")

    def reveal(self) -> str:
        """Return the secret only at the boundary that needs to consume it."""

        return self._value

    def __repr__(self) -> str:
        return "SecretValue('********')"

    def __str__(self) -> str:
        return "********"


@dataclass(frozen=True, slots=True)
class NetworkTargetConfig:
    """One configured connectivity target."""

    name: str
    host: str
    check_type: str
    port: int | None
    timeout_seconds: float


@dataclass(frozen=True, slots=True)
class CollectorConfig:
    """Settings controlling one monitoring-agent collection cycle."""

    interval_seconds: int
    cpu_sample_interval_seconds: float
    filesystems: tuple[str, ...]
    services: tuple[str, ...]
    network_targets: tuple[NetworkTargetConfig, ...]
    include_network_counters: bool


@dataclass(frozen=True, slots=True)
class ThresholdRuleConfig:
    """Warning/critical boundaries and their comparison direction."""

    warning: float
    critical: float
    direction: str

    def __post_init__(self) -> None:
        if self.direction not in {"above", "below"}:
            raise ConfigError("threshold direction must be 'above' or 'below'")
        if not isfinite(self.warning) or not isfinite(self.critical):
            raise ConfigError("threshold values must be finite numbers")
        if self.direction == "above" and self.warning >= self.critical:
            raise ConfigError("an 'above' warning threshold must be below critical")
        if self.direction == "below" and self.warning <= self.critical:
            raise ConfigError("a 'below' warning threshold must be above critical")


@dataclass(frozen=True, slots=True)
class ThresholdsConfig:
    """All resource rules used by the future threshold evaluator."""

    cpu_usage_percent: ThresholdRuleConfig
    normalized_load_5: ThresholdRuleConfig
    memory_usage_percent: ThresholdRuleConfig
    swap_usage_percent: ThresholdRuleConfig
    disk_usage_percent: ThresholdRuleConfig
    disk_free_bytes: ThresholdRuleConfig


@dataclass(frozen=True, slots=True)
class AlertingConfig:
    """Noise-control policy for opening and resolving alerts."""

    breach_cycles: int
    recovery_cycles: int
    hysteresis_percent_points: float
    agent_warning_missed_cycles: int
    agent_critical_missed_cycles: int


@dataclass(frozen=True, slots=True)
class WebConfig:
    """Safe network binding and bounded history-query defaults."""

    bind_host: str
    port: int
    history_default_hours: int
    history_max_points: int


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Complete validated application configuration."""

    collector: CollectorConfig
    thresholds: ThresholdsConfig
    alerting: AlertingConfig
    web: WebConfig
    log_level: str
    database_url: SecretValue | None
    secret_key: SecretValue | None


def load_config(
    path: str | Path = DEFAULT_CONFIG_PATH,
    *,
    environ: Mapping[str, str] | None = None,
    require_database_url: bool = False,
) -> AppConfig:
    """Load YAML, validate its schema, and apply supported environment overrides."""

    config_path = Path(path)
    env = os.environ if environ is None else environ

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"configuration file not found: {config_path}") from exc
    except PermissionError as exc:
        raise ConfigError(f"configuration file is not readable: {config_path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {config_path}: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read configuration file {config_path}: {exc}") from exc

    root = _mapping(raw, "configuration root")
    _reject_unknown(root, {"collector", "thresholds", "alerting", "web"}, "configuration root")

    collector = _parse_collector(_required_mapping(root, "collector", "configuration root"))
    thresholds = _parse_thresholds(_required_mapping(root, "thresholds", "configuration root"))
    alerting = _parse_alerting(_required_mapping(root, "alerting", "configuration root"))
    web = _parse_web(_required_mapping(root, "web", "configuration root"))

    collector = replace(
        collector,
        interval_seconds=_environment_int(
            env,
            "INFRA_MONITOR_COLLECTION_INTERVAL_SECONDS",
            collector.interval_seconds,
            minimum=5,
            maximum=3600,
        ),
    )
    web = replace(
        web,
        bind_host=_environment_text(env, "INFRA_MONITOR_BIND_HOST", web.bind_host),
        port=_environment_int(env, "INFRA_MONITOR_PORT", web.port, minimum=1, maximum=65535),
    )

    log_level = _environment_text(env, "INFRA_MONITOR_LOG_LEVEL", "INFO").upper()
    if log_level not in LOG_LEVELS:
        allowed = ", ".join(sorted(LOG_LEVELS))
        raise ConfigError(f"INFRA_MONITOR_LOG_LEVEL must be one of: {allowed}")

    database_url = _optional_secret(env, "INFRA_MONITOR_DATABASE_URL")
    if require_database_url and database_url is None:
        raise ConfigError("INFRA_MONITOR_DATABASE_URL is required for database-enabled operation")
    if database_url is not None and not database_url.reveal().startswith(
        ("postgresql://", "postgresql+psycopg://")
    ):
        raise ConfigError("INFRA_MONITOR_DATABASE_URL must use PostgreSQL")

    return AppConfig(
        collector=collector,
        thresholds=thresholds,
        alerting=alerting,
        web=web,
        log_level=log_level,
        database_url=database_url,
        secret_key=_optional_secret(env, "INFRA_MONITOR_SECRET_KEY"),
    )


def _parse_collector(data: Mapping[str, Any]) -> CollectorConfig:
    context = "collector"
    _reject_unknown(
        data,
        {
            "interval_seconds",
            "cpu_sample_interval_seconds",
            "filesystems",
            "services",
            "network_targets",
            "include_network_counters",
        },
        context,
    )

    filesystems = tuple(_text_list(data, "filesystems", context))
    if not filesystems:
        raise ConfigError("collector.filesystems must contain at least one mount point")
    for mount_point in filesystems:
        if not PurePosixPath(mount_point).is_absolute():
            raise ConfigError(f"collector.filesystems entry must be absolute: {mount_point!r}")
    _reject_duplicates(filesystems, "collector.filesystems")

    services = tuple(_text_list(data, "services", context))
    for service in services:
        if SERVICE_NAME_PATTERN.fullmatch(service) is None:
            raise ConfigError(
                f"unsafe service name {service!r}; expected an allow-listed *.service unit name"
            )
    _reject_duplicates(services, "collector.services")

    target_values = _sequence(data.get("network_targets"), "collector.network_targets")
    targets = tuple(
        _parse_network_target(_mapping(value, f"collector.network_targets[{index}]"), index)
        for index, value in enumerate(target_values)
    )
    _reject_duplicates(tuple(target.name for target in targets), "collector.network_targets names")

    return CollectorConfig(
        interval_seconds=_integer(data, "interval_seconds", context, minimum=5, maximum=3600),
        cpu_sample_interval_seconds=_number(
            data,
            "cpu_sample_interval_seconds",
            context,
            minimum=0.1,
            maximum=5.0,
        ),
        filesystems=filesystems,
        services=services,
        network_targets=targets,
        include_network_counters=_boolean(data, "include_network_counters", context),
    )


def _parse_network_target(data: Mapping[str, Any], index: int) -> NetworkTargetConfig:
    context = f"collector.network_targets[{index}]"
    _reject_unknown(data, {"name", "host", "check_type", "port", "timeout_seconds"}, context)

    name = _text(data, "name", context)
    if TARGET_NAME_PATTERN.fullmatch(name) is None:
        raise ConfigError(f"{context}.name contains unsupported characters")
    host = _text(data, "host", context)
    check_type = _text(data, "check_type", context).lower()
    if check_type not in {"tcp", "dns", "icmp"}:
        raise ConfigError(f"{context}.check_type must be tcp, dns, or icmp")

    port_value = data.get("port")
    if check_type == "tcp":
        if port_value is None:
            raise ConfigError(f"{context}.port is required for a TCP target")
        port = _validated_int(port_value, f"{context}.port", minimum=1, maximum=65535)
    elif port_value is not None:
        raise ConfigError(f"{context}.port is only valid for a TCP target")
    else:
        port = None

    return NetworkTargetConfig(
        name=name,
        host=host,
        check_type=check_type,
        port=port,
        timeout_seconds=_number(data, "timeout_seconds", context, minimum=0.1, maximum=30.0),
    )


def _parse_thresholds(data: Mapping[str, Any]) -> ThresholdsConfig:
    names = {
        "cpu_usage_percent",
        "normalized_load_5",
        "memory_usage_percent",
        "swap_usage_percent",
        "disk_usage_percent",
        "disk_free_bytes",
    }
    _reject_unknown(data, names, "thresholds")
    missing = names.difference(data)
    if missing:
        raise ConfigError(f"thresholds is missing required rules: {', '.join(sorted(missing))}")

    return ThresholdsConfig(
        cpu_usage_percent=_parse_threshold_rule(
            data["cpu_usage_percent"], "thresholds.cpu_usage_percent", "above", 0.0, 100.0
        ),
        normalized_load_5=_parse_threshold_rule(
            data["normalized_load_5"], "thresholds.normalized_load_5", "above", 0.0, None
        ),
        memory_usage_percent=_parse_threshold_rule(
            data["memory_usage_percent"], "thresholds.memory_usage_percent", "above", 0.0, 100.0
        ),
        swap_usage_percent=_parse_threshold_rule(
            data["swap_usage_percent"], "thresholds.swap_usage_percent", "above", 0.0, 100.0
        ),
        disk_usage_percent=_parse_threshold_rule(
            data["disk_usage_percent"], "thresholds.disk_usage_percent", "above", 0.0, 100.0
        ),
        disk_free_bytes=_parse_threshold_rule(
            data["disk_free_bytes"], "thresholds.disk_free_bytes", "below", 0.0, None
        ),
    )


def _parse_threshold_rule(
    value: Any,
    context: str,
    direction: str,
    minimum: float,
    maximum: float | None,
) -> ThresholdRuleConfig:
    data = _mapping(value, context)
    _reject_unknown(data, {"warning", "critical"}, context)
    return ThresholdRuleConfig(
        warning=_number(data, "warning", context, minimum=minimum, maximum=maximum),
        critical=_number(data, "critical", context, minimum=minimum, maximum=maximum),
        direction=direction,
    )


def _parse_alerting(data: Mapping[str, Any]) -> AlertingConfig:
    context = "alerting"
    _reject_unknown(
        data,
        {
            "breach_cycles",
            "recovery_cycles",
            "hysteresis_percent_points",
            "agent_warning_missed_cycles",
            "agent_critical_missed_cycles",
        },
        context,
    )
    warning_cycles = _integer(data, "agent_warning_missed_cycles", context, minimum=1, maximum=60)
    critical_cycles = _integer(data, "agent_critical_missed_cycles", context, minimum=2, maximum=120)
    if warning_cycles >= critical_cycles:
        raise ConfigError("agent warning missed cycles must be below critical missed cycles")

    return AlertingConfig(
        breach_cycles=_integer(data, "breach_cycles", context, minimum=1, maximum=20),
        recovery_cycles=_integer(data, "recovery_cycles", context, minimum=1, maximum=20),
        hysteresis_percent_points=_number(
            data,
            "hysteresis_percent_points",
            context,
            minimum=0.0,
            maximum=50.0,
        ),
        agent_warning_missed_cycles=warning_cycles,
        agent_critical_missed_cycles=critical_cycles,
    )


def _parse_web(data: Mapping[str, Any]) -> WebConfig:
    context = "web"
    _reject_unknown(
        data,
        {"bind_host", "port", "history_default_hours", "history_max_points"},
        context,
    )
    return WebConfig(
        bind_host=_text(data, "bind_host", context),
        port=_integer(data, "port", context, minimum=1, maximum=65535),
        history_default_hours=_integer(
            data, "history_default_hours", context, minimum=1, maximum=24 * 30
        ),
        history_max_points=_integer(data, "history_max_points", context, minimum=10, maximum=10_000),
    )


def _mapping(value: Any, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{context} must be a mapping")
    if any(not isinstance(key, str) for key in value):
        raise ConfigError(f"{context} keys must be strings")
    return value


def _required_mapping(data: Mapping[str, Any], key: str, context: str) -> Mapping[str, Any]:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    return _mapping(data[key], f"{context}.{key}")


def _sequence(value: Any, context: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigError(f"{context} must be a list")
    return value


def _text_list(data: Mapping[str, Any], key: str, context: str) -> list[str]:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    values = _sequence(data[key], f"{context}.{key}")
    result: list[str] = []
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{context}.{key}[{index}] must be a non-empty string")
        result.append(value.strip())
    return result


def _text(data: Mapping[str, Any], key: str, context: str) -> str:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{context}.{key} must be a non-empty string")
    return value.strip()


def _boolean(data: Mapping[str, Any], key: str, context: str) -> bool:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    value = data[key]
    if type(value) is not bool:
        raise ConfigError(f"{context}.{key} must be true or false")
    return value


def _integer(
    data: Mapping[str, Any],
    key: str,
    context: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    return _validated_int(data[key], f"{context}.{key}", minimum=minimum, maximum=maximum)


def _validated_int(value: Any, context: str, *, minimum: int, maximum: int) -> int:
    if type(value) is not int:
        raise ConfigError(f"{context} must be an integer")
    if not minimum <= value <= maximum:
        raise ConfigError(f"{context} must be between {minimum} and {maximum}")
    return value


def _number(
    data: Mapping[str, Any],
    key: str,
    context: str,
    *,
    minimum: float,
    maximum: float | None,
) -> float:
    if key not in data:
        raise ConfigError(f"{context} is missing required key: {key}")
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{context}.{key} must be a number")
    result = float(value)
    if not isfinite(result) or result < minimum or (maximum is not None and result > maximum):
        upper = "unbounded" if maximum is None else str(maximum)
        raise ConfigError(f"{context}.{key} must be between {minimum} and {upper}")
    return result


def _reject_unknown(data: Mapping[str, Any], allowed: set[str], context: str) -> None:
    unknown = set(data).difference(allowed)
    if unknown:
        raise ConfigError(f"{context} has unknown keys: {', '.join(sorted(unknown))}")


def _reject_duplicates(values: tuple[str, ...], context: str) -> None:
    duplicates = sorted({value for value in values if values.count(value) > 1})
    if duplicates:
        raise ConfigError(f"{context} contains duplicates: {', '.join(duplicates)}")


def _environment_text(env: Mapping[str, str], name: str, default: str) -> str:
    if name not in env:
        return default
    value = env[name].strip()
    if not value:
        raise ConfigError(f"{name} cannot be empty")
    return value


def _environment_int(
    env: Mapping[str, str],
    name: str,
    default: int,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if name not in env:
        return default
    raw = env[name].strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    return _validated_int(value, name, minimum=minimum, maximum=maximum)


def _optional_secret(env: Mapping[str, str], name: str) -> SecretValue | None:
    if name not in env:
        return None
    return SecretValue(env[name].strip())
