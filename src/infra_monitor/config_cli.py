"""Command-line validation for monitoring configuration."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import sys

from infra_monitor.config import ConfigError, DEFAULT_CONFIG_PATH, load_config


def main(argv: Sequence[str] | None = None) -> int:
    """Validate configuration and print a deliberately secret-free summary."""

    parser = argparse.ArgumentParser(description="Validate infrastructure-monitor configuration")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--require-database", action="store_true")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config, require_database_url=args.require_database)
    except ConfigError as exc:
        print(f"configuration invalid: {exc}", file=sys.stderr)
        return 2

    summary = {
        "status": "valid",
        "config_path": str(args.config),
        "collection_interval_seconds": config.collector.interval_seconds,
        "filesystems": list(config.collector.filesystems),
        "services": list(config.collector.services),
        "network_targets": [target.name for target in config.collector.network_targets],
        "log_level": config.log_level,
        "database_configured": config.database_url is not None,
        "secret_key_configured": config.secret_key is not None,
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
