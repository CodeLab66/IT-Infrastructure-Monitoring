#!/usr/bin/env bash

set -uo pipefail

if (($# != 1)); then
    printf 'usage: %s UNIT.service\n' "${0##*/}" >&2
    exit 2
fi

SERVICE_NAME="$1"
if [[ ! "${SERVICE_NAME}" =~ ^[A-Za-z0-9_.@:-]+\.service$ ]]; then
    printf 'invalid service unit name\n' >&2
    exit 2
fi

SERVICE_STATE="$(systemctl is-active "${SERVICE_NAME}" 2>/dev/null)"
SYSTEMCTL_STATUS=$?

case "${SERVICE_STATE}" in
    active|inactive|failed|activating|deactivating)
        printf '%s\n' "${SERVICE_STATE}"
        ;;
    *)
        printf 'unknown\n'
        ;;
esac

if [[ "${SERVICE_STATE}" == "active" ]]; then
    exit 0
fi

if ((SYSTEMCTL_STATUS == 3)); then
    exit 3
fi

exit 4
