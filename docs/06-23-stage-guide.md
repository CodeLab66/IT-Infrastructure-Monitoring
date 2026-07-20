# Stages 6–23 — Implementation and Interview Guide

This guide completes the original stage contract. Each stage identifies its architectural boundary, focused code, execution check, expected result, deliberate safe failure, diagnosis/fix, common errors, commit message, and five understanding questions.

Commands using `python` assume the project environment is active with `source .venv/bin/activate`, `PYTHONPATH` has been unset, and `PYTHONNOUSERSITE=1` is exported. The README shows equivalent fully qualified commands.

## Stage 6 — Memory collector

**Placement:** `collectors/memory.py` converts two `psutil` snapshots into immutable `MemoryMetrics` and `SwapMetrics`. Thresholds, SQL, and Flask are not imported.

**Important code:** `virtual_memory()` supplies total/available/used/percent; `swap_memory()` supplies total/used/percent. Both objects are constructed inside one exception boundary. Zero total swap remains valid and `is_configured=False`.

**Run:**

```bash
python -m pytest tests/unit/test_memory_collector.py -q
python -c 'from infra_monitor.collectors.memory import collect_memory; print(collect_memory())'
```

**Expected:** Three tests pass; real output contains one physical-memory and one swap object with byte units and 0–100 percentages.

**Deliberate failure:** The test provider raises `OSError("procfs unavailable")`. It becomes `MemoryCollectionError`. Diagnose unavailable `/proc`, permissions, or provider failure; restore readable host metrics rather than substituting zeros.

**Common errors:** Confusing `available` with `free`; mixing bytes and MiB; treating zero swap as failure; thresholding cached memory manually.

**Commit:** `feat: add memory and swap collectors`

**Questions:** (1) Why use available memory? (2) Why store bytes? (3) Why is zero swap valid? (4) Why return two domain objects? (5) Why normalize provider exceptions?

## Stage 7 — Disk collector

**Placement:** `collectors/disk.py` measures one configured mount, allowing Stage 11 to isolate failures by filesystem.

**Important code:** `disk_usage(mount_point)` is authoritative capacity data. `disk_partitions(all=True)` enriches it with an optional device. Partition-metadata failure does not discard valid capacity.

**Run:**

```bash
python -m pytest tests/unit/test_disk_collector.py -q
python -c 'from infra_monitor.collectors.disk import collect_disk; print(collect_disk("/"))'
```

**Expected:** Three tests pass; output includes absolute mount, total/used/free bytes, utilization percentage, and possibly a device.

**Deliberate failure:** `/missing` causes `FileNotFoundError`, normalized as `DiskCollectionError`. Diagnose mount spelling/existence/namespace and fix configuration; do not report zero capacity.

**Common errors:** Monitoring device names instead of mounts; assuming used+free exactly equals total; ignoring reserved blocks; using relative paths.

**Commit:** `feat: add configured filesystem collector`

**Questions:** (1) Why collect per mount? (2) Why track percent and free bytes? (3) Why is device optional? (4) Why preserve successful mounts? (5) Why not discover and monitor every pseudo-filesystem automatically?

## Stage 8 — Uptime and host information

**Placement:** `collectors/uptime.py` provides identity/context and elapsed host uptime to every later record.

**Important code:** Epoch boot time is converted with `datetime.fromtimestamp(..., tz=UTC)`. Uptime is `int(now - boot_time)`. Host context uses hostname, `/etc/os-release` through `platform`, kernel release, and architecture.

**Run:**

```bash
python -m pytest tests/unit/test_uptime_collector.py -q
python -c 'from infra_monitor.collectors.uptime import collect_host_info, collect_uptime; print(collect_host_info()); print(collect_uptime())'
```

**Expected:** Four tests pass; timestamps contain UTC offset and uptime is non-negative.

**Deliberate failure:** A future boot timestamp creates negative uptime and becomes `UptimeCollectionError`. Diagnose clock/boot source inconsistency; correct time synchronization/source instead of applying `abs()`.

**Common errors:** Naive local datetimes; confusing process and system uptime; empty container hostname; assuming OS-release fields always exist.

**Commit:** `feat: collect host identity and uptime`

