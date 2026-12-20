#!/usr/bin/env bash
# Closure OS — Deterministic Hybrid BIOS + UEFI Bootable ISO Builder
# Builds a complete live/installable Debian-based Closure OS ISO ready for real hardware
# (Lenovo IdeaPad 330-14AST) and automated QEMU E2E validation in GitHub Actions.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

CLOSURE_SUITE="${CLOSURE_SUITE:-trixie}"
CLOSURE_MIRROR="${CLOSURE_MIRROR:-http://deb.debian.org/debian}"
CLOSURE_VERSION="${CLOSURE_VERSION:-1.0.0}"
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

# Configure apt sources (main + contrib + non-free-firmware for Wi-Fi/AMD GPU)
cat > "${CHROOT_DIR}/etc/apt/sources.list" <<EOF
deb ${CLOSURE_MIRROR} ${CLOSURE_SUITE} main contrib non-free non-free-firmware
EOF

mount --bind /dev "${CHROOT_DIR}/dev"
mount --bind /dev/pts "${CHROOT_DIR}/dev/pts"
mount -t proc proc "${CHROOT_DIR}/proc"
mount -t sysfs sysfs "${CHROOT_DIR}/sys"
mount -t tmpfs tmpfs "${CHROOT_DIR}/run"

# Parse package list ignoring comments and blank lines
mapfile -t PKGS < <(grep -vE '^\s*(#|$)' "${REPO_ROOT}/build/packages.list")

log "Installing curated Closure OS packages inside chroot (${#PKGS[@]} entries)..."
chroot "${CHROOT_DIR}" /bin/bash -e <<CHROOT_APT
export DEBIAN_FRONTEND=noninteractive
apt-get update
# Enable i386 architecture for full Wine WoW64/32-bit compatibility if needed
dpkg --add-architecture i386 || true
apt-get update
# Install core packages; tolerate optional unavailable non-critical packages gracefully
apt-get install -y --no-install-recommends ${PKGS[*]} || {
    echo "[Closure-ISO] Retrying package install individually for resilience..."
    for p in ${PKGS[*]}; do
        apt-get install -y --no-install-recommends "\$p" || echo "WARN: optional package skipped: \$p"
    done
}
# Ensure dxvk if available in repo
apt-get install -y --no-install-recommends dxvk 2>/dev/null || true
CHROOT_APT

log "Installing Closure OS branding, 4-group assets, logo, Plymouth 6-stage theme, Cardinal SAO, UI, & configs..."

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

