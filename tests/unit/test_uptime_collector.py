"""Tests for uptime and host identity collection."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from infra_monitor.collectors.uptime import (
    HostInfoCollectionError,
    UptimeCollectionError,
    collect_host_info,
    collect_uptime,
)


BOOT_TIMESTAMP = 1_700_000_000.0
BOOT_TIME = datetime.fromtimestamp(BOOT_TIMESTAMP, tz=UTC)


def test_collect_uptime_uses_utc_and_elapsed_whole_seconds() -> None:
    result = collect_uptime(
        boot_time_provider=lambda: BOOT_TIMESTAMP,
        clock=lambda: datetime.fromtimestamp(BOOT_TIMESTAMP + 123.9, tz=UTC),
    )

    assert result.boot_time == BOOT_TIME
    assert result.uptime_seconds == 123


def test_future_boot_time_is_rejected_as_collection_failure() -> None:
    with pytest.raises(UptimeCollectionError, match="uptime_seconds must be non-negative"):
        collect_uptime(
            boot_time_provider=lambda: BOOT_TIMESTAMP + 60,
            clock=lambda: BOOT_TIME,
        )


def test_collect_host_info_returns_linux_context() -> None:
    result = collect_host_info(
        boot_time_provider=lambda: BOOT_TIMESTAMP,
        hostname_provider=lambda: "server-01",
        os_release_provider=lambda: {"NAME": "Ubuntu", "VERSION_ID": "24.04"},
        uname_provider=lambda: SimpleNamespace(release="6.17.0", machine="x86_64"),
    )

    assert result.hostname == "server-01"
    assert result.os_name == "Ubuntu"
    assert result.boot_time == BOOT_TIME


def test_empty_hostname_is_a_host_collection_failure() -> None:
    with pytest.raises(HostInfoCollectionError, match="hostname must be a non-empty string"):
        collect_host_info(
            boot_time_provider=lambda: BOOT_TIMESTAMP,
            hostname_provider=lambda: "",
            os_release_provider=lambda: {"NAME": "Linux", "VERSION_ID": "1"},
            uname_provider=lambda: SimpleNamespace(release="1", machine="x86_64"),
        )