**Questions:** (1) Why UTC-aware timestamps? (2) How does reboot change boot time? (3) Why is negative uptime invalid? (4) Which fields identify a host? (5) Why cache relatively static metadata later?

## Stage 9 — Bash service checker

**Placement:** `scripts/check_service.sh` talks to `systemd`; `collectors/service.py` validates, invokes it with an argument array, enforces timeout, and returns `ServiceCheck`.

**Important code:** The Bash regex allow-lists `*.service`. `systemctl is-active "$SERVICE_NAME"` is quoted. Python uses `[script, service]`, `shell=False` behavior, `capture_output`, and timeout. Inactive/failed is valid negative data; checker timeout/invalid output is an exception.

**Run:**

```bash
bash -n scripts/check_service.sh
./scripts/check_service.sh ssh.service; echo $?
python -m pytest tests/unit/test_service_collector.py -q
```

**Expected:** Five tests pass. Exit 0 means active; 3/4 represent non-active/unknown normalized output. Restricted containers may truthfully return `unknown`.

**Deliberate failure:** `ssh.service; reboot` exits 2 and never reaches `systemctl`. Diagnosis: shell syntax is not a unit name. Fix the allow-list entry; retain argument-array invocation.

**Common errors:** Requiring root unnecessarily; using `shell=True`; treating inactive as Python failure; no subprocess timeout; confusing sandbox bus denial with host service failure.

**Commit:** `feat: add safe Bash systemd service checks`

**Questions:** (1) Why Bash here? (2) Why quote variables? (3) Why validate twice? (4) Why is stopped service data, not an exception? (5) What does timeout protect?

## Stage 10 — Network checker

**Placement:** `collectors/network.py` performs TCP with Python sockets and bounded DNS/ICMP Linux subprocesses; it separately gathers optional cumulative `psutil` network counters.

**Important code:** Every target has a timeout. Expected refusal, DNS failure, timeout, or permission failure returns `is_available=False` with detail. Missing checker executable becomes `NetworkCollectionError`. Cumulative bytes are not throughput.

**Run:**

```bash
python -m pytest tests/unit/test_network_collector.py -q
python -c 'from infra_monitor.config import load_config; from infra_monitor.collectors.network import collect_network_target; c=load_config(environ={}); print(collect_network_target(c.collector.network_targets[0]))'
```

**Expected:** Four tests pass. A real restricted environment may return unavailable with `PermissionError`; that is accurate evidence.

**Deliberate failure:** Fake TCP connector raises `ConnectionRefusedError`. The check returns unavailable rather than crashing. Diagnose host/port/service/firewall and correct the dependency or target.

**Common errors:** Equating ping with application health; unbounded DNS; treating cumulative bytes as bytes/second; marking network errors unknown when they actually prove unavailability.

**Commit:** `feat: add network availability and counter checks`

**Questions:** (1) What does TCP prove that ping does not? (2) Why are timeouts mandatory? (3) When is failure data versus checker error? (4) How calculate throughput later? (5) Why name targets?

## Stage 11 — Unified collection cycle

**Placement:** `agent.py` orchestrates all collectors and produces one timestamped `CollectionResult`. It has no database dependency.

**Important code:** Host identity is required; other collectors are isolated with per-component `CollectorError`. Lists become immutable tuples. The non-overlapping loop subtracts elapsed collection time from the configured interval.

**Run:**

```bash
python -m pytest tests/unit/test_agent.py -q
python -c 'from infra_monitor.agent import collect_once; from infra_monitor.config import load_config; print(collect_once(load_config(environ={})))'
```

**Expected:** Four tests pass; a live result reports success/partial and all available signals.

**Deliberate failure:** Disk raises `PermissionError`; CPU remains present and run becomes partial. Diagnose `errors[].component`; repair only the failing mount/permission.

**Common errors:** One exception aborting all metrics; overlapping timers; sleeping a full interval after a long cycle; storing missing values as zero.

**Commit:** `feat: orchestrate unified monitoring cycles`

**Questions:** (1) Why is host identity fatal? (2) What makes a cycle partial? (3) Why no overlapping cycles initially? (4) Why use monotonic scheduling? (5) How are errors sanitized?

