"""Python adapter for the timeout-bounded Bash/systemd service checker."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import subprocess
import time
from typing import Any

from infra_monitor.config import SERVICE_NAME_PATTERN
from infra_monitor.domain import ServiceCheck, ServiceState


DEFAULT_SERVICE_CHECK_SCRIPT = Path(__file__).resolve().parents[3] / "scripts/check_service.sh"
VALID_STATES = {state.value: state for state in ServiceState}


class ServiceCollectionError(RuntimeError):
    """Raised when the checking mechanism fails, not when a service is down."""

    component = "service"


def collect_service(
    service_name: str,
    *,
    timeout_seconds: float = 3.0,
    script_path: Path = DEFAULT_SERVICE_CHECK_SCRIPT,
    runner: Callable[..., Any] = subprocess.run,
    clock: Callable[[], float] = time.perf_counter,
) -> ServiceCheck:
    """Check one validated systemd service without shell interpolation."""

    if SERVICE_NAME_PATTERN.fullmatch(service_name) is None:
        raise ValueError("service_name must be a safe *.service unit name")
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)):
        raise TypeError("timeout_seconds must be a number")
    if not 0.1 <= float(timeout_seconds) <= 30.0:
        raise ValueError("timeout_seconds must be between 0.1 and 30.0")

    started = clock()
    try:
        completed = runner(
            [str(script_path), service_name],
            capture_output=True,
            text=True,
            timeout=float(timeout_seconds),
            check=False,
        )
        duration_ms = max(0, int((clock() - started) * 1000))
        state_text = completed.stdout.strip().lower()
        state = VALID_STATES.get(state_text)
        if state is None:
            detail = completed.stderr.strip() or state_text or "no checker output"
            raise RuntimeError(f"invalid service-check output: {detail}")
        if completed.returncode not in {0, 3, 4}:
            detail = completed.stderr.strip() or f"exit status {completed.returncode}"
            raise RuntimeError(detail)
        return ServiceCheck(
            service_name=service_name,
            state=state,
            duration_ms=duration_ms,
            error=None if state is not ServiceState.UNKNOWN else "service state is unknown",
        )
    except subprocess.TimeoutExpired as exc:
        raise ServiceCollectionError(
            f"service check timed out after {timeout_seconds} seconds: {service_name}"
        ) from exc
    except Exception as exc:
        if isinstance(exc, ServiceCollectionError):
            raise
        raise ServiceCollectionError(
            f"service check failed for {service_name!r} ({type(exc).__name__}): {exc}"
        ) from exc
