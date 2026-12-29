#!/usr/bin/env bash
# Closure OS — Arch Linux Minimal Installer (Lenovo IdeaPad 330-14AST, SATA SSD) — DUAL MODE
#
#   MODE 1  full-disk (default) : erases the WHOLE disk -> GPT [bios_grub 2MiB | EFI 512MiB | Btrfs root]
#       Btrfs subvolumes: @ (system), @home, @snapshots, @log, @pkg, @swap — updates can be rolled back.
#       --filesystem ext4 installs without snapshots.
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
ROOT_FS="btrfs"
HOSTNAME_VAL="${CLOSURE_HOSTNAME:-closure-os}"
USERNAME_VAL="${CLOSURE_USERNAME:-closure}"
PASSWORD_VAL="${CLOSURE_PASSWORD:-closure}"
INITIAL_PROFILE="${CLOSURE_INITIAL_PROFILE:-desktop}"
PASSWORD_STDIN=0
TIMEZONE_VAL="${CLOSURE_TIMEZONE:-Asia/Jakarta}"
TARGET=""
EFI_OPT=""

usage() {
    cat >&2 <<USAGE
Usage:
  sudo install-closure-os [--yes] [--hostname NAME] [--username USER] [--profile desktop|server]
                          [--timezone Area/City] [--password-stdin] <disk>          # full-disk
  sudo install-closure-os --mode partition --efi <ESP-partition> [options...] <root-partition>   # partition-only
USAGE
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --yes|-y) AUTO_YES=1; shift ;;
        --mode) MODE="${2:-full-disk}"; shift 2 ;;
        --filesystem) ROOT_FS="${2:-btrfs}"; shift 2 ;;
        --efi) EFI_OPT="${2:-}"; shift 2 ;;
        --hostname) HOSTNAME_VAL="${2:-closure-os}"; shift 2 ;;
        --username) USERNAME_VAL="${2:-closure}"; shift 2 ;;
        --profile) INITIAL_PROFILE="${2:-desktop}"; shift 2 ;;
        --password-stdin) PASSWORD_STDIN=1; shift ;;
        --timezone) TIMEZONE_VAL="${2:-}"; shift 2 ;;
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
case "${ROOT_FS}" in
    btrfs|ext4) ;;
    *) echo "Invalid --filesystem '${ROOT_FS}' (btrfs|ext4)" >&2; exit 2 ;;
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
if ! [[ "${TIMEZONE_VAL}" =~ ^[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*$ && -f "/usr/share/zoneinfo/${TIMEZONE_VAL}" ]]; then
    echo "Unknown time zone: ${TIMEZONE_VAL}" >&2; exit 2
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

# Windows keeps the hardware clock in local time. If a Windows disk is in this PC, Linux must do the same,
# or each system shifts the other's clock by the time-zone offset.
RTC_MODE="UTC"
if lsblk -rno PKNAME,FSTYPE 2>/dev/null | awk -v skip="${DISK##*/}" '$2 == "ntfs" && $1 != skip { f = 1 } END { exit !f }'; then
    RTC_MODE="LOCAL"
fi

echo "=== Closure OS $(cat /usr/lib/closure-os/VERSION 2>/dev/null) (PRTS-Crimson // Arch Linux Minimal) Installer ==="
echo "Mode        : ${MODE}"
echo "Target      : ${TARGET}"
[[ "${MODE}" == "partition" && "${UEFI}" -eq 1 ]] && echo "ESP (reuse) : ${EFI_OPT}"
echo "Firmware    : $([[ ${UEFI} -eq 1 ]] && echo UEFI || echo BIOS)"
echo "Hostname    : ${HOSTNAME_VAL}"
echo "Username    : ${USERNAME_VAL} (admin group: wheel)"
echo "Profile     : ${INITIAL_PROFILE}"
echo "Time zone   : ${TIMEZONE_VAL} (hardware clock in ${RTC_MODE})"

if [[ "${AUTO_YES}" -ne 1 ]]; then
    if [[ "${MODE}" == "full-disk" ]]; then
        echo "WARNING: ALL data on ${TARGET} will be erased."
    else
        echo "WARNING: Partition ${TARGET} will be formatted. Other partitions are not touched."
    fi
    read -r -p "Type 'INSTALL-CLOSURE' to continue: " CONFIRM
    [[ "${CONFIRM}" == "INSTALL-CLOSURE" ]] || { echo "Aborted."; exit 1; }
fi

# Nothing on the target may stay mounted or swapped on while it is rewritten: a desktop that auto-mounted an
# old partition would otherwise keep writing to it and damage the new system.
release_target() {
    local part point
    local parts=("${TARGET}")
    [[ "${MODE}" == "full-disk" ]] && mapfile -t parts < <(lsblk -lnpo NAME "${DISK}")
    for part in "${parts[@]}"; do
        swapoff "${part}" 2>/dev/null || true
        while IFS= read -r point; do
            [[ -n "${point}" ]] || continue
            umount -R "$(printf '%b' "${point}")" 2>/dev/null ||
                { echo "${part} is in use (${point}). Close the programs using it and try again." >&2; exit 1; }
        done < <(findmnt -rno TARGET -S "${part}" | sort -r)
    done
}
release_target

BIOS_PART=""
if [[ "${MODE}" == "full-disk" ]]; then
    echo "[1/6] Partitioning ${DISK} (GPT: 2MiB bios_grub + 512MiB EFI ESP + ${ROOT_FS} CLOSURE_ROOT)..."
    wipefs -af "${DISK}" >/dev/null 2>&1 || true
    parted -s "${DISK}" mklabel gpt
    parted -s "${DISK}" mkpart biosboot 1MiB 3MiB
    parted -s "${DISK}" set 1 bios_grub on
    parted -s "${DISK}" mkpart ESP fat32 3MiB 515MiB
    parted -s "${DISK}" set 2 esp on
    parted -s "${DISK}" mkpart primary 515MiB 100%
    partprobe "${DISK}" 2>/dev/null || true
    udevadm settle 2>/dev/null || sleep 1
    BIOS_PART="$(part_name "${DISK}" 1)"
    EFI_PART="$(part_name "${DISK}" 2)"
    ROOT_PART="$(part_name "${DISK}" 3)"
    mkfs.vfat -F32 -n CLOSURE_EFI "${EFI_PART}"
else
    echo "[1/6] Partition-only: formatting ${TARGET} (${ROOT_FS} CLOSURE_ROOT); ESP ${EFI_OPT:-n/a} is reused without formatting..."
    ROOT_PART="${TARGET}"
    EFI_PART="${EFI_OPT}"
fi
if [[ "${ROOT_FS}" == "btrfs" ]]; then
    mkfs.btrfs -f -L CLOSURE_ROOT "${ROOT_PART}"
else
    mkfs.ext4 -F -L CLOSURE_ROOT "${ROOT_PART}"
fi

MNT="/mnt/closure-install"
cleanup_mnt() {
    set +e
    for d in sys/firmware/efi/efivars dev/pts dev proc sys run; do
        mountpoint -q "${MNT}/${d}" && umount -lf "${MNT}/${d}" 2>/dev/null || true
    done
    mountpoint -q "${MNT}/boot/efi" && umount -lf "${MNT}/boot/efi" 2>/dev/null || true
    mountpoint -q "${MNT}" && umount -R -l "${MNT}" 2>/dev/null || true
}
trap cleanup_mnt EXIT

mkdir -p "${MNT}"
# subvolume -> directory; snapshots cover @ only, so logs, downloads and /home survive a rollback
BTRFS_LAYOUT=("@:/" "@home:/home" "@snapshots:/.snapshots" "@log:/var/log" "@pkg:/var/cache/pacman/pkg" "@swap:/swap")
BTRFS_OPTS="noatime,compress=zstd:1"
if [[ "${ROOT_FS}" == "btrfs" ]]; then
    mount "${ROOT_PART}" "${MNT}"
    for entry in "${BTRFS_LAYOUT[@]}"; do
        btrfs subvolume create "${MNT}/${entry%%:*}"
    done
    umount "${MNT}"
    for entry in "${BTRFS_LAYOUT[@]}"; do
        dir="${entry#*:}"
        mkdir -p "${MNT}${dir%/}"
        mount -o "${BTRFS_OPTS},subvol=${entry%%:*}" "${ROOT_PART}" "${MNT}${dir%/}"
    done
else
    mount "${ROOT_PART}" "${MNT}"
fi
if [[ -n "${EFI_PART}" ]]; then
    mkdir -p "${MNT}/boot/efi"
    mount "${EFI_PART}" "${MNT}/boot/efi"
fi

echo "[2/6] Copying Arch Linux Minimal Closure OS root filesystem to ${ROOT_PART}..."
if [[ -f /run/archiso/bootmnt/arch/x86_64/airootfs.sfs ]]; then
    unsquashfs -f -d "${MNT}" /run/archiso/bootmnt/arch/x86_64/airootfs.sfs
elif [[ -f /run/archiso/copytoram/airootfs.sfs ]]; then
    unsquashfs -f -d "${MNT}" /run/archiso/copytoram/airootfs.sfs
elif [[ -d /run/archiso/airootfs ]]; then
    rsync -aHAX /run/archiso/airootfs/ "${MNT}/"
else
    rsync -aHAX \
        --exclude='/dev/*' --exclude='/proc/*' --exclude='/sys/*' \
        --exclude='/tmp/*' --exclude='/run/*' --exclude='/mnt/*' \
        --exclude='/media/*' --exclude='/lost+found' \
        / "${MNT}/"
fi

# Kernels come from the copied system itself (/usr/lib/modules/<version>/vmlinuz), never from the boot
# medium: with copytoram=y the medium is already unmounted and /boot inside the image is empty.
mkdir -p "${MNT}/boot"
for pkgbase_file in "${MNT}"/usr/lib/modules/*/pkgbase; do
    [[ -f "${pkgbase_file}" ]] || continue
    install -Dm644 "$(dirname "${pkgbase_file}")/vmlinuz" "${MNT}/boot/vmlinuz-$(<"${pkgbase_file}")"
done
[[ -f "${MNT}/boot/vmlinuz-linux-zen" ]] || { echo "No linux-zen kernel in the system image; aborting." >&2; exit 1; }
# Both vendors: the SSD may be booted on an Intel PC tomorrow
for vendor in amd intel; do
    for ucode in "/run/archiso/bootmnt/arch/boot/${vendor}-ucode.img" "${MNT}/usr/share/closure-os/boot/${vendor}-ucode.img"; do
        if [[ -f "${ucode}" && ! -f "${MNT}/boot/${vendor}-ucode.img" ]]; then
            cp "${ucode}" "${MNT}/boot/${vendor}-ucode.img"
        fi
    done
done

# Switch from ArchISO live mkinitcpio hooks & preset to persistent SSD mkinitcpio config
rm -f "${MNT}/etc/mkinitcpio.conf.d/archiso.conf"
if [[ -f "${MNT}/etc/closure-os/mkinitcpio-installed.conf" ]]; then
    cp "${MNT}/etc/closure-os/mkinitcpio-installed.conf" "${MNT}/etc/mkinitcpio.conf"
fi
for kernel in linux-zen linux-lts; do
    if [[ -f "${MNT}/etc/closure-os/${kernel}-installed.preset" && -f "${MNT}/boot/vmlinuz-${kernel}" ]]; then
        cp "${MNT}/etc/closure-os/${kernel}-installed.preset" "${MNT}/etc/mkinitcpio.d/${kernel}.preset"
    else
        rm -f "${MNT}/etc/mkinitcpio.d/${kernel}.preset"
    fi
done
# lets GRUB boot a read-only snapshot from its "snapshots" submenu
if [[ "${ROOT_FS}" == "btrfs" && -f "${MNT}/usr/lib/initcpio/install/grub-btrfs-overlayfs" ]]; then
    sed -i 's/^\(HOOKS=(.*\) fsck)/\1 fsck grub-btrfs-overlayfs)/' "${MNT}/etc/mkinitcpio.conf"
fi

# Remove the live E2E drop-ins (serial and SDDM autologin) and mark the system as initialized
rm -f "${MNT}/etc/systemd/system/serial-getty@ttyS0.service.d/e2e-autologin.conf"
rm -f "${MNT}"/etc/sddm.conf.d/9?-e2e-*.conf
mkdir -p "${MNT}/var/lib/closure-os"
touch "${MNT}/var/lib/closure-os/.initialized"

echo "[3/6] Creating 6GB backup swapfile (priority 10, secondary to zram priority 100)..."
if [[ "${ROOT_FS}" == "btrfs" ]]; then
    SWAPFILE="/swap/swapfile"
    btrfs filesystem mkswapfile --size 6g "${MNT}${SWAPFILE}"
else
    SWAPFILE="/swapfile"
    fallocate -l 6G "${MNT}${SWAPFILE}"
    chmod 600 "${MNT}${SWAPFILE}"
    mkswap "${MNT}${SWAPFILE}"
fi

echo "[4/6] Writing /etc/fstab, hostname, user account, & initial profile..."
ROOT_UUID="$(blkid -s UUID -o value "${ROOT_PART}")"
{
    if [[ "${ROOT_FS}" == "btrfs" ]]; then
        # mounted by subvolume name (no subvolid), so a rollback that replaces @ keeps working
        for entry in "${BTRFS_LAYOUT[@]}"; do
            echo "UUID=${ROOT_UUID}  ${entry#*:}  btrfs  ${BTRFS_OPTS},subvol=/${entry%%:*}  0 0"
        done
    else
        echo "UUID=${ROOT_UUID}  /  ext4  defaults,noatime  0 1"
    fi
    if [[ -n "${EFI_PART}" ]]; then
        echo "UUID=$(blkid -s UUID -o value "${EFI_PART}")  /boot/efi  vfat  umask=0077  0 1"
    fi
    echo "${SWAPFILE}  none  swap  sw,pri=10  0 0"
} > "${MNT}/etc/fstab"

echo "${HOSTNAME_VAL}" > "${MNT}/etc/hostname"
cat > "${MNT}/etc/hosts" <<HOSTS
127.0.0.1   localhost
::1         localhost
127.0.1.1   ${HOSTNAME_VAL}.localdomain ${HOSTNAME_VAL}
HOSTS

echo "[5/6] Configuring Arch chroot (locale, user, SSH, mkinitcpio, boot menu)..."
for d in dev dev/pts proc sys run; do
    mkdir -p "${MNT}/${d}"
    mount --bind "/${d}" "${MNT}/${d}"
done
# without this, nothing inside the chroot can create the firmware boot entry
if [[ "${UEFI}" -eq 1 && -d "${MNT}/sys/firmware/efi/efivars" ]]; then
    mount -t efivarfs efivarfs "${MNT}/sys/firmware/efi/efivars" 2>/dev/null || true
fi

GRUB_ID_ARGS="--bootloader-id=ClosureOS"
[[ "${MODE}" == "full-disk" ]] && GRUB_ID_ARGS="--bootloader-id=ClosureOS --removable"

chroot "${MNT}" /bin/bash -e <<CHROOT_EOF
locale-gen || true
groupadd -f sshusers
if ! id -u "${USERNAME_VAL}" >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G wheel,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
else
    usermod -aG wheel,audio,video,storage,optical,rfkill,sshusers "${USERNAME_VAL}"
fi
ln -sfn /usr/share/zoneinfo/${TIMEZONE_VAL} /etc/localtime
printf '0.0 0 0.0\n0\n%s\n' "${RTC_MODE}" > /etc/adjtime
mkdir -p /var/lib/closure-os
touch /var/lib/closure-os/timezone-configured
systemctl enable systemd-timesyncd.service || true

printf '%s:%s\n' "${USERNAME_VAL}" "${PASSWORD_VAL}" | chpasswd
printf 'root:%s\n' "${PASSWORD_VAL}" | chpasswd

# The passwordless sudo of the live session must not survive on an installed system
printf '%%wheel ALL=(ALL:ALL) ALL\n' > /etc/sudoers.d/closure
chmod 440 /etc/sudoers.d/closure

# Live-ISO settings must not survive either: it ignores the lid and suspend keys, and keeps the pacman
# keyring in RAM. This machine gets a keyring of its own, or pacman rejects every repository package.
rm -f /etc/systemd/logind.conf.d/do-not-suspend.conf
rm -rf /etc/systemd/system/pacman-init.service.d
rm -f /etc/systemd/system/etc-pacman.d-gnupg.mount /etc/systemd/system/pacman-init.service /etc/systemd/system/multi-user.target.wants/pacman-init.service /etc/systemd/system/sound.target.wants/livecd-alsa-unmuter.service
pacman-key --init
pacman-key --populate archlinux
gpgconf --homedir /etc/pacman.d/gnupg --kill all || true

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

# Kernel command line; the menu itself (no countdown, themes, other systems, recovery entries) is put in
# place by closure-boot-apply below, the same program that updates it later.
set_grub() { # set_grub KEY VALUE
    if grep -q "^\$1=" /etc/default/grub 2>/dev/null; then
        sed -i "s|^\$1=.*|\$1=\$2|" /etc/default/grub
    else
        echo "\$1=\$2" >> /etc/default/grub
    fi
}
touch /etc/default/grub
set_grub GRUB_CMDLINE_LINUX_DEFAULT '"quiet splash plymouth.ignore-serial-consoles systemd.unified_cgroup_hierarchy=1 psi=1"'
# slow USB enclosures: maximum wait for the root disk, no delay when it is already there
set_grub GRUB_CMDLINE_LINUX '"rootdelay=30"'
set_grub GRUB_DISTRIBUTOR '"Closure OS"'

# Update safety: snap-pac snapshots before and after every pacman transaction
if [[ "${ROOT_FS}" == "btrfs" ]]; then
    template=/usr/share/snapper/config-templates/default
    [[ -f "\${template}" ]] || template=/etc/snapper/config-templates/default
    mkdir -p /etc/snapper/configs /etc/conf.d
    cp "\${template}" /etc/snapper/configs/root
    sed -i -e 's|^SUBVOLUME=.*|SUBVOLUME="/"|' -e 's|^ALLOW_GROUPS=.*|ALLOW_GROUPS="wheel"|' \
        -e 's|^TIMELINE_CREATE=.*|TIMELINE_CREATE="no"|' -e 's|^NUMBER_LIMIT=.*|NUMBER_LIMIT="10"|' \
        -e 's|^NUMBER_LIMIT_IMPORTANT=.*|NUMBER_LIMIT_IMPORTANT="5"|' /etc/snapper/configs/root
    echo 'SNAPPER_CONFIGS="root"' > /etc/conf.d/snapper
    chmod 750 /.snapshots
    systemctl enable snapper-cleanup.timer grub-btrfsd.service || true
fi
set_grub GRUB_TOP_LEVEL /boot/vmlinuz-linux-zen

# Register the Closure OS files with pacman, so later closure-update runs upgrade them in place (no reinstall).
# No backticks in this heredoc: it is unquoted, so bash would run them on the live system.
if compgen -G "/usr/share/closure-os/repo/*.pkg.tar.zst" >/dev/null; then
    pacman -U --noconfirm --overwrite '*' /usr/share/closure-os/repo/*.pkg.tar.zst
    mkdir -p /var/cache/closure-os/repo
    cp /usr/share/closure-os/repo/* /var/cache/closure-os/repo/
    sed -i 's|^Include = /etc/pacman.d/mirrorlist|Include = /etc/pacman.d/closure-mirrorlist|' /etc/pacman.conf
    sed -i '/^\[options\]/a DisableDownloadTimeout' /etc/pacman.conf  # the Arch archive can be slow
    printf '\\n[closure-os]\\nSigLevel = Optional TrustAll\\nServer = file:///var/cache/closure-os/repo\\n' >> /etc/pacman.conf
fi

mkinitcpio -P
if [[ "${MODE}" == "full-disk" ]]; then
    # Portable disk: boot on UEFI and legacy BIOS PCs no matter how this installer was booted.
    # --removable writes EFI/BOOT/BOOT*.EFI, which every firmware finds without an NVRAM entry.
    grub-install --target=x86_64-efi --efi-directory=/boot/efi ${GRUB_ID_ARGS} --no-nvram --recheck
    if [[ -d /usr/lib/grub/i386-efi ]]; then
        grub-install --target=i386-efi --efi-directory=/boot/efi ${GRUB_ID_ARGS} --no-nvram || true
    fi
    grub-install --target=i386-pc "${DISK}" || echo "BIOS GRUB not installed (bios_grub: ${BIOS_PART})"
elif [[ ${UEFI} -eq 1 ]]; then
    grub-install --target=x86_64-efi --efi-directory=/boot/efi ${GRUB_ID_ARGS} --recheck
else
    grub-install --target=i386-pc --force "${DISK}" || true
fi

# The live medium keeps its journal in RAM; an installed system must keep logs across reboots.
rm -f /etc/systemd/journald.conf.d/volatile-storage.conf
mkdir -p /var/log/journal
/usr/lib/closure-os/boot/closure-boot-apply --installer
CHROOT_EOF

echo "[verify] Reading back what was written to ${DISK}..."
verify_fail() {
    echo "Verification failed: $*. The disk, cable or USB enclosure may not be writing reliably;" >&2
    echo "try another port or cable and run the installation again." >&2
    exit 1
}
sync
echo 3 >/proc/sys/vm/drop_caches 2>/dev/null || true # read from the disk, not from memory
for file in boot/vmlinuz-linux-zen boot/initramfs-linux-zen.img boot/initramfs-linux-zen-fallback.img boot/grub/grub.cfg; do
    [[ -s "${MNT}/${file}" ]] || verify_fail "${file} is missing or empty"
done
for module_dir in "${MNT}"/usr/lib/modules/*/; do
    [[ "$(cat "${module_dir}pkgbase" 2>/dev/null)" == "linux-zen" ]] || continue
    cmp -s "${module_dir}vmlinuz" "${MNT}/boot/vmlinuz-linux-zen" || verify_fail "the kernel reads back differently"
done
grep -q "${ROOT_UUID}" "${MNT}/boot/grub/grub.cfg" || verify_fail "the boot menu does not point at this disk"
if [[ "${MODE}" == "full-disk" ]]; then
    [[ -s "${MNT}/boot/efi/EFI/BOOT/BOOTX64.EFI" ]] || verify_fail "the UEFI boot file is missing"
fi
if [[ "${ROOT_FS}" == "btrfs" ]]; then
    btrfs scrub start -B "${MNT}" || verify_fail "the file system check found damaged data"
fi
sync

cleanup_mnt
trap - EXIT

echo "[6/6] Closure OS Arch Linux Minimal installation complete! Remove USB media and reboot."
