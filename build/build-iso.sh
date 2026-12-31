#!/usr/bin/env bash
# Closure OS — Deterministic Arch Linux Minimal Hybrid BIOS + UEFI Bootable ISO Builder (archiso)
# Integrates:
#   - Arch Linux Minimal + linux-zen (6.14+ NTSYNC, cgroups v2, PSI) + [multilib] + zram-generator
#   - Built-in OS-Level Proton Subsystem (binfmt_misc + MIME + Decoupled Atomic Updater)
#   - Full-Spectrum Cardinal SAO Self-Healing (OS, pacman -Qkk, Server, UI, Apps, Proton, cgroup.freeze)
#   - Pitch Black & Crimson UI + Zero-Terminal 7-Tab Control Hub + GTK3 SSD Installer + Polkit-GNOME
#   - Unrestricted Admin Terminal (Alacritty / wheel sudo) + 9-Profile Browser Memory Saver Policy
#   - Global PipeWire + BlueZ + TLP + Dual-Profile Server OS Mode + MCP Tool-Calling Daemon
#
# Runs natively on Arch Linux (with `archiso`), OR automatically inside an `archlinux:latest`
# Docker container when invoked on Ubuntu/Debian hosts (e.g. GitHub Actions CI runners).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

export CLOSURE_VERSION="${CLOSURE_VERSION:-$(cat "${REPO_ROOT}/VERSION")}"
CLOSURE_BUNDLE_GE_PROTON="${CLOSURE_BUNDLE_GE_PROTON:-0}"
CLOSURE_SQUASHFS_COMP="${CLOSURE_SQUASHFS_COMP:-xz}"
WORK_DIR="${WORK_DIR:-/tmp/closure-archiso-work}"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/dist}"
ISO_NAME="${ISO_NAME:-closure-os-${CLOSURE_VERSION}-x86_64.iso}"

log() { echo "[Closure-ArchISO $(date -u +%H:%M:%S)] $*"; }

# `build-iso.sh --stage DIR` only assembles the Closure OS file tree into DIR (no root, no archiso).
# The pacman packages are cut from that tree, so an updated system matches a freshly installed one.
STAGE_DIR=""
if [[ "${1:-}" == "--stage" ]]; then
    STAGE_DIR="$(mkdir -p "${2:?--stage needs a directory}" && cd "$2" && pwd)"
    WORK_DIR="$(mktemp -d)"
fi
# Arch Linux Archive snapshot the image is built from (empty = current mirrors)
CLOSURE_PIN="${CLOSURE_PIN-$(cat "${REPO_ROOT}/packaging/pinned-date" 2>/dev/null || true)}"

# Auto-delegate to official archlinux:latest container if mkarchiso is unavailable on host (e.g., Ubuntu CI)
if [[ -z "${STAGE_DIR}" ]] && ! command -v mkarchiso >/dev/null 2>&1; then
    if [[ "${CLOSURE_IN_ARCH_CONTAINER:-0}" != "1" ]] && command -v docker >/dev/null 2>&1; then
        log "mkarchiso not found on host; delegating build to privileged archlinux:latest container..."
        mkdir -p "${OUT_DIR}"
        exec docker run --rm --privileged \
            -e CLOSURE_IN_ARCH_CONTAINER=1 \
            -e CLOSURE_VERSION="${CLOSURE_VERSION}" \
            -e CLOSURE_BUNDLE_GE_PROTON="${CLOSURE_BUNDLE_GE_PROTON}" \
            -e CLOSURE_SQUASHFS_COMP="${CLOSURE_SQUASHFS_COMP}" \
            -e CLOSURE_PIN="${CLOSURE_PIN}" \
            -e ISO_NAME="${ISO_NAME}" \
            -e OUT_DIR="/workspace/dist" \
            -e WORK_DIR="/tmp/closure-archiso-work" \
            -v "${REPO_ROOT}:/workspace" \
            archlinux:latest \
            /bin/bash -e -c '
                # Remove container NoExtract rules so grub installs en@quot locale required by grub-mkstandalone
                sed -i "/^NoExtract/d" /etc/pacman.conf
                pacman-key --init
                pacman-key --populate archlinux
                pacman -Sy --noconfirm --needed archlinux-keyring
                pacman -Syu --noconfirm --needed archiso grub syslinux python python-pillow librsvg squashfs-tools fakeroot
                exec /bin/bash /workspace/build/build-iso.sh
            '
    fi
    echo "Error: mkarchiso not found. Install 'archiso' on Arch Linux or install Docker on non-Arch hosts." >&2
    exit 1
fi

if [[ -z "${STAGE_DIR}" && "${EUID}" -ne 0 ]]; then
    echo "Error: build-iso.sh must run as root (use sudo)." >&2
    exit 1
fi

# 0. Build-time zero-syntax-bug gate BEFORE assembling ISO
log "Running build-time Python & Bash syntax validation gate..."
python3 -m compileall -q "${REPO_ROOT}/src" "${REPO_ROOT}/scripts" "${REPO_ROOT}/tests"
bash -n \
    "${REPO_ROOT}/build/build-iso.sh" \
    "${REPO_ROOT}/installer/install-closure-os.sh" \
    "${REPO_ROOT}/src/boot/closure-boot-apply" \
    "${REPO_ROOT}/src/boot/grub-menu.sh" \
    "${REPO_ROOT}/src/boot/initcpio/hooks/closure-usbcompat" \
    "${REPO_ROOT}/src/boot/initcpio/install/closure-usbcompat" \
    "${REPO_ROOT}/src/system/closure_boot_load.sh" \
    "${REPO_ROOT}/scripts/test-vm.sh" \
    "${REPO_ROOT}/shell/scripts/sysinfo.sh" \
    "${REPO_ROOT}/shell/scripts/closure-ws" \
    "${REPO_ROOT}/shell/scripts/closure-media" \
    "${REPO_ROOT}/shell/scripts/closure-shell-guard" \
    "${REPO_ROOT}/themes/labwc-prts-crimson/autostart" \
    "${REPO_ROOT}/src/system/firstboot_init.sh" \
    "${REPO_ROOT}/src/cardinal/recovery/heal_core.sh" \
    "${REPO_ROOT}/src/compat/proton_binfmt_exec.sh" \
    "${REPO_ROOT}/src/compat/install_ge_proton.sh" \
    "${REPO_ROOT}/src/server/closure_firewall_helper.sh" \
    "${REPO_ROOT}/scripts/telemetry_monitor.sh"

