# Stage 1 — Environment Setup

## Outcome

The project now has an isolated Python 3.12 virtual environment, declared runtime and test dependencies, a fully resolved development lock file, ignore rules for generated/secrets files, and an executable environment verifier.

The Python portion is ready. PostgreSQL 16 server, client, libraries, and headers are installed. The current workspace cannot reach a server on the default local socket/port, so server startup/readiness must be resolved before Stage 12.

## Architecture placement

Environment setup is the foundation beneath every later component:

```text
Ubuntu Linux + Bash + PostgreSQL
               |
      Python 3.12 virtual environment
               |
  collectors / evaluator / persistence / Flask / tests
```

- Linux exposes `/proc`, load averages, filesystems, network counters, and `systemd` service state.
- Bash runs the later service-check script.
- Python runs the collector agent, evaluator, database layer, API, dashboard, and tests.
- The virtual environment isolates project Python packages from the operating system's packages.
- PostgreSQL will become the durable timestamped store in Stages 12–14.

No collector, database connection, Flask route, or monitoring configuration is implemented in this stage.

## Detected platform

| Component | Detected result | Stage 1 state |
|---|---|---|
| Operating system | Ubuntu 24.04.4 LTS, Linux x86_64 | Ready |
| Bash | 5.2.21 | Ready |
| Python | 3.12.3 | Ready |
| `venv` | Available | Ready |
| Project `.venv` | Python 3.12.3 | Ready |
| PostgreSQL Python driver | Psycopg 3.3.4 binary distribution | Ready |
| PostgreSQL runtime libraries | `libpq5` 16.14 | Ready |
| PostgreSQL headers | `libpq-dev` 16.14 / `pg_config` | Ready |
| `psql` / `pg_isready` | PostgreSQL 16.14 | Ready |
| Local PostgreSQL server package | PostgreSQL 16.14 | Installed; not currently responding on the default socket/port |
| `systemd` bus | Inaccessible in this workspace sandbox | Must be tested on the actual Linux host in Stage 9 |

## Files added

```text
.python-version
.gitignore
requirements.txt
requirements-dev.txt
requirements.lock
scripts/verify_environment.sh
docs/01-environment-setup.md
```

The `.venv/` directory also exists locally but is deliberately ignored by Git because it contains machine-specific generated files.

## Focused code and important lines

### `.python-version`

```text
3.12
```

This declares the intended Python minor release to tools such as `pyenv`. It does not install Python by itself. Python 3.12 is already supplied by Ubuntu 24.04 on this machine.

### `requirements.txt`

```text
Flask>=3.1,<4.0
psutil>=5.9,<8.0
psycopg[binary]>=3.2,<4.0
PyYAML>=6.0,<7.0
SQLAlchemy>=2.0,<3.0
```

- `Flask` will provide the dashboard and REST API.
- `psutil` provides portable Python access to Linux CPU, memory, swap, disk, uptime, and network counters.
- `psycopg[binary]` is the PostgreSQL driver. The binary extra simplifies development because it bundles required client components; a production build may choose the system-linked distribution after testing.
- `PyYAML` will read the non-secret monitoring configuration in Stage 3. Safe loading and schema validation are still required.
- `SQLAlchemy` separates Python persistence code from raw connection management and will define relational models in Stage 13.
- Lower bounds name the minimum supported feature line; upper bounds prevent unreviewed major-version changes.

### `requirements-dev.txt`

```text
-r requirements.txt
pytest>=8.0,<10.0
pytest-cov>=5.0,<8.0
```

`-r requirements.txt` ensures developers test with the runtime packages installed. `pytest` runs tests and `pytest-cov` measures which application lines the tests exercise. Coverage is evidence, not proof of correct behavior.

### `requirements.lock`

The lock file records the exact direct and transitive versions installed for this Linux/Python development environment. Use:

```bash
env -u PYTHONPATH .venv/bin/python -m pip install -r requirements.lock
```

`requirements.txt` remains the human-maintained compatibility policy; `requirements.lock` is the reproducible tested resolution. The lock must be regenerated and retested intentionally when dependencies are upgraded.

### `.gitignore`

- `.venv/`, Python caches, test caches, coverage output, and logs are generated artifacts.
- `.env` is ignored because it will hold local secrets in a later stage.
- `.env.example` will eventually be committed because it will contain names/placeholders, never real credentials.
- Ignoring `.vscode/` and `.idea/` avoids committing developer-specific editor state.

### `scripts/verify_environment.sh`

```bash
#!/usr/bin/env bash
set -Eeuo pipefail
```

The shebang selects Bash through the current `PATH`. Strict mode means: stop on an unhandled failed command (`-e`), inherit error traps in functions (`-E`), reject unset variables (`-u`), and propagate pipeline failures (`pipefail`). Explicit checks are placed inside `if` statements so expected negative results can be reported rather than terminating silently.

```bash
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="${PROJECT_DIR}/.venv/bin/python"
```

`BASH_SOURCE[0]` locates the verifier itself. Resolving its parent makes the check work regardless of the caller's current directory. Calling `.venv/bin/python` directly avoids accidentally using the global interpreter.

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 "${VENV_PYTHON}" -c \
    'import flask, psutil, psycopg, pytest, sqlalchemy, yaml'
