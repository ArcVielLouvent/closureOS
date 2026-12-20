#!/usr/bin/env bash
# Cardinal SAO — Full-Spectrum Autonomous Self-Healing Helper for Closure OS
# Supports recovery across ALL layers:
#   - unit          : Restart failed Core OS or Server OS systemd services
#   - file          : Restore tampered/missing core files from golden backups
#   - cache         : Purge safe temporary OS, journal, & stale app caches
#   - ui            : Restart crashed Closure Desktop UI widgets (Dock, HUD, Companion, Picom)
#   - app           : Clean up hung/crashed Linux apps (respects unsaved-data whitelist)
#   - proton_prefix : Isolated Proton prefix repair (scoped wineserver cleanup, stale .lock &
#                     corrupted DXVK/VKD3D shader cache removal, pfx directory structure repair)
set -euo pipefail

FAULT_TYPE="${1:-cache}"
TARGET="${2:-core}"
BACKUP_ROOT="/var/backups/closure-os-core"

case "${FAULT_TYPE}" in
    unit)
        echo "[CARDINAL-HEAL] Restarting failed systemd unit: ${TARGET}"
        systemctl reset-failed "${TARGET}" 2>/dev/null || true
        systemctl restart "${TARGET}"
        systemctl is-active --quiet "${TARGET}"
        echo "[CARDINAL-HEAL] Unit ${TARGET} restored to active state."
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
        echo "[CARDINAL-HEAL] Purging safe temporary OS & app caches..."
        journalctl --vacuum-size=64M >/dev/null 2>&1 || true
        find /tmp -maxdepth 1 -name "closure-tmp-*" -mmin +30 -delete 2>/dev/null || true
        find /home -maxdepth 4 -path "*/.cache/mesa_shader_cache/*" -type f -mtime +14 -delete 2>/dev/null || true
        sync
        echo "[CARDINAL-HEAL] Safe OS & app cache maintenance complete."
        ;;

    ui)
        echo "[CARDINAL-HEAL] Recovering Closure Desktop UI component: ${TARGET}"
        case "${TARGET}" in
            closure_dock.py|closure_hud.py|closure_companion.py|closure_sysmon.py)
                pkill -f "/usr/lib/closure-os/ui/${TARGET}" 2>/dev/null || true
                if [[ -S /tmp/.X11-unix/X0 ]]; then
                    su - closure -c "DISPLAY=:0 nohup /usr/bin/python3 /usr/lib/closure-os/ui/${TARGET} >/dev/null 2>&1 &" || true
                fi
                echo "[CARDINAL-HEAL] Desktop UI widget ${TARGET} recovered."
                ;;
            picom)
                pkill -x picom 2>/dev/null || true
                if [[ -S /tmp/.X11-unix/X0 ]]; then
                    su - closure -c "DISPLAY=:0 picom --config /etc/closure-os/picom/picom.conf -b" || true
                fi
                echo "[CARDINAL-HEAL] Compositor picom recovered."
                ;;
            *)
                echo "[CARDINAL-HEAL] Unknown Desktop UI component: ${TARGET}" >&2
                exit 3
                ;;
        esac
        ;;

    app)
        # Double-check unsaved-data protected editors
        BASE_APP="$(basename "${TARGET}")"
        if echo "${BASE_APP}" | grep -iEq '^(code|code-oss|vscodium|vim|nvim|nano|soffice\.bin|libreoffice|gimp|blender|inkscape)$'; then
            echo "[CARDINAL-HEAL] Protected editor '${BASE_APP}' skipped to prevent unsaved data loss." >&2
            exit 43
        fi
        echo "[CARDINAL-HEAL] Performing graceful Linux application recovery for: ${BASE_APP}"
        # Clear stale lock files & gently terminate hung non-protected zombie process if present
        find /tmp -maxdepth 2 -name "*${BASE_APP}*.lock" -delete 2>/dev/null || true
        pkill -TERM -x "${BASE_APP}" 2>/dev/null || true
        echo "[CARDINAL-HEAL] Application '${BASE_APP}' recovery routine completed."
        ;;

    proton_prefix)
        # Validate target resolves inside authorized Proton prefix roots
        if ! echo "${TARGET}" | grep -Eq '^(/home/[^/]+/\.local/share/closure/(proton-prefixes|prefixes)/|/tmp/closure-proton-)'; then
            echo "[CARDINAL-HEAL] Rejected unauthorized Proton prefix path: ${TARGET}" >&2
            exit 44
        fi
        echo "[CARDINAL-HEAL] Running isolated Proton prefix self-healing on: ${TARGET}"
        mkdir -p "${TARGET}/pfx/drive_c"

        # 1. Cleanly terminate hung wineserver scoped STRICTLY to this prefix only
        if command -v wineserver >/dev/null 2>&1; then
            WINEPREFIX="${TARGET}/pfx" wineserver -k 2>/dev/null || true
            WINEPREFIX="${TARGET}" wineserver -k 2>/dev/null || true
        fi

        # 2. Remove stale lock files and corrupted DXVK / VKD3D-Proton shader caches inside this prefix
        find "${TARGET}" -maxdepth 4 \( -name "*.lock" -o -name "*.dxvk-cache" -o -name "vkd3d-proton.cache*" -o -name "*.corrupt" \) -delete 2>/dev/null || true

        # 3. Record isolated recovery stamp inside the prefix
        date -u +"%Y-%m-%dT%H:%M:%SZ" > "${TARGET}/.cardinal-healed"
        echo "[CARDINAL-HEAL] Isolated Proton prefix '${TARGET}' healed cleanly without affecting OS or other prefixes."
        ;;

    *)
        echo "[CARDINAL-HEAL] Unsupported fault type: ${FAULT_TYPE}" >&2
        exit 2
        ;;
esac
