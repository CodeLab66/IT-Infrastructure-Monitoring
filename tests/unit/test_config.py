"""Unit tests for strict YAML and environment configuration loading."""

from pathlib import Path

import pytest
import yaml

from infra_monitor.config import ConfigError, load_config
from infra_monitor.config_cli import main


EXAMPLE_CONFIG = Path("config/monitoring.example.yaml")


def test_example_configuration_loads_with_expected_defaults() -> None:
    config = load_config(EXAMPLE_CONFIG, environ={})

    assert config.collector.interval_seconds == 60
    assert config.collector.filesystems == ("/",)
    assert config.collector.services == ("ssh.service", "postgresql.service")
    assert config.collector.network_targets[0].port == 53
    assert config.thresholds.cpu_usage_percent.warning == 75.0
    assert config.thresholds.disk_free_bytes.direction == "below"
    assert config.database_url is None
    assert config.log_level == "INFO"


def test_supported_environment_values_override_yaml_and_redact_secrets() -> None:
    database_url = "postgresql+psycopg://monitor:private-password@db/monitoring"
    config = load_config(
        EXAMPLE_CONFIG,
        environ={
            "INFRA_MONITOR_COLLECTION_INTERVAL_SECONDS": "30",
            "INFRA_MONITOR_BIND_HOST": "0.0.0.0",
            "INFRA_MONITOR_PORT": "8080",
            "INFRA_MONITOR_LOG_LEVEL": "warning",
            "INFRA_MONITOR_DATABASE_URL": database_url,
            "INFRA_MONITOR_SECRET_KEY": "private-secret-key",
        },
        require_database_url=True,
    )

    assert config.collector.interval_seconds == 30
    assert config.web.bind_host == "0.0.0.0"
    assert config.web.port == 8080
    assert config.log_level == "WARNING"
    assert config.database_url is not None
    assert config.database_url.reveal() == database_url
    assert "private-password" not in repr(config)
    assert "private-secret-key" not in repr(config)
    assert str(config.database_url) == "********"


def test_database_url_can_be_required_by_database_enabled_commands() -> None:
    with pytest.raises(ConfigError, match="INFRA_MONITOR_DATABASE_URL is required"):
        load_config(EXAMPLE_CONFIG, environ={}, require_database_url=True)


def test_unknown_yaml_key_is_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    data["collector"]["intervaal_seconds"] = 30
    path = tmp_path / "unknown-key.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ConfigError, match="unknown keys: intervaal_seconds"):
        load_config(path, environ={})


def test_unsafe_service_name_is_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    data["collector"]["services"] = ["ssh.service; reboot"]
    path = tmp_path / "unsafe-service.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ConfigError, match="unsafe service name"):
        load_config(path, environ={})


def test_reversed_thresholds_are_rejected(tmp_path: Path) -> None:
    data = yaml.safe_load(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    data["thresholds"]["cpu_usage_percent"] = {"warning": 95, "critical": 90}
    path = tmp_path / "bad-threshold.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")

    with pytest.raises(ConfigError, match="warning threshold must be below critical"):
        load_config(path, environ={})


@pytest.mark.parametrize("bad_port", ["five-thousand", 0, 65536, True])
def test_invalid_environment_port_is_rejected(bad_port: object) -> None:
    with pytest.raises(ConfigError, match="INFRA_MONITOR_PORT"):
        load_config(EXAMPLE_CONFIG, environ={"INFRA_MONITOR_PORT": str(bad_port)})


def test_config_cli_prints_safe_summary(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv(
        "INFRA_MONITOR_DATABASE_URL",
        "postgresql+psycopg://monitor:do-not-print@localhost/monitoring",
    )

    assert main(["--config", str(EXAMPLE_CONFIG), "--require-database"]) == 0

    output = capsys.readouterr().out
    assert '"status": "valid"' in output
    assert '"database_configured": true' in output
    assert "do-not-print" not in output