log "Verifying committed PRTS-Crimson assets (regenerate with: python3 scripts/prepare-assets.py --all)..."
for required in \
    assets/wallpapers/prts-wireframe-red.png \
    assets/wallpapers/prts-wireframe-red-1366x768.png \
    assets/wallpapers/prts-obsidian-emblem.png \
    assets/sprites/act1_launch.png \
    assets/sprites/act2_victoria.png \
    assets/sprites/act3_prts.png \
    assets/companion/companion.json \
    assets/companion/act1_launch_body.png \
    assets/companion/act2_victoria_body.png \
    assets/companion/act3_prts_body.png \
    assets/icons/closure-emblem.svg \
    assets/plymouth/frame-1.png \
    assets/plymouth/frame-240.png \
    archiso/profiledef.sh \
    archiso/packages.x86_64 \
    themes/grub-closure/veil/theme.txt \
    themes/plymouth-prts-crimson/prts-crimson.script \
    themes/sddm-prts-crimson/Main.qml \
    themes/labwc-prts-crimson/rc.xml \
    shell/shell.qml; do
    [[ -e "${REPO_ROOT}/${required}" ]] || { echo "Error: missing required file ${required}" >&2; exit 1; }
done

PROFILE_DIR="${WORK_DIR}/profile"
MKARCHISO_WORK="${WORK_DIR}/mkarchiso"
AIROOTFS="${PROFILE_DIR}/airootfs"

rm -rf "${WORK_DIR}"
mkdir -p "${WORK_DIR}" "${OUT_DIR}"

if [[ -n "${STAGE_DIR}" ]]; then
    AIROOTFS="${STAGE_DIR}"
    mkdir -p "${PROFILE_DIR}" "${AIROOTFS}"/etc/systemd/{system,user} \
        "${AIROOTFS}"/etc/systemd/system/{multi-user.target.wants,sysinit.target.wants,timers.target.wants} \
        "${AIROOTFS}"/etc/systemd/user/{default.target.wants,sockets.target.wants}
else
# Copy official archiso releng skeleton as clean base and strip conflicting releng defaults
cp -r /usr/share/archiso/configs/releng "${PROFILE_DIR}"
rm -rf \
    "${AIROOTFS}/etc/motd" \
    "${AIROOTFS}/etc/passwd" \
    "${AIROOTFS}/etc/shadow" \
    "${AIROOTFS}/etc/group" \
    "${AIROOTFS}/etc/gshadow" \
    "${AIROOTFS}/etc/mkinitcpio.d/linux.preset" \
    "${AIROOTFS}/etc/ssh/sshd_config.d/10-archiso.conf" \
    "${AIROOTFS}/etc/systemd/system/getty@tty1.service.d" \
    "${AIROOTFS}/etc/systemd/system/cloud-init.target.wants" \
    "${AIROOTFS}/etc/systemd/system/systemd-networkd-wait-online.service.d" \
    "${AIROOTFS}/root/.automated_script.sh" \
    "${AIROOTFS}/root/.zlogin"

# Remove conflicting releng service symlinks (NetworkManager + wpa_supplicant replaces iwd/networkd; sshd managed by closure-mode)
for unit in \
    iwd.service \
    systemd-networkd.service \
    systemd-networkd-wait-online.service \
    systemd-resolved.service \
    sshd.service \
    reflector.service \
    livecd-talk.service \
    choose-mirror.service \
    cloud-init-local.service \
    cloud-init.service \
    cloud-config.service \
    cloud-final.service; do
    rm -f "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/${unit}" \
          "${AIROOTFS}/etc/systemd/system/network-online.target.wants/${unit}" \
          "${AIROOTFS}/etc/systemd/system/sockets.target.wants/${unit}"
done

# Replace pacman.conf and packages.x86_64 with Closure OS Minimal Arch manifest
# Disable CheckSpace in build-time profile pacman.conf only (Docker overlay2 safe)
cp "${REPO_ROOT}/build/pacman.conf" "${PROFILE_DIR}/pacman.conf"
sed -i '/^CheckSpace/d' "${PROFILE_DIR}/pacman.conf"
grep -vE '^\s*(#|$)' "${REPO_ROOT}/archiso/packages.x86_64" > "${PROFILE_DIR}/packages.x86_64"

fi

log "Populating ArchISO airootfs with Closure OS branding, Cardinal SAO, Integrated Proton, Zero-Terminal GUIs, Polkit, MCP Agent & Server Mode..."

# 1. OS Release, Hostname, Locale, Pacman Config
mkdir -p "${AIROOTFS}/etc/pacman.d"
sed -e "s/^PRETTY_NAME=.*/PRETTY_NAME=\"Closure OS ${CLOSURE_VERSION} (PRTS-Crimson)\"/" \
    -e "s/^VERSION_ID=.*/VERSION_ID=\"${CLOSURE_VERSION}\"/" \
    -e "s/^VERSION=.*/VERSION=\"${CLOSURE_VERSION} (PRTS-Crimson)\"/" \
    "${REPO_ROOT}/os-release/closure-os.conf" > "${AIROOTFS}/etc/os-release"
mkdir -p "${AIROOTFS}/usr/lib/closure-os"
echo "${CLOSURE_VERSION}" > "${AIROOTFS}/usr/lib/closure-os/VERSION"
cp "${REPO_ROOT}/build/pacman.conf" "${AIROOTFS}/etc/pacman.conf"
echo "closure-os" > "${AIROOTFS}/etc/hostname"
cat > "${AIROOTFS}/etc/hosts" <<'EOF'
127.0.0.1   localhost
::1         localhost
127.0.1.1   closure-os.localdomain closure-os
EOF
echo "en_US.UTF-8 UTF-8" > "${AIROOTFS}/etc/locale.gen"
echo "LANG=en_US.UTF-8" > "${AIROOTFS}/etc/locale.conf"

# 2. Static overlay from archiso/airootfs (plymouth, mkinitcpio, SDDM conf, display-manager symlink)
cp -a "${REPO_ROOT}/archiso/airootfs/." "${AIROOTFS}/"

