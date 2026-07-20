# Stage 5 — CPU Collector

## Outcome

The project now collects five CPU facts from the local Linux host through `psutil`:

1. Host-wide CPU usage percentage over a configured sampling window
2. 1-minute load average
3. 5-minute load average
4. 15-minute load average
5. Logical CPU count

The collector returns the immutable `CpuMetrics` domain model from Stage 4. That model also derives normalized 1/5/15-minute load values by dividing raw load by the logical CPU count.

The collector validates its sample interval, uses a narrow injectable `psutil` interface for deterministic tests, and converts operating-system/provider/model failures into `CpuCollectionError`. It does not evaluate thresholds, write logs, store data, schedule cycles, or render Flask output yet.

## Architecture placement

```text
Linux scheduler and /proc statistics
                 |
              psutil
                 |
 collectors/cpu.py ----> CpuCollectionError on failure
                 |
             CpuMetrics
                 |
      future unified collection cycle
         /          |           \
  thresholds    PostgreSQL    Flask API/UI
```

The CPU collector knows how to ask the operating system for CPU facts. It does not know whether `75%` is warning, which database table receives the value, or how a chart displays it. Those decisions belong to later boundaries.

## Files added

```text
src/infra_monitor/collectors/cpu.py
tests/unit/test_cpu_collector.py
docs/05-cpu-collector.md
```

The existing Stage 3 setting `collector.cpu_sample_interval_seconds` supplies the collection window. The example uses `0.5` seconds.

## Focused implementation

```python
def collect_cpu(
    sample_interval_seconds: float,
    *,
    provider: CpuStatsProvider = psutil,
) -> CpuMetrics:
```

- `sample_interval_seconds` makes the measurement window explicit and configurable.
- `provider` defaults to the real `psutil` module.
- The `*` forces `provider` to be named, making test injection obvious at call sites.
- The return type promises validated domain data rather than a `psutil` tuple or unstructured dictionary.

## Important lines explained

### Narrow provider protocol

```python
class CpuStatsProvider(Protocol):
    def cpu_percent(self, interval: float | None = None, percpu: bool = False) -> float: ...
    def getloadavg(self) -> tuple[float, float, float]: ...
    def cpu_count(self, logical: bool = True) -> int | None: ...
```

The collector depends on only three operations instead of every `psutil` feature. A protocol documents that contract for static tools and permits a small fake provider in tests. Production passes the real module; unit tests pass deterministic Python objects without reading the actual host.

### Sampling-window validation

```python
MIN_SAMPLE_INTERVAL_SECONDS = 0.1
MAX_SAMPLE_INTERVAL_SECONDS = 5.0
```

A positive blocking interval gives `psutil` time to measure CPU activity between two internal readings. Values below 0.1 seconds may be too noisy for this dashboard. Values above 5 seconds unnecessarily delay every collection cycle. The Stage 3 loader and collector both validate this boundary because the collector may be called independently.

```python
if isinstance(value, bool) or not isinstance(value, (int, float)):
    raise TypeError("sample_interval_seconds must be a number")
```

Python treats `True` as integer `1`; explicitly rejecting booleans prevents a YAML/programming error from looking like a valid one-second interval. NaN and infinity are also rejected.

### CPU usage

```python
usage_percent = provider.cpu_percent(interval=interval, percpu=False)
```

With `interval > 0`, this call blocks for the requested window and returns the percentage of time the logical CPUs were busy during that window. `percpu=False` requests one host-wide value in the 0–100 range. It does not return one value per CPU and the collector never sums per-core percentages.

The percentage is not a permanent state and not an instantaneous hardware reading; it is a short utilization sample.

### Load averages

```python
load_1, load_5, load_15 = provider.getloadavg()
```

Linux load average represents the average number of runnable or uninterruptible tasks over three time windows. It is not a percentage. High load with moderate CPU can indicate tasks waiting in uninterruptible I/O. Raw values are preserved so the dashboard can show familiar Linux numbers.

### CPU-count context

```python
logical_cpu_count = provider.cpu_count(logical=True)
```

Logical CPU count includes hardware threads visible to the OS. A load of `4.0` has different meaning on a 2-CPU and a 16-CPU host. `psutil` documents that count as potentially unknown, so `None` becomes a collection failure rather than causing division by zero or being guessed.

### Typed result

```python
return CpuMetrics(
    usage_percent=usage_percent,
    load_1=load_1,
    load_5=load_5,
    load_15=load_15,
    logical_cpu_count=logical_cpu_count,
)
```

`CpuMetrics` revalidates percentages, load values, and CPU count. This defense catches a provider bug or unit-conversion mistake at the boundary. The collector does not round; presentation code can round later without corrupting stored evidence.

Normalized load remains a derived property:

```python
normalized_load_5 = load_5 / logical_cpu_count
```

Approximately `1.0` means the 5-minute load equals the number of logical CPUs. It is a useful general comparison, not proof that every CPU was continuously saturated.

### Error normalization

```python
except Exception as exc:
    raise CpuCollectionError(
        f"CPU collection failed ({type(exc).__name__}): {exc}"
    ) from exc
```

The future orchestrator needs one CPU-specific exception rather than separate handling for `OSError`, `PermissionError`, malformed provider data, and model validation errors. `raise ... from exc` preserves the original cause for tests and future structured logging.

`KeyboardInterrupt` and `SystemExit` are not caught because they derive from `BaseException`, not `Exception`; operators must still be able to stop the agent.

The sample-interval validation occurs before this block because an invalid caller/configuration argument is not an OS collection failure.

## Unit-test design

`FakeCpuProvider` returns fixed values and records calls. Tests verify:

