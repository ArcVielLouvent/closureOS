#!/usr/bin/env bash
# Closure OS — Arch Linux Minimal Installer (Lenovo IdeaPad 330-14AST, SATA SSD) — DUAL MODE
#
#   MODE 1  full-disk (default) : erases the WHOLE disk -> GPT [bios_grub 2MiB | EFI 512MiB | ext4 root]
#       sudo install-closure-os /dev/sda
#   MODE 2  partition-only      : formats ONE root partition only; other disks and partitions are NOT touched,
#                                 the existing ESP is reused (Windows/Linux dual boot, os-prober enabled)
#       sudo install-closure-os --mode partition --efi /dev/sda1 /dev/sda5
#
# Also called non-interactively by `closure-installer-gui` (pkexec):
#   echo "secret" | pkexec /usr/local/bin/install-closure-os --yes --hostname closure-os \
#       --username closure --profile desktop --password-stdin /dev/sda
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
    echo "Run as root: sudo install-closure-os [options] <device>" >&2
    exit 1
fi

AUTO_YES=0
MODE="full-disk"
HOSTNAME_VAL="${CLOSURE_HOSTNAME:-closure-os}"
USERNAME_VAL="${CLOSURE_USERNAME:-closure}"
PASSWORD_VAL="${CLOSURE_PASSWORD:-closure}"
INITIAL_PROFILE="${CLOSURE_INITIAL_PROFILE:-desktop}"
PASSWORD_STDIN=0
TARGET=""
EFI_OPT=""