# Releng leftovers that break a real machine: a second DHCP client next to NetworkManager, a boot that never
# finishes without a network time server, and dangling VM units that abort systemd's first-boot preset run.
UNIT_DIR="${AIROOTFS}/etc/systemd/system"
rm -f "${UNIT_DIR}"/*.wants/systemd-networkd*.service "${UNIT_DIR}"/*.wants/systemd-networkd*.socket \
      "${UNIT_DIR}"/*.wants/systemd-time-wait-sync.service \
      "${UNIT_DIR}"/*.wants/{ModemManager,vboxservice,vmtoolsd,vmware-vmblock-fuse,hv_fcopy_daemon,hv_kvp_daemon,hv_vss_daemon}.service \
      "${UNIT_DIR}/dbus-org.freedesktop.network1.service" \
      "${UNIT_DIR}/dbus-org.freedesktop.ModemManager1.service" \
      "${AIROOTFS}"/etc/systemd/network/20-{ethernet,wlan,wwan}.network
# A first boot enables everything the vendor presets list, so say no here as well
mkdir -p "${AIROOTFS}/etc/systemd/system-preset"
cat > "${AIROOTFS}/etc/systemd/system-preset/00-closure.preset" <<'EOF'
disable systemd-networkd.service
disable systemd-networkd.socket
disable systemd-networkd-wait-online.service
disable systemd-time-wait-sync.service
disable systemd-homed.service
enable systemd-resolved.service
EOF

# 3. PRTS-Crimson assets and themes (wallpapers, Closure sprites, icons, Plymouth, SDDM, labwc, Quickshell)
SHARE="${AIROOTFS}/usr/share/closure-os"
mkdir -p "${SHARE}"/{wallpapers,sprites,icons,companion}
cp -a "${REPO_ROOT}/assets/wallpapers/"*.png "${SHARE}/wallpapers/"
cp -a "${REPO_ROOT}/assets/sprites/"*.png "${SHARE}/sprites/"
cp -a "${REPO_ROOT}/assets/icons/"* "${SHARE}/icons/"
# Closure herself: body and drone layers plus their positions (without these only her pet appears)
cp -a "${REPO_ROOT}/assets/companion/"*.png "${REPO_ROOT}/assets/companion/companion.json" "${SHARE}/companion/"
for sz in 48 128 256; do
    mkdir -p "${AIROOTFS}/usr/share/icons/hicolor/${sz}x${sz}/apps"
    cp "${REPO_ROOT}/assets/icons/closure-emblem-${sz}.png" "${AIROOTFS}/usr/share/icons/hicolor/${sz}x${sz}/apps/closure-os.png"
done
mkdir -p "${AIROOTFS}/usr/share/icons/hicolor/scalable/apps"
cp "${REPO_ROOT}/assets/icons/closure-emblem.svg" "${AIROOTFS}/usr/share/icons/hicolor/scalable/apps/closure-os.svg"

# Plymouth PRTS-Crimson: the boot animation video as frames (Init -> Loading -> Reveal)
PLY_DEST="${AIROOTFS}/usr/share/plymouth/themes/prts-crimson"
mkdir -p "${PLY_DEST}"
cp "${REPO_ROOT}/themes/plymouth-prts-crimson/"* "${PLY_DEST}/"
cp -a "${REPO_ROOT}/assets/plymouth/"*.png "${PLY_DEST}/"

# Boot menu of installed systems: themes, generator, update hook (closure-boot-apply puts them in place)
mkdir -p "${AIROOTFS}/usr/share/grub/themes/closure" "${AIROOTFS}/usr/lib/closure-os/boot" \
    "${AIROOTFS}/etc/grub.d" "${AIROOTFS}/usr/share/libalpm/hooks"
cp -a "${REPO_ROOT}/themes/grub-closure/." "${AIROOTFS}/usr/share/grub/themes/closure/"
install -m755 "${REPO_ROOT}/src/boot/closure-boot-apply" "${REPO_ROOT}/src/boot/grub-menu.sh" \
    "${AIROOTFS}/usr/lib/closure-os/boot/"
install -m755 "${REPO_ROOT}/config/grub.d/"* "${AIROOTFS}/etc/grub.d/"
mkdir -p "${AIROOTFS}/usr/lib/initcpio/hooks" "${AIROOTFS}/usr/lib/initcpio/install"
for part in hooks install; do
    cp "${REPO_ROOT}/src/boot/initcpio/${part}/closure-usbcompat" "${AIROOTFS}/usr/lib/initcpio/${part}/"
done
cp "${REPO_ROOT}/config/pacman-hooks/95-closure-boot.hook" "${AIROOTFS}/usr/share/libalpm/hooks/"

# SDDM PRTS-Crimson (phase 4, authentication)
SDDM_DEST="${AIROOTFS}/usr/share/sddm/themes/prts-crimson"
mkdir -p "${SDDM_DEST}"
cp "${REPO_ROOT}/themes/sddm-prts-crimson/"* "${SDDM_DEST}/"
cp "${REPO_ROOT}/assets/wallpapers/prts-wireframe-red.png" "${SDDM_DEST}/background.png"
cp "${REPO_ROOT}/assets/sprites/act3_prts.png" "${SDDM_DEST}/sprite.png"
cp "${REPO_ROOT}/assets/icons/closure-emblem-256.png" "${SDDM_DEST}/emblem.png"

# labwc (compositor) + theme + lock screen, and Quickshell (Dock/HUD/Companion/Launcher)
LABWC_SRC="${REPO_ROOT}/themes/labwc-prts-crimson"
mkdir -p "${AIROOTFS}/etc/xdg/labwc" "${AIROOTFS}/usr/share/themes/prts-crimson/labwc" "${AIROOTFS}/etc/closure-os/labwc"
cp "${LABWC_SRC}/rc.xml" "${LABWC_SRC}/menu.xml" "${LABWC_SRC}/environment" "${LABWC_SRC}/autostart" "${AIROOTFS}/etc/xdg/labwc/"
cp "${LABWC_SRC}/themerc" "${AIROOTFS}/usr/share/themes/prts-crimson/labwc/themerc"
# older labwc releases only read the openbox-3 location
mkdir -p "${AIROOTFS}/usr/share/themes/prts-crimson/openbox-3"
cp "${LABWC_SRC}/themerc" "${AIROOTFS}/usr/share/themes/prts-crimson/openbox-3/themerc"
cp "${LABWC_SRC}/swaylock.conf" "${AIROOTFS}/etc/closure-os/labwc/swaylock.conf"
# GTK theme for every application window (Control Hub, installers, file manager)
GTK_SRC="${REPO_ROOT}/themes/gtk-prts-crimson"
mkdir -p "${AIROOTFS}/usr/share/themes/PRTS-Crimson/gtk-3.0" "${AIROOTFS}/usr/share/glib-2.0/schemas" \
         "${AIROOTFS}/etc/gtk-3.0" "${AIROOTFS}/etc/gtk-4.0"
cp "${GTK_SRC}/index.theme" "${AIROOTFS}/usr/share/themes/PRTS-Crimson/"
cp "${GTK_SRC}/gtk-3.0/gtk.css" "${AIROOTFS}/usr/share/themes/PRTS-Crimson/gtk-3.0/"
cp "${GTK_SRC}/90_closure.gschema.override" "${AIROOTFS}/usr/share/glib-2.0/schemas/"
cp "${GTK_SRC}/settings.ini" "${AIROOTFS}/etc/gtk-3.0/settings.ini"
printf '[Settings]\ngtk-application-prefer-dark-theme=1\n' > "${AIROOTFS}/etc/gtk-4.0/settings.ini"

mkdir -p "${AIROOTFS}/etc/xdg/quickshell/prts"
cp -a "${REPO_ROOT}/shell/." "${AIROOTFS}/etc/xdg/quickshell/prts/"
rm -f "${AIROOTFS}/etc/xdg/quickshell/prts/scripts/closure-ws" \
      "${AIROOTFS}/etc/xdg/quickshell/prts/scripts/closure-shell-guard" \
      "${AIROOTFS}/etc/xdg/quickshell/prts/scripts/closure-media"
mkdir -p "${AIROOTFS}/usr/local/bin"
cp "${REPO_ROOT}/shell/scripts/closure-ws" "${AIROOTFS}/usr/local/bin/closure-ws"
cp "${REPO_ROOT}/shell/scripts/closure-media" "${AIROOTFS}/usr/local/bin/closure-media"
chmod 755 "${AIROOTFS}/usr/local/bin/closure-media"
chmod 755 "${AIROOTFS}/usr/local/bin/closure-ws" "${AIROOTFS}/etc/xdg/quickshell/prts/scripts/sysinfo.sh" "${AIROOTFS}/etc/xdg/labwc/autostart"

mkdir -p "${AIROOTFS}/etc/mkinitcpio.conf.d" "${AIROOTFS}/etc/mkinitcpio.d"

# 4. Python Modules (Cardinal SAO, MCP Automation, Server Mode, Auth, UI, Integrated Proton Subsystem)
mkdir -p "${AIROOTFS}/usr/lib/closure-os"/{cardinal,automation,server,auth,ui,compat}
cp -a "${REPO_ROOT}/src/cardinal/"*.py "${AIROOTFS}/usr/lib/closure-os/cardinal/"
cp -a "${REPO_ROOT}/src/automation/"*.py "${AIROOTFS}/usr/lib/closure-os/automation/"
cp -a "${REPO_ROOT}/src/server/"*.py "${AIROOTFS}/usr/lib/closure-os/server/"
cp -a "${REPO_ROOT}/src/auth/"*.py "${AIROOTFS}/usr/lib/closure-os/auth/"
cp -a "${REPO_ROOT}/src/ui/"*.py "${AIROOTFS}/usr/lib/closure-os/ui/"
cp -a "${REPO_ROOT}/src/compat/"*.py "${REPO_ROOT}/src/compat/windows_recipes.json" "${AIROOTFS}/usr/lib/closure-os/compat/"
mkdir -p "${AIROOTFS}/usr/lib/closure-os/system" "${AIROOTFS}/usr/local/bin"
cp -a "${REPO_ROOT}/src/system/closure_rollback.py" "${REPO_ROOT}/src/system/closure_update.py" "${REPO_ROOT}/src/system/closure_boot_load.sh" "${AIROOTFS}/usr/lib/closure-os/system/"
cat > "${AIROOTFS}/usr/local/bin/closure-update" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/system/closure_update.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-update"
cat > "${AIROOTFS}/usr/local/bin/closure-rollback" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/system/closure_rollback.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-rollback"
chmod +x "${AIROOTFS}/usr/lib/closure-os/"*/*.py

