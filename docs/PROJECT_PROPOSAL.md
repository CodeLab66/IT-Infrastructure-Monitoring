# Linux Infrastructure Monitoring and Alerting Dashboard

## Stage 0 — Project Proposal

**Status:** Baseline implemented through Stage 23; live PostgreSQL round-trip awaits a running local test cluster  
**Initial scope:** One Linux host, one monitoring agent, one PostgreSQL database, and one Flask web application  
**Collection interval:** 60 seconds by default  
**Time standard:** UTC in the application and database; the dashboard may render browser-local time  

## 1. Problem statement

A Linux server can become slow or unavailable because of exhausted CPU, memory, swap, or disk capacity; stopped services; broken connectivity; or a failed monitoring process. Operators need a small system that collects these conditions consistently, preserves timestamped evidence, identifies threshold breaches, and presents the current and historical state without requiring a large monitoring platform.

The project must also be understandable enough to explain in a DevOps internship interview. Its design therefore favors explicit modules, a visible collection workflow, relational data, structured errors, and testable boundaries over hidden automation.

## 2. Objective

Build a Linux monitoring and alerting application that:

1. Collects CPU, memory, disk, uptime, service, network, host, and agent-health information.
2. Uses Python and `psutil` for host metrics and Bash for Linux service checks.
3. Evaluates configurable warning and critical thresholds.
4. Writes timestamped collection results and alert history to PostgreSQL.
5. Emits structured application logs for normal cycles, errors, and alerts.
6. Exposes current and historical information through a versioned REST API.
7. Displays resource charts, service state, connectivity, alerts, and agent health in Flask.
8. Remains small enough to run locally or on a single Linux server and to be explained component by component.

### Success criteria

- All six CV-level operational signals are demonstrably covered: CPU, memory, disk, uptime, service status, and network availability.
- A stopped configured service, failed network check, or sustained resource threshold breach creates a timestamped alert.
- The dashboard and API can show current state and bounded historical results from PostgreSQL.
- A stale or failing collector is distinguishable from a healthy host.
- Unit tests cover collectors, threshold boundary behavior, alert transitions, API responses, and error paths.

### Explicitly out of scope for the initial version

- Multi-host orchestration and remote agent management
- Automatic remediation, paging integrations, or notification escalation
- User accounts and role-based authorization
- Prometheus, Grafana, Kubernetes, Kafka, or enterprise distributed-monitoring patterns

Those technologies may be considered later, after the single-host fundamentals are complete.

## 3. Target users

- A junior DevOps engineer learning practical Linux observability
- A Linux administrator checking the health of a small server
- An SRE or support engineer diagnosing recent resource or availability failures
- An interviewer or reviewer validating the implementation and the stated CV claims

## 4. Monitoring use cases

1. **Resource pressure:** Identify sustained high CPU, memory, swap, or filesystem use before exhaustion.
2. **Capacity investigation:** Review disk free space and utilization over a selected time range.
3. **Service failure:** Detect when an allow-listed `systemd` unit such as `ssh.service` or `postgresql.service` is not active.
4. **Connectivity failure:** Detect when a configured DNS name, IP endpoint, or TCP port is unavailable.
5. **Host context:** Show the hostname, OS, kernel, architecture, boot time, and uptime alongside measurements.
6. **Incident reconstruction:** Use timestamped snapshots, checks, logs, and alert transitions to explain what happened.
7. **Collector failure:** Mark monitoring data stale when expected collection cycles stop or repeatedly fail.
8. **Automation access:** Let another program retrieve current state or bounded history through JSON endpoints.

## 5. Functional requirements

| ID | Requirement | Acceptance evidence |
|---|---|---|
| FR-01 | Run a Python collection cycle on a configurable interval. | Successful `collection_runs` appear approximately every configured interval. |
| FR-02 | Collect CPU percentage and 1/5/15-minute load averages with `psutil`/OS APIs. | Current API and stored system metric rows contain all CPU fields. |
| FR-03 | Collect memory and swap totals, used values, and percentages with `psutil`. | Values appear in bytes and percentages and handle zero swap safely. |
| FR-04 | Collect utilization and free bytes for configured filesystems. | One disk record exists per configured accessible mount. |
| FR-05 | Collect boot time and derive uptime. | Uptime is non-negative and increases between cycles unless the host reboots. |
| FR-06 | Check allow-listed Linux services using a Bash wrapper around `systemctl is-active`. | Each configured service has a timestamped result and normalized state. |
| FR-07 | Check configured network targets with bounded timeouts. | Each target records availability, latency when known, and failure detail. |
| FR-08 | Optionally record cumulative network bytes sent and received. | Counters appear when enabled and are documented as cumulative since boot. |
| FR-09 | Record hostname, OS, kernel, architecture, and collector version. | Host metadata is visible through the API/dashboard. |
| FR-10 | Persist timestamps in PostgreSQL using timezone-aware columns. | Database timestamps are `TIMESTAMPTZ` and application datetimes are UTC-aware. |
| FR-11 | Evaluate configurable warning and critical thresholds. | Boundary and sustained-breach tests produce deterministic states. |
| FR-12 | Create, update, and resolve resource, service, network, and agent alerts. | Alert history preserves opened and resolved transitions. |
| FR-13 | Emit structured logs for cycles, errors, threshold decisions, and alerts. | Each log line is valid JSON with timestamp, level, event, and context. |
| FR-14 | Expose current metrics, bounded history, alerts, and health as JSON. | Versioned endpoints return documented payloads and status codes. |
| FR-15 | Render resource charts and current service/connectivity panels in Flask. | Dashboard loads from stored/API data and represents unknown/stale states. |
| FR-16 | Continue collecting unaffected metrics after a recoverable collector failure. | A failed disk/service/network check is recorded without losing CPU/memory results. |
| FR-17 | Validate configuration at startup and report actionable errors. | Missing secrets, invalid thresholds, intervals, mounts, or targets fail clearly. |
| FR-18 | Provide automated unit tests and database-aware integration tests. | Documented test command passes in a prepared development environment. |