- Exact `CpuMetrics` output
- Host-wide `percpu=False` behavior
- Sample interval forwarding and integer-to-float normalization
- Rejection of zero, excessive, infinite, NaN, boolean, string, and `None` intervals
- Provider exception normalization and preserved exception cause
- `None` logical CPU count handling
- Rejection of an impossible provider percentage

These tests do not depend on the current host load, so they remain reliable when the laptop or CI runner is busy.

## How to run Stage 5

Run only the CPU collector tests:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest tests/unit/test_cpu_collector.py -q
```

Expected test result:

```text
............                                                             [100%]
12 passed in ...s
```

Collect real CPU data using the configured sample interval:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 .venv/bin/python -c '
from dataclasses import asdict
import json
from infra_monitor.collectors.cpu import collect_cpu
from infra_monitor.config import load_config

config = load_config("config/monitoring.example.yaml", environ={})
cpu = collect_cpu(config.collector.cpu_sample_interval_seconds)
result = asdict(cpu) | {
    "normalized_load_1": cpu.normalized_load_1,
    "normalized_load_5": cpu.normalized_load_5,
    "normalized_load_15": cpu.normalized_load_15,
}
print(json.dumps(result, indent=2, sort_keys=True))
'
```

No root privileges, PostgreSQL connection, network access, or Flask process is required.

## Actual local output

One Stage 5 run on the development host produced:

```json
{
  "load_1": 1.02099609375,
  "load_15": 1.0263671875,
  "load_5": 0.8505859375,
  "logical_cpu_count": 12,
  "normalized_load_1": 0.0850830078125,
  "normalized_load_15": 0.08553059895833333,
  "normalized_load_5": 0.07088216145833333,
  "usage_percent": 5.2
}
```

Your values should differ because CPU usage and load change continuously. The required shape, types, and ranges should remain stable.

Interpretation of this sample:

- The CPUs were busy for about 5.2% of the short sample window.
- The 5-minute runnable/uninterruptible workload averaged about 0.85 tasks.
- With 12 logical CPUs, normalized 5-minute load was about 0.071, well below one task per logical CPU.
- Threshold state is intentionally not calculated until Stage 15.

## Deliberate failure, diagnosis, and fix

### Failure created

The failure test uses a provider whose logical CPU count is unavailable:

```python
class MissingCountProvider(FakeCpuProvider):
    def cpu_count(self, logical: bool = True) -> int | None:
        return None
```

Run it:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest \
  tests/unit/test_cpu_collector.py::test_missing_logical_cpu_count_is_a_collection_failure -vv
```

The test passes by confirming this controlled error:

```text
CpuCollectionError: CPU collection failed (ValueError): psutil could not determine the logical CPU count
```

### Diagnosis

Usage and load might have been collected, but normalized load cannot be calculated truthfully without CPU-count context. Substituting `1` would make a 12-CPU host appear twelve times more loaded. Returning a partially initialized `CpuMetrics` is also impossible because its invariants require a positive count.

### Fix

On a real host:

1. Check whether `python -c 'import psutil; print(psutil.cpu_count(logical=True))'` returns an integer.
2. Inspect container/cgroup CPU visibility and `/proc/cpuinfo` accessibility.
3. Confirm the installed `psutil` version supports the environment.
4. Record the CPU collector error as an unknown CPU state in the future unified cycle while continuing other collectors.

The correct fix restores trustworthy CPU-count visibility; it does not invent a fallback value.

## Common errors

### CPU usage unexpectedly reports `0.0`

A non-blocking first `cpu_percent(interval=None)` call may have no previous reference sample. This collector deliberately uses a positive blocking interval. Confirm the configured interval is passed to this function.

### CPU usage exceeds 100

The wrong source was probably supplied, such as summing a `percpu=True` list. The collector explicitly requests `percpu=False`, and `CpuMetrics` rejects values over 100.

### Load average is higher than CPU percentage suggests

Load includes runnable tasks and tasks in uninterruptible sleep, commonly I/O waits. CPU percentage and load measure different phenomena; inspect disk/process/I/O context rather than assuming one value is wrong.

### `psutil could not determine the logical CPU count`

Inspect procfs/cgroup visibility and the execution environment. Do not default to one CPU.

### Collection cycles become slow

`cpu_percent(interval=...)` intentionally blocks for the sample duration. Keep it between 0.1 and 5 seconds and ensure the eventual cycle duration remains below the overall collection interval.

### Host and container CPU views differ

Depending on runtime/cgroup configuration, `psutil` may expose host-visible logical CPUs rather than an application's CPU quota. The initial project monitors the Linux environment it runs in; cgroup quota-aware normalization is a future refinement.

### Error shows as zero CPU

That is a caller bug. Catch `CpuCollectionError`, store a `CollectorError`, and represent CPU as `None`/unknown. Zero is a legitimate idle measurement and must not mean failure.

## Security and performance notes

- CPU collection normally requires no root privileges.
- No subprocess, shell input, network request, secret, or database access occurs.
- One call blocks for the configured sampling window; on the example configuration this costs approximately 0.5 seconds per cycle.
- The collector preserves full numeric precision. Rounding belongs at presentation time.
- Errors should be structured/logged once by the future orchestrator rather than redundantly in this low-level function.

## Suggested Git commit message

```text
feat: add psutil CPU metrics collector
```

## Understanding questions

1. Why does the collector use a positive `cpu_percent` interval, and what trade-off does that create for collection-cycle duration?
2. Why are CPU usage percentage and Linux load average different signals that can legitimately disagree?
3. Why must load average be stored with logical CPU count, and what does normalized load add?
4. How does provider injection make the unit tests deterministic without mocking the whole operating system?
5. Why should `CpuCollectionError` become unknown CPU data rather than a stored value of zero?
