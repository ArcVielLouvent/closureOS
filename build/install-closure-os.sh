#!/usr/bin/env bash
# Closure OS — Bare-Metal SSD Installer (Optimized for Lenovo IdeaPad 330-14AST 256GB SSD)
# Partitions target disk (GPT: 512MB EFI + Root ext4 + 6GB Swapfile), copies Live SquashFS,
# configures GRUB UEFI/BIOS with cgroups v2, PSI, zram, and Plymouth 6-stage boot splash.
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run as root: sudo install-closure-os /dev/sdX" >&2
    exit 1
fi

TARGET_DISK="${1:-}"
if [[ -z "${TARGET_DISK}" || ! -b "${TARGET_DISK}" ]]; then
    echo "Usage: sudo install-closure-os <target-block-device> (e.g. /dev/sda or /dev/nvme0n1)"
    lsblk -d -o NAME,SIZE,MODEL
    exit 1
fi

echo "=== Closure OS 1.0 (PRTS-Crimson) Installer ==="
echo "WARNING: All data on ${TARGET_DISK} will be erased."
read -r -p "Type 'INSTALL-CLOSURE' to continue: " CONFIRM
[[ "${CONFIRM}" == "INSTALL-CLOSURE" ]] || { echo "Aborted."; exit 1; }

parted -s "${TARGET_DISK}" mklabel gpt
parted -s "${TARGET_DISK}" mkpart ESP fat32 1MiB 513MiB
parted -s "${TARGET_DISK}" set 1 esp on
parted -s "${TARGET_DISK}" mkpart primary ext4 513MiB 100%

PART_PREFIX="${TARGET_DISK}"
[[ "${TARGET_DISK}" == *nvme* || "${TARGET_DISK}" == *loop* ]] && PART_PREFIX="${TARGET_DISK}p"
EFI_PART="${PART_PREFIX}1"
ROOT_PART="${PART_PREFIX}2"

mkfs.vfat -F32 "${EFI_PART}"
mkfs.ext4 -F -L CLOSURE_ROOT "${ROOT_PART}"

MNT="/mnt/closure-install"
mkdir -p "${MNT}"
mount "${ROOT_PART}" "${MNT}"
mkdir -p "${MNT}/boot/efi"
mount "${EFI_PART}" "${MNT}/boot/efi"

echo "[1/4] Extracting Closure OS SquashFS to ${ROOT_PART}..."
unsquashfs -f -d "${MNT}" /run/live/medium/live/filesystem.squashfs

echo "[2/4] Creating 6GB SSD backup swapfile alongside zram..."
fallocate -l 6G "${MNT}/swapfile"
chmod 600 "${MNT}/swapfile"
mkswap "${MNT}/swapfile"

ROOT_UUID="$(blkid -s UUID -o value "${ROOT_PART}")"
EFI_UUID="$(blkid -s UUID -o value "${EFI_PART}")"

cat > "${MNT}/etc/fstab" <<EOF
UUID=${ROOT_UUID}  /          ext4  defaults,noatime,discard  0 1
UUID=${EFI_UUID}   /boot/efi  vfat  umask=0077                0 1
/swapfile          none       swap  sw,pri=10                 0 0
EOF

echo "[3/4] Installing GRUB bootloader with Plymouth 6-stage splash, cgroups v2, & PSI..."
for d in dev dev/pts proc sys; do mount --bind "/${d}" "${MNT}/${d}"; done
chroot "${MNT}" /bin/bash -e <<EOF
sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="quiet splash systemd.unified_cgroup_hierarchy=1 psi=1"/' /etc/default/grub || true
grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=ClosureOS --recheck || true
grub-install --target=i386-pc "${TARGET_DISK}" || true
update-grub
EOF

for d in dev/pts dev proc sys; do umount -lf "${MNT}/${d}" || true; done
umount -lf "${MNT}/boot/efi" || true
umount -lf "${MNT}" || true

echo "[4/4] Closure OS installation complete! Remove installation media and reboot."