## 6. Non-functional requirements

- **Reliability:** A failure in one subcollector must not crash the whole cycle. Database failure must be logged and retried on the next cycle without inventing stored data.
- **Accuracy:** Preserve raw measured values; calculate display rounding only at API or presentation boundaries.
- **Freshness:** A normal snapshot should be no older than twice the configured interval. Older data must be labeled stale, not healthy.
- **Performance:** A normal local cycle should finish well inside the 60-second interval, with every external check bounded by a timeout.
- **Maintainability:** Collectors, persistence, threshold evaluation, Flask routes, and presentation must have separate modules and tests.
- **Portability:** Target modern Linux distributions using Python 3, `/proc`-compatible `psutil`, Bash, `systemd`, and PostgreSQL. Non-`systemd` systems are a documented limitation.
- **Observability:** Logs must make a cycle traceable by `run_id`; health output must distinguish web-process, database, and collector freshness.
- **Usability:** States use text and icons in addition to color. The dashboard remains useful at common laptop widths.
- **Testability:** OS calls, subprocess calls, clocks, network calls, and database sessions must be injectable or mockable.
- **Data integrity:** A collection run and its child measurements should commit atomically where practical.

## 7. Metrics catalogue

| Signal | Metric/field | Source | Unit/type | Meaning and notes |
|---|---|---|---|---|
| CPU | `cpu_usage_percent` | `psutil.cpu_percent(interval=...)` | percent | Busy CPU over a short sampling interval; not an instantaneous point. |
| CPU | `load_1`, `load_5`, `load_15` | `psutil.getloadavg()` | runnable-task average | Linux load averages; also expose normalized load (`load / logical_cpu_count`) for fair thresholds. |
| CPU | `logical_cpu_count` | `psutil.cpu_count()` | count | Context for interpreting load. |
| Memory | `memory_total_bytes` | `psutil.virtual_memory()` | bytes | Installed/available memory context. |
| Memory | `memory_available_bytes` | `psutil.virtual_memory()` | bytes | Memory the kernel estimates can be allocated without swapping. |
| Memory | `memory_used_bytes` | `psutil.virtual_memory()` | bytes | Used memory as reported by `psutil`. |
| Memory | `memory_usage_percent` | `psutil.virtual_memory()` | percent | Preferred threshold input; Linux cache behavior is accounted for by `psutil`. |
| Swap | `swap_total_bytes`, `swap_used_bytes` | `psutil.swap_memory()` | bytes | Total and consumed swap. A zero total means “not configured,” not an error. |
| Swap | `swap_usage_percent` | `psutil.swap_memory()` | percent | Resource-pressure indicator when swap exists. |
| Disk | `disk_total_bytes`, `disk_used_bytes`, `disk_free_bytes` | `psutil.disk_usage(mount)` | bytes | Recorded per configured mount point. |
| Disk | `disk_usage_percent` | `psutil.disk_usage(mount)` | percent | Capacity used per mount point. |
| Uptime | `boot_time`, `uptime_seconds` | `psutil.boot_time()` and UTC clock | timestamp/seconds | `uptime = now - boot_time`; detects reboot when boot time changes. |
| Service | `service_state`, `is_available` | Bash + `systemctl is-active` | enum/boolean | Normalized to active, inactive, failed, activating, deactivating, unknown. |
| Network | `is_available`, `latency_ms` | Python socket/ICMP strategy | boolean/ms | A target-specific reachability result; a TCP check proves more than a ping when a port matters. |
| Network | `network_bytes_sent`, `network_bytes_received` | `psutil.net_io_counters()` | cumulative bytes | Optional counters since boot; rates require differences between samples. |
| Host | hostname, OS, version, kernel, architecture | `socket`, `platform`, OS release | text | Identifies and describes the monitored host. |
| Agent | `last_success_at`, `last_run_status`, `collection_duration_ms` | collection-run records | timestamp/enum/ms | Agent health is derived from observed successful cycles, not self-asserted. |

