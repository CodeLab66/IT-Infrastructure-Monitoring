# Stage 4 — Metric Data Model

## Outcome

The project now has immutable, validated Python domain objects for host information, CPU, memory, swap, disk, uptime, network counters, service checks, connectivity checks, sanitized collector errors, and coherent collection results.

The model normalizes operational states, enforces units and ranges, requires timezone-aware timestamps, represents optional/failed measurements explicitly, and derives successful/partial/failed collection status. It contains no `psutil`, Bash, PostgreSQL, SQLAlchemy, or Flask code.

## Architecture placement

```text
psutil / Bash / socket collectors
               |
               v
       immutable domain.py objects
          /          |          \
 threshold evaluator |      structured logs
                     v
              PostgreSQL mapper
                     |
                Flask API/UI
```

The domain model is the common language between layers. A CPU collector will return `CpuMetrics`; the evaluator will read it; the persistence mapper will store it; and the API will serialize it. None of those consumers needs to understand the original `psutil` named tuple.

Keeping domain objects independent prevents:

- Flask dictionaries becoming the de facto data contract.
- SQLAlchemy objects leaking active database sessions into collectors.
- Collectors formatting values for the dashboard and losing precision.
- Missing metrics being converted to misleading zero values.

## Model catalogue

| Type | Responsibility | Important invariants |
|---|---|---|
| `HealthState` | UI/API metric state vocabulary | Includes OK, warning, critical, unknown, and stale |
| `RunStatus` | Unified-cycle result | Success, partial, or failed |
| `ServiceState` | Normalized `systemd` result | Active/inactive/failed/transitional/unknown |
| `CheckType` | Connectivity strategy | TCP, DNS, or ICMP |
| `HostInfo` | Host/OS context | Non-empty strings and aware boot time |
| `CpuMetrics` | Usage, 1/5/15 loads, CPU count | Percentage 0–100, non-negative loads, positive count |
| `MemoryMetrics` | Total/available/used/percent | Positive total, non-negative values not above total |
| `SwapMetrics` | Total/used/percent | Zero swap is valid; nonzero percent on zero total is invalid |
| `DiskMetrics` | Capacity per mount | Absolute mount, positive total, bounded byte fields/percentage |
| `UptimeMetrics` | Boot time and elapsed seconds | Aware timestamp and non-negative uptime |
| `NetworkCounters` | Cumulative bytes since boot | Non-negative integer counters |
| `ServiceCheck` | One service outcome | Typed state, duration, derived availability |
| `NetworkCheck` | One target outcome | Type/port consistency, duration/latency ranges, failed-check detail |
| `CollectorError` | Sanitized component failure | Component, exception type, and safe message are non-empty |
| `CollectionResult` | Coherent timestamped cycle | Typed immutable children, at least a measurement or error |

## Focused code and important lines

### String-valued state enums

```python
class HealthState(StrEnum):
    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"
    UNKNOWN = "unknown"
    STALE = "stale"
```

Enums prevent inconsistent free-text states such as `warn`, `Warning`, and `WARNING`. `StrEnum` values serialize naturally as stable lowercase API/database values. Unknown means the current measurement is not trustworthy; stale means a previous trustworthy measurement is too old.

### Immutable metric objects

```python
@dataclass(frozen=True, slots=True)
class CpuMetrics:
    usage_percent: float
    load_1: float
    load_5: float
    load_15: float
    logical_cpu_count: int
```

These fields preserve raw operational meaning. They do not include formatted strings such as `"25%"` or `"4 cores"`; formatting belongs to the API/dashboard boundary.

`frozen=True` prevents a later layer from rewriting collected evidence. `slots=True` rejects undeclared attributes and saves memory when many records are briefly handled.

### Validation at construction

```python
def __post_init__(self) -> None:
    _percentage(self.usage_percent, "usage_percent")
    _non_negative_number(self.load_1, "load_1")
    _positive_int(self.logical_cpu_count, "logical_cpu_count")
```

Invalid values fail where they enter the model, not much later during a database insert or chart render. Booleans are explicitly rejected as numbers because Python considers `bool` a subclass of `int`.

NaN and infinity are rejected because comparisons and JSON/database serialization can behave unexpectedly with non-finite values.

### Normalized load

```python
@property
def normalized_load_5(self) -> float:
    return self.load_5 / self.logical_cpu_count
```

A load of `4.0` is fully loaded on roughly four logical CPUs but severe on one. The model stores raw load and CPU count, then derives normalized load without discarding either fact.

### Linux memory semantics

```python
class MemoryMetrics:
    total_bytes: int
    available_bytes: int
    used_bytes: int
    usage_percent: float
```

`available_bytes` is more operationally useful than treating every cache page as unavailable. The model does not require `used + available == total`, because Linux/`psutil` categories and rounding do not guarantee that equation; it only ensures neither field exceeds total.

### Zero-swap handling

```python
if self.total_bytes == 0 and self.usage_percent != 0:
    raise ValueError("usage_percent must be zero when swap is not configured")
```

A host with no swap is a valid environment, not a collector failure. `is_configured` exposes that distinction so the evaluator can mark the swap threshold not applicable instead of critical.

