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

CLOSURE_VERSION="${CLOSURE_VERSION:-1.0.0}"
CLOSURE_BUNDLE_GE_PROTON="${CLOSURE_BUNDLE_GE_PROTON:-0}"
CLOSURE_SQUASHFS_COMP="${CLOSURE_SQUASHFS_COMP:-xz}"
WORK_DIR="${WORK_DIR:-/tmp/closure-archiso-work}"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/dist}"
ISO_NAME="${ISO_NAME:-closure-os-${CLOSURE_VERSION}-x86_64.iso}"

log() { echo "[Closure-ArchISO $(date -u +%H:%M:%S)] $*"; }

# Auto-delegate to official archlinux:latest container if mkarchiso is unavailable on host (e.g., Ubuntu CI)
if ! command -v mkarchiso >/dev/null 2>&1; then
    if [[ "${CLOSURE_IN_ARCH_CONTAINER:-0}" != "1" ]] && command -v docker >/dev/null 2>&1; then
        log "mkarchiso not found on host; delegating build to privileged archlinux:latest container..."
        mkdir -p "${OUT_DIR}"
        exec docker run --rm --privileged \
            -e CLOSURE_IN_ARCH_CONTAINER=1 \
            -e CLOSURE_VERSION="${CLOSURE_VERSION}" \
            -e CLOSURE_BUNDLE_GE_PROTON="${CLOSURE_BUNDLE_GE_PROTON}" \
            -e CLOSURE_SQUASHFS_COMP="${CLOSURE_SQUASHFS_COMP}" \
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
                pacman -Syu --noconfirm --needed archiso grub syslinux python python-pillow librsvg squashfs-tools
                exec /bin/bash /workspace/build/build-iso.sh
            '
    fi
    echo "Error: mkarchiso not found. Install 'archiso' on Arch Linux or install Docker on non-Arch hosts." >&2
    exit 1
fi

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: build-iso.sh must run as root (use sudo)." >&2
    exit 1
fi

# 0. Build-time zero-syntax-bug gate BEFORE assembling ISO
log "Running build-time Python & Bash syntax validation gate..."
python3 -m compileall -q "${REPO_ROOT}/src" "${REPO_ROOT}/scripts" "${REPO_ROOT}/tests"
bash -n \
    "${REPO_ROOT}/build/build-iso.sh" \
    "${REPO_ROOT}/build/install-closure-os.sh" \
    "${REPO_ROOT}/src/system/firstboot_init.sh" \
    "${REPO_ROOT}/src/cardinal/recovery/heal_core.sh" \
    "${REPO_ROOT}/src/compat/proton_binfmt_exec.sh" \
    "${REPO_ROOT}/src/compat/install_ge_proton.sh" \
    "${REPO_ROOT}/src/server/closure_firewall_helper.sh" \
    "${REPO_ROOT}/scripts/telemetry_monitor.sh"

log "Generating deterministic Closure OS 4-group assets & official logo icons..."
python3 "${REPO_ROOT}/scripts/generate_assets.py"

PROFILE_DIR="${WORK_DIR}/profile"
MKARCHISO_WORK="${WORK_DIR}/mkarchiso"
AIROOTFS="${PROFILE_DIR}/airootfs"

rm -rf "${WORK_DIR}"
mkdir -p "${WORK_DIR}" "${OUT_DIR}"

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
    pacman-init.service \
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
grep -vE '^\s*(#|$)' "${REPO_ROOT}/build/packages.list" > "${PROFILE_DIR}/packages.x86_64"

log "Populating ArchISO airootfs with Closure OS branding, Cardinal SAO, Integrated Proton, Zero-Terminal GUIs, Polkit, MCP Agent & Server Mode..."

# 1. OS Release, Hostname, Locale, Pacman Config
mkdir -p "${AIROOTFS}/etc/pacman.d"
cp "${REPO_ROOT}/os-release/closure-os.conf" "${AIROOTFS}/etc/os-release"
cp "${REPO_ROOT}/build/pacman.conf" "${AIROOTFS}/etc/pacman.conf"
echo "closure-os" > "${AIROOTFS}/etc/hostname"
cat > "${AIROOTFS}/etc/hosts" <<'EOF'
127.0.0.1   localhost
::1         localhost
127.0.1.1   closure-os.localdomain closure-os
EOF
echo "en_US.UTF-8 UTF-8" > "${AIROOTFS}/etc/locale.gen"
echo "LANG=en_US.UTF-8" > "${AIROOTFS}/etc/locale.conf"