### Metric-state semantics

- `ok`: value is current and below the warning boundary.
- `warning`: value has sustained the warning condition but not the critical condition.
- `critical`: value has sustained a critical condition, or an availability check has failed according to policy.
- `unknown`: no trustworthy value was collected, the metric is inapplicable, or a required check errored.
- `stale`: a previous value exists, but it is older than the freshness policy. Stale is never displayed as OK.

## 8. Threshold strategy

Thresholds will live in a version-controlled YAML configuration file; environment variables will provide secrets and deployment overrides. Defaults are starting points, not universal truths.

| Condition | Warning default | Critical default | Evaluation note |
|---|---:|---:|---|
| CPU usage | `>= 75%` | `>= 90%` | Require 2 consecutive breached cycles. |
| Normalized 5-minute load | `>= 1.0` | `>= 1.5` | Divide load by logical CPU count; require 2 cycles. |
| Memory usage | `>= 80%` | `>= 90%` | Require 2 cycles. |
| Swap usage, when swap exists | `>= 50%` | `>= 75%` | Require 2 cycles; zero-swap hosts are N/A. |
| Disk utilization per mount | `>= 80%` | `>= 90%` | Require 2 cycles. |
| Disk free bytes per mount | `<= 10 GiB` | `<= 5 GiB` | Optional; worst of percentage and absolute-free rules wins. |
| Service availability | transitional/unknown | inactive or failed | Critical after 2 failed cycles; configurable per service. |
| Network availability | latency above target policy | target unavailable | Critical after 2 failed cycles; each request has a timeout. |
| Agent freshness | no success for `> 2 × interval` | no success for `> 3 × interval` | Evaluated by web/health logic using stored runs. |

### Evaluation rules

1. Validate that warning and critical boundaries are ordered correctly for the comparison direction.
2. Store raw values and the threshold configuration/version used for the decision.
3. Use consecutive breaches to reduce one-sample noise.
4. Use hysteresis for recovery: for example, a high CPU alert resolves only after the value falls below `warning - 5 percentage points` for two cycles.
5. Deduplicate alerts by a stable fingerprint such as `host + category + subject + rule`.
6. Escalate an existing warning incident to critical rather than opening duplicates.
7. Treat collection errors as unknown and separately alert on repeated collector/agent failure; never convert a missing measurement into zero.
8. Keep uptime informational initially; an unexpected boot-time change may later produce a reboot event rather than an exhaustion alert.

## 9. Alert strategy

### Alert categories

- `resource`: CPU, load, memory, swap, disk utilization, or disk free space
- `service`: configured Linux service unavailable
- `network`: configured endpoint unavailable or latency policy breached
- `agent`: collection cycles failing or data becoming stale

### Alert lifecycle

```text
normal -> pending breach -> open warning -> open critical -> recovering -> resolved
                     \---------------------------> resolved
```

- **Pending breach:** held in evaluator state until the configured consecutive-cycle count is met.
- **Open:** one incident row represents the ongoing problem and is updated with the latest value and time.
- **Escalated:** a warning becomes critical, generating a history event.
- **Recovering:** healthy samples have begun but the recovery count has not yet been met.
- **Resolved:** recovery criteria are satisfied; the incident remains queryable.

The initial project records alerts in PostgreSQL and emits matching structured logs. External email, chat, or paging delivery is deliberately deferred. This keeps the CV claim precise: the system generates alerts and preserves alert history; it does not yet claim to page responders.

### Alert contents

Every alert should identify the host, category, subject (such as `/` or `ssh.service`), severity, rule, measured value, threshold, human-readable message, first-seen time, last-seen time, and resolved time when applicable. An `alert_events` table preserves open, escalate, and resolve transitions.

## 10. High-level architecture

```mermaid
flowchart LR
    OS[Linux kernel and /proc] -->|psutil and platform| Agent[Python monitoring agent]
    SD[systemd] -->|Bash service checker| Agent
    NT[Configured network targets] -->|bounded availability checks| Agent
    CFG[YAML config and environment] --> Agent
    Agent --> Eval[Threshold evaluator]
    Eval -->|snapshots, checks, alerts| DB[(PostgreSQL)]
    Agent -->|structured JSON| Logs[stdout and rotating log file]
    Eval -->|alert events| Logs
    DB --> Web[Flask application]
    Web --> API[REST API]
    Web --> UI[Dashboard and charts]
    Web --> Health[Health endpoint]
```

### Component responsibilities

- **Python monitoring agent:** schedules collection, calls isolated collectors, assigns a run ID, handles partial errors, evaluates thresholds, and persists one coherent cycle.
- **`psutil` collectors:** obtain local resource, boot, and optional network-counter measurements.
- **Bash service checker:** performs a tightly validated, timeout-bounded `systemctl is-active` check and returns machine-readable output/exit status.
- **Threshold evaluator:** converts measurements and configured policies into states and alert transitions without performing I/O.
- **Persistence layer:** maps domain records to PostgreSQL and controls transactions and queries.
- **Flask application:** exposes read-only API routes, renders HTML, applies history limits, and reports health/freshness.
- **Browser dashboard:** displays current status, basic historical charts, service/connectivity panels, and alerts.