## Stage 12 — PostgreSQL connection

**Placement:** `persistence/database.py` owns engine/pool, sessions, transaction scope, and `SELECT 1` readiness.

**Important code:** Only PostgreSQL/Psycopg URLs are accepted for production. Pool size is 5 with overflow 2, pre-ping is enabled, and connect timeout is 5 seconds. `session_scope` commits, rolls back on exception, and always closes.

**Run:**

```bash
pg_isready
python -m pytest tests/unit/test_persistence.py::test_database_health_uses_select_one -q
```

**Expected:** Unit health passes. Real `pg_isready` must say accepting connections before persistent execution.

**Deliberate failure:** Transaction raises `RuntimeError`; inserted host count remains zero. Diagnose rollback behavior; keep one transaction per cycle.

**Common errors:** Client installed but server down; wrong database/role; secrets in logs; connection leak; testing production with SQLite URL through the production factory.

**Commit:** `feat: add PostgreSQL connection lifecycle`

**Questions:** (1) Why pre-ping? (2) Why bounded pool? (3) Why rollback? (4) What does `SELECT 1` prove? (5) Why hide URLs?

## Stage 13 — Database models

**Placement:** `persistence/models.py` and `migrations/001_initial.sql` define relational truth and constraints.

**Important code:** Hosts own runs; runs own system/disk/service/network rows; alerts own events. PostgreSQL uses `TIMESTAMPTZ`, UUID hosts, byte `BIGINT`s, percentage checks, uniqueness per run/subject, and indexed time/history access.

**Run:**

```bash
psql "$INFRA_MONITOR_DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_initial.sql
```

**Expected:** Transaction commits and eight tables appear with `\dt`.

**Deliberate failure:** Insert percentage 125; database constraint rejects it. Diagnose unit/source; fix collector data, never remove the constraint to accept corruption.

**Common errors:** Naive timestamp columns; no indexes; global alert fingerprint uniqueness blocking later incidents; child rows without cascade.

**Commit:** `feat: add monitoring database schema`

**Questions:** (1) Why a collection-run parent? (2) Why separate disk rows? (3) Why `TIMESTAMPTZ`? (4) Why checks in model and DB? (5) Which indexes support history?

## Stage 14 — Metric persistence

**Placement:** `persistence/repositories.py` maps domain/evaluation objects to relational rows in the caller transaction; `queries.py` provides bounded reads.

**Important code:** Host is upserted by hostname; one run receives duration/status/errors; successful metric/check children persist; assessment states are stored with raw values. No method commits internally.

**Run:**

```bash
python -m pytest tests/unit/test_persistence.py::test_persist_collection_writes_timestamped_coherent_rows -q
```

**Expected:** Test passes and CPU 91 is stored with critical state in the same run.

**Deliberate failure:** Rollback test aborts after add; no host remains. Diagnose transaction boundary and ensure callers use `session_scope`.

**Common errors:** Committing each row; duplicate host creation; losing component errors; unbounded reads; rounding before storage.

**Commit:** `feat: persist timestamped monitoring cycles`

**Questions:** (1) Why does repository not commit? (2) Why upsert host? (3) Why store raw value and state? (4) How are partial errors stored? (5) Why limit history?

## Stage 15 — Threshold evaluator

**Placement:** `evaluation/thresholds.py` is pure logic between domain measurements and persistence/alerts.

**Important code:** Above/below comparisons are inclusive. CPU/memory/swap/disk utilization and normalized load use above rules; disk-free uses below. Service/network states are normalized. Missing/inapplicable values become unknown.

**Run:**

```bash
python -m pytest tests/unit/test_thresholds.py -q
```

**Expected:** Three tests pass, including exact boundary values and a mixed critical collection.

**Deliberate failure:** Reverse disk-free ordering in YAML; configuration fails before evaluation. Diagnose direction and restore warning > critical for low-is-bad values.

**Common errors:** `>` instead of `>=`; load treated as percent; zero swap critical; unknown treated OK; direction confusion.

**Commit:** `feat: evaluate configurable health thresholds`

