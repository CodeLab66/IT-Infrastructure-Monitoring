"""Monitoring-agent command-line entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from infra_monitor.config import ConfigError, DEFAULT_CONFIG_PATH, load_config
from infra_monitor.logging_config import configure_logging
from infra_monitor.monitor import run_monitoring_loop, run_persisted_cycle
from infra_monitor.persistence.database import create_database_engine, create_session_factory
from infra_monitor.persistence.models import Base


def main() -> int:
    parser = argparse.ArgumentParser(description="Linux infrastructure monitoring agent")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--once", action="store_true", help="collect and persist one cycle")
    parser.add_argument("--init-schema", action="store_true", help="create missing development tables")
    args = parser.parse_args()

    try:
        config = load_config(args.config, require_database_url=True)
    except ConfigError as exc:
        parser.error(str(exc))

    configure_logging(config.log_level)
    assert config.database_url is not None
    engine = create_database_engine(config.database_url)
    if args.init_schema:
        Base.metadata.create_all(engine)
        return 0

    factory = create_session_factory(engine)
    if args.once:
        run_persisted_cycle(config, factory)
        return 0
    try:
        run_monitoring_loop(config, factory)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
