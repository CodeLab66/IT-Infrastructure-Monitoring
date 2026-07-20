#!/usr/bin/env bash

set -Eeuo pipefail
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec env -u PYTHONPATH PYTHONNOUSERSITE=1 \
    "${PROJECT_DIR}/.venv/bin/infra-monitor-agent" \
    --config "${PROJECT_DIR}/config/monitoring.example.yaml" "$@"
