"""Pure threshold and availability-state evaluation."""

from __future__ import annotations

from dataclasses import dataclass

from infra_monitor.config import ThresholdRuleConfig, ThresholdsConfig
from infra_monitor.domain import CollectionResult, HealthState, ServiceState


@dataclass(frozen=True, slots=True)
class MetricAssessment:
    """One explainable state decision used by persistence, alerts, and APIs."""

    metric_name: str
    subject: str
    category: str
    value: float | None
    unit: str
    state: HealthState
    warning_threshold: float | None
    critical_threshold: float | None
    message: str
    direction: str | None = None

    @property
    def triggered_threshold(self) -> float | None:
        if self.state is HealthState.CRITICAL:
            return self.critical_threshold
        if self.state is HealthState.WARNING:
            return self.warning_threshold
        return None


def evaluate_threshold(value: float, rule: ThresholdRuleConfig) -> HealthState:
    """Evaluate one value with inclusive warning/critical boundaries."""

    if rule.direction == "above":
        if value >= rule.critical:
            return HealthState.CRITICAL
        if value >= rule.warning:
            return HealthState.WARNING
    else:
        if value <= rule.critical:
            return HealthState.CRITICAL
        if value <= rule.warning:
            return HealthState.WARNING
    return HealthState.OK


def evaluate_collection(
    result: CollectionResult, thresholds: ThresholdsConfig
) -> tuple[MetricAssessment, ...]:
    """Evaluate all available resources, services, and connectivity checks."""

    assessments: list[MetricAssessment] = []
    if result.cpu is None:
        assessments.extend(
            (
                _unknown("cpu_usage_percent", "host", "resource", "%", "CPU data unavailable"),
                _unknown("normalized_load_5", "host", "resource", "ratio", "load data unavailable"),
            )
        )
    else:
        assessments.append(
            _resource("cpu_usage_percent", "host", result.cpu.usage_percent, "%", thresholds.cpu_usage_percent)
        )
        assessments.append(
            _resource(
                "normalized_load_5",
                "host",
                result.cpu.normalized_load_5,
                "ratio",
                thresholds.normalized_load_5,
            )
        )

    assessments.append(
        _unknown("memory_usage_percent", "host", "resource", "%", "memory data unavailable")
        if result.memory is None
        else _resource(
            "memory_usage_percent",
            "host",
            result.memory.usage_percent,
            "%",
            thresholds.memory_usage_percent,
        )
    )
    if result.swap is None:
        assessments.append(
            _unknown("swap_usage_percent", "host", "resource", "%", "swap data unavailable")
        )
    elif not result.swap.is_configured:
        assessments.append(
            _unknown("swap_usage_percent", "host", "resource", "%", "swap is not configured")
        )
    else:
        assessments.append(
            _resource(
                "swap_usage_percent",
                "host",
                result.swap.usage_percent,
                "%",
                thresholds.swap_usage_percent,
            )
        )

    for disk in result.disks:
        assessments.append(
            _resource(
                "disk_usage_percent",
                disk.mount_point,
                disk.usage_percent,
                "%",
                thresholds.disk_usage_percent,
            )
        )
        assessments.append(
            _resource(
                "disk_free_bytes",
                disk.mount_point,
                float(disk.free_bytes),
                "bytes",
                thresholds.disk_free_bytes,
            )
        )

    for service in result.services:
        if service.state is ServiceState.ACTIVE:
            state = HealthState.OK
        elif service.state in {ServiceState.ACTIVATING, ServiceState.DEACTIVATING}:
            state = HealthState.WARNING
        elif service.state in {ServiceState.INACTIVE, ServiceState.FAILED}:
            state = HealthState.CRITICAL
        else:
            state = HealthState.UNKNOWN
        assessments.append(
            MetricAssessment(
                "service_available",
                service.service_name,
                "service",
                1.0 if service.is_available else 0.0,
                "boolean",
                state,
                None,
                None,
                f"service {service.service_name} is {service.state.value}",
            )
        )

    for check in result.connectivity:
        state = HealthState.OK if check.is_available else HealthState.CRITICAL
        assessments.append(
            MetricAssessment(
                "network_available",
                check.target_name,
                "network",
                1.0 if check.is_available else 0.0,
                "boolean",
                state,
                None,
                None,
                (
                    f"network target {check.target_name} is available"
                    if check.is_available
                    else f"network target {check.target_name} is unavailable: {check.error}"
                ),
            )
        )
    return tuple(assessments)


def _resource(
    metric_name: str,
    subject: str,
    value: float,
    unit: str,
    rule: ThresholdRuleConfig,
) -> MetricAssessment:
    state = evaluate_threshold(value, rule)
    return MetricAssessment(
        metric_name,
        subject,
        "resource",
        float(value),
        unit,
        state,
        rule.warning,
        rule.critical,
        f"{metric_name} for {subject} is {state.value}: {value:g} {unit}",
        rule.direction,
    )


def _unknown(
    metric_name: str, subject: str, category: str, unit: str, message: str
) -> MetricAssessment:
    return MetricAssessment(
        metric_name,
        subject,
        category,
        None,
        unit,
        HealthState.UNKNOWN,
        None,
        None,
        message,
    )