usage() {
    cat >&2 <<USAGE
Usage:
  sudo install-closure-os [--yes] [--hostname NAME] [--username USER] [--profile desktop|server]
                          [--password-stdin] <disk>                                  # full-disk
  sudo install-closure-os --mode partition --efi <ESP-partition> [options...] <root-partition>   # partition-only
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes|-y) AUTO_YES=1; shift ;;
        --mode) MODE="${2:-full-disk}"; shift 2 ;;
        --efi) EFI_OPT="${2:-}"; shift 2 ;;
        --hostname) HOSTNAME_VAL="${2:-closure-os}"; shift 2 ;;
        --username) USERNAME_VAL="${2:-closure}"; shift 2 ;;
        --profile) INITIAL_PROFILE="${2:-desktop}"; shift 2 ;;
        --password-stdin) PASSWORD_STDIN=1; shift ;;
        --help|-h) usage; exit 0 ;;
        /dev/*) TARGET="$1"; shift ;;
        *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
    esac
done

if [[ "${PASSWORD_STDIN}" -eq 1 ]]; then
    IFS= read -r PASSWORD_VAL || true
fi

case "${MODE}" in
    full-disk|partition) ;;
    *) echo "Invalid --mode '${MODE}' (full-disk|partition)" >&2; exit 2 ;;
esac

if [[ -z "${TARGET}" || ! -b "${TARGET}" ]]; then
    usage
    lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MODEL
    exit 1
fi
if ! [[ "${HOSTNAME_VAL}" =~ ^[a-zA-Z0-9][a-zA-Z0-9-]{0,62}$ ]]; then
    echo "Invalid hostname: ${HOSTNAME_VAL}" >&2; exit 2
fi
if ! [[ "${USERNAME_VAL}" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then
    echo "Invalid username: ${USERNAME_VAL}" >&2; exit 2
fi
if [[ "${INITIAL_PROFILE}" != "desktop" && "${INITIAL_PROFILE}" != "server" ]]; then
    echo "Invalid profile: ${INITIAL_PROFILE}" >&2; exit 2
fi

UEFI=0
[[ -d /sys/firmware/efi ]] && UEFI=1

# Guard against the wrong target: never write to the live medium in use
live_dev="$(findmnt -n -o SOURCE /run/archiso/bootmnt 2>/dev/null || true)"
if [[ -n "${live_dev}" ]]; then
    live_parent="/dev/$(lsblk -no PKNAME "${live_dev}" 2>/dev/null | head -n1)"
    if [[ "${TARGET}" == "${live_dev}" || "${TARGET}" == "${live_parent}" ]]; then
        echo "Target ${TARGET} is the live medium currently in use." >&2; exit 2
    fi
fi

part_name() { # part_name <disk> <n>
    local d="$1" n="$2"
    if [[ "${d}" == *nvme* || "${d}" == *loop* || "${d}" == *mmcblk* ]]; then echo "${d}p${n}"; else echo "${d}${n}"; fi
}

if [[ "${MODE}" == "full-disk" ]]; then
    [[ "$(lsblk -dno TYPE "${TARGET}")" == "disk" ]] || { echo "full-disk mode needs a whole disk, not a partition: ${TARGET}" >&2; exit 2; }
    DISK="${TARGET}"
else
    [[ "$(lsblk -dno TYPE "${TARGET}")" == "part" ]] || { echo "partition mode needs a root partition (e.g. /dev/sda5): ${TARGET}" >&2; exit 2; }
    if findmnt -rn -S "${TARGET}" >/dev/null 2>&1; then
        echo "Partition ${TARGET} is mounted; unmount it first." >&2; exit 2
    fi
    if [[ "${UEFI}" -eq 1 ]]; then
        [[ -n "${EFI_OPT}" && -b "${EFI_OPT}" ]] || { echo "UEFI boot: pass --efi <existing ESP partition>." >&2; exit 2; }
        [[ "$(lsblk -dno PARTTYPE "${EFI_OPT}" 2>/dev/null)" == "c12a7328-f81f-11d2-ba4b-00a0c93ec93b" || "$(lsblk -dno FSTYPE "${EFI_OPT}")" == "vfat" ]] \
            || { echo "${EFI_OPT} is not an ESP (vfat/EFI System)." >&2; exit 2; }
    fi
    DISK="/dev/$(lsblk -no PKNAME "${TARGET}" | head -n1)"
fi

echo "=== Closure OS 1.0 (PRTS-Crimson // Arch Linux Minimal) Installer ==="
echo "Mode        : ${MODE}"
echo "Target      : ${TARGET}"
[[ "${MODE}" == "partition" && "${UEFI}" -eq 1 ]] && echo "ESP (reuse) : ${EFI_OPT}"
echo "Firmware    : $([[ ${UEFI} -eq 1 ]] && echo UEFI || echo BIOS)"
echo "Hostname    : ${HOSTNAME_VAL}"
echo "Username    : ${USERNAME_VAL} (admin group: wheel)"
echo "Profile     : ${INITIAL_PROFILE}"

if [[ "${AUTO_YES}" -ne 1 ]]; then
    if [[ "${MODE}" == "full-disk" ]]; then
        echo "WARNING: ALL data on ${TARGET} will be erased."
    else
        echo "WARNING: Partition ${TARGET} will be formatted. Other partitions are not touched."
    fi
    read -r -p "Type 'INSTALL-CLOSURE' to continue: " CONFIRM
    [[ "${CONFIRM}" == "INSTALL-CLOSURE" ]] || { echo "Aborted."; exit 1; }
fi

BIOS_PART=""
if [[ "${MODE}" == "full-disk" ]]; then
    echo "[1/6] Partitioning ${DISK} (GPT: 2MiB bios_grub + 512MiB EFI ESP + ext4 CLOSURE_ROOT)..."
    wipefs -af "${DISK}" >/dev/null 2>&1 || true
    parted -s "${DISK}" mklabel gpt
    parted -s "${DISK}" mkpart biosboot 1MiB 3MiB
    parted -s "${DISK}" set 1 bios_grub on
    parted -s "${DISK}" mkpart ESP fat32 3MiB 515MiB
    parted -s "${DISK}" set 2 esp on
    parted -s "${DISK}" mkpart primary ext4 515MiB 100%
    partprobe "${DISK}" 2>/dev/null || true
    udevadm settle 2>/dev/null || sleep 1
    BIOS_PART="$(part_name "${DISK}" 1)"
    EFI_PART="$(part_name "${DISK}" 2)"
    ROOT_PART="$(part_name "${DISK}" 3)"
    mkfs.vfat -F32 -n CLOSURE_EFI "${EFI_PART}"
else
    echo "[1/6] Partition-only: formatting ${TARGET} (ext4 CLOSURE_ROOT); ESP ${EFI_OPT:-n/a} is reused without formatting..."
    ROOT_PART="${TARGET}"
    EFI_PART="${EFI_OPT}"
fi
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
if [[ -n "${EFI_PART}" ]]; then
    mkdir -p "${MNT}/boot/efi"
    mount "${EFI_PART}" "${MNT}/boot/efi"
fi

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

# Remove the live E2E drop-ins (serial and SDDM autologin) and mark the system as initialized
rm -f "${MNT}/etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf"
rm -f "${MNT}"/etc/sddm.conf.d/9?-e2e-*.conf
mkdir -p "${MNT}/var/lib/closure-os"
touch "${MNT}/var/lib/closure-os/.initialized"

# PRTS-Crimson GRUB theme for the installed system
mkdir -p "${MNT}/boot/grub/themes/prts-crimson"
if [[ -d "${MNT}/usr/share/grub/themes/prts-crimson" ]]; then
    cp -a "${MNT}/usr/share/grub/themes/prts-crimson/." "${MNT}/boot/grub/themes/prts-crimson/"
fi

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
    {
        echo "UUID=${ROOT_UUID}  /          ext4  defaults,noatime,discard  0 1"
        if [[ -n "${EFI_PART}" ]]; then
            echo "UUID=$(blkid -s UUID -o value "${EFI_PART}")   /boot/efi  vfat  umask=0077                0 1"
        fi
        echo "/swapfile          none       swap  sw,pri=10                 0 0"
    } > "${MNT}/etc/fstab"
fi

echo "${HOSTNAME_VAL}" > "${MNT}/etc/hostname"
cat > "${MNT}/etc/hosts" <<HOSTS
127.0.0.1   localhost
::1         localhost
127.0.1.1   ${HOSTNAME_VAL}.localdomain ${HOSTNAME_VAL}
HOSTS

echo "[5/6] Configuring Arch chroot (locale, user, SSH, mkinitcpio, PRTS-Crimson GRUB theme)..."
for d in dev dev/pts proc sys run; do
    mkdir -p "${MNT}/${d}"
    mount --bind "/${d}" "${MNT}/${d}"
done

GRUB_ID_ARGS="--bootloader-id=ClosureOS"
[[ "${MODE}" == "full-disk" ]] && GRUB_ID_ARGS="--bootloader-id=ClosureOS --removable"
OSPROBER="true"
[[ "${MODE}" == "partition" ]] && OSPROBER="false"

chroot "${MNT}" /bin/bash -e <<CHROOT_EOF
locale-gen || true
groupadd -f sshusers
if ! id -u "${USERNAME_VAL}" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G wheel,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
else
    usermod -aG wheel,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
fi
printf '%s:%s\n' "${USERNAME_VAL}" "${PASSWORD_VAL}" | chpasswd
printf 'root:%s\n' "${PASSWORD_VAL}" | chpasswd

# Ensure sshd_config loads Closure OS hardening drop-in & generate host keys
if [[ -f /etc/ssh/sshd_config ]] && ! grep -Eq '^Include[[:space:]]+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config; then
    sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
fi
ssh-keygen -A >/dev/null 2>&1 || true

mkdir -p "/home/${USERNAME_VAL}/.config/alacritty" "/home/${USERNAME_VAL}/.config/closure-os" "/home/${USERNAME_VAL}/.local/share/closure/proton-prefixes/default/pfx"
cp /etc/closure-os/alacritty/alacritty.toml "/home/${USERNAME_VAL}/.config/alacritty/alacritty.toml"
# Instalasi pertama: wallpaper desktop default = Obsidian Emblem (referensi Desktop UI)
echo /usr/share/closure-os/wallpapers/prts-obsidian-emblem.png > "/home/${USERNAME_VAL}/.config/closure-os/wallpaper"
chown -R "${USERNAME_VAL}:${USERNAME_VAL}" "/home/${USERNAME_VAL}"

# SDDM: the PRTS-Crimson login screen is always shown (no autologin), last user is remembered
mkdir -p /etc/sddm.conf.d
cat > /etc/sddm.conf.d/20-closure-installed.conf <<SDDM
[Users]
RememberLastUser=true
SDDM

if [[ "${INITIAL_PROFILE}" == "server" ]]; then
    cp /etc/closure-os/profiles/99-closure-server-sysctl.conf /etc/sysctl.d/99-closure-sysctl.conf || true
    cp /etc/closure-os/profiles/tlp-server.conf /etc/tlp.conf || true
    echo '{"mode": "server", "target": "multi-user.target"}' > /etc/closure-os/active-mode.json
    systemctl set-default multi-user.target || true
    systemctl enable sshd.service nftables.service || true
    systemctl disable sddm.service bluetooth.service || true
fi

# GRUB: PRTS-Crimson theme, 1366x768, menu visible for 5 seconds
set_grub() { # set_grub KEY VALUE
    if grep -q "^\$1=" /etc/default/grub 2>/dev/null; then
        sed -i "s|^\$1=.*|\$1=\$2|" /etc/default/grub
    else
        echo "\$1=\$2" >> /etc/default/grub
    fi
}
touch /etc/default/grub
set_grub GRUB_CMDLINE_LINUX_DEFAULT '"quiet splash systemd.unified_cgroup_hierarchy=1 psi=1"'
set_grub GRUB_DISTRIBUTOR '"Closure OS"'
set_grub GRUB_TIMEOUT 5
set_grub GRUB_TIMEOUT_STYLE menu
set_grub GRUB_GFXMODE '"1366x768,1920x1080,auto"'
set_grub GRUB_GFXPAYLOAD_LINUX keep
set_grub GRUB_TERMINAL_OUTPUT gfxterm
set_grub GRUB_THEME /boot/grub/themes/prts-crimson/theme.txt
set_grub GRUB_DISABLE_OS_PROBER ${OSPROBER}

mkinitcpio -P
if [[ ${UEFI} -eq 1 ]]; then
    grub-install --target=x86_64-efi --efi-directory=/boot/efi ${GRUB_ID_ARGS} --recheck
fi
if [[ "${MODE}" == "full-disk" ]]; then
    grub-install --target=i386-pc "${DISK}" || echo "BIOS GRUB not installed (bios_grub: ${BIOS_PART})"
elif [[ ${UEFI} -eq 0 ]]; then
    grub-install --target=i386-pc --force "${DISK}" || true
fi
grub-mkconfig -o /boot/grub/grub.cfg
CHROOT_EOF

cleanup_mnt
trap - EXIT

echo "[6/6] Closure OS Arch Linux Minimal installation complete! Remove USB media and reboot."