# 2. Assets & Official Logo (Taskbar + System-wide hicolor icons)
mkdir -p "${AIROOTFS}/usr/share/closure-os"/{icons,bg,characters,plymouth}
cp -a "${REPO_ROOT}/build/generated_assets/icons/"* "${AIROOTFS}/usr/share/closure-os/icons/"
cp -a "${REPO_ROOT}/assets/logo/"*.svg "${AIROOTFS}/usr/share/closure-os/icons/"
cp -a "${REPO_ROOT}/build/generated_assets/bg/"* "${AIROOTFS}/usr/share/closure-os/bg/"
cp -a "${REPO_ROOT}/build/generated_assets/characters/"* "${AIROOTFS}/usr/share/closure-os/characters/"
cp -a "${REPO_ROOT}/build/generated_assets/plymouth/"* "${AIROOTFS}/usr/share/closure-os/plymouth/"

for sz in 16 24 32 48 64 128 256 512; do
    mkdir -p "${AIROOTFS}/usr/share/icons/hicolor/${sz}x${sz}/apps"
    cp "${REPO_ROOT}/build/generated_assets/icons/closure-logo-${sz}.png" \
       "${AIROOTFS}/usr/share/icons/hicolor/${sz}x${sz}/apps/closure-os.png"
done
mkdir -p "${AIROOTFS}/usr/share/icons/hicolor/scalable/apps"
cp "${REPO_ROOT}/assets/logo/closure-logo.svg" "${AIROOTFS}/usr/share/icons/hicolor/scalable/apps/closure-os.svg"

# 3. Plymouth 6-Stage Boot Theme & mkinitcpio Hooks (linux-zen)
PLY_DEST="${AIROOTFS}/usr/share/plymouth/themes/closure-boot"
mkdir -p "${PLY_DEST}" "${AIROOTFS}/etc/plymouth" "${AIROOTFS}/etc/mkinitcpio.conf.d" "${AIROOTFS}/etc/mkinitcpio.d"
cp "${REPO_ROOT}/plymouth/closure-boot/closure-boot.plymouth" "${PLY_DEST}/"
cp "${REPO_ROOT}/plymouth/closure-boot/closure-boot.script" "${PLY_DEST}/"
cp -a "${REPO_ROOT}/build/generated_assets/plymouth/"*.png "${PLY_DEST}/"
cp "${REPO_ROOT}/build/generated_assets/icons/closure-logo-64.png" "${PLY_DEST}/closure-logo-64.png"

cat > "${AIROOTFS}/etc/plymouth/plymouthd.conf" <<'EOF'
[Daemon]
Theme=closure-boot
ShowDelay=0
DeviceTimeout=8
EOF

# Live ArchISO mkinitcpio hook override & linux-zen preset
cat > "${AIROOTFS}/etc/mkinitcpio.conf.d/archiso.conf" <<'EOF'
HOOKS=(base udev plymouth microcode modconf kms memdisk archiso archiso_loop_mnt block filesystems keyboard)
COMPRESSION="zstd"
COMPRESSION_OPTIONS=(-c -T0 --auto-threads=logical --long -19)
EOF

cat > "${AIROOTFS}/etc/mkinitcpio.d/linux-zen.preset" <<'EOF'
PRESETS=('archiso')
ALL_kver='/boot/vmlinuz-linux-zen'
archiso_config='/etc/mkinitcpio.conf.d/archiso.conf'
archiso_image="/boot/initramfs-linux-zen.img"
EOF

# Installed SSD persistent mkinitcpio.conf & linux-zen preset templates (used by install-closure-os)
mkdir -p "${AIROOTFS}/etc/closure-os"
cat > "${AIROOTFS}/etc/closure-os/mkinitcpio-installed.conf" <<'EOF'
MODULES=()
BINARIES=()
FILES=()
HOOKS=(base udev plymouth autodetect microcode modconf kms keyboard keymap consolefont block filesystems fsck)
COMPRESSION="zstd"
EOF

cat > "${AIROOTFS}/etc/closure-os/linux-zen-installed.preset" <<'EOF'
ALL_kver="/boot/vmlinuz-linux-zen"
PRESETS=('default' 'fallback')
default_image="/boot/initramfs-linux-zen.img"
fallback_image="/boot/initramfs-linux-zen-fallback.img"
fallback_options="-S autodetect"
EOF

