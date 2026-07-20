"""Tests for structured JSON logging."""

import json
import logging

from infra_monitor.logging_config import JsonFormatter


def test_json_formatter_emits_required_and_context_fields() -> None:
    record = logging.LogRecord(
        "infra_monitor.agent", logging.WARNING, __file__, 10, "disk high", (), None
    )
    record.event = "threshold_breached"
    record.run_id = 42
    record.value = 91.5

    payload = json.loads(JsonFormatter().format(record))

    assert payload["level"] == "warning"
    assert payload["event"] == "threshold_breached"
    assert payload["message"] == "disk high"
    assert payload["run_id"] == 42
    assert payload["value"] == 91.5
    assert payload["timestamp"].endswith("Z")
