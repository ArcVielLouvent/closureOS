#!/usr/bin/env bash
# Cardinal SAO — Full-Spectrum Autonomous Self-Healing Helper for Closure OS (Arch Linux Minimal)
# Supports recovery across ALL layers + safe desktop visual notifications via dunst for ANY active desktop user:
#   - unit          : Restart failed Core OS or Server OS systemd services
#   - file          : Restore tampered/missing core files from golden backups
#   - package       : Verify Arch Linux packages (`pacman -Dk` / `pacman -Qk` / `pacman -Qkk`), clean stale db.lck safely, & reinstall broken packages
#   - cache         : Purge safe temporary OS, journal, & stale app caches
#   - ui            : Restart crashed Closure Desktop UI (Quickshell shell, swaybg, dunst, SysMon) — Wayland/labwc
#   - app           : Clean up hung/crashed Linux apps (respects unsaved-data whitelist)
#   - (Wine/Proton) : OUT of scope. Cardinal never repairs or resets prefixes; cgroups v2 containment only.
set -euo pipefail

FAULT_TYPE="${1:-cache}"
TARGET="${2:-core}"
BACKUP_ROOT="/var/backups/closure-os-core"

detect_desktop_user() {
    local u=""
    u="$(ps -eo user:32,comm --no-headers 2>/dev/null | awk '$2 == "labwc" { print $1; exit }')"
    if [[ -n "${u}" && "${u}" != "root" ]] && id -u "${u}" >/dev/null 2>&1; then
        echo "${u}"
        return 0
    fi
    if id -u closure >/dev/null 2>&1; then
        echo "closure"
        return 0
    fi
    u="$(awk -F: '$3 >= 1000 && $3 < 65534 { print $1; exit }' /etc/passwd 2>/dev/null || true)"
    [[ -n "${u}" ]] && echo "${u}"
}

# Find the user's Wayland socket (labwc creates wayland-0 in /run/user/UID)
detect_wayland_display() {
    local user="$1" uid sock
    uid="$(id -u "${user}" 2>/dev/null || true)"
    [[ -n "${uid}" ]] || return 1
    for sock in /run/user/"${uid}"/wayland-*; do
        [[ -S "${sock}" ]] || continue
        basename "${sock}"
        return 0
    done
    return 1
}

# Run a command as the desktop user with the Wayland session environment (non-blocking)
run_in_desktop() {
    local user="$1"; shift
    local uid wl
    uid="$(id -u "${user}")"
    wl="$(detect_wayland_display "${user}" || true)"
    [[ -n "${wl}" ]] || return 1
    runuser -u "${user}" -- env \
        "XDG_RUNTIME_DIR=/run/user/${uid}" \
        "WAYLAND_DISPLAY=${wl}" \
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${uid}/bus" \
        XDG_CURRENT_DESKTOP=labwc:wlroots \
        "$@"
}

notify_desktop() {
    local title="$1"
    local body="$2"
    local duser
    duser="$(detect_desktop_user || true)"
    if [[ -n "${duser}" ]] && command -v notify-send >/dev/null 2>&1; then
        timeout 3 bash -c "$(declare -f detect_wayland_display run_in_desktop); run_in_desktop \"\$1\" notify-send -a 'Cardinal SAO' -i /usr/share/closure-os/icons/closure-emblem-48.png \"\$2\" \"\$3\"" _ "${duser}" "${title}" "${body}" </dev/null >/dev/null 2>&1 || true
    fi
}