### Timezone-aware time

```python
if value.tzinfo is None or value.utcoffset() is None:
    raise ValueError(f"{name} must be timezone-aware")
```

Naive datetimes do not say whether they represent UTC, server local time, or browser time. Requiring awareness makes later PostgreSQL `TIMESTAMPTZ` storage and historical comparison unambiguous.

### Availability derived from service state

```python
@property
def is_available(self) -> bool:
    return self.state is ServiceState.ACTIVE
```

Availability is derived rather than stored twice. This prevents impossible values such as `state=failed` with `is_available=True`.

### Network semantics

```python
if self.check_type is CheckType.TCP:
    if self.port is None:
        raise ValueError("port is required for a TCP check")
elif self.port is not None:
    raise ValueError("port is only valid for a TCP check")
```

TCP availability is about a host/port pair. DNS and ICMP strategies do not use that TCP port field. An unavailable check must include sanitized failure detail so operators can distinguish timeout, name resolution, refusal, and permission failures.

### Partial collection results

```python
@property
def status(self) -> RunStatus:
    if self.errors:
        return RunStatus.PARTIAL if self.has_measurements else RunStatus.FAILED
    return RunStatus.SUCCESS
```

If disk collection fails but CPU succeeds, the run is partial and CPU evidence remains usable. If every attempted measurement failed, the run is failed. Missing data is never replaced by zero.

Child collections must be tuples containing their declared frozen types. A `CollectionResult` with neither measurements nor errors is rejected because it cannot explain what the agent did.

## How to run Stage 4

Run the domain tests:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest tests/unit/test_domain.py -q
```

Try a valid CPU object:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -c '
from infra_monitor.domain import CpuMetrics
cpu = CpuMetrics(usage_percent=25.0, load_1=2.0, load_5=4.0, load_15=6.0, logical_cpu_count=4)
print(cpu)
print("normalized_load_5:", cpu.normalized_load_5)
'
```

## Expected output

```text
CpuMetrics(usage_percent=25.0, load_1=2.0, load_5=4.0, load_15=6.0, logical_cpu_count=4)
normalized_load_5: 1.0
```

The Stage 4 test module reports all domain tests passing. The complete repository currently reports 31 passing tests, including packaging and configuration.

## Deliberate failure, diagnosis, and fix

### Failure created

The parameterized test deliberately constructs CPU usage above the physical percentage range:

```python
CpuMetrics(
    usage_percent=100.1,
    load_1=0.1,
    load_5=0.1,
    load_15=0.1,
    logical_cpu_count=4,
)
```

Direct construction raises:

```text
ValueError: usage_percent must be between 0 and 100
```

Run the failure-path test:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest \
  tests/unit/test_domain.py::test_invalid_cpu_percentage_is_rejected -vv
```

### Diagnosis

The input violated the metric unit invariant. Treating `100.1` as valid could indicate a collector conversion bug—for example summing per-core percentages while labeling the result host percentage.

### Fix

The future CPU collector must use the host-wide `psutil.cpu_percent` result as a 0–100 value and pass valid raw load averages separately:

```python
CpuMetrics(25.0, 0.1, 0.1, 0.1, 4)
```

Do not clamp invalid input silently to 100; that would hide the collector bug and corrupt stored evidence.

## Common errors

### `usage_percent must be between 0 and 100`

Confirm the collector's unit and whether the value is host-wide or per-core. Do not divide or clamp until the source semantics are understood.

### `boot_time must be timezone-aware`

Convert epoch time using `datetime.fromtimestamp(epoch, tz=UTC)`, not a naive local-time constructor.

### `used_bytes cannot exceed total_bytes`

Verify that all fields use bytes from the same sample and source. Do not mix KiB, MB, and bytes.

### `port is required for a TCP check`

TCP availability needs a specific service port. Add the configured port or use the appropriate DNS/ICMP check type.

### `an unavailable network check must explain its error`

Catch the expected exception at the network collector boundary and store a sanitized category/message such as timeout or connection refused.

### `disks must be a tuple`

Convert the collector's temporary list with `tuple(results)` before constructing the immutable cycle result.

### `FrozenInstanceError`

Metric records are immutable. Create a new record if a legitimate transformation is required; do not rewrite collected evidence in place.

### Confusing unknown with zero

Use `None` plus `CollectorError` for a failed component. Zero CPU, zero swap use, and zero bytes are possible valid measurements and must remain distinguishable from failure.

## Suggested Git commit message

```text
feat: define immutable monitoring domain models
```

If Stages 3 and 4 are committed together instead, use:

```text
feat: add validated config and metric domain models
```

## Understanding questions

1. Why should the domain model store raw numeric values rather than dashboard-formatted strings?
2. Why is zero total swap valid while zero total physical memory or disk capacity is rejected?
3. Why does the memory model avoid requiring `used_bytes + available_bytes == total_bytes`?
4. How does `CollectionResult` distinguish success, partial success, and complete failure without converting missing data to zero?
5. Why are timezone-aware datetimes and immutable records important for trustworthy historical monitoring data?
