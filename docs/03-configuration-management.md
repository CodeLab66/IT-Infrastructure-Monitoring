# Stage 3 — Configuration Management

## Outcome

The monitoring application now loads operational policy from strict YAML and deployment-specific values from an explicit environment-variable allow-list. It rejects malformed YAML, missing fields, unknown keys, invalid ranges, unsafe service names, duplicate targets, incompatible network target options, and incorrectly ordered thresholds.

Database credentials and the Flask secret are never accepted from the committed YAML file. A command named `infra-monitor-config` validates the effective configuration and prints a secret-free JSON summary.

## Architecture placement

```text
config/monitoring.example.yaml       process environment
  operational policy                  secrets + deployment overrides
              \                         /
               \                       /
                config.load_config()
                         |
                  immutable AppConfig
                         |
      agent / collectors / evaluator / persistence / Flask
```

Configuration is an input boundary. Later modules receive an already validated `AppConfig`; they should not repeatedly read YAML or directly interpret arbitrary environment variables.

### Precedence

1. YAML supplies the normal operational policy.
2. Supported environment variables override only their documented YAML/default values.
3. CLI options select the configuration file and whether a database URL is mandatory; they do not contain secrets.

There is no automatic `.env` loading. Development users may export variables from a private mechanism, while a future `systemd` unit can use an `EnvironmentFile` with restrictive permissions.

## Files added or changed

```text
.env.example
config/monitoring.example.yaml
src/infra_monitor/config.py
src/infra_monitor/config_cli.py
tests/unit/test_config.py
pyproject.toml
```

`pyproject.toml` now exposes the command:

```toml
[project.scripts]
infra-monitor-config = "infra_monitor.config_cli:main"
```

Setuptools creates `.venv/bin/infra-monitor-config`, which calls `main()` without requiring a handwritten shell wrapper.

## Configuration catalogue

| Section/value | Meaning | Validation |
|---|---|---|
| `collector.interval_seconds` | Delay between collection cycles | Integer, 5–3600 seconds |
| `cpu_sample_interval_seconds` | Measurement window used by the future CPU collector | Number, 0.1–5 seconds |
| `filesystems` | Mount points to measure | Non-empty, absolute POSIX paths, no duplicates |
| `services` | `systemd` units to check | Unique names matching the safe `*.service` allow-list pattern |
| `network_targets` | Named TCP/DNS/ICMP checks | Unique safe names, non-empty host, 0.1–30 second timeout |
| TCP `port` | Endpoint port | Required for TCP, forbidden for DNS/ICMP, 1–65535 |
| `include_network_counters` | Collect cumulative bytes sent/received | Strict YAML boolean |
| `thresholds` | Warning and critical boundaries | Every required rule present and correctly ordered |
| `alerting` | Consecutive breach/recovery and staleness policy | Bounded integer/number values |
| `web` | Bind address, port, and history limits | Non-empty bind address and bounded integers |

Supported environment variables:

| Variable | Purpose | Secret? |
|---|---|---|
| `INFRA_MONITOR_DATABASE_URL` | PostgreSQL/Psycopg connection URL | Yes |
| `INFRA_MONITOR_SECRET_KEY` | Future Flask signing secret | Yes |
| `INFRA_MONITOR_COLLECTION_INTERVAL_SECONDS` | Deployment-specific cycle interval | No |
| `INFRA_MONITOR_BIND_HOST` | Flask bind interface override | No |
| `INFRA_MONITOR_PORT` | Flask port override | No |
| `INFRA_MONITOR_LOG_LEVEL` | DEBUG/INFO/WARNING/ERROR/CRITICAL | No |

## Focused code and important lines

### Safe YAML loading

```python
raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
```

`Path.read_text` makes the file and encoding explicit. `yaml.safe_load` accepts ordinary data types but refuses Python-object construction tags. A general `yaml.load` call on untrusted content could instantiate unsafe objects.

The loader converts file-not-found, permission, YAML syntax, and other operating-system errors into `ConfigError` with the relevant safe path and cause.

### Unknown-key rejection

```python
_reject_unknown(
    root,
    {"collector", "thresholds", "alerting", "web"},
    "configuration root",
)
```

Every mapping has an allow-list. Without this check, `intervaal_seconds` would be silently ignored while the default interval remained active—a dangerous configuration that appears accepted.

### Frozen typed configuration

```python
@dataclass(frozen=True, slots=True)
class CollectorConfig:
    interval_seconds: int
    cpu_sample_interval_seconds: float
    filesystems: tuple[str, ...]
```

- `frozen=True` prevents one component from changing shared configuration after startup.
- `slots=True` prevents accidental attributes and reduces small-object overhead.
- Tuples keep list-like configuration immutable.
- Types make the contract visible to later modules and development tools.

### Safe service allow-list

```python
SERVICE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.@:-]+\.service$")
```

