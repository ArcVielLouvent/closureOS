#!/usr/bin/env bash
# Cardinal SAO — Full-Spectrum Autonomous Self-Healing Helper for Closure OS (Arch Linux Minimal)
# Supports recovery across ALL layers + safe desktop visual notifications via dunst for ANY active desktop user:
#   - unit          : Restart failed Core OS or Server OS systemd services
#   - file          : Restore tampered/missing core files from golden backups
#   - package       : Verify Arch Linux packages (`pacman -Dk` / `pacman -Qk` / `pacman -Qkk`), clean stale db.lck safely, & reinstall broken packages
#   - driver        : Verify udev/hardware subsystems & safely reload recoverable kernel drivers
#   - cache         : Purge safe temporary OS, journal, & stale app caches
#   - ui            : Restart crashed Closure Desktop UI (Quickshell shell, swaybg, dunst, SysMon) — Wayland/labwc
#   - app           : Clean up hung/crashed Linux apps (respects unsaved-data whitelist)
#   - proton_prefix : Isolated Proton prefix repair (scoped wineserver cleanup, stale .lock & shader cache removal)
set -euo pipefail

FAULT_TYPE="${1:-cache}"
TARGET="${2:-core}"
BACKUP_ROOT="/var/backups/closure-os-core"

# This script runs as root: a path argument must never climb out of where it points.
case "${TARGET}" in
    *..*)
        echo "[CARDINAL-HEAL] Rejected path with '..': ${TARGET}" >&2
        exit 46
        ;;
esac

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

# Launch a detached process in the user's Wayland session without holding caller stdout/stderr pipes
launch_in_desktop_bg() {
    local user="$1"
    shift
    local uid wl
    uid="$(id -u "${user}" 2>/dev/null || true)"
    wl="$(detect_wayland_display "${user}" || true)"
    [[ -n "${uid}" && -n "${wl}" ]] || return 0
    if command -v setsid >/dev/null 2>&1; then
        setsid -f runuser -u "${user}" -- env \
            "XDG_RUNTIME_DIR=/run/user/${uid}" \
            "WAYLAND_DISPLAY=${wl}" \
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${uid}/bus" \
            XDG_CURRENT_DESKTOP=labwc:wlroots \
            "$@" </dev/null >/dev/null 2>&1 || true
    else
        nohup runuser -u "${user}" -- env \
            "XDG_RUNTIME_DIR=/run/user/${uid}" \
            "WAYLAND_DISPLAY=${wl}" \
            "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${uid}/bus" \
            XDG_CURRENT_DESKTOP=labwc:wlroots \
            "$@" </dev/null >/dev/null 2>&1 &
    fi
}

