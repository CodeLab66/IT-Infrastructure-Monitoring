"""Smoke tests for the Stage 2 Python package boundaries."""

from importlib import import_module
from importlib.metadata import version

import infra_monitor


def test_distribution_and_package_versions_match() -> None:
    """The installed distribution and imported package describe one release."""

    assert version("infra-monitor") == infra_monitor.__version__


def test_architecture_packages_are_importable() -> None:
    """Every planned internal boundary is a real Python package."""

    package_names = (
        "infra_monitor.collectors",
        "infra_monitor.evaluation",
        "infra_monitor.persistence",
        "infra_monitor.web",
    )

    for package_name in package_names:
        assert import_module(package_name) is not None
