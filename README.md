# Linux Infrastructure Monitoring and Alerting Dashboard

A single-host Linux monitoring project built with Python, `psutil`, Bash, PostgreSQL, SQLAlchemy, and Flask. It collects resource, service, connectivity, host, and agent-health signals; evaluates warning/critical thresholds; persists timestamped evidence and alert transitions; and exposes a dashboard plus a versioned REST API.

## Implemented signals

- Host-wide CPU percentage and 1/5/15-minute load averages
- Logical CPU count and normalized load
- Physical memory and swap usage
- Per-configured-mount disk utilization and free bytes
- UTC boot time and system uptime
- Allow-listed `systemd` service state through Bash
- TCP, DNS, and ICMP connectivity checks
- Optional cumulative network bytes sent/received
- Hostname, OS, kernel, architecture, collector version, and collection duration
- Agent freshness derived from the latest stored cycle

## Architecture

```text
Linux/psutil + Bash/systemd + network targets
                     |
              Python collectors
                     |
          immutable domain records
                     |
       threshold and alert evaluation
                     |
                PostgreSQL
                     |
        Flask API + dashboard + health
```

See [docs/architecture.md](docs/architecture.md) for component, workflow, and data diagrams.

## Quick verification

```bash
./scripts/verify_environment.sh
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -m pytest -q
```

Expected in the current restricted workspace:

```text
85 passed, 1 skipped
```

The skipped test is the opt-in destructive-schema PostgreSQL integration test. Unit tests exercise all layers using an isolated in-memory database.

## Collect once without persistence

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -c '
from infra_monitor.agent import collect_once
from infra_monitor.config import load_config
print(collect_once(load_config(environ={})))
'
```

This demonstrates local collection even before PostgreSQL is ready.

## PostgreSQL setup

Start the installed PostgreSQL cluster on the real host:

```bash
sudo systemctl start postgresql
pg_isready
```

Create a dedicated owner/database (choose a strong private password):

```bash
sudo -u postgres psql
```

```sql
CREATE ROLE monitor_user LOGIN PASSWORD 'replace-this-password';
CREATE DATABASE infra_monitor OWNER monitor_user;
\q
```

Export the private connection URL without committing it:

```bash
export INFRA_MONITOR_DATABASE_URL='postgresql+psycopg://monitor_user:replace-this-password@localhost:5432/infra_monitor'
export INFRA_MONITOR_SECRET_KEY='replace-with-a-long-random-value'
```

Apply the versioned schema:

```bash
psql 'postgresql://monitor_user:replace-this-password@localhost:5432/infra_monitor' \
  -v ON_ERROR_STOP=1 -f migrations/001_initial.sql
```

For a disposable development database, `infra-monitor-agent --init-schema` can create missing tables from SQLAlchemy metadata. The SQL migration remains the auditable deployment method.

## Run the monitoring agent

One cycle:

```bash
./scripts/run_agent.sh --once
```

Continuous 60-second cycles:

```bash
./scripts/run_agent.sh
```

Logs are one JSON object per line. Stop an interactive loop with `Ctrl+C`.

## Run the Flask dashboard

In another terminal with the same database environment:

```bash
./scripts/run_web.sh
```

Open `http://127.0.0.1:5000`. The bundled server is suitable for this private learning deployment; use a reviewed WSGI server and reverse proxy before public exposure.

Useful endpoints:

```text
GET /api/v1/metrics/current
GET /api/v1/metrics/history?metric=cpu_usage_percent
GET /api/v1/metrics/history?metric=disk_usage_percent&subject=/
GET /api/v1/services/current
GET /api/v1/services/history?name=ssh.service
GET /api/v1/connectivity/current
GET /api/v1/connectivity/history?target=cloudflare_dns
GET /api/v1/alerts?status=open
GET /api/v1/hosts/current
GET /health
GET /health/live
```

## Configuration

Operational settings live in `config/monitoring.example.yaml`. Validate them with:

```bash
infra-monitor-config --config config/monitoring.example.yaml
```

Secrets and deployment overrides use the allow-listed `INFRA_MONITOR_*` variables shown in `.env.example`. The application does not automatically parse `.env`, and safe summaries never print secret values.

Default resource thresholds:

| Metric | Warning | Critical |
|---|---:|---:|
| CPU | 75% | 90% |
| Normalized 5-minute load | 1.0 | 1.5 |
| Memory | 80% | 90% |
| Swap | 50% | 75% |
| Disk utilization | 80% | 90% |
| Disk free | 10 GiB | 5 GiB |

Alerts require two breached cycles, resolve after two recovered cycles, and use five percentage points of recovery hysteresis for percentage metrics.

## Tests

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -m pytest -q
```

Run the PostgreSQL round-trip only against an expendable database whose URL contains `test`:

```bash
export INFRA_MONITOR_TEST_DATABASE_URL='postgresql+psycopg://user:password@localhost/infra_monitor_test'
export INFRA_MONITOR_ALLOW_TEST_SCHEMA_RESET=yes
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -m pytest \
  tests/integration/test_postgresql.py -m integration -vv
```

That test drops and recreates tables. Never point it at production data.

## Deployment notes

Example `systemd` units are under `deploy/`. Adjust users, paths, environment files, and filesystem permissions before installation. The Bash service checker requires visibility of the host `systemd` bus; restricted containers may correctly return `unknown`.

Security defaults include loopback web binding, no Flask debug mode, no shell interpolation, service-name allow-listing, bounded external checks/history queries, secret redaction, least-privilege unit examples, generic API errors, request IDs, and response security headers.

## Known limitations

- Initial scope is one local Linux host.
- `systemd` is required for service status.
- Static thresholds require workload-specific tuning.
- Alerts are stored and logged but not delivered to email/chat/paging systems.
- A local database cannot preserve evidence if the entire host is lost.
- Cgroup quota-aware CPU normalization and network throughput rates are future improvements.
- Authentication/TLS must be added through a reverse proxy before non-private exposure.

Prometheus, Grafana, Kubernetes, Kafka, and distributed fleet management remain future improvements, not current project claims.

## Documentation

- [Project proposal](docs/PROJECT_PROPOSAL.md)
- [Architecture](docs/architecture.md)
- [Stage 6–23 implementation guide](docs/06-23-stage-guide.md)
- [Interview guide](docs/interview-guide.md)
- Stage-specific guides for Stages 1–5 under `docs/`