# 5. Libexec Helpers, Polkit Policies, Desktop Entries, & Integrated OS-Level Proton Subsystem
mkdir -p "${AIROOTFS}/usr/libexec/closure-os" \
         "${AIROOTFS}/usr/lib/closure-os/proton/builtin" \
         "${AIROOTFS}/var/lib/closure-os/proton/runtimes" \
         "${AIROOTFS}/etc/binfmt.d" \
         "${AIROOTFS}/usr/share/polkit-1/actions" \
         "${AIROOTFS}/usr/share/polkit-1/rules.d" \
         "${AIROOTFS}/usr/share/applications"

cp "${REPO_ROOT}/src/system/firstboot_init.sh" "${AIROOTFS}/usr/libexec/closure-os/firstboot-init.sh"
chmod 755 "${AIROOTFS}/usr/libexec/closure-os/firstboot-init.sh"

cp "${REPO_ROOT}/src/cardinal/recovery/heal_core.sh" "${AIROOTFS}/usr/libexec/closure-os/heal_core.sh"
chmod 755 "${AIROOTFS}/usr/libexec/closure-os/heal_core.sh"

cp "${REPO_ROOT}/src/compat/proton_binfmt_exec.sh" "${AIROOTFS}/usr/libexec/closure-os/proton-binfmt-exec"
chmod 755 "${AIROOTFS}/usr/libexec/closure-os/proton-binfmt-exec"

cp "${REPO_ROOT}/src/server/closure_firewall_helper.sh" "${AIROOTFS}/usr/libexec/closure-os/closure-firewall-helper"
chmod 755 "${AIROOTFS}/usr/libexec/closure-os/closure-firewall-helper"