# 4. Python Modules (Cardinal SAO, MCP Automation, Server Mode, Auth, UI, Integrated Proton Subsystem)
mkdir -p "${AIROOTFS}/usr/lib/closure-os"/{cardinal,automation,server,auth,ui,compat}
cp -a "${REPO_ROOT}/src/cardinal/"*.py "${AIROOTFS}/usr/lib/closure-os/cardinal/"
cp -a "${REPO_ROOT}/src/automation/"*.py "${AIROOTFS}/usr/lib/closure-os/automation/"
cp -a "${REPO_ROOT}/src/server/"*.py "${AIROOTFS}/usr/lib/closure-os/server/"
cp -a "${REPO_ROOT}/src/auth/"*.py "${AIROOTFS}/usr/lib/closure-os/auth/"
cp -a "${REPO_ROOT}/src/ui/"*.py "${AIROOTFS}/usr/lib/closure-os/ui/"
cp -a "${REPO_ROOT}/src/compat/"*.py "${AIROOTFS}/usr/lib/closure-os/compat/"
chmod +x "${AIROOTFS}/usr/lib/closure-os/"*/*.py

# 5. Libexec Helpers, Polkit Policies, Desktop Entries, & Integrated OS-Level Proton Subsystem
mkdir -p "${AIROOTFS}/usr/libexec/closure-os" \
         "${AIROOTFS}/usr/lib/closure-os/proton/builtin" \
         "${AIROOTFS}/var/lib/closure-os/proton/runtimes" \
         "${AIROOTFS}/etc/binfmt.d" \
         "${AIROOTFS}/usr/share/polkit-1/actions" \
         "${AIROOTFS}/etc/polkit-1/rules.d" \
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

# Ensure Arch wheel group is recognized as Polkit admin
cat > "${AIROOTFS}/etc/polkit-1/rules.d/49-closure-wheel-admin.rules" <<'EOF'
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
cp "${REPO_ROOT}/build/install-closure-os.sh" "${AIROOTFS}/usr/local/bin/install-closure-os"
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

# Enable core system services & default graphical target via ArchISO systemd symlinks
ln -sfn /usr/lib/systemd/system/graphical.target "${AIROOTFS}/etc/systemd/system/default.target"
ln -sfn /usr/lib/systemd/system/lightdm.service "${AIROOTFS}/etc/systemd/system/display-manager.service"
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
mkdir -p "${AIROOTFS}/etc/closure-os"/{i3,picom,rofi,dunst,alacritty,profiles,server}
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

# 8. Desktop UI Configs
cp "${REPO_ROOT}/config/i3/config" "${AIROOTFS}/etc/closure-os/i3/config"
cp "${REPO_ROOT}/config/picom/picom.conf" "${AIROOTFS}/etc/closure-os/picom/picom.conf"
cp "${REPO_ROOT}/config/rofi/closure.rasi" "${AIROOTFS}/etc/closure-os/rofi/closure.rasi"
cp "${REPO_ROOT}/config/dunst/dunstrc" "${AIROOTFS}/etc/closure-os/dunst/dunstrc"
cp "${REPO_ROOT}/config/alacritty/alacritty.toml" "${AIROOTFS}/etc/closure-os/alacritty/alacritty.toml"
mkdir -p "${AIROOTFS}/etc/lightdm"
cp "${REPO_ROOT}/config/lightdm/lightdm.conf" "${AIROOTFS}/etc/lightdm/lightdm.conf"
cp "${REPO_ROOT}/config/lightdm/lightdm-gtk-greeter.conf" "${AIROOTFS}/etc/lightdm/lightdm-gtk-greeter.conf"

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

# 10. Configure GRUB (UEFI + Loopback) & Syslinux (BIOS) Boot Entries for linux-zen
# cow_spacesize=50% expands Live overlayfs beyond ArchISO's 256M default (supports Proton prefixes, stress tests & live updates)
mkdir -p "${PROFILE_DIR}/grub" "${PROFILE_DIR}/syslinux"

cat > "${PROFILE_DIR}/grub/grub.cfg" <<'EOF'
set default=0
set timeout=3
set color_normal=white/black
set color_highlight=white/red

menuentry "Closure OS 1.0 (PRTS-Crimson) — Arch Minimal Workstation Live / Install" {
    set gfxpayload=keep
    linux /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% quiet splash systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
}

menuentry "Closure OS 1.0 — Headless Server Mode (multi-user.target)" {
    linux /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% systemd.unit=multi-user.target systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
}

menuentry "Closure OS 1.0 — Safe Graphics & Verbose Diagnostics" {
    linux /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% nomodeset systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
}
EOF

cat > "${PROFILE_DIR}/grub/loopback.cfg" <<'EOF'
set default=0
set timeout=3

menuentry "Closure OS 1.0 (PRTS-Crimson) — Loopback Live" {
    linux /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen img_dev=UUID=${archiso_img_dev_uuid} img_loop="${iso_path}" archisobasedir=%INSTALL_DIR% cow_spacesize=50% quiet splash systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
}
EOF

cat > "${PROFILE_DIR}/syslinux/archiso_sys.cfg" <<'EOF'
INCLUDE archiso_head.cfg
DEFAULT closure_workstation
TIMEOUT 30
PROMPT 0
INCLUDE archiso_sys-linux.cfg
INCLUDE archiso_tail.cfg
EOF

cat > "${PROFILE_DIR}/syslinux/archiso_sys-linux.cfg" <<'EOF'
LABEL closure_workstation
MENU LABEL Closure OS 1.0 (PRTS-Crimson) — Arch Minimal Workstation Live / Install
LINUX /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen
INITRD /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
APPEND archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% quiet splash systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8

LABEL closure_server
MENU LABEL Closure OS 1.0 — Headless Server Mode (multi-user.target)
LINUX /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen
INITRD /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
APPEND archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% systemd.unit=multi-user.target systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8

LABEL closure_safe
MENU LABEL Closure OS 1.0 — Safe Graphics & Verbose Diagnostics
LINUX /%INSTALL_DIR%/boot/x86_64/vmlinuz-linux-zen
INITRD /%INSTALL_DIR%/boot/x86_64/initramfs-linux-zen.img
APPEND archisobasedir=%INSTALL_DIR% archisosearchuuid=%ARCHISO_UUID% cow_spacesize=50% nomodeset systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
EOF

# 11. Write Closure OS ArchISO profiledef.sh (modern archiso bootmodes)
# Default SquashFS uses xz + x86 BCJ filter (official Arch releng standard) to keep ISO well below 2 GiB GitHub Release cap.
if [[ "${CLOSURE_SQUASHFS_COMP}" == "zstd" ]]; then
    SQUASHFS_OPTS="('-comp' 'zstd' '-Xcompression-level' '19' '-b' '1M')"
else
    SQUASHFS_OPTS="('-comp' 'xz' '-Xbcj' 'x86' '-b' '1M' '-Xdict-size' '1M')"
fi

cat > "${PROFILE_DIR}/profiledef.sh" <<EOF
#!/usr/bin/env bash
iso_name="closure-os"
iso_label="CLOSURE_OS_1_0"
iso_publisher="Closure OS <https://github.com/ArcVielLouvent/closureOS>"
iso_application="Closure OS ${CLOSURE_VERSION} (PRTS-Crimson) — Arch Linux Minimal"
iso_version="${CLOSURE_VERSION}"
install_dir="arch"
buildmodes=('iso')
bootmodes=('bios.syslinux' 'uefi.grub')
arch="x86_64"
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
airootfs_image_tool_options=${SQUASHFS_OPTS}
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--auto-threads=logical' '--long' '-19')
file_permissions=(
  ["/etc/sudoers.d/closure"]="0:0:440"
  ["/usr/libexec/closure-os/firstboot-init.sh"]="0:0:755"
  ["/usr/libexec/closure-os/heal_core.sh"]="0:0:755"
  ["/usr/libexec/closure-os/proton-binfmt-exec"]="0:0:755"
  ["/usr/libexec/closure-os/closure-firewall-helper"]="0:0:755"
  ["/usr/lib/closure-os/ui/closure_launcher.py"]="0:0:755"
  ["/usr/local/bin/install-closure-os"]="0:0:755"
  ["/usr/local/bin/closure-installer-gui"]="0:0:755"
  ["/usr/local/bin/closure-proton"]="0:0:755"
  ["/usr/local/bin/closure-proton-update"]="0:0:755"
  ["/usr/local/bin/closure-install-proton"]="0:0:755"
  ["/usr/local/bin/closure-mode"]="0:0:755"
  ["/usr/local/bin/closure-mcp"]="0:0:755"
  ["/opt/closure-os/tests/guest_e2e_suite.py"]="0:0:755"
)
EOF

log "Building hybrid BIOS + UEFI ArchISO via mkarchiso (squashfs=${CLOSURE_SQUASHFS_COMP}) -> ${OUT_DIR}/${ISO_NAME}..."
mkarchiso -v -w "${MKARCHISO_WORK}" -o "${OUT_DIR}" "${PROFILE_DIR}"

BUILT_ISO="$(ls -1t "${OUT_DIR}"/closure-os-*.iso | head -n1)"
if [[ "${BUILT_ISO}" != "${OUT_DIR}/${ISO_NAME}" ]]; then
    mv -f "${BUILT_ISO}" "${OUT_DIR}/${ISO_NAME}"
fi

(
    cd "${OUT_DIR}"
    sha256sum "${ISO_NAME}" > "${ISO_NAME}.sha256"
    ls -lh "${ISO_NAME}" "${ISO_NAME}.sha256"
)

log "Build complete! Arch Linux Minimal hybrid bootable ISO ready at ${OUT_DIR}/${ISO_NAME}"
