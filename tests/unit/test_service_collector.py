"""Tests for the Bash service-check adapter."""

from pathlib import Path
import subprocess

import pytest

from infra_monitor.collectors.service import ServiceCollectionError, collect_service
from infra_monitor.domain import ServiceState


class Clock:
    def __init__(self) -> None:
        self.values = iter((10.0, 10.012))

    def __call__(self) -> float:
        return next(self.values)


def test_active_service_is_a_valid_available_result() -> None:
    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert command[-1] == "ssh.service"
        assert kwargs["timeout"] == 3.0
        return subprocess.CompletedProcess(command, 0, stdout="active\n", stderr="")

    result = collect_service("ssh.service", runner=runner, clock=Clock())

    assert result.state is ServiceState.ACTIVE
    assert result.is_available is True
    assert result.duration_ms == 12


def test_inactive_service_is_data_not_an_exception() -> None:
    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 3, stdout="inactive\n", stderr="")

    result = collect_service("nginx.service", runner=runner, clock=Clock())

    assert result.state is ServiceState.INACTIVE
    assert result.is_available is False


def test_service_timeout_is_normalized() -> None:
    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(command, timeout=3.0)

    with pytest.raises(ServiceCollectionError, match="timed out"):
        collect_service("ssh.service", runner=runner)


def test_unsafe_service_never_reaches_subprocess() -> None:
    called = False

    def runner(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        nonlocal called
        called = True
        return subprocess.CompletedProcess(command, 0, stdout="active\n", stderr="")

    with pytest.raises(ValueError, match="safe.*service"):
        collect_service("ssh.service; reboot", runner=runner)

    assert called is False


def test_bash_checker_rejects_unsafe_unit_name() -> None:
    script = Path("scripts/check_service.sh")
    completed = subprocess.run(
        [str(script), "ssh.service; reboot"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 2
    assert "invalid service unit name" in completed.stderr
