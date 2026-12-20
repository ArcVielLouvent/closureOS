#!/usr/bin/env bash
# Cardinal SAO — Full-Spectrum Autonomous Self-Healing Helper for Closure OS
# Supports recovery across ALL layers + safe desktop visual notifications via dunst:
#   - unit          : Restart failed Core OS or Server OS systemd services
#   - file          : Restore tampered/missing core files from golden backups
#   - package       : Verify Debian packages (`dpkg --configure -a` / `dpkg --audit`) & reinstall broken packages
#   - cache         : Purge safe temporary OS, journal, & stale app caches
#   - ui            : Restart crashed Closure Desktop UI widgets (TopBar, Dock, HUD, Companion, SysMon, Picom, Dunst)
#   - app           : Clean up hung/crashed Linux apps (respects unsaved-data whitelist)
#   - proton_prefix : Isolated Proton prefix repair (scoped wineserver cleanup, stale .lock & shader cache removal)
set -euo pipefail

FAULT_TYPE="${1:-cache}"
TARGET="${2:-core}"
BACKUP_ROOT="/var/backups/closure-os-core"

notify_desktop() {
    local title="$1"
    local body="$2"
    if [[ -S /tmp/.X11-unix/X0 ]] && command -v notify-send >/dev/null 2>&1 && id -u closure >/dev/null 2>&1; then
        local uid
        uid="$(id -u closure)"
        runuser -u closure -- env \
            DISPLAY=:0 \
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${uid}/bus" \
            notify-send -a "Cardinal SAO" \
            -i /usr/share/closure-os/icons/closure-logo-taskbar-48.png \
            "${title}" "${body}" >/dev/null 2>&1 || true
    fi
}