cp "${REPO_ROOT}/config/polkit/org.closureos.policy" "${AIROOTFS}/usr/share/polkit-1/actions/org.closureos.policy"
cp "${REPO_ROOT}/config/system/binfmt-closure-proton.conf" "${AIROOTFS}/etc/binfmt.d/closure-proton.conf"
cp "${REPO_ROOT}/config/system/closure-proton-handler.desktop" "${AIROOTFS}/usr/share/applications/closure-proton-handler.desktop"
cp "${REPO_ROOT}/config/system/closure-control-hub.desktop" "${AIROOTFS}/usr/share/applications/closure-control-hub.desktop"
cp "${REPO_ROOT}/config/system/closure-installer.desktop" "${AIROOTFS}/usr/share/applications/closure-installer.desktop"
cp "${REPO_ROOT}/config/system/closure-install.desktop" "${AIROOTFS}/usr/share/applications/closure-install.desktop"
mkdir -p "${AIROOTFS}/etc/xdg" "${AIROOTFS}/usr/share/mime/packages"
cp "${REPO_ROOT}/config/system/mimeapps.list" "${AIROOTFS}/etc/xdg/mimeapps.list"
cp "${REPO_ROOT}/config/system/closure-mime.xml" "${AIROOTFS}/usr/share/mime/packages/closure-os.xml"

# Ensure Arch wheel group is recognized as Polkit admin. Vendor rules belong in /usr/share: the polkit
# package owns /etc/polkit-1/rules.d with its own mode and pacman warned about it on every update.
cat > "${AIROOTFS}/usr/share/polkit-1/rules.d/49-closure-wheel-admin.rules" <<'EOF'
polkit.addAdminRule(function(action, subject) {
    return ["unix-group:wheel"];
});
EOF

# Initialize decoupled Proton runtime symlink -> built-in OS Proton slot (updatable independently of OS)
echo "closure-builtin-wow64-1.0" > "${AIROOTFS}/usr/lib/closure-os/proton/builtin/version"
ln -sfn /usr/lib/closure-os/proton/builtin "${AIROOTFS}/var/lib/closure-os/proton/active"
cat > "${AIROOTFS}/var/lib/closure-os/proton/state.json" <<'EOF'
{
  "decoupled_from_os_updates": true,
  "channel": "ge-proton-stable",
  "active_version": "builtin",
  "previous_version": null,
  "last_checked_at": null,
  "last_updated_at": null
}
EOF

# Optional offline bundle of latest GE-Proton into the decoupled slot when CLOSURE_BUNDLE_GE_PROTON=1
if [[ "${CLOSURE_BUNDLE_GE_PROTON}" == "1" ]]; then
    log "Bundling latest GE-Proton into decoupled slot ${AIROOTFS}/var/lib/closure-os/proton/runtimes/..."
    CLOSURE_PROTON_STATE_ROOT="${AIROOTFS}/var/lib/closure-os/proton" \
    CLOSURE_PROTON_BUILTIN_DIR="${AIROOTFS}/usr/lib/closure-os/proton/builtin" \
    python3 "${REPO_ROOT}/src/compat/proton_updater.py" update || log "WARN: GE-Proton bundle skipped (builtin slot active)"
    if [[ -L "${AIROOTFS}/var/lib/closure-os/proton/active" ]]; then
        ACTIVE_TARGET="$(readlink "${AIROOTFS}/var/lib/closure-os/proton/active")"
        ln -sfn "${ACTIVE_TARGET#${AIROOTFS}}" "${AIROOTFS}/var/lib/closure-os/proton/active"
    fi
fi

# CLI Wrappers & Guest E2E Suite
mkdir -p "${AIROOTFS}/usr/local/bin" "${AIROOTFS}/opt/closure-os/tests"
cp "${REPO_ROOT}/installer/install-closure-os.sh" "${AIROOTFS}/usr/local/bin/install-closure-os"
chmod 755 "${AIROOTFS}/usr/local/bin/install-closure-os"

cp "${REPO_ROOT}/src/compat/install_ge_proton.sh" "${AIROOTFS}/usr/local/bin/closure-install-proton"
chmod 755 "${AIROOTFS}/usr/local/bin/closure-install-proton"

cat > "${AIROOTFS}/usr/local/bin/closure-installer-gui" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/ui/closure_installer_gui.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-installer-gui"

cat > "${AIROOTFS}/usr/local/bin/closure-proton" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_proton_runner.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-proton"

cat > "${AIROOTFS}/usr/local/bin/closure-proton-update" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/proton_updater.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-proton-update"

cat > "${AIROOTFS}/usr/local/bin/closure-install" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_install_any.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-install"

cat > "${AIROOTFS}/usr/local/bin/closure-control-hub" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_app_hub.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-control-hub"

cat > "${AIROOTFS}/usr/local/bin/closure-gpu" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_gpu.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-gpu"

cp "${REPO_ROOT}/shell/scripts/closure-shell-guard" "${AIROOTFS}/usr/local/bin/closure-shell-guard"
chmod 755 "${AIROOTFS}/usr/local/bin/closure-shell-guard"

cat > "${AIROOTFS}/usr/local/bin/closure-mode" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/server/closure_mode.py "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-mode"

cat > "${AIROOTFS}/usr/local/bin/closure-mcp" <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH=/usr/lib/closure-os
exec /usr/bin/python3 -m automation.mcp_server --transport stdio "$@"
EOF
chmod 755 "${AIROOTFS}/usr/local/bin/closure-mcp"

cp "${REPO_ROOT}/tests/e2e/guest_e2e_suite.py" "${AIROOTFS}/opt/closure-os/tests/guest_e2e_suite.py"
chmod 755 "${AIROOTFS}/opt/closure-os/tests/guest_e2e_suite.py"
cp "${REPO_ROOT}/tests/stability/guest_checks.py" "${AIROOTFS}/opt/closure-os/tests/guest_checks.py"