Configured units must be explicit `.service` names using a restricted character set. A later subprocess call will still pass the value as an argument array rather than interpolating it into shell text; validation and safe process invocation are complementary controls.

### Threshold ordering

```python
if self.direction == "above" and self.warning >= self.critical:
    raise ConfigError("an 'above' warning threshold must be below critical")
if self.direction == "below" and self.warning <= self.critical:
    raise ConfigError("a 'below' warning threshold must be above critical")
```

High CPU becomes worse as the value rises, so warning must be below critical. Low free space becomes worse as the value falls, so its warning byte value must be above critical. This distinction prevents incorrect disk-free evaluation later.

### Environment overrides

```python
env = os.environ if environ is None else environ
```

Production uses the real environment. Tests supply a plain mapping, which makes configuration behavior deterministic without editing the developer's process.

Only named variables are read. Numeric variables go through the same bounded validation as YAML. `warning` as a log level is normalized to `WARNING`.

### Secret redaction

```python
@dataclass(frozen=True, slots=True, repr=False)
class SecretValue:
    _value: str

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "SecretValue('********')"
```

Normal `repr()` and `str()` never expose the value. Only the database/Flask boundary should call `reveal()`. This reduces accidental disclosure but does not make the secret encrypted in process memory.

### Safe CLI summary

```python
"database_configured": config.database_url is not None,
"secret_key_configured": config.secret_key is not None,
```

The validator reports presence as a boolean. It never serializes a credential or calls `reveal()`.

Returning code `0` means valid. A configuration failure prints one actionable line to standard error and returns code `2`, which distinguishes invalid operator input from a software crash.

## How to run Stage 3

Reinstall editable metadata once after the new command is added:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pip install --no-deps --no-build-isolation --editable .
```

Validate the committed safe example:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/infra-monitor-config --config config/monitoring.example.yaml
```

Validate database-enabled configuration without displaying its secret:

```bash
INFRA_MONITOR_DATABASE_URL='postgresql+psycopg://monitor_user:password@localhost/infra_monitor' \
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/infra-monitor-config \
  --config config/monitoring.example.yaml \
  --require-database
```

Run only the configuration tests:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest tests/unit/test_config.py -q
```

## Expected output

The safe example summary contains:

```json
{
  "collection_interval_seconds": 60,
  "database_configured": false,
  "filesystems": ["/"],
  "log_level": "INFO",
  "network_targets": ["cloudflare_dns"],
  "secret_key_configured": false,
  "services": ["ssh.service", "postgresql.service"],
  "status": "valid"
}
```

The exact formatting uses indented JSON. No database URL or secret value appears.

## Deliberate failure, diagnosis, and fix

### Failure created

The test replaces the service allow-list with:

```yaml
services:
  - ssh.service; reboot
```

Run the deliberate failure test:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest \
  tests/unit/test_config.py::test_unsafe_service_name_is_rejected -vv
```

The test passes because loading the unsafe configuration raises:

```text
ConfigError: unsafe service name 'ssh.service; reboot'; expected an allow-listed *.service unit name
```

### Diagnosis

The semicolon and space indicate shell syntax rather than one valid `systemd` unit argument. Accepting it would be unsafe if a later implementation mistakenly used shell interpolation.

### Fix

Use one explicit unit name:

```yaml
services:
  - ssh.service
```

The future Bash checker must additionally quote arguments and the Python adapter must invoke subprocesses with an argument list and `shell=False`.

## Common errors

### `configuration file not found`

Run from the repository root or pass an explicit correct path with `--config`. Do not silently fall back to a different production file.

### `mapping values are not allowed here`

The YAML indentation or colon syntax is invalid. Use spaces, keep child keys consistently indented, and rerun the validator.

### `configuration root has unknown keys`

Check spelling and nesting. Unknown keys are intentional failures, not forward-compatible warnings.

### `warning threshold must be below critical`

For utilization rules, raise the critical value above warning. Disk-free bytes use the reverse ordering because lower free space is worse.

### `INFRA_MONITOR_DATABASE_URL is required`

The `--require-database` option was used without exporting the variable. Export a PostgreSQL URL through a private environment mechanism; do not add it to committed YAML.

### Secret appears in terminal history

Inline environment examples are convenient for learning but can enter shell history. For real deployment, use a root/owner-readable environment file or secret manager and restrict file permissions.

### Environment override seems ignored

Only documented `INFRA_MONITOR_*` variables are supported. Confirm spelling and inspect the safe CLI summary.

## Suggested Git commit message

```text
feat: add validated monitoring configuration
```

## Understanding questions

1. Why are threshold policy and service/target lists suitable for YAML while database credentials are not?
2. Why should unknown configuration keys fail startup instead of being ignored?
3. Why is disk-free threshold ordering the reverse of CPU-usage ordering?
4. What security risk is reduced by both service-name validation and `shell=False` argument-based subprocess execution?
5. What does `SecretValue` protect against, and what does it not protect against?
