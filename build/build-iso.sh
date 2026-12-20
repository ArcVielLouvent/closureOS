#!/usr/bin/env bash
# Closure OS — Deterministic Hybrid BIOS + UEFI Bootable ISO Builder
# Integrates:
#   - Built-in OS-Level Proton Subsystem (binfmt_misc + MIME + Decoupled Atomic Updater)
#   - Full-Spectrum Cardinal SAO Self-Healing (OS, dpkg, Server, UI, Apps, Proton, cgroup.freeze)
#   - Pitch Black & Crimson UI + Zero-Terminal 7-Tab Control Hub + GTK3 SSD Installer + Polkit
#   - 9-Profile Browser Memory Saver Policy + Focus Prioritizer + systemd-zram-generator
#   - Global PipeWire + BlueZ + TLP + Dual-Profile Server OS Mode + MCP Tool-Calling Daemon
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

CLOSURE_SUITE="${CLOSURE_SUITE:-trixie}"
CLOSURE_MIRROR="${CLOSURE_MIRROR:-http://deb.debian.org/debian}"
CLOSURE_VERSION="${CLOSURE_VERSION:-1.0.0}"
CLOSURE_BUNDLE_GE_PROTON="${CLOSURE_BUNDLE_GE_PROTON:-0}"
WORK_DIR="${WORK_DIR:-/tmp/closure-iso-work}"
OUT_DIR="${OUT_DIR:-${REPO_ROOT}/dist}"
ISO_NAME="${ISO_NAME:-closure-os-${CLOSURE_VERSION}-amd64.iso}"

CHROOT_DIR="${WORK_DIR}/chroot"
IMAGE_DIR="${WORK_DIR}/image"

log() { echo "[Closure-ISO $(date -u +%H:%M:%S)] $*"; }

cleanup_mounts() {
    set +e
    for mnt in dev/pts dev proc sys run; do
        if mountpoint -q "${CHROOT_DIR}/${mnt}" 2>/dev/null; then
            umount -lf "${CHROOT_DIR}/${mnt}" 2>/dev/null || true
        fi
    done
}
trap cleanup_mounts EXIT

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: build-iso.sh must run as root (use sudo)." >&2
    exit 1
fi

log "Generating deterministic Closure OS 4-group assets & official logo icons..."
python3 "${REPO_ROOT}/scripts/generate_assets.py"

rm -rf "${WORK_DIR}"
mkdir -p "${CHROOT_DIR}" "${IMAGE_DIR}/live" "${IMAGE_DIR}/boot/grub" "${OUT_DIR}"

log "Bootstrapping Debian Minimal (${CLOSURE_SUITE}) into ${CHROOT_DIR}..."
debootstrap --arch=amd64 --variant=minbase "${CLOSURE_SUITE}" "${CHROOT_DIR}" "${CLOSURE_MIRROR}"

cat > "${CHROOT_DIR}/etc/apt/sources.list" <<EOF
deb ${CLOSURE_MIRROR} ${CLOSURE_SUITE} main contrib non-free non-free-firmware
EOF

mount --bind /dev "${CHROOT_DIR}/dev"
mount --bind /dev/pts "${CHROOT_DIR}/dev/pts"
mount -t proc proc "${CHROOT_DIR}/proc"
mount -t sysfs sysfs "${CHROOT_DIR}/sys"
mount -t tmpfs tmpfs "${CHROOT_DIR}/run"

mapfile -t PKGS < <(grep -vE '^\s*(#|$)' "${REPO_ROOT}/build/packages.list")

log "Installing curated Closure OS packages inside chroot (${#PKGS[@]} entries)..."
chroot "${CHROOT_DIR}" /bin/bash -e <<CHROOT_APT
export DEBIAN_FRONTEND=noninteractive
apt-get update
dpkg --add-architecture i386 || true
apt-get update
apt-get install -y --no-install-recommends ${PKGS[*]} || {
    echo "[Closure-ISO] Retrying package install individually for resilience..."
    for p in ${PKGS[*]}; do
        apt-get install -y --no-install-recommends "\$p" || echo "WARN: optional package skipped: \$p"
    done
}
apt-get install -y --no-install-recommends dxvk umu-launcher 2>/dev/null || true
CHROOT_APT