# 6. Systemd Services, Firstboot Initializer, Timers, Fast Shutdown & cgroups v2 Slices
mkdir -p "${AIROOTFS}/etc/systemd/system" \
         "${AIROOTFS}/etc/systemd/system.conf.d" \
         "${AIROOTFS}/etc/systemd/system/multi-user.target.wants" \
         "${AIROOTFS}/etc/systemd/system/timers.target.wants" \
         "${AIROOTFS}/etc/systemd/system/sysinit.target.wants" \
         "${AIROOTFS}/etc/systemd/user/default.target.wants" \
         "${AIROOTFS}/etc/systemd/user/sockets.target.wants"

# Prevent 90s systemd stop-job stalls on workstation & QEMU shutdown
cat > "${AIROOTFS}/etc/systemd/system.conf.d/10-closure-fast-shutdown.conf" <<'EOF'
[Manager]
DefaultTimeoutStopSec=15s
EOF

cp "${REPO_ROOT}/config/systemd/closure-firstboot-init.service" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/cardinal-sao.service" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-agentd.service" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton-update.service" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton-update.timer" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-apps.slice" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-background.slice" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-services.slice" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton.slice" "${AIROOTFS}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-boot-load.service" "${AIROOTFS}/etc/systemd/system/"
ln -sfn /etc/systemd/system/closure-boot-load.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/closure-boot-load.service"

# Local time instead of UTC on the live desktop; the installer asks again for the installed system
ln -sfn /usr/share/zoneinfo/Asia/Jakarta "${AIROOTFS}/etc/localtime"

# Enable core system services & default graphical target via ArchISO systemd symlinks
ln -sfn /usr/lib/systemd/system/graphical.target "${AIROOTFS}/etc/systemd/system/default.target"
ln -sfn /usr/lib/systemd/system/sddm.service "${AIROOTFS}/etc/systemd/system/display-manager.service"
ln -sfn /etc/systemd/system/closure-firstboot-init.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/closure-firstboot-init.service"
ln -sfn /etc/systemd/system/cardinal-sao.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/cardinal-sao.service"
ln -sfn /etc/systemd/system/closure-agentd.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/closure-agentd.service"
ln -sfn /etc/systemd/system/closure-proton-update.timer "${AIROOTFS}/etc/systemd/system/timers.target.wants/closure-proton-update.timer"
ln -sfn /usr/lib/systemd/system/NetworkManager.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/NetworkManager.service"
ln -sfn /usr/lib/systemd/system/tlp.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/tlp.service"
ln -sfn /usr/lib/systemd/system/bluetooth.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/bluetooth.service"
ln -sfn /usr/lib/systemd/system/systemd-binfmt.service "${AIROOTFS}/etc/systemd/system/sysinit.target.wants/systemd-binfmt.service"

# Enable PipeWire + WirePlumber user services globally for all accounts
ln -sfn /usr/lib/systemd/user/pipewire.service "${AIROOTFS}/etc/systemd/user/default.target.wants/pipewire.service"
ln -sfn /usr/lib/systemd/user/pipewire-pulse.service "${AIROOTFS}/etc/systemd/user/default.target.wants/pipewire-pulse.service"
ln -sfn /usr/lib/systemd/user/wireplumber.service "${AIROOTFS}/etc/systemd/user/default.target.wants/wireplumber.service"
ln -sfn /usr/lib/systemd/user/pipewire.socket "${AIROOTFS}/etc/systemd/user/sockets.target.wants/pipewire.socket"

# Serial console autologin for QEMU E2E orchestrator (removed on bare-metal SSD install)
mkdir -p "${AIROOTFS}/etc/systemd/system/serial-getty@ttyS0.service.d"
cat > "${AIROOTFS}/etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf" <<'EOF'
[Service]
ExecStart=
ExecStart=-/usr/bin/agetty -o '-p -f -- \\u' --noclear --keep-baud 115200,57600,38400,9600 --autologin root %I $TERM
EOF
ln -sfn /usr/lib/systemd/system/serial-getty@.service "${AIROOTFS}/etc/systemd/system/multi-user.target.wants/serial-getty@ttyS0.service"

# Sudoers (Terminal is unrestricted supreme admin access for wheel group + live closure user)
mkdir -p "${AIROOTFS}/etc/sudoers.d"
cat > "${AIROOTFS}/etc/sudoers.d/closure" <<'EOF'
%wheel ALL=(ALL:ALL) ALL
closure ALL=(ALL:ALL) NOPASSWD: ALL
EOF

# 7. Dual-Profile Templates, Automation Policy, Browser Memory Saver, TLP, PipeWire, BlueZ, zram, sysctl
mkdir -p "${AIROOTFS}/etc/closure-os"/{dunst,alacritty,profiles,server}
cp "${REPO_ROOT}/config/automation/policy.json" "${AIROOTFS}/etc/closure-os/agent-policy.json"

mkdir -p "${AIROOTFS}/etc/chromium/policies/managed" "${AIROOTFS}/etc/opt/chrome/policies/managed"
cp "${REPO_ROOT}/config/browser/closure-memory-saver.json" "${AIROOTFS}/etc/chromium/policies/managed/closure-memory-saver.json"
cp "${REPO_ROOT}/config/browser/closure-memory-saver.json" "${AIROOTFS}/etc/opt/chrome/policies/managed/closure-memory-saver.json"

cp "${REPO_ROOT}/config/system/tlp.conf" "${AIROOTFS}/etc/closure-os/profiles/tlp-desktop.conf"
cp "${REPO_ROOT}/config/system/tlp-server.conf" "${AIROOTFS}/etc/closure-os/profiles/tlp-server.conf"
cp "${REPO_ROOT}/config/system/99-closure-sysctl.conf" "${AIROOTFS}/etc/closure-os/profiles/99-closure-desktop-sysctl.conf"
cp "${REPO_ROOT}/config/system/99-closure-server-sysctl.conf" "${AIROOTFS}/etc/closure-os/profiles/99-closure-server-sysctl.conf"

mkdir -p "${AIROOTFS}/etc/sysctl.d"
cp "${REPO_ROOT}/config/system/tlp.conf" "${AIROOTFS}/etc/tlp.conf"
cp "${REPO_ROOT}/config/system/99-closure-sysctl.conf" "${AIROOTFS}/etc/sysctl.d/99-closure-sysctl.conf"
echo '{"mode": "desktop", "target": "graphical.target"}' > "${AIROOTFS}/etc/closure-os/active-mode.json"

