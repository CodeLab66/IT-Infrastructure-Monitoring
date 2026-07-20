"""Versioned read-only JSON API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy.orm import Session, sessionmaker

from infra_monitor.persistence.queries import (
    get_alerts,
    get_check_history,
    get_current_connectivity,
    get_current_services,
    get_current_snapshot,
    get_agent_observation,
    get_metric_history,
)


api = Blueprint("api", __name__, url_prefix="/api/v1")


@api.before_app_request
def assign_request_id() -> None:
    g.request_id = request.headers.get("X-Request-ID", str(uuid4()))


@api.after_app_request
def add_request_id(response):
    response.headers["X-Request-ID"] = getattr(g, "request_id", "unknown")
    return response


@api.get("/metrics/current")
def current_metrics():
    with _factory()() as session:
        snapshot = get_current_snapshot(session)
    if snapshot is None:
        return _error("no_metrics", "no collection run has been stored", 404)
    snapshot["stale"] = _is_stale(snapshot["sampled_at"])
    return jsonify({"data": snapshot, "meta": {"api_version": "v1"}})


@api.get("/metrics/history")
def metric_history():
    metric = request.args.get("metric", "cpu_usage_percent")
    try:
        from_time, to_time, limit = _history_parameters()
        with _factory()() as session:
            points = get_metric_history(
                session,
                metric,
                from_time=from_time,
                to_time=to_time,
                limit=limit,
                subject=request.args.get("subject"),
            )
    except ValueError as exc:
        return _error("invalid_query_parameter", str(exc), 400)
    return jsonify({"data": points, "meta": {"metric": metric, "count": len(points)}})


@api.get("/services/current")
def current_services():
    with _factory()() as session:
        items = get_current_services(session)
    return jsonify({"data": items, "meta": {"count": len(items)}})


@api.get("/services/history")
def service_history():
    name = request.args.get("name")
    if not name:
        return _error("invalid_query_parameter", "name is required", 400)
    try:
        from_time, to_time, limit = _history_parameters()
        with _factory()() as session:
            items = get_check_history(
                session, "service", name, from_time=from_time, to_time=to_time, limit=limit
            )
    except ValueError as exc:
        return _error("invalid_query_parameter", str(exc), 400)
    return jsonify({"data": items, "meta": {"name": name, "count": len(items)}})


@api.get("/connectivity/current")
def current_connectivity():
    with _factory()() as session:
        items = get_current_connectivity(session)
    return jsonify({"data": items, "meta": {"count": len(items)}})


@api.get("/connectivity/history")
def connectivity_history():
    target = request.args.get("target")
    if not target:
        return _error("invalid_query_parameter", "target is required", 400)
    try:
        from_time, to_time, limit = _history_parameters()
        with _factory()() as session:
            items = get_check_history(
                session, "network", target, from_time=from_time, to_time=to_time, limit=limit
            )
    except ValueError as exc:
        return _error("invalid_query_parameter", str(exc), 400)
    return jsonify({"data": items, "meta": {"target": target, "count": len(items)}})


@api.get("/alerts")
def alerts():
    try:
        limit = _integer_argument("limit", 100, 1, 10_000)
        with _factory()() as session:
            items = get_alerts(
                session,
                status=request.args.get("status"),
                severity=request.args.get("severity"),
                category=request.args.get("category"),
                limit=limit,
            )
    except ValueError as exc:
        return _error("invalid_query_parameter", str(exc), 400)
    return jsonify({"data": items, "meta": {"count": len(items)}})


@api.get("/hosts/current")
def current_host():
    with _factory()() as session:
        snapshot = get_current_snapshot(session)
        observation = get_agent_observation(session)
    if snapshot is None:
        return _error("no_host", "no host has been observed", 404)
    return jsonify(
        {
            "data": {
                "host": snapshot["host"],
                "agent": {
                    "last_run_status": snapshot["run_status"],
                    "last_success_at": (
                        _utc_timestamp(observation["last_success_at"])
                        if observation and observation["last_success_at"]
                        else None
                    ),
                    "collector_version": snapshot["collector_version"],
                    "stale": _is_stale(snapshot["sampled_at"]),
                },
            }
        }
    )


def _factory() -> sessionmaker[Session]:
    return current_app.extensions["monitor_session_factory"]


def _history_parameters() -> tuple[datetime, datetime, int]:
    config = current_app.extensions["monitor_config"]
    now = current_app.extensions["monitor_clock"]()
    to_time = _timestamp_argument("to", now)
    from_time = _timestamp_argument(
        "from", to_time - timedelta(hours=config.web.history_default_hours)
    )
    if from_time >= to_time:
        raise ValueError("from must be earlier than to")
    limit = _integer_argument("limit", config.web.history_max_points, 1, 10_000)
    return from_time, to_time, limit


def _timestamp_argument(name: str, default: datetime) -> datetime:
    value = request.args.get(name)
    if value is None:
        return default
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an RFC 3339 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    return parsed.astimezone(UTC)


def _integer_argument(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _is_stale(sampled_at: str) -> bool:
    sample = datetime.fromisoformat(sampled_at.replace("Z", "+00:00"))
    interval = current_app.extensions["monitor_config"].collector.interval_seconds
    return (current_app.extensions["monitor_clock"]() - sample).total_seconds() > interval * 2


def _utc_timestamp(value: datetime) -> str:
    aware = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _error(code: str, message: str, status: int):
    return (
        jsonify(
            {
                "error": {
                    "code": code,
                    "message": message,
                    "request_id": getattr(g, "request_id", "unknown"),
                }
            }
        ),
        status,
    )
