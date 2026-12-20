#!/usr/bin/env bash
# Closure OS — Wrapper forwarding to the Decoupled Independent Proton Runtime Updater
# Updating Proton NEVER touches OS packages, and OS updates NEVER overwrite Proton slots.
set -euo pipefail
exec /usr/bin/python3 /usr/lib/closure-os/compat/proton_updater.py update "$@"