mkdir -p "${AIROOTFS}/etc/modules-load.d"
echo "tcp_bbr" > "${AIROOTFS}/etc/modules-load.d/closure-bbr.conf"

mkdir -p "${AIROOTFS}/etc/ssh/sshd_config.d"
cp "${REPO_ROOT}/config/server/sshd_config.d/99-closure-hardening.conf" \
   "${AIROOTFS}/etc/ssh/sshd_config.d/99-closure-hardening.conf"
cp "${REPO_ROOT}/config/server/nftables-closure.conf" \
   "${AIROOTFS}/etc/closure-os/server/nftables-closure.conf"
cp "${REPO_ROOT}/config/server/nftables-closure.conf" "${AIROOTFS}/etc/nftables.conf"

mkdir -p "${AIROOTFS}/etc/pipewire/pipewire.conf.d"
cp "${REPO_ROOT}/config/system/pipewire-closure.conf" "${AIROOTFS}/etc/pipewire/pipewire.conf.d/10-closure-audio.conf"
mkdir -p "${AIROOTFS}/etc/wireplumber/wireplumber.conf.d"
cp "${REPO_ROOT}/config/system/wireplumber-bluetooth.conf" "${AIROOTFS}/etc/wireplumber/wireplumber.conf.d/51-closure-bluez.conf"
mkdir -p "${AIROOTFS}/etc/systemd"
cp "${REPO_ROOT}/config/system/zram-generator.conf" "${AIROOTFS}/etc/systemd/zram-generator.conf"

# 8. Desktop UI configs (dunst, alacritty; labwc/Quickshell/SDDM are installed in step 3)
cp "${REPO_ROOT}/config/dunst/dunstrc" "${AIROOTFS}/etc/closure-os/dunst/dunstrc"
cp "${REPO_ROOT}/config/alacritty/alacritty.toml" "${AIROOTFS}/etc/closure-os/alacritty/alacritty.toml"

# 9. Core Integrity Canary, 1:1 Immutable Golden Backups, & Golden SHA-256 Manifest
# Note: /etc/os-release is intentionally excluded because mkarchiso appends IMAGE_ID/IMAGE_VERSION after airootfs copy
# and Arch `filesystem` package updates legitimately modify /usr/lib/os-release.
echo "CLOSURE_CARDINAL_CANARY=INTACT_V1" > "${AIROOTFS}/etc/closure-os/cardinal-canary.conf"
mkdir -p "${AIROOTFS}/var/backups/closure-os-core/etc/closure-os/profiles" \
         "${AIROOTFS}/var/backups/closure-os-core/etc/ssh/sshd_config.d" \
         "${AIROOTFS}/var/backups/closure-os-core/etc/binfmt.d" \
         "${AIROOTFS}/var/backups/closure-os-core/usr/share/polkit-1/actions"
cp -a "${AIROOTFS}/etc/closure-os/cardinal-canary.conf" "${AIROOTFS}/var/backups/closure-os-core/etc/closure-os/"
cp -a "${AIROOTFS}/etc/closure-os/agent-policy.json" "${AIROOTFS}/var/backups/closure-os-core/etc/closure-os/"
cp -a "${AIROOTFS}/etc/closure-os/profiles/99-closure-desktop-sysctl.conf" "${AIROOTFS}/var/backups/closure-os-core/etc/closure-os/profiles/"
cp -a "${AIROOTFS}/etc/closure-os/profiles/99-closure-server-sysctl.conf" "${AIROOTFS}/var/backups/closure-os-core/etc/closure-os/profiles/"
cp -a "${AIROOTFS}/etc/ssh/sshd_config.d/99-closure-hardening.conf" "${AIROOTFS}/var/backups/closure-os-core/etc/ssh/sshd_config.d/"
cp -a "${AIROOTFS}/etc/binfmt.d/closure-proton.conf" "${AIROOTFS}/var/backups/closure-os-core/etc/binfmt.d/"
cp -a "${AIROOTFS}/usr/share/polkit-1/actions/org.closureos.policy" "${AIROOTFS}/var/backups/closure-os-core/usr/share/polkit-1/actions/"

(
    cd "${AIROOTFS}"
    sha256sum \
        etc/closure-os/cardinal-canary.conf \
        etc/closure-os/agent-policy.json \
        etc/closure-os/profiles/99-closure-desktop-sysctl.conf \
        etc/closure-os/profiles/99-closure-server-sysctl.conf \
        etc/ssh/sshd_config.d/99-closure-hardening.conf \
        etc/binfmt.d/closure-proton.conf \
        usr/share/polkit-1/actions/org.closureos.policy \
        | sed 's|  |  /|' > "${AIROOTFS}/etc/closure-os/core-integrity.sha256"
)

if [[ -n "${STAGE_DIR}" ]]; then
    log "Stage complete: ${STAGE_DIR}"
    rm -rf "${WORK_DIR}"
    exit 0
fi

# Pin the image contents to the tested Arch snapshot
if [[ -n "${CLOSURE_PIN}" ]]; then
    log "Pinning packages to the Arch Linux Archive snapshot ${CLOSURE_PIN}"
    # CacheServer serves package files only (never databases): the snapshot still decides every
    # version, while the Arch mirrors deliver the files and the slow archive is the fallback for old ones.
    # No caching CDN (fastly) here: it can still serve a superseded package whose .sig is already gone,
    # and pacman fetches the .sig from the same server as the package, without fallback.
    cat > "${WORK_DIR}/mirrorlist" <<EOF
CacheServer = https://geo.mirror.pkgbuild.com/\$repo/os/\$arch
Server = https://archive.archlinux.org/repos/${CLOSURE_PIN}/\$repo/os/\$arch
EOF
    sed -i "s|^Include = /etc/pacman.d/mirrorlist|Include = ${WORK_DIR}/mirrorlist|" "${PROFILE_DIR}/pacman.conf"
    sed -i '/^\[options\]/a DisableDownloadTimeout' "${PROFILE_DIR}/pacman.conf"
fi

