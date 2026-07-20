"""Flask application factory for API, dashboard, and health routes."""

from __future__ import annotations

from datetime import UTC, datetime
import logging

from flask import Flask, g, jsonify, render_template, request
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from werkzeug.exceptions import HTTPException

from infra_monitor.config import AppConfig
from infra_monitor.web.api import api
from infra_monitor.web.health import health


LOGGER = logging.getLogger("infra_monitor.web")


def create_app(
    config: AppConfig,
    engine: Engine,
    session_factory: sessionmaker[Session],
) -> Flask:
    app = Flask(__name__)
    if config.secret_key is not None:
        app.secret_key = config.secret_key.reveal()
    app.extensions["monitor_config"] = config
    app.extensions["monitor_engine"] = engine
    app.extensions["monitor_session_factory"] = session_factory
    app.extensions["monitor_clock"] = lambda: datetime.now(UTC)
    app.register_blueprint(api)
    app.register_blueprint(health)

    @app.get("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return jsonify({"error": {"code": "not_found", "message": "route not found", "request_id": getattr(g, "request_id", "unknown")}}), 404
        return error

    @app.errorhandler(Exception)
    def unexpected_error(error):
        if isinstance(error, HTTPException):
            return jsonify({"error": {"code": "http_error", "message": error.description, "request_id": getattr(g, "request_id", "unknown")}}), error.code
        LOGGER.exception("unhandled web error", extra={"event": "web_error"})
        return (
            jsonify(
                {
                    "error": {
                        "code": "internal_error",
                        "message": "an internal error occurred",
                        "request_id": getattr(g, "request_id", "unknown"),
                    }
                }
            ),
            500,
        )

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'"
        return response

    return app