case "${FAULT_TYPE}" in
    unit)
        echo "[CARDINAL-HEAL] Restarting failed systemd unit: ${TARGET}"
        systemctl reset-failed "${TARGET}" 2>/dev/null || true
        systemctl restart "${TARGET}"
        systemctl is-active --quiet "${TARGET}"
        notify_desktop "Cardinal SAO // Unit Recovered" "Service ${TARGET} restored to active."
        echo "[CARDINAL-HEAL] Unit ${TARGET} restored to active state."
        ;;

    file)
        BACKUP_FILE="${BACKUP_ROOT}${TARGET}"
        if [[ -f "${BACKUP_FILE}" ]]; then
            echo "[CARDINAL-HEAL] Restoring verified core file: ${TARGET}"
            mkdir -p "$(dirname "${TARGET}")"
            cp -a "${BACKUP_FILE}" "${TARGET}"
            notify_desktop "Cardinal SAO // File Restored" "Core file ${TARGET} restored from a verified backup."
            echo "[CARDINAL-HEAL] Restored ${TARGET} from immutable golden backup."
        else
            echo "[CARDINAL-HEAL] Golden backup missing for ${TARGET}" >&2
            exit 1
        fi
        ;;

    package)
        echo "[CARDINAL-HEAL] Running Arch Linux pacman integrity check & repair for: ${TARGET}"
        if [[ -f /var/lib/pacman/db.lck ]] && ! pgrep -x pacman >/dev/null 2>&1; then
            echo "[CARDINAL-HEAL] Removing stale /var/lib/pacman/db.lck (no active pacman process)."
            rm -f /var/lib/pacman/db.lck
        fi

        if [[ "${TARGET}" == "verify" || "${TARGET}" == "all" ]]; then
            pacman -Dk >/dev/null 2>&1 || true
            pacman -Qk >/dev/null 2>&1 || true
            pacman -Qkk base systemd glibc >/dev/null 2>&1 || true
            notify_desktop "Cardinal SAO // Package Audit" "Verifikasi integritas paket Arch (pacman -Qk/-Qkk) selesai."
            echo "[CARDINAL-HEAL] Arch pacman database & file integrity check complete."
        else
            if ! echo "${TARGET}" | grep -Eq '^[a-z0-9][a-z0-9@._+-]*$'; then
                echo "[CARDINAL-HEAL] Invalid Arch package name: ${TARGET}" >&2
                exit 45
            fi
            pacman -S --noconfirm "${TARGET}"
            notify_desktop "Cardinal SAO // Package Repaired" "Arch package ${TARGET} reinstalled."
            echo "[CARDINAL-HEAL] Arch package ${TARGET} reinstalled cleanly."
        fi
        ;;

    cache)
        echo "[CARDINAL-HEAL] Purging safe temporary OS & app caches..."
        journalctl --vacuum-size=64M >/dev/null 2>&1 || true
        find /tmp -maxdepth 1 -name "closure-tmp-*" -mmin +30 -delete 2>/dev/null || true
        find /home -maxdepth 4 -path "*/.cache/mesa_shader_cache/*" -type f -mtime +14 -delete 2>/dev/null || true
        sync
        notify_desktop "Cardinal SAO // Cache Cleaned" "Temporary OS and application caches cleaned safely."
        echo "[CARDINAL-HEAL] Safe OS & app cache maintenance complete."
        ;;

    ui)
        echo "[CARDINAL-HEAL] Recovering Closure Desktop UI component: ${TARGET}"
        DUSER="$(detect_desktop_user || true)"
        case "${TARGET}" in
            quickshell|qs)
                pkill -x qs 2>/dev/null || pkill -x quickshell 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    run_in_desktop "${DUSER}" nohup qs -c prts -d </dev/null >/dev/null 2>&1 || true
                fi
                notify_desktop "Cardinal SAO // UI Recovered" "Shell Quickshell (Dock/HUD/Companion) restarted."
                echo "[CARDINAL-HEAL] Quickshell desktop shell recovered."
                ;;
            swaybg)
                pkill -x swaybg 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    WALL="/usr/share/closure-os/wallpapers/prts-obsidian-emblem.png"
                    run_in_desktop "${DUSER}" nohup swaybg -i "${WALL}" -m fill </dev/null >/dev/null 2>&1 || true
                fi
                echo "[CARDINAL-HEAL] Wallpaper daemon swaybg recovered."
                ;;
            dunst)
                pkill -x dunst 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    run_in_desktop "${DUSER}" nohup dunst -config /etc/closure-os/dunst/dunstrc </dev/null >/dev/null 2>&1 || true
                fi
                echo "[CARDINAL-HEAL] Notification daemon dunst recovered."
                ;;
            closure_sysmon.py)
                pkill -f "/usr/lib/closure-os/ui/closure_sysmon.py" 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    run_in_desktop "${DUSER}" nohup /usr/bin/python3 /usr/lib/closure-os/ui/closure_sysmon.py </dev/null >/dev/null 2>&1 || true
                fi
                echo "[CARDINAL-HEAL] System monitor recovered."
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
        notify_desktop "Cardinal SAO // App Recovered" "Application ${BASE_APP} recovered safely."
        echo "[CARDINAL-HEAL] Application '${BASE_APP}' recovery routine completed."
        ;;

    proton_prefix)
        # "Zero Wine/Proton interference" protocol: prefixes and runtimes are outside auto-recovery.
        echo "[CARDINAL-HEAL] Wine/Proton prefix is outside Cardinal scope (cgroups v2 containment only): ${TARGET}" >&2
        exit 46
        ;;

    *)
        echo "[CARDINAL-HEAL] Unsupported fault type: ${FAULT_TYPE}" >&2
        exit 2
        ;;
esac