log "Installing Closure OS branding, 4-group assets, Plymouth, Cardinal SAO, Integrated Proton, Zero-Terminal GUIs, Polkit, MCP Agent & Server OS mode..."

# 1. OS Release & Hostname
cp "${REPO_ROOT}/os-release/closure-os.conf" "${CHROOT_DIR}/etc/os-release"
echo "closure-os" > "${CHROOT_DIR}/etc/hostname"
cat > "${CHROOT_DIR}/etc/hosts" <<EOF
127.0.0.1   localhost
127.0.1.1   closure-os
EOF

# 2. Assets & Official Logo (Taskbar + System-wide hicolor icons)
mkdir -p "${CHROOT_DIR}/usr/share/closure-os"/{icons,bg,characters,plymouth}
cp -a "${REPO_ROOT}/build/generated_assets/icons/"* "${CHROOT_DIR}/usr/share/closure-os/icons/"
cp -a "${REPO_ROOT}/assets/logo/"*.svg "${CHROOT_DIR}/usr/share/closure-os/icons/"
cp -a "${REPO_ROOT}/build/generated_assets/bg/"* "${CHROOT_DIR}/usr/share/closure-os/bg/"
cp -a "${REPO_ROOT}/build/generated_assets/characters/"* "${CHROOT_DIR}/usr/share/closure-os/characters/"
cp -a "${REPO_ROOT}/build/generated_assets/plymouth/"* "${CHROOT_DIR}/usr/share/closure-os/plymouth/"

for sz in 16 24 32 48 64 128 256 512; do
    mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/${sz}x${sz}/apps"
    cp "${REPO_ROOT}/build/generated_assets/icons/closure-logo-${sz}.png" \
       "${CHROOT_DIR}/usr/share/icons/hicolor/${sz}x${sz}/apps/closure-os.png"
done
mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/scalable/apps"
cp "${REPO_ROOT}/assets/logo/closure-logo.svg" "${CHROOT_DIR}/usr/share/icons/hicolor/scalable/apps/closure-os.svg"

# 3. Plymouth 6-Stage Boot Theme
PLY_DEST="${CHROOT_DIR}/usr/share/plymouth/themes/closure-boot"
mkdir -p "${PLY_DEST}"
cp "${REPO_ROOT}/plymouth/closure-boot/closure-boot.plymouth" "${PLY_DEST}/"
cp "${REPO_ROOT}/plymouth/closure-boot/closure-boot.script" "${PLY_DEST}/"
cp -a "${REPO_ROOT}/build/generated_assets/plymouth/"*.png "${PLY_DEST}/"
cp "${REPO_ROOT}/build/generated_assets/icons/closure-logo-64.png" "${PLY_DEST}/closure-logo-64.png"

