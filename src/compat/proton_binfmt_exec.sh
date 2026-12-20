#!/usr/bin/env bash
# Closure OS — Kernel binfmt_misc Entry Point for Transparent Native .exe Execution
# Automatically isolates each executable into its own Proton prefix while using
# Closure OS's decoupled active Proton runtime (/var/lib/closure-os/proton/active).
set -euo pipefail

EXE_PATH="${1:-}"
shift || true

if [[ -z "${EXE_PATH}" ]]; then
    echo "[Closure Proton binfmt] No executable path provided." >&2
    exit 1
fi

ABS_EXE="$(readlink -f "${EXE_PATH}" 2>/dev/null || echo "${EXE_PATH}")"
APP_SLUG="$(basename "${ABS_EXE%.*}" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9._-]/-/g')"
[[ -z "${APP_SLUG}" ]] && APP_SLUG="default"

exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_proton_runner.py \
    --prefix "${APP_SLUG}" \
    "${ABS_EXE}" "$@"
