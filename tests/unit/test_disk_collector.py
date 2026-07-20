"""Tests for configured-filesystem collection."""

from types import SimpleNamespace

import pytest

from infra_monitor.collectors.disk import DiskCollectionError, collect_disk


class FakeDiskProvider:
    def disk_usage(self, path: str) -> SimpleNamespace:
        assert path == "/"
        return SimpleNamespace(total=1_000, used=700, free=300, percent=70.0)

    def disk_partitions(self, all: bool = False) -> list[SimpleNamespace]:
        assert all is True
        return [SimpleNamespace(mountpoint="/", device="/dev/vda1")]


def test_collect_disk_returns_capacity_and_device() -> None:
    result = collect_disk("/", provider=FakeDiskProvider())

    assert result.mount_point == "/"
    assert result.device == "/dev/vda1"
    assert result.free_bytes == 300
    assert result.usage_percent == 70.0


def test_partition_lookup_failure_keeps_valid_capacity() -> None:
    class PartitionFailureProvider(FakeDiskProvider):
        def disk_partitions(self, all: bool = False) -> list[SimpleNamespace]:
            raise OSError("partition metadata denied")

    result = collect_disk("/", provider=PartitionFailureProvider())

    assert result.device is None
    assert result.total_bytes == 1_000


def test_inaccessible_mount_is_normalized() -> None:
    class FailingProvider(FakeDiskProvider):
        def disk_usage(self, path: str) -> SimpleNamespace:
            raise FileNotFoundError(path)

    with pytest.raises(DiskCollectionError, match="FileNotFoundError"):
        collect_disk("/missing", provider=FailingProvider())
