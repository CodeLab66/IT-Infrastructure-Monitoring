"""Development web-server entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from infra_monitor.config import DEFAULT_CONFIG_PATH, load_config
from infra_monitor.logging_config import configure_logging
from infra_monitor.persistence.database import create_database_engine, create_session_factory
from infra_monitor.web.app import create_app


def main() -> int:
    parser = argparse.ArgumentParser(description="Infrastructure monitor Flask dashboard")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    args = parser.parse_args()
    config = load_config(args.config, require_database_url=True)
    configure_logging(config.log_level)
    assert config.database_url is not None
    engine = create_database_engine(config.database_url)
    app = create_app(config, engine, create_session_factory(engine))
    app.run(host=config.web.bind_host, port=config.web.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