The agent and Flask app may initially run as separate processes from the same Python package. This prevents web traffic from controlling collection timing and makes process failures independently visible.

## 11. Data-collection workflow

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant A as Collection orchestrator
    participant C as psutil collectors
    participant B as Bash service checker
    participant N as Network checker
    participant E as Threshold evaluator
    participant P as PostgreSQL

    S->>A: Start cycle at configured interval
    A->>A: Create run ID and UTC start time
    A->>C: Collect host/resource metrics
    C-->>A: Typed values or per-collector error
    A->>B: Check allow-listed services with timeout
    B-->>A: Normalized status per service
    A->>N: Check configured targets with timeout
    N-->>A: Availability/latency or error
    A->>E: Evaluate values and previous alert state
    E-->>A: Metric states and alert transitions
    A->>P: Commit run, measurements, and alert changes
    A->>A: Emit cycle summary log
    A->>S: Sleep until next monotonic deadline
```

### Cycle rules

1. Use a monotonic clock for duration/scheduling and a UTC wall clock for stored timestamps.
2. Give each run a unique database identity and include it in logs.
3. Catch errors at subcollector boundaries and retain successful measurements.
4. Bound service and network operations with timeouts so a cycle cannot hang indefinitely.
5. Perform threshold evaluation on typed domain objects before formatting values for display.
6. Commit the run and child records in a transaction. If the transaction fails, roll it back and log the persistence failure.
7. Do not overlap cycles initially. If one cycle exceeds the interval, log an overrun and begin the next cycle after completion.

## 12. Data model

```mermaid
erDiagram
    HOSTS ||--o{ COLLECTION_RUNS : has
    COLLECTION_RUNS ||--o| SYSTEM_METRICS : contains
    COLLECTION_RUNS ||--o{ DISK_METRICS : contains
    COLLECTION_RUNS ||--o{ SERVICE_CHECKS : contains
    COLLECTION_RUNS ||--o{ NETWORK_CHECKS : contains
    HOSTS ||--o{ ALERTS : experiences
    COLLECTION_RUNS ||--o{ ALERTS : updates
    ALERTS ||--o{ ALERT_EVENTS : records

    HOSTS {
      uuid id PK
      text hostname UK
      text os_name
      text os_version
      text kernel_release
      text architecture
      timestamptz boot_time
      timestamptz last_seen_at
    }
    COLLECTION_RUNS {
      bigint id PK
      uuid host_id FK
      timestamptz started_at
      timestamptz finished_at
      text status
      integer duration_ms
      text collector_version
      text error_summary
    }
    SYSTEM_METRICS {
      bigint run_id PK_FK
      double cpu_usage_percent
      double load_1
      double load_5
      double load_15
      integer logical_cpu_count
      bigint memory_total_bytes
      bigint memory_available_bytes
      bigint memory_used_bytes
      double memory_usage_percent
      bigint swap_total_bytes
      bigint swap_used_bytes
      double swap_usage_percent
      bigint uptime_seconds
      bigint network_bytes_sent
      bigint network_bytes_received
    }
    DISK_METRICS {
      bigint id PK
      bigint run_id FK
      text mount_point
      text device
      bigint total_bytes
      bigint used_bytes
      bigint free_bytes
      double usage_percent
      text state
      text error
    }
    SERVICE_CHECKS {
      bigint id PK
      bigint run_id FK
      text service_name
      text state
      boolean is_available
      integer duration_ms
      text error
    }
    NETWORK_CHECKS {
      bigint id PK
      bigint run_id FK
      text target
      text check_type
      integer port
      boolean is_available
      double latency_ms
      integer duration_ms
      text error
    }
    ALERTS {
      bigint id PK
      uuid host_id FK
      bigint last_run_id FK
      text fingerprint UK
      text category
      text subject
      text severity
      text status
      text rule_name
      double current_value
      double threshold_value
      timestamptz opened_at
      timestamptz last_seen_at
      timestamptz resolved_at
      text message
    }
    ALERT_EVENTS {
      bigint id PK
      bigint alert_id FK
      timestamptz occurred_at
      text event_type
      text from_severity
      text to_severity
      double observed_value
      jsonb details
    }
```

### Domain objects

Before database models are added, Python dataclasses will represent `HostInfo`, `CpuMetrics`, `MemoryMetrics`, `DiskMetrics`, `UptimeMetrics`, `ServiceCheck`, `NetworkCheck`, `CollectionResult`, `MetricState`, and `AlertTransition`. These objects keep collection and evaluation independent of Flask and SQLAlchemy.

## 13. PostgreSQL schema proposal

The schema follows the data model above with these constraints:

- All event timestamps use `TIMESTAMPTZ` and are written as UTC-aware values.
- Percentages use `DOUBLE PRECISION` with checks from 0 through 100.
- Byte counts and uptime use `BIGINT` with non-negative checks.
- Parent deletion cascades from a collection run to its measurement/check rows, but not from a host to alert history by normal application operation.
- Enumerated application states are enforced with `CHECK` constraints initially. PostgreSQL enum types are avoided at first because changing a `CHECK` constraint is easier during an educational build.
- Unique child keys prevent duplicates per cycle: `(run_id, mount_point)`, `(run_id, service_name)`, and `(run_id, target, check_type, port)`.
- `alerts.fingerprint` uniquely identifies the currently tracked incident lineage. If repeated resolved incidents must reuse the same fingerprint, use a partial unique index on fingerprints where `status = 'open'` instead of a global unique constraint.

### Proposed indexes

- `collection_runs(host_id, started_at DESC)` for current and historical host queries
- `service_checks(service_name, run_id DESC)` for service history
- `network_checks(target, run_id DESC)` for target history
- `alerts(host_id, status, severity, last_seen_at DESC)` for current alert panels
- `alert_events(alert_id, occurred_at DESC)` for incident timelines

### Retention

Keep raw collection data for 30 days initially. At a 60-second interval, one host creates 43,200 collection runs per 30 days plus child rows, which is reasonable for a learning deployment. A documented maintenance command will delete old completed runs in bounded batches; summary/downsample tables are a future improvement.

## 14. REST API proposal

Base path: `/api/v1`. Responses use JSON, UTC RFC 3339 timestamps, consistent units in field names, and a standard error envelope.

| Method and path | Purpose | Important parameters/statuses |
|---|---|---|
| `GET /api/v1/metrics/current` | Latest coherent system and disk metrics plus derived states | `200`; `404` if no run exists; includes `sampled_at` and `stale` |
| `GET /api/v1/metrics/history` | Bounded resource history for charts | `metric`, `from`, `to`, `limit`; `200`, `400` invalid input |
| `GET /api/v1/services/current` | Latest result for every configured service | `200`; exposes unknown/stale explicitly |
| `GET /api/v1/services/history` | Bounded history for one service | `name`, `from`, `to`, `limit` |
| `GET /api/v1/connectivity/current` | Latest result for every configured network target | `200` |
| `GET /api/v1/connectivity/history` | Bounded history for one target | `target`, `from`, `to`, `limit` |
| `GET /api/v1/alerts` | Filterable alert history | `status`, `severity`, `category`, `from`, `to`, `limit` |
| `GET /api/v1/hosts/current` | Host and collector metadata | `200` or `404` |
| `GET /health` | Web, database, and collector-freshness status | `200` healthy, `503` not ready/unhealthy |

### Example current-metrics shape

```json
{
  "data": {
    "host": "server-01",
    "sampled_at": "2026-07-20T11:15:00Z",
    "stale": false,
    "cpu": {"usage_percent": 24.8, "load_1": 0.42, "state": "ok"},
    "memory": {"usage_percent": 63.1, "state": "ok"},
    "swap": {"usage_percent": 2.0, "state": "ok"},
    "disks": [
      {"mount_point": "/", "usage_percent": 71.4, "free_bytes": 53687091200, "state": "ok"}
    ],
    "uptime_seconds": 345600,
    "agent": {"last_run_status": "success", "state": "ok"}
  },
  "meta": {"api_version": "v1"}
}
```

### Error envelope

```json
{
  "error": {
    "code": "invalid_query_parameter",
    "message": "'from' must be an RFC 3339 timestamp",
    "request_id": "7d69d98d-65de-4e90-9031-7dc022be0312"
  }
}
```

The API is read-only in the initial version. History endpoints must enforce a maximum range/row limit and deterministic ascending timestamp order for charts.

## 15. Dashboard page layout

```text
+----------------------------------------------------------------------------------+
| Linux Infrastructure Monitor    host: server-01    updated: 4s ago    Agent: OK  |
+----------------------------------------------------------------------------------+
| Overall: WARNING | CPU 76% | Memory 63% | Swap 2% | / Disk 71% | Uptime 4d 00h |
+----------------------------------------------------------------------------------+
| CPU usage + normalized load (time-series) | Memory + swap usage (time-series)   |
+-------------------------------------------+--------------------------------------+
| Disk utilization/free by mount            | Network bytes sent/received (opt.)  |
+-------------------------------------------+--------------------------------------+
| Services                                  | Connectivity                         |
| ssh.service          ACTIVE      OK       | db.example:5432    UP      12 ms    |
| postgresql.service   ACTIVE      OK       | 1.1.1.1            DOWN    CRITICAL |
+-------------------------------------------+--------------------------------------+
| Active alerts: severity | subject | message | opened | latest value              |
+----------------------------------------------------------------------------------+
| Host: OS, kernel, architecture, boot time | Recent collection errors             |
+----------------------------------------------------------------------------------+
```

### Presentation rules

- Use cards for the latest resource values and small line charts for bounded history.
- Show units and timestamps; format byte values for humans without discarding raw API values.
- Use green/amber/red/gray plus labels/icons for OK/warning/critical/unknown.
- Clearly show stale data and the last successful collection time.
- Render charts with a small browser chart library or simple native approach only at the chart stage; chart queries remain server-bounded.
- Keep service and connectivity details visible without requiring chart interpretation.

## 16. Proposed folder structure

```text
IT-Infrastructure-Monitoring/
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── config/
│   └── monitoring.example.yaml
├── docs/
│   ├── PROJECT_PROPOSAL.md
│   ├── architecture.md
│   └── interview-guide.md
├── migrations/
├── scripts/
│   ├── check_service.sh
│   ├── run_agent.sh
│   └── run_web.sh
├── src/
│   └── infra_monitor/
│       ├── __init__.py
│       ├── config.py
│       ├── domain.py
│       ├── logging_config.py
│       ├── agent.py
│       ├── collectors/
│       │   ├── cpu.py
│       │   ├── memory.py
│       │   ├── disk.py
│       │   ├── uptime.py
│       │   ├── service.py
│       │   └── network.py
│       ├── evaluation/
│       │   ├── thresholds.py
│       │   └── alerts.py
│       ├── persistence/
│       │   ├── database.py
│       │   ├── models.py
│       │   └── repositories.py
│       └── web/
│           ├── app.py
│           ├── api.py
│           ├── health.py
│           ├── templates/
│           └── static/
└── tests/
    ├── unit/
    ├── integration/
    └── fixtures/
```

### Placement rationale

- `collectors/` knows operating-system measurement details but not Flask or SQL.
- `evaluation/` is pure decision logic and can be tested with plain values.
- `persistence/` owns SQLAlchemy/PostgreSQL concerns and query limits.
- `web/` is a read-oriented presentation boundary.
- `scripts/check_service.sh` makes the required Bash role explicit and independently testable.
- `docs/` holds the proposal now and later architecture/interview documentation.

## 17. Configuration management

Although configuration implementation is Stage 3, the proposed split is:

- YAML: interval, filesystems, service allow-list, network targets, timeouts, feature flags, and thresholds.
- Environment: database URL/password, Flask secret, bind address, log level, and deployment-specific overrides.
- CLI options: explicit config-file path and one-shot versus continuous agent mode.

Startup validation will reject unknown keys, unsafe service names, invalid ports/URLs, non-positive timeouts, impossible threshold ordering, and inaccessible required mounts. Logs must never print database credentials or full secret-bearing URLs.

## 18. Logging design

The agent and Flask app will write one JSON object per log line to stdout. A rotating file handler can be enabled for a standalone host, but Linux service deployment should also allow `journald` to own retention.

### Required fields

- `timestamp` — UTC RFC 3339
- `level` — debug, info, warning, error, or critical
- `logger` — component name
- `event` — stable machine-readable event such as `collection_completed`
- `message` — short human-readable description
- `run_id`, `host`, and `request_id` when applicable
- contextual fields such as collector, metric, target, duration, state, value, or exception type

### Example

```json
{"timestamp":"2026-07-20T11:15:01Z","level":"warning","logger":"infra_monitor.agent","event":"threshold_breached","message":"Disk utilization is above warning threshold","run_id":421,"host":"server-01","metric":"disk_usage_percent","subject":"/","value":84.2,"threshold":80.0,"state":"warning"}
```

Exceptions are logged at the boundary that can act on them. Avoid logging the same stack trace in every layer. Expected unavailable-service results are alert-worthy states, not Python exceptions.

## 19. Testing strategy

### Unit tests

- Mock `psutil` to test exact CPU, memory, swap, disk, uptime, and network-counter conversions.
- Mock the subprocess boundary to test Bash service states, nonzero exits, invalid output, permission errors, and timeout handling.
- Mock socket/check adapters to test success, DNS errors, refused connections, and timeouts.
- Parameterize threshold tests at values just below, equal to, and just above every boundary.
- Test consecutive breach, escalation, hysteresis recovery, deduplication, unknown, and stale logic.
- Test configuration defaults, schema validation, secret redaction, and unsafe service-name rejection.
- Test Flask routes with its test client for success, empty database, bad parameters, stale data, and internal errors.

### Integration tests

- Use a dedicated disposable PostgreSQL test database and apply migrations.
- Verify a complete collection result persists atomically and can be queried in timestamp order.
- Verify rollback behavior when a child record violates a constraint.
- Verify alert lifecycle persistence across multiple simulated cycles.
- Verify API serialization from real database rows.

### Manual failure tests

- Stop a safe, purpose-created test service and observe pending then critical service state.
- Configure a reserved/unreachable TCP target with a short timeout and observe a network alert.
- Temporarily use a very low threshold to cause and then resolve a resource alert without actually exhausting the host.
- Pause the agent while Flask remains running and confirm that `/health` reports stale collector data.
- Use an invalid database password and verify redacted, actionable errors plus a non-ready health result.

Tests must never intentionally fill the real disk, exhaust memory, saturate CPU for long periods, or stop essential production services.

## 20. Security considerations

- Run the agent and web app as dedicated unprivileged users. Most `psutil` metrics and `systemctl is-active` checks do not require root.
- Allow-list service unit names and pass them as subprocess argument arrays; never interpolate user/API input into a shell command.
- Treat YAML as trusted local configuration, validate it strictly, and do not load arbitrary YAML object types.
- Keep credentials outside source control; provide only `.env.example`; redact database URLs and secrets in logs/errors.
- Give the application database role only required privileges on its schema. Use a separate migration role where practical.
- Bind Flask to loopback by default. Put TLS and authentication at a reverse proxy if exposed beyond the host.
- Disable Flask debug mode and interactive debugger outside development.
- Apply request size, history range, row-limit, and database statement-timeout controls.
- Return generic API errors while retaining detailed internal logs linked by request ID.
- Set secure response headers and a restrictive Content Security Policy compatible with local static assets.
- Because the first API is read-only, CSRF risk is low; reassess authentication/CSRF before adding write routes.

## 21. Performance considerations

- A 60-second interval balances useful visibility with low overhead for one host.
- Sample CPU over a short, known interval so the value has meaning without delaying the full cycle excessively.
- Bound and, where safe, perform independent service/network checks concurrently with a small worker limit in a later refinement; start sequentially for clarity.
- Cache relatively static host metadata and refresh it on startup/reboot rather than every expensive path.
- Use one transaction per cycle and connection pooling with conservative limits.
- Select only requested columns, require time bounds, cap history rows, and use timestamp indexes.
- Downsample chart points in the query or application when the time range exceeds the chart width.
- Track collection duration and log cycle overruns to expose the monitor's own overhead.
- Avoid unbounded in-memory queues: if PostgreSQL is unavailable, log the loss and retry future cycles rather than accumulating unlimited samples.

## 22. Error-handling policy

- **Configuration error:** fail fast at startup with the invalid key/path and a safe suggested correction.
- **Collector error:** record that component as unknown, attach a sanitized error, continue other collectors, and mark the run partial.
- **Service/network timeout:** record a bounded failed/unknown check according to check semantics; never hang the cycle.
- **Database error:** roll back, log one clear persistence error with exception type, expose database-not-ready health, and retry on the next scheduled cycle.
- **API validation error:** return `400` with the standard error envelope.
- **No data:** return `404` for a requested current resource that has never been collected, or an empty list for a valid history search.
- **Unexpected web error:** return `500` without internals and log the traceback once with `request_id`.
- **Stale data:** return the last sample with `stale: true` where useful and make `/health` non-ready; never silently present it as current.

## 23. Limitations

- The initial design monitors only the local Linux host; it is not a fleet-management system.
- Service checks assume `systemd`; SysV init, containers, and user services require later adapters.
- ICMP may be blocked or require capabilities, so TCP/DNS checks are often more reliable indicators of application connectivity.
- A successful ping does not prove an application port works; the configured check type defines what “available” means.
- `psutil` and Linux utilities can observe host-level metrics but do not explain application-level root causes by themselves.
- Load average is not CPU percentage and includes runnable/uninterruptible work; it must be interpreted using CPU count and other signals.
- Cumulative network bytes need two samples and elapsed time to become throughput rates.
- Threshold alerts are static policy, not anomaly detection, and may need tuning for the workload.
- Logs/database alert records do not yet deliver notifications to an on-call person.
- If the agent and PostgreSQL share the same failed host, local outage evidence may be unavailable externally.
- No authentication is included initially, so the web server should remain private/loopback unless protected by a reverse proxy.

## 24. Implementation roadmap

Each numbered stage ends with a focused demonstration, deliberate safe failure, tests appropriate to that stage, a proposed commit message, and five understanding questions before moving on.

| Stage | Deliverable | Architectural boundary / learning result |
|---:|---|---|
| 1 | Environment setup | Python virtual environment, PostgreSQL prerequisites, dependency strategy, and verification commands |
| 2 | Folder structure | Package/test/script/docs skeleton with imports verified |
| 3 | Configuration management | Validated YAML + environment configuration and secret handling |
| 4 | Metric data model | Typed dataclasses/enums independent of OS, database, and Flask |
| 5 | CPU collector | CPU percentage, load averages, CPU count, error boundary |
| 6 | Memory collector | Memory/swap values and zero-swap behavior |
| 7 | Disk collector | Per-configured-mount capacity values and inaccessible-mount behavior |
| 8 | Uptime collector | UTC boot time and non-negative uptime derivation |
| 9 | Service checker | Safe Bash `systemctl` check plus Python adapter and normalized state |
| 10 | Network checker | Timeout-bounded TCP/DNS or ICMP availability and optional counters |
| 11 | Unified collection cycle | One run ID, partial-success policy, duration, and one-shot/loop modes |
| 12 | PostgreSQL connection | Secure URL, connection lifecycle, readiness, rollback behavior |
| 13 | Database models | Tables, constraints, relationships, indexes, and migration |
| 14 | Metric persistence | Transactional storage and current/history repository queries |
| 15 | Threshold evaluator | Pure warning/critical/unknown/stale and hysteresis logic |
| 16 | Alert records | Incident fingerprinting, open/escalate/resolve transitions, history |
| 17 | Structured logging | JSON schema, correlation IDs, redaction, and rotation/journald guidance |
| 18 | REST API | Versioned read routes, validation, serialization, limits, errors |
| 19 | Flask dashboard | Current host/resource, service, connectivity, and alert layout |
| 20 | Charts | Bounded historical queries and basic client-side time-series charts |
| 21 | Health-check endpoint | Web liveness, DB readiness, collector freshness, and status codes |
| 22 | Tests | Complete unit/integration suite, fixtures, coverage of failure paths |
| 23 | Documentation | README, operations guide, architecture, troubleshooting, interview guide |

## 25. CV-claim traceability

| CV claim | Planned evidence |
|---|---|
| Collects CPU, memory, disk, uptime, service status, and network availability | Collector modules, API response, dashboard panels, PostgreSQL records, and tests |
| Uses Python, `psutil`, and Bash | Python package and agent, `psutil` collectors, `scripts/check_service.sh` |
| Performs threshold-based monitoring | YAML threshold configuration, pure evaluator, boundary tests |
| Generates logs and alerts for exhaustion/unavailable services/network failures | Structured JSON events, alert incidents/events, deliberate-failure demonstrations |
| Stores timestamped health data in PostgreSQL | Migrations, `TIMESTAMPTZ` schema, persistence integration tests |
| Displays resource, service, and connectivity status through Flask | Versioned API, Flask templates/routes, charts and status panels |

The accurate interview wording is: “I built a single-host Linux monitoring agent and Flask dashboard that samples health signals every minute, evaluates configurable thresholds, stores timestamped snapshots and alert transitions in PostgreSQL, and explicitly detects stale collector data.” Do not describe it as a production fleet-monitoring platform.

## 26. Stage 0 review and demonstration

### Architecture placement

This proposal is the design contract above all implementation layers. Later stages should update it when an intentional design decision changes; implementation should not silently diverge from it.

### Focused code

There is intentionally no application code in Stage 0. Coding before agreeing on metric semantics, states, storage, and boundaries would make tests and interview explanations inconsistent.

### How to review it

From the repository root:

```bash
sed -n '1,220p' docs/PROJECT_PROPOSAL.md
```

Render the Markdown in a viewer that supports Mermaid to see the architecture, sequence, and entity-relationship diagrams.

### Expected output

- A complete proposal at `docs/PROJECT_PROPOSAL.md`
- Explicit coverage of all required metrics and capabilities
- A 23-stage implementation roadmap
- No production/application code yet

### Common proposal errors

- **Calling load average a percentage:** load is a runnable/uninterruptible work average and must be interpreted against CPU count.
- **Treating missing data as healthy or zero:** missing/error states must be unknown; old data must be stale.
- **Checking services with unsafe shell interpolation:** service names must be configured, validated, and passed as arguments.
- **Using naive timestamps:** use UTC-aware application values and PostgreSQL `TIMESTAMPTZ`.
- **Opening one alert every minute:** use fingerprints and lifecycle transitions to deduplicate incidents.
- **Equating ping with service health:** select a check that represents the dependency, commonly TCP host/port.
- **Claiming notifications exist:** initial alerts are database/log records; delivery integrations are future work.

### Deliberate design failure, diagnosis, and fix

**Failure:** Suppose the current dashboard simply shows the latest database row as green, even when the monitoring agent stopped three hours ago.

**Observed symptom:** The Flask process and database are reachable, `/health` returns success, and the dashboard appears healthy, but no new `collection_runs` are being created.

**Diagnosis:** Web-process liveness was incorrectly treated as monitoring-system health. The latest measurement had no freshness calculation, so stale evidence was presented as current truth.

**Fix:** Derive agent state from `last_success_at` and the configured interval. Mark values stale after two missed intervals and return `503` from readiness/health after the critical freshness boundary. Display the sample timestamp and stale label prominently. This failure will be reproduced safely in Stage 21 by pausing the agent, not by damaging the host.

### Suggested Git commit message

```text
docs: add infrastructure monitoring project proposal
```

## 27. Understanding questions

1. Why should CPU load average be normalized by logical CPU count, and why is it not the same measurement as CPU usage percentage?
2. Why does the design store one `collection_run` with child disk, service, and network records instead of one wide metrics table?
3. What is the difference between `unknown` and `stale`, and why would displaying either as OK be dangerous?
4. How do consecutive breaches, alert fingerprints, and recovery hysteresis prevent noisy or duplicate alerts?
5. Why should `/health` consider the time of the last successful agent cycle as well as the Flask process and PostgreSQL connection?