```

`env -u PYTHONPATH` removes externally injected Python package paths for this command. `PYTHONNOUSERSITE=1` prevents user-level packages from hiding missing project dependencies. Successful imports prove that the virtual environment contains the required importable modules.

```bash
"${VENV_PYTHON}" -m pip check
```

Running pip as a module guarantees it belongs to the selected interpreter. `pip check` validates installed dependency metadata; it does not test application behavior.

The PostgreSQL checks currently produce warnings rather than a failed exit because database code begins at Stage 12. Required Linux/Python failures return exit code 1, which later makes the verifier useful in CI.

## How to create the environment

Run from the repository root:

```bash
python3 -m venv .venv
env -u PYTHONPATH .venv/bin/python -m pip install -r requirements.lock
bash scripts/verify_environment.sh
```

Activation is optional. Direct interpreter paths are less ambiguous in automation. For an interactive shell:

```bash
source .venv/bin/activate
unset PYTHONPATH
export PYTHONNOUSERSITE=1
python --version
```

`deactivate` leaves the interactive virtual environment when finished.

## PostgreSQL prerequisite

The local server and client were installed on Ubuntu 24.04 with:

```bash
sudo apt-get update
sudo apt-get install -y postgresql-16 postgresql-client-16
psql --version
pg_isready
```

Expected version output begins with `psql (PostgreSQL) 16`. The current `pg_isready` result is `/var/run/postgresql:5432 - no response`; that means the client exists but no server is accepting connections at the default socket/port. On the actual host, inspect/start PostgreSQL with `sudo systemctl status postgresql` and `sudo systemctl start postgresql`. Database creation remains part of Stage 12.

Do not place a database password on the shell command line or commit one to Git. Database user/schema creation belongs to Stage 12.

## Expected verifier output on the current host

```text
PASS: Linux operating system detected
PASS: Bash 5.2.21(1)-release is supported
PASS: project virtual environment uses Python 3.12.3
PASS: runtime and test dependencies import successfully
PASS: Python dependency graph has no broken requirements
PASS: PostgreSQL client tools are installed: psql (PostgreSQL) 16.14 (...)
WARN: PostgreSQL is installed but no server is accepting connections on the default socket/port
PASS: PostgreSQL development metadata is available: PostgreSQL 16.14 (...)
Environment is ready for the Python-only build stages.
```

After the PostgreSQL service is started and accepts default local connections, the warning becomes a `PASS` line.

## Deliberate failure, diagnosis, and fix

### Failure performed

The workstation shell exports a ROS development `PYTHONPATH`. Running the initial project check without removing it produced unrelated errors such as:

```text
ament-clang-format ... requires setuptools, which is not installed
launch-ros ... requires setuptools, which is not installed
```

### Diagnosis

The `.venv/pyvenv.cfg` correctly said `include-system-site-packages = false`, but `sys.path` still contained `/opt/ros/jazzy/...` and another workspace. A virtual environment prevents normal system-site inheritance; it cannot override an explicit `PYTHONPATH` exported by the parent shell.

Useful diagnostic commands are:

```bash
printf '%s\n' "${PYTHONPATH-<unset>}"
.venv/bin/python -c 'import sys; print("\n".join(sys.path))'
```

### Fix applied

The verifier executes project Python commands through `env -u PYTHONPATH` and sets `PYTHONNOUSERSITE=1`. With those controls:

```text
No broken requirements found.
```

The fix does not modify or damage the user's ROS environment; it isolates only monitoring-project commands.

## Common errors

### `No module named venv` or `ensurepip is not available`

The Ubuntu Python virtual-environment package is absent. Install the package matching the interpreter, commonly `sudo apt-get install python3.12-venv`, then recreate `.venv`.

### `externally-managed-environment`

Pip is being run against Ubuntu's system interpreter. Use `.venv/bin/python -m pip ...`; do not bypass the operating system protection with `--break-system-packages`.

### `No matching distribution found` with DNS warnings

This often means the package index could not be reached, not that Flask does not exist. Check DNS/proxy/network access, then rerun the install. Do not loosen version constraints merely to hide a network failure.

### `psql: command not found`

`libpq-dev` supplies headers and `pg_config`, but not necessarily the `psql` program. Install `postgresql-client-16`.

### `pg_isready: no response`

The client is installed, but the server is stopped, listening elsewhere, blocked, or not installed. Check the PostgreSQL service, socket/host, port, and logs.

### `Failed to connect to bus: Operation not permitted`

The command is running in a restricted container/sandbox without access to host `systemd`. Perform Stage 9 service integration on the actual Linux host or explicitly document the test adapter; do not treat sandbox bus denial as proof that the real service is down.

### Dependency leakage from another project

Inspect `PYTHONPATH` and `sys.path`, unset external paths for project commands, and ensure `PYTHONNOUSERSITE=1`. Installing missing packages from the unrelated project into this `.venv` is the wrong fix.

## Security and operations notes

- Never use `sudo pip`; the project environment belongs to the project user.
- Do not commit `.venv`, `.env`, logs, database dumps, or credentials.
- Review dependency upgrades and run `pip check` plus the test suite before updating the lock.
- `psycopg[binary]` is appropriate for this development build, but production deployment should evaluate system-linked Psycopg and patch management.
- The verifier deliberately reports PostgreSQL absence instead of downloading or starting system software unexpectedly.

## Suggested Git commit message

```text
chore: establish Python monitoring development environment
```

## Understanding questions

1. Why should project dependencies be installed in `.venv` instead of with `sudo pip` into Ubuntu's system Python?
2. What different purposes do `requirements.txt` and `requirements.lock` serve?
3. Why can an exported `PYTHONPATH` contaminate an otherwise isolated virtual environment, and how does the verifier prevent it?
4. What is the difference between having `libpq-dev`, having the `psql` client, and having a running PostgreSQL server?
5. Why does `pip check` help validate the environment but not prove that collectors, alerts, or the Flask dashboard work correctly?
