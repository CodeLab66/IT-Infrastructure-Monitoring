"""Web liveness, database readiness, and monitoring-agent freshness."""

from __future__ import annotations

from datetime import UTC

from flask import Blueprint, current_app, jsonify

from infra_monitor.persistence.database import check_database
from infra_monitor.persistence.queries import get_agent_observation


health = Blueprint("health", __name__)


@health.get("/health/live")
def live():
    return jsonify({"status": "ok", "components": {"web": "ok"}})


@health.get("/health")
def ready():
    database = check_database(current_app.extensions["monitor_engine"])
    payload = {
        "status": "ok",
        "components": {
            "web": {"state": "ok"},
            "database": {
                "state": "ok" if database.available else "critical",
                "latency_ms": database.latency_ms,
                "error": database.error,
            },
            "agent": {"state": "unknown", "last_sample_at": None, "age_seconds": None},
        },
    }
    if not database.available:
        payload["status"] = "critical"
        return jsonify(payload), 503

    factory = current_app.extensions["monitor_session_factory"]
    with factory() as session:
        observation = get_agent_observation(session)
    if observation is None:
        payload["status"] = "critical"
        payload["components"]["agent"]["state"] = "unknown"
        return jsonify(payload), 503
    latest = observation["last_run_at"]
    if latest.tzinfo is None:
        latest = latest.replace(tzinfo=UTC)
    age = max(0, int((current_app.extensions["monitor_clock"]() - latest).total_seconds()))
    interval = current_app.extensions["monitor_config"].collector.interval_seconds
    if observation["last_run_status"] == "failed":
        agent_state, status_code = "critical", 503
        payload["status"] = "critical"
    elif age > interval * 3:
        agent_state, status_code = "critical", 503
        payload["status"] = "critical"
    elif age > interval * 2 or observation["last_run_status"] == "partial":
        agent_state, status_code = "warning", 200
        payload["status"] = "warning"
    else:
        agent_state, status_code = "ok", 200
    payload["components"]["agent"] = {
        "state": agent_state,
        "last_sample_at": latest.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "last_run_status": observation["last_run_status"],
        "last_success_at": (
            observation["last_success_at"].replace(tzinfo=UTC).isoformat().replace("+00:00", "Z")
            if observation["last_success_at"] is not None
            and observation["last_success_at"].tzinfo is None
            else observation["last_success_at"].astimezone(UTC).isoformat().replace("+00:00", "Z")
            if observation["last_success_at"] is not None
            else None
        ),
        "age_seconds": age,
    }
    return jsonify(payload), status_code