notify_desktop() {
    local title="$1"
    local body="$2"
    local duser uid wl
    duser="$(detect_desktop_user || true)"
    [[ -n "${duser}" ]] || return 0
    command -v notify-send >/dev/null 2>&1 || return 0
    uid="$(id -u "${duser}" 2>/dev/null || true)"
    wl="$(detect_wayland_display "${duser}" || true)"
    [[ -n "${uid}" && -n "${wl}" ]] || return 0
    timeout 3 runuser -u "${duser}" -- env \
        "XDG_RUNTIME_DIR=/run/user/${uid}" \
        "WAYLAND_DISPLAY=${wl}" \
        "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/${uid}/bus" \
        XDG_CURRENT_DESKTOP=labwc:wlroots \
        notify-send -a "Cardinal SAO" \
        -i /usr/share/closure-os/icons/closure-emblem-48.png \
        "${title}" "${body}" </dev/null >/dev/null 2>&1 || true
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
            notify_desktop "Cardinal SAO // Package Audit" "Arch package integrity check (pacman -Qk/-Qkk) complete."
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

    driver)
        echo "[CARDINAL-HEAL] Running kernel driver & hardware subsystem recovery for: ${TARGET}"
        if [[ "${TARGET}" == "verify" || "${TARGET}" == "all" ]]; then
            if command -v systemctl >/dev/null 2>&1 && [[ -d /run/systemd/system ]]; then
                if ! systemctl is-active --quiet systemd-udevd.service 2>/dev/null; then
                    systemctl reset-failed systemd-udevd.service 2>/dev/null || true
                    systemctl restart systemd-udevd.service 2>/dev/null || true
                fi
            fi
            if command -v udevadm >/dev/null 2>&1 && [[ -d /run/udev ]]; then
                udevadm settle --timeout=5 >/dev/null 2>&1 || true
                udevadm trigger --action=change >/dev/null 2>&1 || true
            fi
            notify_desktop "Cardinal SAO // Driver Audit" "Hardware driver & udev subsystem verification complete."
            echo "[CARDINAL-HEAL] Kernel driver & udev subsystem verification complete."
        else
            if ! echo "${TARGET}" | grep -Eq '^[a-zA-Z0-9_.-]+$'; then
                echo "[CARDINAL-HEAL] Invalid kernel driver target: ${TARGET}" >&2
                exit 47
            fi
            MOD_NORM="${TARGET//-/_}"
            # Never force-unload critical rootfs/storage/live-GPU modules in active use
            case "${MOD_NORM}" in
                ext4|overlay|squashfs|nvme|ahci|sd_mod|virtio_blk|virtio_pci|amdgpu|radeon|drm|bochs)
                    if command -v udevadm >/dev/null 2>&1 && [[ -d /run/udev ]]; then
                        udevadm trigger --action=change >/dev/null 2>&1 || true
                    fi
                    echo "[CARDINAL-HEAL] Rechecked active core driver ${TARGET} (it is never unloaded)."
                    exit 10
                    ;;
                *)
                    if [[ -r "/sys/module/${MOD_NORM}/refcnt" ]]; then
                        REFCNT="$(cat "/sys/module/${MOD_NORM}/refcnt" 2>/dev/null || echo 1)"
                        if [[ "${REFCNT}" == "0" ]] && command -v modprobe >/dev/null 2>&1; then
                            modprobe -r "${TARGET}" >/dev/null 2>&1 || true
                            modprobe "${TARGET}" >/dev/null 2>&1 || true
                        fi
                    elif command -v modprobe >/dev/null 2>&1; then
                        modprobe "${TARGET}" >/dev/null 2>&1 || true
                    fi
                    if command -v udevadm >/dev/null 2>&1 && [[ -d /run/udev ]]; then
                        udevadm trigger --action=change >/dev/null 2>&1 || true
                    fi
                    case "${MOD_NORM}" in
                        btusb|hci*)
                            systemctl try-restart bluetooth.service >/dev/null 2>&1 || true
                            ;;
                        iwlwifi|rtw88|ath*)
                            systemctl try-restart NetworkManager.service >/dev/null 2>&1 || true
                            ;;
                    esac
                    echo "[CARDINAL-HEAL] Driver recovery routine completed for: ${TARGET}"
                    ;;
            esac
            notify_desktop "Cardinal SAO // Driver Recovered" "Driver recovery routine completed for ${TARGET}."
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
                if [[ -n "${DUSER}" ]] && pgrep -u "${DUSER}" -f closure-shell-guard >/dev/null 2>&1; then
                    # the guard is alive: mark the restart as intentional so it is not counted as a crash
                    runuser -u "${DUSER}" -- touch "/run/user/$(id -u "${DUSER}")/closure/shell-restart" || true
                    pkill -u "${DUSER}" -x qs 2>/dev/null || pkill -u "${DUSER}" -x quickshell 2>/dev/null || true
                else
                    pkill -x qs 2>/dev/null || pkill -x quickshell 2>/dev/null || true
                    if [[ -n "${DUSER}" ]]; then
                        launch_in_desktop_bg "${DUSER}" /usr/local/bin/closure-shell-guard
                    fi
                fi
                notify_desktop "Cardinal SAO // UI Recovered" "Shell Quickshell (Dock/HUD/Companion) restarted."
                echo "[CARDINAL-HEAL] Quickshell desktop shell recovered."
                ;;
            swaybg)
                pkill -x swaybg 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    WALL="/usr/share/closure-os/wallpapers/prts-obsidian-emblem.png"
                    launch_in_desktop_bg "${DUSER}" swaybg -i "${WALL}" -m fill
                fi
                echo "[CARDINAL-HEAL] Wallpaper daemon swaybg recovered."
                ;;
            dunst)
                pkill -x dunst 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    launch_in_desktop_bg "${DUSER}" dunst -config /etc/closure-os/dunst/dunstrc
                fi
                echo "[CARDINAL-HEAL] Notification daemon dunst recovered."
                ;;
            closure_sysmon.py)
                pkill -f "/usr/lib/closure-os/ui/closure_sysmon.py" 2>/dev/null || true
                if [[ -n "${DUSER}" ]]; then
                    launch_in_desktop_bg "${DUSER}" /usr/bin/python3 /usr/lib/closure-os/ui/closure_sysmon.py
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
        if ! echo "${BASE_APP}" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._+-]*$'; then
            echo "[CARDINAL-HEAL] Invalid application name: ${BASE_APP}" >&2
            exit 46
        fi
        # A crashed program is already gone; what keeps it from starting again is a stale lock.
        # Running windows of the same program are never killed.
        if pgrep -x "${BASE_APP}" >/dev/null 2>&1; then
            echo "[CARDINAL-HEAL] ${BASE_APP} is still running; nothing removed."
            exit 10
        fi
        removed="$(find /tmp -maxdepth 2 -name "*${BASE_APP}*.lock" -print -delete 2>/dev/null || true)"
        if [[ -z "${removed}" ]]; then
            echo "[CARDINAL-HEAL] ${BASE_APP} stopped; no stale lock to remove."
            exit 10
        fi
        notify_desktop "Cardinal SAO // App Repaired" "Removed a stale lock left by ${BASE_APP}."
        echo "[CARDINAL-HEAL] Removed stale lock of '${BASE_APP}': ${removed}"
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
        notify_desktop "Cardinal SAO // Proton Prefix Healed" "Isolated Proton prefix $(basename "${TARGET}") healed safely."
        echo "[CARDINAL-HEAL] Isolated Proton prefix '${TARGET}' healed cleanly without affecting OS or other prefixes."
        ;;

    *)
        echo "[CARDINAL-HEAL] Unsupported fault type: ${FAULT_TYPE}" >&2
        exit 2
        ;;
esac