case "${FAULT_TYPE}" in
    unit)
        echo "[CARDINAL-HEAL] Restarting failed systemd unit: ${TARGET}"
        systemctl reset-failed "${TARGET}" 2>/dev/null || true
        systemctl restart "${TARGET}"
        systemctl is-active --quiet "${TARGET}"
        notify_desktop "Cardinal SAO // Unit Recovered" "Service ${TARGET} dipulihkan ke status aktif."
        echo "[CARDINAL-HEAL] Unit ${TARGET} restored to active state."
        ;;

    file)
        BACKUP_FILE="${BACKUP_ROOT}${TARGET}"
        if [[ -f "${BACKUP_FILE}" ]]; then
            echo "[CARDINAL-HEAL] Restoring verified core file: ${TARGET}"
            mkdir -p "$(dirname "${TARGET}")"
            cp -a "${BACKUP_FILE}" "${TARGET}"
            notify_desktop "Cardinal SAO // File Restored" "Berkas inti ${TARGET} dipulihkan dari backup terverifikasi."
            echo "[CARDINAL-HEAL] Restored ${TARGET} from immutable golden backup."
        else
            echo "[CARDINAL-HEAL] Golden backup missing for ${TARGET}" >&2
            exit 1
        fi
        ;;

    package)
        echo "[CARDINAL-HEAL] Running Debian package integrity check & repair for: ${TARGET}"
        if [[ "${TARGET}" == "verify" || "${TARGET}" == "all" ]]; then
            dpkg --configure -a >/dev/null 2>&1 || true
            dpkg --audit || true
            notify_desktop "Cardinal SAO // Package Audit" "Verifikasi paket OS (dpkg) selesai."
            echo "[CARDINAL-HEAL] Package database audit & configuration check complete."
        else
            if ! echo "${TARGET}" | grep -Eq '^[a-z0-9][a-z0-9+.-]+$'; then
                echo "[CARDINAL-HEAL] Invalid Debian package name: ${TARGET}" >&2
                exit 45
            fi
            dpkg --configure -a >/dev/null 2>&1 || true
            DEBIAN_FRONTEND=noninteractive apt-get install -y --reinstall --no-install-recommends "${TARGET}"
            notify_desktop "Cardinal SAO // Package Repaired" "Paket ${TARGET} berhasil diinstal ulang."
            echo "[CARDINAL-HEAL] Package ${TARGET} reinstalled cleanly."
        fi
        ;;

    cache)
        echo "[CARDINAL-HEAL] Purging safe temporary OS & app caches..."
        journalctl --vacuum-size=64M >/dev/null 2>&1 || true
        find /tmp -maxdepth 1 -name "closure-tmp-*" -mmin +30 -delete 2>/dev/null || true
        find /home -maxdepth 4 -path "*/.cache/mesa_shader_cache/*" -type f -mtime +14 -delete 2>/dev/null || true
        sync
        notify_desktop "Cardinal SAO // Cache Cleaned" "Cache sementara OS & aplikasi dibersihkan aman."
        echo "[CARDINAL-HEAL] Safe OS & app cache maintenance complete."
        ;;

    ui)
        echo "[CARDINAL-HEAL] Recovering Closure Desktop UI component: ${TARGET}"
        case "${TARGET}" in
            closure_topbar.py|closure_dock.py|closure_hud.py|closure_companion.py|closure_sysmon.py)
                pkill -f "/usr/lib/closure-os/ui/${TARGET}" 2>/dev/null || true
                if [[ -S /tmp/.X11-unix/X0 ]] && id -u closure >/dev/null 2>&1; then
                    runuser -u closure -- env DISPLAY=:0 nohup /usr/bin/python3 "/usr/lib/closure-os/ui/${TARGET}" >/dev/null 2>&1 &
                fi
                notify_desktop "Cardinal SAO // UI Recovered" "Komponen UI ${TARGET} dijalankan kembali."
                echo "[CARDINAL-HEAL] Desktop UI widget ${TARGET} recovered."
                ;;
            picom)
                pkill -x picom 2>/dev/null || true
                if [[ -S /tmp/.X11-unix/X0 ]] && id -u closure >/dev/null 2>&1; then
                    runuser -u closure -- env DISPLAY=:0 picom --config /etc/closure-os/picom/picom.conf -b || true
                fi
                echo "[CARDINAL-HEAL] Compositor picom recovered."
                ;;
            dunst)
                pkill -x dunst 2>/dev/null || true
                if [[ -S /tmp/.X11-unix/X0 ]] && id -u closure >/dev/null 2>&1; then
                    runuser -u closure -- env DISPLAY=:0 nohup dunst -config /etc/closure-os/dunst/dunstrc >/dev/null 2>&1 &
                fi
                echo "[CARDINAL-HEAL] Notification daemon dunst recovered."
                ;;
            *)
                echo "[CARDINAL-HEAL] Unknown Desktop UI component: ${TARGET}" >&2
                exit 3
                ;;
        esac
        ;;

    app)
        BASE_APP="$(basename "${TARGET}")"
        if echo "${BASE_APP}" | grep -iEq '^(code|code-oss|vscodium|vim|nvim|nano|soffice\.bin|libreoffice|gimp|blender|inkscape)$'; then
            echo "[CARDINAL-HEAL] Protected editor '${BASE_APP}' skipped to prevent unsaved data loss." >&2
            exit 43
        fi
        echo "[CARDINAL-HEAL] Performing graceful Linux application recovery for: ${BASE_APP}"
        find /tmp -maxdepth 2 -name "*${BASE_APP}*.lock" -delete 2>/dev/null || true
        pkill -TERM -x "${BASE_APP}" 2>/dev/null || true
        notify_desktop "Cardinal SAO // App Recovered" "Aplikasi ${BASE_APP} dipulihkan secara aman."
        echo "[CARDINAL-HEAL] Application '${BASE_APP}' recovery routine completed."
        ;;

    proton_prefix)
        if ! echo "${TARGET}" | grep -Eq '^(/home/[^/]+/\.local/share/closure/(proton-prefixes|prefixes)/|/tmp/closure-proton-)'; then
            echo "[CARDINAL-HEAL] Rejected unauthorized Proton prefix path: ${TARGET}" >&2
            exit 44
        fi
        echo "[CARDINAL-HEAL] Running isolated Proton prefix self-healing on: ${TARGET}"
        mkdir -p "${TARGET}/pfx/drive_c"

        if command -v wineserver >/dev/null 2>&1; then
            WINEPREFIX="${TARGET}/pfx" wineserver -k 2>/dev/null || true
            WINEPREFIX="${TARGET}" wineserver -k 2>/dev/null || true
        fi

        find "${TARGET}" -maxdepth 4 \( -name "*.lock" -o -name "*.dxvk-cache" -o -name "vkd3d-proton.cache*" -o -name "*.corrupt" \) -delete 2>/dev/null || true
        date -u +"%Y-%m-%dT%H:%M:%SZ" > "${TARGET}/.cardinal-healed"
        notify_desktop "Cardinal SAO // Proton Prefix Healed" "Prefix Proton $(basename "${TARGET}") dipulihkan secara terisolasi."
        echo "[CARDINAL-HEAL] Isolated Proton prefix '${TARGET}' healed cleanly without affecting OS or other prefixes."
        ;;

    *)
        echo "[CARDINAL-HEAL] Unsupported fault type: ${FAULT_TYPE}" >&2
        exit 2
        ;;
esac