**Questions:** (1) Why inclusive boundaries? (2) Why pure logic? (3) Why normalized load? (4) Why disk free uses below? (5) When is unknown correct?

## Stage 16 — Alert records

**Placement:** `evaluation/alerts.py` applies assessment history to persistent incidents/events.

**Important code:** Fingerprint is host/category/rule/subject. Two breaches open; warning can escalate; recovery enters recovering and resolves after two cycles. Percentage recovery must cross the five-point hysteresis band. Unknown never resolves an alert.

**Run:**

```bash
python -m pytest tests/unit/test_persistence.py::test_alert_opens_after_two_breaches_and_resolves_after_two_healthy_cycles -q
```

**Expected:** Event sequence is opened then resolved, with one incident rather than one row per minute.

**Deliberate failure:** CPU drops from warning 75 to 72; it is nominally OK but still inside hysteresis and does not recover. Diagnose anti-flapping behavior; wait for below 70 with default policy.

**Common errors:** Duplicate alerts; resolving on unknown; forgetting escalation events; one-sample noise; fingerprint unique across resolved history.

**Commit:** `feat: persist alert lifecycle and history`

**Questions:** (1) What is a fingerprint? (2) Why pending? (3) Why hysteresis? (4) Why event table? (5) Why not resolve on missing data?

## Stage 17 — Structured logging

**Placement:** `logging_config.py` formats agent/web events independently of database alert history.

**Important code:** Each line has UTC timestamp, lowercase level, logger, stable event, message, and context. Exceptions include tracebacks. Stdout supports journald/container capture; optional file rotates at 10 MiB with five backups.

**Run:**

```bash
python -m pytest tests/unit/test_logging_config.py -q
```

**Expected:** Parsed JSON contains event, run ID, value, and `Z` timestamp.

**Deliberate failure:** Non-JSON context object is supplied; formatter safely stringifies it. Diagnose context type; prefer primitives rather than breaking logging.

**Common errors:** Multiline pretty JSON; duplicate handlers; credentials in context; logging same exception at every layer; unbounded files.

**Commit:** `feat: add structured monitoring logs`

**Questions:** (1) Why JSON lines? (2) What is a stable event name? (3) Why correlation IDs? (4) Logs versus alerts? (5) Who owns retention?

## Stage 18 — REST API

**Placement:** `web/api.py` is a read-only HTTP boundary over bounded persistence queries.

**Important code:** `/api/v1` versioning, RFC3339 UTC time parsing, allow-listed metrics, 1–10,000 limits, standard errors, and request IDs. Current, history, services, connectivity, alerts, and host/agent endpoints are implemented.

**Run:**

```bash
python -m pytest tests/unit/test_web.py::test_current_metrics_and_history -q
curl http://127.0.0.1:5000/api/v1/metrics/current
```

**Expected:** JSON includes `sampled_at`, raw metrics, states, and stale flag.

**Deliberate failure:** `metric=not_real` returns HTTP 400 and `invalid_query_parameter`. Diagnose client input; use an allowed documented metric.

**Common errors:** Unlimited queries; naive timestamps; 500 on validation; leaking traceback; unstable field units.

**Commit:** `feat: expose monitoring REST API`

**Questions:** (1) Why version API? (2) Why field units? (3) Why request ID? (4) 404 current versus empty history? (5) Why read-only initially?

## Stage 19 — Flask dashboard

**Placement:** `web/app.py` and `templates/dashboard.html` present API data without collecting metrics.

**Important code:** App factory receives config/engine/session factory. Dashboard has resource cards, disk/service/connectivity/alert panels, host context, and stale state. Text accompanies color.

**Run:**

```bash
./scripts/run_web.sh
```

**Expected:** `http://127.0.0.1:5000` renders panels after PostgreSQL has at least one run.

**Deliberate failure:** Empty DB makes API 404 and UI shows dashboard error rather than green. Diagnose agent/database setup; run a stored cycle.

**Common errors:** Collecting in a request; Flask debug exposure; color-only state; HTML-injecting server messages; binding publicly by default.

**Commit:** `feat: add Flask monitoring dashboard`

**Questions:** (1) Why app factory? (2) Why API-driven UI? (3) Why separate agent process? (4) How show stale? (5) Why loopback default?

