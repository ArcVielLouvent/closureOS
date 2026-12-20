#!/usr/bin/env bash
# Closure OS — Arch Linux Minimal Bare-Metal SSD Installer (Lenovo IdeaPad 330-14AST 256GB SSD)
# Supports both interactive terminal usage AND non-interactive invocation from `closure-installer-gui` via pkexec:
#   sudo install-closure-os /dev/sda
#   echo "secret" | pkexec /usr/local/bin/install-closure-os --yes --hostname closure-os --username closure --profile desktop --password-stdin /dev/sda
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run as root: sudo install-closure-os /dev/sdX" >&2
    exit 1
fi

AUTO_YES=0
HOSTNAME_VAL="${CLOSURE_HOSTNAME:-closure-os}"
USERNAME_VAL="${CLOSURE_USERNAME:-closure}"
PASSWORD_VAL="${CLOSURE_PASSWORD:-closure}"
INITIAL_PROFILE="${CLOSURE_INITIAL_PROFILE:-desktop}"
PASSWORD_STDIN=0
TARGET_DISK=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes|-y)
            AUTO_YES=1
            shift
            ;;
        --hostname)
            HOSTNAME_VAL="${2:-closure-os}"
            shift 2
            ;;
        --username)
            USERNAME_VAL="${2:-closure}"
            shift 2
            ;;
        --profile)
            INITIAL_PROFILE="${2:-desktop}"
            shift 2
            ;;
        --password-stdin)
            PASSWORD_STDIN=1
            shift
            ;;
        /dev/*)
            TARGET_DISK="$1"
            shift
            ;;
        *)
            echo "Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

if [[ "${PASSWORD_STDIN}" -eq 1 ]]; then
    IFS= read -r PASSWORD_VAL || true
fi

if [[ -z "${TARGET_DISK}" || ! -b "${TARGET_DISK}" ]]; then
    echo "Usage: sudo install-closure-os [--yes] [--hostname NAME] [--username USER] [--profile desktop|server] [--password-stdin] <target-block-device>" >&2
    lsblk -d -o NAME,SIZE,MODEL
    exit 1
fi

if ! [[ "${HOSTNAME_VAL}" =~ ^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$ ]]; then
    echo "Invalid hostname: ${HOSTNAME_VAL}" >&2
    exit 2
fi
if ! [[ "${USERNAME_VAL}" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then
    echo "Invalid username: ${USERNAME_VAL}" >&2
    exit 2
fi

echo "=== Closure OS 1.0 (PRTS-Crimson // Arch Linux Minimal) SSD Installer ==="
echo "Target Disk : ${TARGET_DISK}"
echo "Hostname    : ${HOSTNAME_VAL}"
echo "Username    : ${USERNAME_VAL} (admin group: wheel)"
echo "Profile     : ${INITIAL_PROFILE}"

if [[ "${AUTO_YES}" -ne 1 ]]; then
    echo "WARNING: All data on ${TARGET_DISK} will be erased."
    read -r -p "Type 'INSTALL-CLOSURE' to continue: " CONFIRM
    [[ "${CONFIRM}" == "INSTALL-CLOSURE" ]] || { echo "Aborted."; exit 1; }
fi

echo "[1/6] Partitioning ${TARGET_DISK} (GPT: 512MiB EFI ESP + ext4 CLOSURE_ROOT)..."
wipefs -af "${TARGET_DISK}" >/dev/null 2>&1 || true
parted -s "${TARGET_DISK}" mklabel gpt
parted -s "${TARGET_DISK}" mkpart ESP fat32 1MiB 513MiB
parted -s "${TARGET_DISK}" set 1 esp on
parted -s "${TARGET_DISK}" mkpart primary ext4 513MiB 100%
partprobe "${TARGET_DISK}" 2>/dev/null || true
sleep 1

PART_PREFIX="${TARGET_DISK}"
[[ "${TARGET_DISK}" == *nvme* || "${TARGET_DISK}" == *loop* || "${TARGET_DISK}" == *mmcblk* ]] && PART_PREFIX="${TARGET_DISK}p"
EFI_PART="${PART_PREFIX}1"
ROOT_PART="${PART_PREFIX}2"

mkfs.vfat -F32 -n CLOSURE_EFI "${EFI_PART}"
mkfs.ext4 -F -L CLOSURE_ROOT "${ROOT_PART}"

MNT="/mnt/closure-install"
cleanup_mnt() {
    set +e
    for d in dev/pts dev proc sys run; do
        mountpoint -q "${MNT}/${d}" && umount -lf "${MNT}/${d}" 2>/dev/null || true
    done
    mountpoint -q "${MNT}/boot/efi" && umount -lf "${MNT}/boot/efi" 2>/dev/null || true
    mountpoint -q "${MNT}" && umount -lf "${MNT}" 2>/dev/null || true
}
trap cleanup_mnt EXIT

mkdir -p "${MNT}"
mount "${ROOT_PART}" "${MNT}"
mkdir -p "${MNT}/boot/efi"
mount "${EFI_PART}" "${MNT}/boot/efi"

echo "[2/6] Copying Arch Linux Minimal Closure OS root filesystem to ${ROOT_PART}..."
if [[ -f /run/archiso/bootmnt/arch/x86_64/airootfs.sfs ]]; then
    unsquashfs -f -d "${MNT}" /run/archiso/bootmnt/arch/x86_64/airootfs.sfs
elif [[ -d /run/archiso/airootfs ]]; then
    rsync -aHAX /run/archiso/airootfs/ "${MNT}/"
else
    rsync -aHAX \
        --exclude='/dev/*' --exclude='/proc/*' --exclude='/sys/*' \
        --exclude='/tmp/*' --exclude='/run/*' --exclude='/mnt/*' \
        --exclude='/media/*' --exclude='/lost+found' \
        / "${MNT}/"
fi

# Copy linux-zen kernel & amd-ucode from ArchISO boot media into installed /boot
mkdir -p "${MNT}/boot"
for kfile in vmlinuz-linux-zen amd-ucode.img; do
    if [[ -f "/run/archiso/bootmnt/arch/boot/x86_64/${kfile}" ]]; then
        cp -a "/run/archiso/bootmnt/arch/boot/x86_64/${kfile}" "${MNT}/boot/${kfile}"
    elif [[ -f "/run/archiso/bootmnt/arch/boot/${kfile}" ]]; then
        cp -a "/run/archiso/bootmnt/arch/boot/${kfile}" "${MNT}/boot/${kfile}"
    fi
done

# Switch from ArchISO live mkinitcpio hooks & preset to persistent SSD mkinitcpio config
rm -f "${MNT}/etc/mkinitcpio.conf.d/archiso.conf"
if [[ -f "${MNT}/etc/closure-os/mkinitcpio-installed.conf" ]]; then
    cp "${MNT}/etc/closure-os/mkinitcpio-installed.conf" "${MNT}/etc/mkinitcpio.conf"
fi
if [[ -f "${MNT}/etc/closure-os/linux-zen-installed.preset" ]]; then
    cp "${MNT}/etc/closure-os/linux-zen-installed.preset" "${MNT}/etc/mkinitcpio.d/linux-zen.preset"
fi

# Remove live E2E serial autologin drop-in & mark initialized so firstboot won't recreate live user
rm -f "${MNT}/etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf"
mkdir -p "${MNT}/var/lib/closure-os"
touch "${MNT}/var/lib/closure-os/.initialized"

echo "[3/6] Creating 6GB SSD backup swapfile (priority 10, secondary to zram priority 100)..."
fallocate -l 6G "${MNT}/swapfile"
chmod 600 "${MNT}/swapfile"
mkswap "${MNT}/swapfile"

echo "[4/6] Writing /etc/fstab, hostname, user account, & initial profile..."
if command -v genfstab >/dev/null 2>&1; then
    genfstab -U "${MNT}" > "${MNT}/etc/fstab"
    echo "/swapfile  none  swap  sw,pri=10  0 0" >> "${MNT}/etc/fstab"
else
    ROOT_UUID="$(blkid -s UUID -o value "${ROOT_PART}")"
    EFI_UUID="$(blkid -s UUID -o value "${EFI_PART}")"
    cat > "${MNT}/etc/fstab" <<EOF
UUID=${ROOT_UUID}  /          ext4  defaults,noatime,discard  0 1
UUID=${EFI_UUID}   /boot/efi  vfat  umask=0077                0 1
/swapfile          none       swap  sw,pri=10                 0 0
EOF
fi

echo "${HOSTNAME_VAL}" > "${MNT}/etc/hostname"
cat > "${MNT}/etc/hosts" <<EOF
127.0.0.1   localhost
::1         localhost
127.0.1.1   ${HOSTNAME_VAL}.localdomain ${HOSTNAME_VAL}
EOF

echo "[5/6] Configuring Arch chroot (locale, user + autologin/wheel, SSH, mkinitcpio, GRUB UEFI+BIOS)..."
for d in dev dev/pts proc sys run; do
    mkdir -p "${MNT}/${d}"
    mount --bind "/${d}" "${MNT}/${d}"
done

chroot "${MNT}" /bin/bash -e <<CHROOT_EOF
locale-gen || true
groupadd -f sshusers
groupadd -f autologin
if ! id -u "${USERNAME_VAL}" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G wheel,autologin,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
else
    usermod -aG wheel,autologin,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
fi
printf '%s:%s\n' "${USERNAME_VAL}" "${PASSWORD_VAL}" | chpasswd
printf 'root:%s\n' "${PASSWORD_VAL}" | chpasswd

# Ensure sshd_config loads Closure OS hardening drop-in & generate host keys
if [[ -f /etc/ssh/sshd_config ]] && ! grep -Eq '^Include[[:space:]]+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config; then
    sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
fi
ssh-keygen -A >/dev/null 2>&1 || true

mkdir -p "/home/${USERNAME_VAL}/.config/i3" "/home/${USERNAME_VAL}/.config/alacritty" "/home/${USERNAME_VAL}/.local/share/closure/proton-prefixes/default/pfx"
cp /etc/closure-os/i3/config "/home/${USERNAME_VAL}/.config/i3/config"
cp /etc/closure-os/alacritty/alacritty.toml "/home/${USERNAME_VAL}/.config/alacritty/alacritty.toml"
chown -R "${USERNAME_VAL}:${USERNAME_VAL}" "/home/${USERNAME_VAL}"
sed -i "s/^autologin-user=.*/autologin-user=${USERNAME_VAL}/" /etc/lightdm/lightdm.conf || true

if [[ "${INITIAL_PROFILE}" == "server" ]]; then
    cp /etc/closure-os/profiles/99-closure-server-sysctl.conf /etc/sysctl.d/99-closure-sysctl.conf || true
    cp /etc/closure-os/profiles/tlp-server.conf /etc/tlp.conf || true
    echo '{"mode": "server", "target": "multi-user.target"}' > /etc/closure-os/active-mode.json
    systemctl set-default multi-user.target || true
    systemctl enable sshd.service nftables.service || true
    systemctl disable lightdm.service bluetooth.service || true
fi

mkinitcpio -P
sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="quiet splash systemd.unified_cgroup_hierarchy=1 psi=1"/' /etc/default/grub || true
grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=ClosureOS --removable --recheck || true
grub-install --target=i386-pc "${TARGET_DISK}" || true
grub-mkconfig -o /boot/grub/grub.cfg
CHROOT_EOF

cleanup_mnt
trap - EXIT

echo "[6/6] Closure OS Arch Linux Minimal installation complete! Remove USB media and reboot."