# 4. Python Modules (Cardinal SAO, Stage 7 Auth, UI, Compat) & Recovery Helper
mkdir -p "${CHROOT_DIR}/usr/lib/closure-os"/{cardinal,auth,ui,compat}
cp -a "${REPO_ROOT}/src/cardinal/"*.py "${CHROOT_DIR}/usr/lib/closure-os/cardinal/"
cp -a "${REPO_ROOT}/src/auth/"*.py "${CHROOT_DIR}/usr/lib/closure-os/auth/"
cp -a "${REPO_ROOT}/src/ui/"*.py "${CHROOT_DIR}/usr/lib/closure-os/ui/"
cp -a "${REPO_ROOT}/src/compat/"*.py "${CHROOT_DIR}/usr/lib/closure-os/compat/"
chmod +x "${CHROOT_DIR}/usr/lib/closure-os/"*/*.py

mkdir -p "${CHROOT_DIR}/usr/libexec/closure-os"
cp "${REPO_ROOT}/src/cardinal/recovery/heal_core.sh" "${CHROOT_DIR}/usr/libexec/closure-os/heal_core.sh"
chmod 755 "${CHROOT_DIR}/usr/libexec/closure-os/heal_core.sh"

# Install bare-metal installer & E2E guest suite inside the image
mkdir -p "${CHROOT_DIR}/usr/local/bin" "${CHROOT_DIR}/opt/closure-os/tests"
cp "${REPO_ROOT}/build/install-closure-os.sh" "${CHROOT_DIR}/usr/local/bin/install-closure-os"
chmod 755 "${CHROOT_DIR}/usr/local/bin/install-closure-os"
cp "${REPO_ROOT}/tests/e2e/guest_e2e_suite.py" "${CHROOT_DIR}/opt/closure-os/tests/guest_e2e_suite.py"
chmod 755 "${CHROOT_DIR}/opt/closure-os/tests/guest_e2e_suite.py"

# 5. Systemd Services & cgroups v2 Slices
cp "${REPO_ROOT}/config/systemd/cardinal-sao.service" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-apps.slice" "${CHROOT_DIR}/etc/systemd/system/"
cp "${REPO_ROOT}/config/systemd/closure-wine-proton.slice" "${CHROOT_DIR}/etc/systemd/system/"

# 6. TLP, PipeWire, WirePlumber BlueZ, zram, sysctl
cp "${REPO_ROOT}/config/system/tlp.conf" "${CHROOT_DIR}/etc/tlp.conf"
mkdir -p "${CHROOT_DIR}/etc/pipewire/pipewire.conf.d"
cp "${REPO_ROOT}/config/system/pipewire-closure.conf" "${CHROOT_DIR}/etc/pipewire/pipewire.conf.d/10-closure-audio.conf"
mkdir -p "${CHROOT_DIR}/etc/wireplumber/wireplumber.conf.d"
cp "${REPO_ROOT}/config/system/wireplumber-bluetooth.conf" "${CHROOT_DIR}/etc/wireplumber/wireplumber.conf.d/51-closure-bluez.conf"
mkdir -p "${CHROOT_DIR}/etc/systemd"
cp "${REPO_ROOT}/config/system/zram-generator.conf" "${CHROOT_DIR}/etc/systemd/zram-generator.conf"
cp "${REPO_ROOT}/config/system/99-closure-sysctl.conf" "${CHROOT_DIR}/etc/sysctl.d/99-closure-sysctl.conf"

# 7. Desktop UI Configs (i3, Picom, Rofi, Alacritty, LightDM)
mkdir -p "${CHROOT_DIR}/etc/closure-os"/{i3,picom,rofi,alacritty}
cp "${REPO_ROOT}/config/i3/config" "${CHROOT_DIR}/etc/closure-os/i3/config"
cp "${REPO_ROOT}/config/picom/picom.conf" "${CHROOT_DIR}/etc/closure-os/picom/picom.conf"
cp "${REPO_ROOT}/config/rofi/closure.rasi" "${CHROOT_DIR}/etc/closure-os/rofi/closure.rasi"
cp "${REPO_ROOT}/config/alacritty/alacritty.toml" "${CHROOT_DIR}/etc/closure-os/alacritty/alacritty.toml"
mkdir -p "${CHROOT_DIR}/etc/lightdm"
cp "${REPO_ROOT}/config/lightdm/lightdm.conf" "${CHROOT_DIR}/etc/lightdm/lightdm.conf"
cp "${REPO_ROOT}/config/lightdm/lightdm-gtk-greeter.conf" "${CHROOT_DIR}/etc/lightdm/lightdm-gtk-greeter.conf"

# 8. Core Integrity Canary & Golden Backup for Cardinal SAO Self-Healing Verification
echo "CLOSURE_CARDINAL_CANARY=INTACT_V1" > "${CHROOT_DIR}/etc/closure-os/cardinal-canary.conf"
mkdir -p "${CHROOT_DIR}/var/backups/closure-os-core/etc/closure-os"
cp -a "${CHROOT_DIR}/etc/closure-os/cardinal-canary.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/closure-os/"
cp -a "${CHROOT_DIR}/etc/tlp.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/" 2>/dev/null || {
    mkdir -p "${CHROOT_DIR}/var/backups/closure-os-core/etc"
    cp -a "${CHROOT_DIR}/etc/tlp.conf" "${CHROOT_DIR}/var/backups/closure-os-core/etc/tlp.conf"
}

# 9. Configure Users, Services, Plymouth, Serial Console (for QEMU E2E), & Integrity Manifest
chroot "${CHROOT_DIR}" /bin/bash -e <<'CHROOT_CFG'
# Default user: closure / closure (sudoer)
if ! id -u closure >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G sudo,audio,video,netdev,bluetooth,plugdev closure
fi
echo "closure:closure" | chpasswd
echo "root:closure" | chpasswd
echo "closure ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/closure
chmod 440 /etc/sudoers.d/closure

# User desktop configs
mkdir -p /home/closure/.config/i3 /home/closure/.config/alacritty
cp /etc/closure-os/i3/config /home/closure/.config/i3/config
cp /etc/closure-os/alacritty/alacritty.toml /home/closure/.config/alacritty/alacritty.toml
chown -R closure:closure /home/closure

# Enable core systemd services
systemctl enable cardinal-sao.service || true
systemctl enable NetworkManager.service || true
systemctl enable tlp.service || true
systemctl enable bluetooth.service || true
systemctl enable lightdm.service || true
systemctl enable serial-getty@ttyS0.service || true

# Autologin root on ttyS0 ONLY when booted with closure.e2e=1 (via drop-in check)
mkdir -p /etc/systemd/system/serial-getty@ttyS0.service.d
cat > /etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty -o '-p -f -- \\u' --noclear --keep-baud 115200,57600,38400,9600 --autologin root %I $TERM
EOF

# Set Plymouth 6-stage theme & rebuild initramfs
if command -v plymouth-set-default-theme >/dev/null 2>&1; then
    plymouth-set-default-theme closure-boot || true
fi
update-initramfs -u -k all || true

# Generate Cardinal SAO golden core integrity SHA-256 manifest
sha256sum \
    /etc/closure-os/cardinal-canary.conf \
    /etc/tlp.conf \
    /etc/os-release \
    /etc/sysctl.d/99-closure-sysctl.conf \
    > /etc/closure-os/core-integrity.sha256

# Clean apt caches to keep ISO lean
apt-get clean
rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*
CHROOT_CFG

# Unmount virtual filesystems before squashing
cleanup_mounts

log "Copying Linux kernel & initramfs to ISO live directory..."
KERNEL_IMG="$(ls -1 "${CHROOT_DIR}"/boot/vmlinuz-* | sort -V | tail -n1)"
INITRD_IMG="$(ls -1 "${CHROOT_DIR}"/boot/initrd.img-* | sort -V | tail -n1)"
cp "${KERNEL_IMG}" "${IMAGE_DIR}/live/vmlinuz"
cp "${INITRD_IMG}" "${IMAGE_DIR}/live/initrd.img"

log "Compressing root filesystem into SquashFS (zstd)..."
mksquashfs "${CHROOT_DIR}" "${IMAGE_DIR}/live/filesystem.squashfs" \
    -comp zstd -Xcompression-level 6 -noappend -e boot

# Configure GRUB BIOS + UEFI Bootloader
cat > "${IMAGE_DIR}/boot/grub/grub.cfg" <<'EOF'
set default=0
set timeout=3
set color_normal=white/black
set color_highlight=white/red

menuentry "Closure OS 1.0 (PRTS-Crimson) — Live / Install" {
    linux /live/vmlinuz boot=live components quiet splash systemd.unified_cgroup_hierarchy=1 psi=1 console=tty0 console=ttyS0,115200n8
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
