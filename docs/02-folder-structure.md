# Stage 2 — Folder Structure and Package Boundaries

## Outcome

The repository now has an installable `src/`-layout Python package with explicit boundaries for collection, evaluation, persistence, and web presentation. It also has dedicated locations for configuration examples, database migrations, unit tests, integration tests, fixtures, scripts, and documentation.

Two smoke tests prove that the installed distribution version matches the imported package and that every planned subpackage is importable. No monitoring behavior has been implemented yet.

## Architecture placement

```text
Linux / psutil / Bash
          |
    collectors/          config/ (Stage 3)
          |
     domain model (Stage 4)
          |
     evaluation/
          |
     persistence/ <----> PostgreSQL
          |
         web/ <--------> API and dashboard
```

The folders define dependency direction and ownership:

- `collectors/` will translate operating-system observations into typed domain data.
- `evaluation/` will make threshold and alert decisions without knowing about Flask.
- `persistence/` will own PostgreSQL sessions, models, transactions, and queries.
- `web/` will read application data and present REST/HTML responses.
- `config/` will hold non-secret example configuration; secrets remain environmental.
- `migrations/` will contain auditable database schema changes.
- `tests/unit/` will test one boundary in isolation.
- `tests/integration/` will test interactions such as persistence plus PostgreSQL.
- `tests/fixtures/` will hold deterministic reusable test inputs, never production data.

Defining these boundaries early avoids a single Flask file that collects metrics, opens database connections, evaluates thresholds, and renders HTML in one tightly coupled process.

## Current folder tree

```text
IT-Infrastructure-Monitoring/
├── config/
│   └── README.md
├── docs/
│   ├── 01-environment-setup.md
│   ├── 02-folder-structure.md
│   └── PROJECT_PROPOSAL.md
├── migrations/
│   └── README.md
├── scripts/
│   └── verify_environment.sh
├── src/
│   └── infra_monitor/
│       ├── __init__.py
│       ├── collectors/
│       │   └── __init__.py
│       ├── evaluation/
│       │   └── __init__.py
│       ├── persistence/
│       │   └── __init__.py
│       └── web/
│           └── __init__.py
├── tests/
│   ├── fixtures/
│   │   └── README.md
│   ├── integration/
│   │   └── README.md
│   └── unit/
│       └── test_package_structure.py
├── .gitignore
├── .python-version
├── pyproject.toml
├── requirements-dev.txt
├── requirements.lock
└── requirements.txt
```

Generated `.venv`, cache, bytecode, coverage, and editable-install metadata are intentionally excluded from this tree and Git.

## Focused code and important lines

### Packaging metadata

```toml
[build-system]
requires = ["setuptools>=68,<82"]
build-backend = "setuptools.build_meta"
```

`build-system` tells pip how to build/install this repository. The compatible Setuptools range is bounded below for modern editable-install support and above to prevent an unreviewed major change. `setuptools.build_meta` is the standard PEP 517 backend used for the build.

```toml
[project]
name = "infra-monitor"
version = "0.1.0"
description = "Single-host Linux infrastructure monitoring and alerting dashboard"
requires-python = ">=3.12,<3.13"
dynamic = ["dependencies"]
```

- `name` is the installable distribution name used by pip and `importlib.metadata`.
- `version` is the current project release identifier.
- `description` states the deliberately limited initial scope.
- `requires-python` rejects unsupported interpreter versions instead of failing later in obscure ways.
- `dynamic = ["dependencies"]` declares that dependencies come from another configured source rather than an inline TOML list.

```toml
[tool.setuptools.dynamic]
dependencies = {file = ["requirements.txt"]}
```

Runtime dependency metadata is read from the existing Stage 1 requirements file. This avoids manually maintaining the same runtime list twice.

```toml
[tool.setuptools.packages.find]
where = ["src"]
include = ["infra_monitor*"]
```

Setuptools searches under `src`, not the repository root. The include rule packages `infra_monitor` and its subpackages while excluding tests, docs, and configuration files.

```toml
[tool.pytest.ini_options]
addopts = "-ra"
testpaths = ["tests"]
```

Pytest searches only under `tests`. `-ra` prints useful summaries for skipped, failed, and other non-passing outcomes without enabling excessive output.

### Root package

```python
"""Linux infrastructure monitoring and alerting application."""

__version__ = "0.1.0"

__all__ = ["__version__"]
```

The docstring describes the package. `__version__` exposes the current application version for future agent records and health output. `__all__` documents the deliberately public symbol; internal modules should not become an accidental public API.

The four subpackage `__init__.py` files currently contain only boundary docstrings. Their presence makes the boundaries explicit Python packages without pretending that their later-stage behavior exists.

### Package smoke tests

```python
from importlib import import_module
from importlib.metadata import version

import infra_monitor
```

`import_module` checks subpackages from string names. `importlib.metadata.version` reads the installed distribution's metadata. A normal `infra_monitor` import proves the current interpreter can resolve the installed package.

```python
assert version("infra-monitor") == infra_monitor.__version__
```

The distribution uses a hyphen while Python imports use an underscore. This assertion prevents the packaging version and runtime-reported version from silently disagreeing.

```python
for package_name in package_names:
    assert import_module(package_name) is not None
```

