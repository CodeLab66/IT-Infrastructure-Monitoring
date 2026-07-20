# DevOps Internship Interview Guide

## Thirty-second explanation

“I built a single-host Linux monitoring agent using Python, `psutil`, and a safe Bash `systemctl` checker. It collects CPU/load, memory/swap, disk, uptime, service, network, host, and agent-health signals on a configurable interval. Pure evaluation logic assigns warning and critical states, while a PostgreSQL transaction stores each timestamped cycle and alert transition. A separate Flask process exposes bounded current/history APIs, a Canvas dashboard, and a health endpoint that detects stale agent data.”

## Important concepts to explain

### CPU percentage versus load

CPU percentage is busy time during a short sample. Linux load average is the average count of runnable or uninterruptible tasks over 1/5/15 minutes. Load is divided by logical CPU count for host-size context, but raw load is retained.

### Linux memory

`available` memory is preferred over treating all cache as unavailable. Swap total zero is valid and means not configured. Missing collection data is `unknown`, never numeric zero.

### Disk

Both utilization percentage and absolute free bytes matter. A large disk can have a high percentage but ample bytes; a small disk can run out with a less dramatic percentage.

### Availability

An inactive service and refused TCP connection are valid negative measurements, not Python exceptions. Failure of the checking mechanism itself—timeout calling the Bash script, missing executable, invalid output—is a collector error/unknown state.

### Alert noise control

Two breached cycles open an incident, stable fingerprints prevent duplicate alerts, severity can escalate, two recovered cycles resolve it, and percentage metrics must cross a five-point recovery hysteresis band.

### Transactions

One run, its metrics/checks, and its alert updates are committed together. On error the session rolls back, avoiding a “successful run” row with missing children caused by a partial commit.

### Health versus liveness

`/health/live` proves Flask can respond. `/health` also checks PostgreSQL and the time of the newest collection run. Old green measurements become stale and eventually make readiness return `503`.

### Testing

OS and network dependencies are injected or monkeypatched for deterministic unit tests. Flask uses its test client. SQLAlchemy behavior is tested with isolated SQLite, while timezone/PostgreSQL behavior has an explicit opt-in PostgreSQL integration test.

## Honest CV boundary

The project generates database/log alerts; it does not yet page a human. It monitors one host; it is not fleet management. It has basic charts; it does not claim Grafana. It stores PostgreSQL time-series rows; it does not claim a specialized time-series database.

## Likely questions

1. Why not collect metrics inside Flask? Separate process failure/timing boundaries.
2. Why PostgreSQL? Durable relational history, constraints, timestamps, indexed queries, and alert transactions.
3. Why Bash for service checks? It demonstrates Linux tooling while Python safely handles orchestration, timeouts, and typed results.
4. Why `shell=False`? It prevents shell metacharacters from being interpreted.
5. What happens when one collector fails? Successful metrics remain; the cycle is partial and the failed signal is unknown.
6. How do you avoid alert storms? Consecutive breaches, fingerprints, lifecycle updates, and recovery hysteresis.
7. How do you prevent unbounded dashboard queries? Allow-listed metrics, required bounds/default time window, row limits, and indexes.
8. What happens if PostgreSQL fails? The transaction rolls back, JSON logs record the error, readiness fails, and the next cycle retries without an unbounded memory queue.
9. What would you add next? Notification delivery, authentication/TLS, retention jobs, cgroup awareness, multiple agents/hosts, and later Prometheus/Grafana if scale justifies them.