## Stage 20 — Charts

**Placement:** `static/dashboard.js` fetches bounded history and draws basic local Canvas lines; no third-party/CDN dependency is introduced.

**Important code:** Points arrive ascending by timestamp, values remain numeric, chart bounds percentage values 0–100, and refresh occurs every 30 seconds.

**Run:**

```bash
python -m pytest tests/unit/test_web.py::test_dashboard_and_local_chart_asset_render -q
```

**Expected:** Template contains canvases and local JS contains `drawChart`.

**Deliberate failure:** No historical points draws an empty grid without throwing. Diagnose no data/range and collect cycles or adjust query bounds.

**Common errors:** CDN blocked by CSP; thousands of browser points; unordered time; formatting numbers server-side; chart treated as alert truth.

**Commit:** `feat: add basic resource history charts`

**Questions:** (1) Why bound points? (2) Why ascending time? (3) Why local JS? (4) Why Canvas is sufficient here? (5) Why retain raw API values?

## Stage 21 — Health endpoint

**Placement:** `web/health.py` combines Flask liveness, DB readiness, and latest-run freshness.

**Important code:** `/health/live` only proves web response. `/health` performs `SELECT 1`; no run is unknown/503; age >2 intervals warns; age >3 intervals is critical/503.

**Run:**

```bash
python -m pytest tests/unit/test_web.py::test_health_is_critical_when_agent_data_is_too_old -q
curl -i http://127.0.0.1:5000/health
```

**Expected:** Recent data returns 200; data older than 180 seconds at a 60-second interval returns 503.

**Deliberate failure:** Stop/pause agent while Flask remains alive. Diagnosis: liveness stays 200 but readiness detects stale last run. Fix agent/DB cause, not the dashboard color.

**Common errors:** Flask alive equals monitor healthy; stale green data; no component detail; DB exceptions as 500; negative age from clock error.

**Commit:** `feat: add database and agent health checks`

**Questions:** (1) Liveness versus readiness? (2) Why derive agent health? (3) Why missed intervals? (4) Why 503? (5) What if DB is down?

## Stage 22 — Tests

**Placement:** `tests/unit` isolates components; `tests/integration` holds explicitly authorized external PostgreSQL checks.

**Important code:** Providers, clocks, subprocesses, collection functions, and Flask client are controlled. SQLite checks fast relational behavior; opt-in PostgreSQL proves real `TIMESTAMPTZ` and schema round-trip.

**Run:**

```bash
python -m pytest -q
```

**Expected:** `85 passed, 1 skipped` without a dedicated PostgreSQL test URL.

**Deliberate failure:** Persistence transaction deliberately raises and proves rollback. Diagnose any leftover row as an atomicity bug.

**Common errors:** Tests depend on current load/network; destructive test points to production; skipped integration described as passed; coverage confused with correctness.

**Commit:** `test: cover monitoring success and failure paths`

**Questions:** (1) Why fake providers? (2) Why test boundaries? (3) Why opt-in Postgres? (4) What does rollback test prove? (5) What remains manual?

## Stage 23 — Documentation

**Placement:** `README.md`, architecture diagrams, stage guides, migration notes, deployment examples, and interview guide form the operations/learning boundary.

**Important content:** Exact setup/run/test commands, CV claim boundaries, REST routes, threshold semantics, security, limitations, failure diagnosis, and future improvements.

**Run:**

```bash
rg '^## ' README.md docs/*.md
```

**Expected:** Proposal, Stages 1–23, architecture, and interview material are discoverable. Mermaid-aware Markdown renders diagrams.

**Deliberate failure:** PostgreSQL client exists but server is down. Documentation distinguishes package, client, and readiness and provides `pg_isready`/startup diagnosis.

**Common errors:** README overclaims paging/fleet monitoring; stale test counts; secrets in examples; no limitations; diagrams diverge from code.

**Commit:** `docs: complete monitoring operations and interview guide`

**Questions:** (1) Can you explain every arrow? (2) Which claims are currently accurate? (3) How does a new operator run it? (4) Where are limitations recorded? (5) Which future improvement comes first and why?
