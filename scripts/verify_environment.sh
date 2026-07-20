#!/usr/bin/env bash

set -Eeuo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="${PROJECT_DIR}/.venv/bin/python"
CHECK_FAILURES=0

pass() {
    printf 'PASS: %s\n' "$1"
}

warn() {
    printf 'WARN: %s\n' "$1"
}

fail() {
    printf 'FAIL: %s\n' "$1" >&2
    CHECK_FAILURES=$((CHECK_FAILURES + 1))
}

if [[ "$(uname -s)" == "Linux" ]]; then
    pass "Linux operating system detected"
else
    fail "this project requires Linux"
fi

if ((BASH_VERSINFO[0] >= 5)); then
    pass "Bash ${BASH_VERSION} is supported"
else
    fail "Bash 5 or newer is required"
fi

if [[ -x "${VENV_PYTHON}" ]]; then
    PYTHON_VERSION="$("${VENV_PYTHON}" -c 'import platform; print(platform.python_version())')"
    pass "project virtual environment uses Python ${PYTHON_VERSION}"
else
    fail "missing .venv; run: python3 -m venv .venv"
fi

if [[ -x "${VENV_PYTHON}" ]]; then
    if env -u PYTHONPATH PYTHONNOUSERSITE=1 "${VENV_PYTHON}" -c \
        'import flask, psutil, psycopg, pytest, sqlalchemy, yaml' >/dev/null; then
        pass "runtime and test dependencies import successfully"
    else
        fail "dependencies are missing; install requirements.lock in .venv"
    fi

    if env -u PYTHONPATH PYTHONNOUSERSITE=1 PIP_CACHE_DIR=/tmp/infra-monitor-pip-cache \
        "${VENV_PYTHON}" -m pip check >/dev/null; then
        pass "Python dependency graph has no broken requirements"
    else
        fail "pip found incompatible or missing Python dependencies"
    fi
fi

if command -v psql >/dev/null 2>&1 && command -v pg_isready >/dev/null 2>&1; then
    pass "PostgreSQL client tools are installed: $(psql --version)"

    if pg_isready >/dev/null 2>&1; then
        pass "PostgreSQL server is accepting connections"
    else
        warn "PostgreSQL is installed but no server is accepting connections on the default socket/port"
    fi
else
    warn "PostgreSQL client/server tools are not installed; they are required before Stage 12"
fi

if command -v pg_config >/dev/null 2>&1; then
    pass "PostgreSQL development metadata is available: $(pg_config --version)"
else
    warn "pg_config is unavailable; psycopg[binary] still supports development use"
fi

if ((CHECK_FAILURES > 0)); then
    printf 'Environment verification failed with %d required check(s).\n' "${CHECK_FAILURES}" >&2
    exit 1
fi

printf 'Environment is ready for the Python-only build stages.\n'