# Ship the Closure packages inside the image; the installer registers them so `pacman -Syu` can update them
if command -v makepkg >/dev/null 2>&1; then
    log "Building Closure OS pacman packages..."
    REPO_OUT="${OUT_DIR}/repo" bash "${REPO_ROOT}/packaging/build-repo.sh"
    mkdir -p "${AIROOTFS}/usr/share/closure-os/repo"
    cp "${OUT_DIR}"/repo/*.pkg.tar.zst "${OUT_DIR}"/repo/closure-os.db "${OUT_DIR}"/repo/closure-os.files \
        "${AIROOTFS}/usr/share/closure-os/repo/"
fi

# 10. Bootloader and profile: GRUB (UEFI, three rotating themes) + Syslinux (BIOS) + profiledef from archiso/
# cow_spacesize=50% memperluas overlayfs Live (prefix Proton, stress test & update langsung)
mkdir -p "${PROFILE_DIR}/grub" "${PROFILE_DIR}/syslinux"
cp -a "${REPO_ROOT}/archiso/grub/." "${PROFILE_DIR}/grub/"
cp -a "${REPO_ROOT}/archiso/syslinux/." "${PROFILE_DIR}/syslinux/"
mkdir -p "${PROFILE_DIR}/grub/themes/closure"
cp -a "${REPO_ROOT}/themes/grub-closure/." "${PROFILE_DIR}/grub/themes/closure/"
# The live menu also offers the other systems on this computer, the installed Closure OS among them.
live_menu() {
    local section
    for section in systems power; do
        CLOSURE_ROOT_UUID=live CLOSURE_FS=iso9660 CLOSURE_BOOTDIR=/boot CLOSURE_ROOTFLAGS='' \
            bash "${REPO_ROOT}/src/boot/grub-menu.sh" "${section}"
    done
}
live_menu > "${PROFILE_DIR}/closure-systems.cfg"
sed -i -e "/^# @closure-systems@\$/r ${PROFILE_DIR}/closure-systems.cfg" -e '/^# @closure-systems@$/d' \
    "${PROFILE_DIR}/grub/grub.cfg"
rm -f "${PROFILE_DIR}/closure-systems.cfg"
grep -q 'Windows Boot Manager' "${PROFILE_DIR}/grub/grub.cfg" || { echo "Error: live boot menu is incomplete." >&2; exit 1; }

# 11. profiledef.sh — SquashFS xz + BCJ x86 (standar releng) menjaga ISO < 2 GiB (batas GitHub Release)
if [[ "${CLOSURE_SQUASHFS_COMP}" == "zstd" ]]; then
    SQUASHFS_OPTS="('-comp' 'zstd' '-Xcompression-level' '19' '-b' '1M')"
else
    SQUASHFS_OPTS="('-comp' 'xz' '-Xbcj' 'x86' '-b' '1M' '-Xdict-size' '1M')"
fi
sed -e "s|@CLOSURE_VERSION@|${CLOSURE_VERSION}|g" \
    -e "s|@SQUASHFS_OPTS@|${SQUASHFS_OPTS}|g" \
    "${REPO_ROOT}/archiso/profiledef.sh" > "${PROFILE_DIR}/profiledef.sh"
bash "${REPO_ROOT}/build/profile-permissions.sh" "${AIROOTFS}" "${PROFILE_DIR}/profiledef.sh"

log "Building hybrid BIOS + UEFI ArchISO via mkarchiso (squashfs=${CLOSURE_SQUASHFS_COMP}) -> ${OUT_DIR}/${ISO_NAME}..."
# A dropped download must not throw away the whole build: downloaded packages stay cached.
for attempt in 1 2 3; do
    mkarchiso -v -w "${MKARCHISO_WORK}" -o "${OUT_DIR}" "${PROFILE_DIR}" && break
    [[ "${attempt}" == 3 ]] && { echo "Error: mkarchiso failed three times." >&2; exit 1; }
    log "mkarchiso failed (attempt ${attempt}); retrying in 60 s"
    sleep 60
    rm -rf "${MKARCHISO_WORK}"
    # retry from the pinned archive only, in case a cache server is the broken one
    if [[ -f "${WORK_DIR}/mirrorlist" ]]; then sed -i '/^CacheServer/d' "${WORK_DIR}/mirrorlist"; fi
done

BUILT_ISO="$(ls -1t "${OUT_DIR}"/closure-os-*.iso | head -n1)"
if [[ "${BUILT_ISO}" != "${OUT_DIR}/${ISO_NAME}" ]]; then
    mv -f "${BUILT_ISO}" "${OUT_DIR}/${ISO_NAME}"
fi

# what makes the image large, published with the CI report
{
    echo "== ISO boot files and system image"
    ls -l "${MKARCHISO_WORK}"/iso/arch/boot/x86_64/ "${MKARCHISO_WORK}"/iso/arch/x86_64/
    echo "== Largest directories in the system image (MB)"
    du -xm --max-depth=3 "${MKARCHISO_WORK}/x86_64/airootfs/usr" | sort -rn | awk 'NR<=40'
    echo "== Largest packages (installed MB)"
    pacman --root "${MKARCHISO_WORK}/x86_64/airootfs" --dbpath "${MKARCHISO_WORK}/x86_64/airootfs/var/lib/pacman" -Qi |
        awk -F': +' '/^Name/{n=$2} /^Installed Size/{split($2,a," "); m=a[2]=="GiB"?1024:(a[2]=="MiB"?1:(a[2]=="KiB"?1/1024:1/1048576)); printf "%.1f %s\n", a[1]*m, n}' |
        sort -rn | awk 'NR<=50'
    echo "== Inside the biggest trees (MB)"
    (cd "${MKARCHISO_WORK}/x86_64/airootfs/usr/lib" &&
        du -sm code/extensions/* code/node_modules.asar.unpacked/*/* firmware/* modules/*/kernel/drivers/* 2>/dev/null |
        sort -rn | awk 'NR<=60')
} > "${OUT_DIR}/size-report.txt" 2>&1 || echo "size report incomplete" >&2

(
    cd "${OUT_DIR}"
    sha256sum "${ISO_NAME}" > "${ISO_NAME}.sha256"
    ls -lh "${ISO_NAME}" "${ISO_NAME}.sha256"
)

log "Build complete! Arch Linux Minimal hybrid bootable ISO ready at ${OUT_DIR}/${ISO_NAME}"