The loop confirms every architecture boundary is packaged and importable. It does not test collector or database behavior; those modules do not exist yet.

## Why use a `src/` layout?

With code directly in the repository root, `python` and pytest can sometimes import it from the current working directory even when packaging configuration is broken. Under `src/`, a clean interpreter cannot import `infra_monitor` until the distribution is correctly installed or `src` is explicitly injected. This makes packaging errors visible early and makes local tests closer to installed behavior.

An editable install does not copy the source into `.venv`. It installs metadata and a link/import mechanism pointing back to `src/`, so code changes are visible immediately while the import path still behaves like an installed package.

## How to install and check Stage 2

Run these commands from the repository root:

```bash
./scripts/verify_environment.sh
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pip install --no-deps --no-build-isolation --editable .
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -c 'import infra_monitor; print(infra_monitor.__version__)'
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pytest -q
```

- `--editable .` installs the current repository as an editable distribution.
- `--no-deps` avoids reinstalling dependencies already established from the lock file.
- `--no-build-isolation` uses the reviewed Setuptools version already installed in `.venv` rather than creating a temporary build environment and downloading another version.
- Clearing `PYTHONPATH` keeps unrelated ROS workspaces out of package discovery and testing.

To inspect where Python found the package:

```bash
env -u PYTHONPATH .venv/bin/python -c \
  'import infra_monitor; print(infra_monitor.__file__)'
```

The result should point into this repository's `src/infra_monitor` directory.

## Expected output

Package import:

```text
0.1.0
```

Tests:

```text
..                                                                       [100%]
2 passed in ...s
```

Environment verification currently passes the Linux, Bash, Python, dependencies, PostgreSQL client, and PostgreSQL metadata checks. It warns that the installed PostgreSQL server is not accepting connections on the default socket/port; that is resolved before Stage 12.

## Deliberate failure, diagnosis, and fix

### Failure created

After creating `src/infra_monitor` but before installing the distribution, this clean command was run:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -c 'import infra_monitor'
```

Expected and observed failure:

```text
ModuleNotFoundError: No module named 'infra_monitor'
```

### Diagnosis

This was not missing source code. The package intentionally lives below `src/`, and the clean interpreter had neither an installed distribution nor an unsafe manually injected `PYTHONPATH=src`. The failure proved that the `src/` layout was preventing an accidental repository-root import.

Diagnostics:

```bash
find src/infra_monitor -maxdepth 2 -type f
env -u PYTHONPATH .venv/bin/python -m pip show infra-monitor
```

The source files existed while `pip show` initially found no installed distribution.

### Fix applied

The repository was installed in editable mode:

```bash
env -u PYTHONPATH PYTHONNOUSERSITE=1 \
  .venv/bin/python -m pip install --no-deps --no-build-isolation --editable .
```

The same import then printed `0.1.0`, and both smoke tests passed. The fix validates packaging instead of hiding the problem with a permanent global `PYTHONPATH=src`.

## Common errors

### `ModuleNotFoundError: No module named 'infra_monitor'`

Confirm `.venv` is selected, run the editable install, and inspect `pip show infra-monitor`. Do not install an unrelated similarly named package from the internet.

### `BackendUnavailable` or `No module named setuptools`

Install `requirements.lock` in the project virtual environment, or repeat the Stage 1 dependency setup. Do not fall back to the global Python environment.

### `PackageNotFoundError: No package metadata was found for infra-monitor`

Python may be finding source through an injected path without the distribution being installed. Remove `PYTHONPATH`, perform the editable install, and rerun the test.

### Pytest reports `collected 0 items`

Run pytest from the repository root and confirm `tests/unit/test_package_structure.py` exists. The configured `testpaths` deliberately excludes arbitrary locations.

### A new folder does not appear in Git

Git tracks files, not empty directories. Add an intentional file such as `README.md` explaining the directory's purpose; avoid unexplained `.gitkeep` files when documentation is useful.

### Import works only from one directory

That usually indicates reliance on the current working directory or `PYTHONPATH`. Check `infra_monitor.__file__`, clean external paths, and use the editable distribution.

### Package and distribution versions differ

Update both `pyproject.toml` and `src/infra_monitor/__init__.py` as one reviewed release change. The smoke test intentionally fails until they agree.

## Security and maintainability notes

- No credentials or real configuration values belong in package initializers or committed fixture files.
- Package imports should not collect metrics, open network connections, contact PostgreSQL, or start threads. Import side effects make tests and deployments unpredictable.
- Lower layers must not import Flask merely for convenience; this would reverse the architecture dependency direction.
- README placeholders define ownership without inventing unused implementation.
- The initial version string is sufficient for learning; a future release workflow can derive one canonical version from source-control tags.

## Suggested Git commit message

```text
chore: establish application package structure
```

## Understanding questions

1. Why can placing application code directly at the repository root allow tests to pass even when package installation is broken?
2. What is the difference between the distribution name `infra-monitor` and the import package name `infra_monitor`?
3. What does an editable install do, and why is it useful during development?
4. Why should collectors, threshold evaluation, persistence, and Flask presentation remain separate package boundaries?
5. What do the two Stage 2 smoke tests prove, and what important behaviors do they deliberately not prove?