# 4. Python Modules (Cardinal SAO, MCP Automation, Server Mode, Auth, UI, Integrated Proton Subsystem)
mkdir -p "${CHROOT_DIR}/usr/lib/closure-os"/{cardinal,automation,server,auth,ui,compat}
cp -a "${REPO_ROOT}/src/cardinal/"*.py "${CHROOT_DIR}/usr/lib/closure-os/cardinal/"
cp -a "${REPO_ROOT}/src/automation/"*.py "${CHROOT_DIR}/usr/lib/closure-os/automation/"
cp -a "${REPO_ROOT}/src/server/"*.py "${CHROOT_DIR}/usr/lib/closure-os/server/"
cp -a "${REPO_ROOT}/src/auth/"*.py "${CHROOT_DIR}/usr/lib/closure-os/auth/"
cp -a "${REPO_ROOT}/src/ui/"*.py "${CHROOT_DIR}/usr/lib/closure-os/ui/"
cp -a "${REPO_ROOT}/src/compat/"*.py "${CHROOT_DIR}/usr/lib/closure-os/compat/"
chmod +x "${CHROOT_DIR}/usr/lib/closure-os/"*/*.py

# 5. Libexec Helpers, Polkit Policies, Desktop Entries, & Integrated OS-Level Proton Subsystem
mkdir -p "${CHROOT_DIR}/usr/libexec/closure-os" \
         "${CHROOT_DIR}/usr/lib/closure-os/proton/builtin" \
         "${CHROOT_DIR}/var/lib/closure-os/proton/runtimes" \
         "${CHROOT_DIR}/etc/binfmt.d" \
         "${CHROOT_DIR}/usr/share/polkit-1/actions" \
         "${CHROOT_DIR}/usr/share/applications"

cp "${REPO_ROOT}/src/cardinal/recovery/heal_core.sh" "${CHROOT_DIR}/usr/libexec/closure-os/heal_core.sh"
chmod 755 "${CHROOT_DIR}/usr/libexec/closure-os/heal_core.sh"

cp "${REPO_ROOT}/src/compat/proton_binfmt_exec.sh" "${CHROOT_DIR}/usr/libexec/closure-os/proton-binfmt-exec"
chmod 755 "${CHROOT_DIR}/usr/libexec/closure-os/proton-binfmt-exec"

cp "${REPO_ROOT}/src/server/closure_firewall_helper.sh" "${CHROOT_DIR}/usr/libexec/closure-os/closure-firewall-helper"
chmod 755 "${CHROOT_DIR}/usr/libexec/closure-os/closure-firewall-helper"

cp "${REPO_ROOT}/config/polkit/org.closureos.policy" "${CHROOT_DIR}/usr/share/polkit-1/actions/org.closureos.policy"
cp "${REPO_ROOT}/config/system/binfmt-closure-proton.conf" "${CHROOT_DIR}/etc/binfmt.d/closure-proton.conf"
cp "${REPO_ROOT}/config/system/closure-proton-handler.desktop" "${CHROOT_DIR}/usr/share/applications/closure-proton-handler.desktop"
cp "${REPO_ROOT}/config/system/closure-control-hub.desktop" "${CHROOT_DIR}/usr/share/applications/closure-control-hub.desktop"
cp "${REPO_ROOT}/config/system/closure-installer.desktop" "${CHROOT_DIR}/usr/share/applications/closure-installer.desktop"

# Initialize decoupled Proton runtime symlink -> built-in OS Proton slot (updatable independently of OS)
echo "closure-builtin-wow64-1.0" > "${CHROOT_DIR}/usr/lib/closure-os/proton/builtin/version"
ln -sfn /usr/lib/closure-os/proton/builtin "${CHROOT_DIR}/var/lib/closure-os/proton/active"
cat > "${CHROOT_DIR}/var/lib/closure-os/proton/state.json" <<'EOF'
{
  "decoupled_from_os_updates": true,
  "channel": "ge-proton-stable",
  "active_version": "builtin",
  "previous_version": null,
  "last_checked_at": null,
  "last_updated_at": null
}
EOF

# CLI Wrappers
mkdir -p "${CHROOT_DIR}/usr/local/bin" "${CHROOT_DIR}/opt/closure-os/tests"
cp "${REPO_ROOT}/build/install-closure-os.sh" "${CHROOT_DIR}/usr/local/bin/install-closure-os"
chmod 755 "${CHROOT_DIR}/usr/local/bin/install-closure-os"

cp "${REPO_ROOT}/src/compat/install_ge_proton.sh" "${CHROOT_DIR}/usr/local/bin/closure-install-proton"
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-install-proton"

cat > "${CHROOT_DIR}/usr/local/bin/closure-installer-gui" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/ui/closure_installer_gui.py "$@"
EOF
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-installer-gui"

cat > "${CHROOT_DIR}/usr/local/bin/closure-proton" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/closure_proton_runner.py "$@"
EOF
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-proton"

cat > "${CHROOT_DIR}/usr/local/bin/closure-proton-update" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/compat/proton_updater.py "$@"
EOF
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-proton-update"

cat > "${CHROOT_DIR}/usr/local/bin/closure-mode" <<'EOF'
#!/usr/bin/env bash
exec /usr/bin/python3 /usr/lib/closure-os/server/closure_mode.py "$@"
EOF
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-mode"

cat > "${CHROOT_DIR}/usr/local/bin/closure-mcp" <<'EOF'
#!/usr/bin/env bash
export PYTHONPATH=/usr/lib/closure-os
exec /usr/bin/python3 -m automation.mcp_server --transport stdio "$@"
EOF
chmod 755 "${CHROOT_DIR}/usr/local/bin/closure-mcp"

cp "${REPO_ROOT}/tests/e2e/guest_e2e_suite.py" "${CHROOT_DIR}/opt/closure-os/tests/guest_e2e_suite.py"
chmod 755 "${CHROOT_DIR}/opt/closure-os/tests/guest_e2e_suite.py"

# Optional offline bundle of GE-Proton into the decoupled slot when CLOSURE_BUNDLE_GE_PROTON=1
if [[ "${CLOSURE_BUNDLE_GE_PROTON}" == "1" ]]; then
    log "Bundling latest GE-Proton into decoupled slot /var/lib/closure-os/proton/runtimes/..."
    chroot "${CHROOT_DIR}" /usr/local/bin/closure-proton-update update || log "WARN: GE-Proton bundle skipped (builtin active)"
fi

# 6. Systemd Services, Timers & cgroups v2 Slices
cp "${REPO_ROOT}/config/systemd/cardinal-sao.service" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-agentd.service" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton-update.service" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton-update.timer" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-apps.slice" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-background.slice" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-services.slice" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-proton.slice" "${CHROOT_DIR}/etc/systemd/system/"

# 7. Dual-Profile Templates, Automation Policy, Browser Memory Saver, TLP, PipeWire, BlueZ, zram, sysctl
mkdir -p "${CHROOT_DIR}/etc/closure-os"/{i3,picom,rofi,dunst,alacritty,profiles,server}
cp "${REPO_ROOT}/config/automation/policy.json" "${CHROOT_DIR}/etc/closure-os/agent-policy.json"

mkdir -p "${CHROOT_DIR}/etc/chromium/policies/managed" "${CHROOT_DIR}/etc/opt/chrome/policies/managed"
cp "${REPO_ROOT}/config/browser/closure-memory-saver.json" "${CHROOT_DIR}/etc/chromium/policies/managed/closure-memory-saver.json"
cp "${REPO_ROOT}/config/browser/closure-memory-saver.json" "${CHROOT_DIR}/etc/opt/chrome/policies/managed/closure-memory-saver.json"

cp "${REPO_ROOT}/config/system/tlp.conf" "${CHROOT_DIR}/etc/closure-os/profiles/tlp-desktop.conf"
cp "${REPO_ROOT}/config/system/tlp-server.conf" "${CHROOT_DIR}/etc/closure-os/profiles/tlp-server.conf"
cp "${REPO_ROOT}/config/system/99-closure-sysctl.conf" "${CHROOT_DIR}/etc/closure-os/profiles/99-closure-desktop-sysctl.conf"
cp "${REPO_ROOT}/config/system/99-closure-server-sysctl.conf" "${CHROOT_DIR}/etc/closure-os/profiles/99-closure-server-sysctl.conf"

cp "${REPO_ROOT}/config/system/tlp.conf" "${CHROOT_DIR}/etc/tlp.conf"
cp "${REPO_ROOT}/config/system/99-closure-sysctl.conf" "${CHROOT_DIR}/etc/sysctl.d/99-closure-sysctl.conf"
echo '{"mode": "desktop", "target": "graphical.target"}' > "${CHROOT_DIR}/etc/closure-os/active-mode.json"

mkdir -p "${CHROOT_DIR}/etc/modules-load.d"
echo "tcp_bbr" > "${CHROOT_DIR}/etc/modules-load.d/closure-bbr.conf"

mkdir -p "${CHROOT_DIR}/etc/ssh/sshd_config.d"
cp "${REPO_ROOT}/config/server/sshd_config.d/99-closure-hardening.conf" \
   "${CHROOT_DIR}/etc/ssh/sshd_config.d/99-closure-hardening.conf"
cp "${REPO_ROOT}/config/server/nftables-closure.conf" \
   "${CHROOT_DIR}/etc/closure-os/server/nftables-closure.conf"
cp "${REPO_ROOT}/config/server/nftables-closure.conf" "${CHROOT_DIR}/etc/nftables.conf"

mkdir -p "${CHROOT_DIR}/etc/pipewire/pipewire.conf.d"
cp "${REPO_ROOT}/config/system/pipewire-closure.conf" "${CHROOT_DIR}/etc/pipewire/pipewire.conf.d/10-closure-audio.conf"
mkdir -p "${CHROOT_DIR}/etc/wireplumber/wireplumber.conf.d"
cp "${REPO_ROOT}/config/system/wireplumber-bluetooth.conf" "${CHROOT_DIR}/etc/wireplumber/wireplumber.conf.d/51-closure-bluez.conf"
mkdir -p "${CHROOT_DIR}/etc/systemd"
cp "${REPO_ROOT}/config/system/zram-generator.conf" "${CHROOT_DIR}/etc/systemd/zram-generator.conf"

# 8. Desktop UI Configs
cp "${REPO_ROOT}/config/i3/config" "${CHROOT_DIR}/etc/closure-os/i3/config"
cp "${REPO_ROOT}/config/picom/picom.conf" "${CHROOT_DIR}/etc/closure-os/picom/picom.conf"
cp "${REPO_ROOT}/config/rofi/closure.rasi" "${CHROOT_DIR}/etc/closure-os/rofi/closure.rasi"
cp "${REPO_ROOT}/config/dunst/dunstrc" "${CHROOT_DIR}/etc/closure-os/dunst/dunstrc"
cp "${REPO_ROOT}/config/alacritty/alacritty.toml" "${CHROOT_DIR}/etc/closure-os/alacritty/alacritty.toml"
mkdir -p "${CHROOT_DIR}/etc/lightdm"
cp "${REPO_ROOT}/config/lightdm/lightdm.conf" "${CHROOT_DIR}/etc/lightdm/lightdm.conf"
cp "${REPO_ROOT}/config/lightdm/lightdm-gtk-greeter.conf" "${CHROOT_DIR}/etc/lightdm/lightdm-gtk-greeter.conf"

# 9. Core Integrity Canary & Immutable Golden Backups
echo "CLOSURE_CARDINAL_CANARY=INTACT_V1" > "${CHROOT_DIR}/etc/closure-os/cardinal-canary.conf"
mkdir -p "${CHROOT_DIR}/var/backups/closure-os-core/etc/closure-os" \
         "${CHROOT_DIR}/var/backups/closure-os-core/etc/ssh/sshd_config.d" \
         "${CHROOT_DIR}/var/backups/closure-os-core/etc/binfmt.d" \
         "${CHROOT_DIR}/var/backups/closure-os-core/usr/share/polkit-1/actions"
cp -a "${CHROOT_DIR}/etc/closure-os/cardinal-canary.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/closure-os/"
cp -a "${CHROOT_DIR}/etc/closure-os/agent-policy.json" "${CHROOT_DIR}/var/backups/closure-os-core/etc/closure-os/"
cp -a "${CHROOT_DIR}/etc/ssh/sshd_config.d/99-closure-hardening.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/ssh/sshd_config.d/"
cp -a "${CHROOT_DIR}/etc/binfmt.d/closure-proton.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/binfmt.d/"
cp -a "${CHROOT_DIR}/usr/share/polkit-1/actions/org.closureos.policy" "${CHROOT_DIR}/var/backups/closure-os-core/usr/share/polkit-1/actions/"

# 10. Configure Users, Build-Time Syntax Validation, Services, Global PipeWire, Desktop MIME, Plymouth, & Integrity Manifest
chroot "${CHROOT_DIR}" /bin/bash -e <<'CHROOT_CFG'
# Build-time zero-syntax-bug gate for all Closure OS Python modules & shell helpers
python3 -m compileall -q /usr/lib/closure-os
bash -n /usr/libexec/closure-os/heal_core.sh \
        /usr/libexec/closure-os/proton-binfmt-exec \
        /usr/libexec/closure-os/closure-firewall-helper \
        /usr/local/bin/install-closure-os

groupadd -f sshusers
if ! id -u closure >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G sudo,audio,video,netdev,bluetooth,plugdev,sshusers closure
else
    usermod -aG sshusers closure
fi
echo "closure:closure" | chpasswd
echo "root:closure" | chpasswd
echo "closure ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/closure
chmod 440 /etc/sudoers.d/closure

mkdir -p /run/sshd
ssh-keygen -A >/dev/null 2>&1 || true
sshd -t

mkdir -p /home/closure/.config/i3 /home/closure/.config/alacritty /home/closure/.local/share/closure/proton-prefixes/default/pfx
cp /etc/closure-os/i3/config /home/closure/.config/i3/config
cp /etc/closure-os/alacritty/alacritty.toml /home/closure/.config/alacritty/alacritty.toml
chown -R closure:closure /home/closure

systemctl enable cardinal-sao.service || true
systemctl enable closure-agentd.service || true
systemctl enable closure-proton-update.timer || true
systemctl enable systemd-binfmt.service || true
systemctl enable NetworkManager.service || true
systemctl enable tlp.service || true
systemctl enable bluetooth.service || true
systemctl enable lightdm.service || true
systemctl enable serial-getty@ttyS0.service || true
systemctl disable ssh.service || true
systemctl disable nftables.service || true

# Explicitly enable PipeWire + WirePlumber user services globally for all accounts
systemctl --global enable pipewire.service pipewire-pulse.service wireplumber.service || true

# Update MIME desktop database so .exe files default to integrated Proton handler
update-desktop-database /usr/share/applications 2>/dev/null || true

mkdir -p /etc/systemd/system/serial-getty@ttyS0.service.d
cat > /etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty -o '-p -f -- \\u' --noclear --keep-baud 115200,57600,38400,9600 --autologin root %I $TERM
EOF

if command -v plymouth-set-default-theme >/dev/null 2>&1; then
    plymouth-set-default-theme closure-boot || true
fi
update-initramfs -u -k all || true

sha256sum \
    /etc/closure-os/cardinal-canary.conf \
    /etc/closure-os/agent-policy.json \
    /etc/closure-os/profiles/99-closure-desktop-sysctl.conf \
    /etc/closure-os/profiles/99-closure-server-sysctl.conf \
    /etc/ssh/sshd_config.d/99-closure-hardening.conf \
    /etc/binfmt.d/closure-proton.conf \
    /usr/share/polkit-1/actions/org.closureos.policy \
    /etc/os-release \
    > /etc/closure-os/core-integrity.sha256

apt-get clean
rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*
CHROOT_CFG

cleanup_mounts

log "Copying Linux kernel & initramfs to ISO live directory..."
KERNEL_IMG="$(ls -1 "${CHROOT_DIR}"/boot/vmlinuz-* | sort -V | tail -n1)"
INITRD_IMG="$(ls -1 "${CHROOT_DIR}"/boot/initrd.img-* | sort -V | tail -n1)"
cp "${KERNEL_IMG}" "${IMAGE_DIR}/live/vmlinuz"
cp "${INITRD_IMG}" "${IMAGE_DIR}/live/initrd.img"

log "Compressing root filesystem into SquashFS (zstd)..."
mksquashfs "${CHROOT_DIR}" "${IMAGE_DIR}/live/filesystem.squashfs" \
    -comp zstd -Xcompression-level 6 -noappend -e boot

cat > "${IMAGE_DIR}/boot/grub/grub.cfg" <<'EOF'
set default=0
set timeout=3
set color_normal=white/black
set color_highlight=white/red

menuentry "Closure OS 1.0 (PRTS-Crimson) — Workstation Live / Install" {
    linux /live/vmlinuz boot=live components quiet splash systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /live/initrd.img
}

menuentry "Closure OS 1.0 — Headless Server Mode (multi-user.target)" {
    linux /live/vmlinuz boot=live components systemd.unit=multi-user.target systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /live/initrd.img
}

menuentry "Closure OS 1.0 — Safe Graphics & Verbose Diagnostics" {
    linux /live/vmlinuz boot=live components nomodeset systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
    initrd /live/initrd.img
}
EOF

log "Building hybrid BIOS + UEFI bootable ISO -> ${OUT_DIR}/${ISO_NAME}..."
grub-mkrescue -o "${OUT_DIR}/${ISO_NAME}" "${IMAGE_DIR}" \
    -- -volid "CLOSURE_OS_1_0"

(
    cd "${OUT_DIR}"
    sha256sum "${ISO_NAME}" > "${ISO_NAME}.sha256"
    ls -lh "${ISO_NAME}" "${ISO_NAME}.sha256"
)

log "Build complete! Hybrid bootable ISO ready at ${OUT_DIR}/${ISO_NAME}"
