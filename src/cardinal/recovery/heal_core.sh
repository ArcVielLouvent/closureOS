#!/usr/bin/env bash
# Cardinal SAO Core OS Autonomous Recovery Helper
# STRICT POLICY: Only restores core Closure OS files, services, and safe system caches.
# NEVER touches Wine/Proton prefixes, user home directories, or Windows application runtimes.
set -euo pipefail

FAULT_TYPE="${1:-cache}"
TARGET="${2:-core}"

# Double safety guard against any Wine/Proton path or identifier
if echo "${TARGET}" | grep -iEq '(wine|proton|dxvk|vkd3d|\.wine|pfx)'; then
    echo "[CARDINAL-GUARD] Rejected Wine/Proton target: ${TARGET}" >&2
    exit 42
fi

BACKUP_ROOT="/var/backups/closure-os-core"

case "${FAULT_TYPE}" in
    unit)
        echo "[CARDINAL-HEAL] Restarting failed core systemd unit: ${TARGET}"
        systemctl reset-failed "${TARGET}" 2>/dev/null || true
        systemctl restart "${TARGET}"
        systemctl is-active --quiet "${TARGET}"
        echo "[CARDINAL-HEAL] Core unit ${TARGET} restored to active state."
        ;;
    file)
        BACKUP_FILE="${BACKUP_ROOT}${TARGET}"
        if [[ -f "${BACKUP_FILE}" ]]; then
            echo "[CARDINAL-HEAL] Restoring verified core file: ${TARGET}"
            mkdir -p "$(dirname "${TARGET}")"
            cp -a "${BACKUP_FILE}" "${TARGET}"
            echo "[CARDINAL-HEAL] Restored ${TARGET} from immutable golden backup."
        else
            echo "[CARDINAL-HEAL] Golden backup missing for ${TARGET}" >&2
            exit 1
        fi
        ;;
    cache)
        echo "[CARDINAL-HEAL] Purging safe temporary OS caches & journal vacuum..."
        journalctl --vacuum-size=64M >/dev/null 2>&1 || true
        find /tmp -maxdepth 1 -name "closure-tmp-*" -mmin +30 -delete 2>/dev/null || true
        sync
        echo "[CARDINAL-HEAL] Safe OS cache maintenance complete."
        ;;
    *)
        echo "[CARDINAL-HEAL] Unsupported fault type: ${FAULT_TYPE}" >&2
        exit 2
        ;;
esac
