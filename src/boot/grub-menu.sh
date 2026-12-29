#!/usr/bin/env bash
# Closure OS — the boot menu. Prints one section of grub.cfg; called by /etc/grub.d/*_closure_*.
#
#   grub-menu.sh theme|closure|systems|power
#
# Inputs (grub-mkconfig exports the GRUB_* ones; the rest are probed when not given):
#   CLOSURE_ROOT_UUID  CLOSURE_ROOTFLAGS  CLOSURE_BOOTDIR  CLOSURE_ESP_UUID  CLOSURE_FS
set -euo pipefail

VERSION="$(cat "${CLOSURE_VERSION_FILE:-/usr/lib/closure-os/VERSION}" 2>/dev/null || true)"
ROOT_UUID="${CLOSURE_ROOT_UUID:-${GRUB_DEVICE_UUID:-}}"
FS="${CLOSURE_FS:-${GRUB_FS:-$(grub-probe --target=fs / 2>/dev/null || echo btrfs)}}"
if [[ -n "${CLOSURE_BOOTDIR:-}" ]]; then
    BOOTDIR="${CLOSURE_BOOTDIR}"
else
    BOOTDIR="$(grub-mkrelpath /boot)"
fi
if [[ -n "${CLOSURE_ROOTFLAGS+x}" ]]; then
    ROOTFLAGS="${CLOSURE_ROOTFLAGS}"
elif [[ "${FS}" == "btrfs" ]]; then
    subvol="$(grub-mkrelpath /)"
    ROOTFLAGS="rootflags=subvol=${subvol#/}"
else
    ROOTFLAGS=""
fi
ESP_UUID="${CLOSURE_ESP_UUID:-$(grub-probe --target=fs_uuid /boot/efi 2>/dev/null || true)}"
CMDLINE="${GRUB_CMDLINE_LINUX:-}"
QUIET="${GRUB_CMDLINE_LINUX_DEFAULT:-quiet splash}"
BOOTFS="${CLOSURE_BOOT_ROOT:-/boot}"  # where the kernels are on the running system

need_root() {
    [[ -n "${ROOT_UUID}" ]] || { echo "grub-menu: no root filesystem UUID" >&2; exit 1; }
}

theme() {
    need_root
    cat <<EOF
# Closure OS theme: one of three artworks, never the same twice in a row
insmod part_gpt
insmod part_msdos
insmod fat
insmod ${FS}
insmod png
insmod all_video
insmod gfxterm
insmod gfxmenu
insmod regexp
insmod datehook
insmod loadenv
search --no-floppy --fs-uuid --set=closure_boot ${ROOT_UUID}
EOF
    if [[ -n "${ESP_UUID}" ]]; then
        cat <<EOF
search --no-floppy --fs-uuid --set=closure_esp ${ESP_UUID}
# submenus only see exported variables
export closure_esp
EOF
    fi
    cat <<EOF
set closure_theme=veil
if [ -n "\$closure_esp" ]; then
    if [ -f (\$closure_esp)/EFI/closure/grubenv ]; then
        load_env -f (\$closure_esp)/EFI/closure/grubenv closure_theme
    fi
fi
# GRUB has no random numbers: the clock decides which of the other two comes next
set closure_pick=b
if regexp '[02468]\$' "\$SECOND"; then set closure_pick=a; fi
if [ "\$closure_theme" = amiya ]; then
    if [ "\$closure_pick" = a ]; then set closure_theme=ember; else set closure_theme=veil; fi
elif [ "\$closure_theme" = ember ]; then
    if [ "\$closure_pick" = a ]; then set closure_theme=veil; else set closure_theme=amiya; fi
else
    if [ "\$closure_pick" = a ]; then set closure_theme=amiya; else set closure_theme=ember; fi
fi
if [ -n "\$closure_esp" ]; then
    if [ -f (\$closure_esp)/EFI/closure/grubenv ]; then
        save_env -f (\$closure_esp)/EFI/closure/grubenv closure_theme
    fi
fi
# remembers which entry was started, readable from any computer on the ESP
function closure_mark {
    if [ -n "\$closure_esp" ]; then
        if [ -f (\$closure_esp)/EFI/closure/grubenv ]; then
            set closure_last="\$1"
            save_env -f (\$closure_esp)/EFI/closure/grubenv closure_last
        fi
    fi
}
loadfont (\$closure_boot)${BOOTDIR}/grub/themes/closure/fonts/jbm-regular14.pf2
loadfont (\$closure_boot)${BOOTDIR}/grub/themes/closure/fonts/jbm-regular15.pf2
loadfont (\$closure_boot)${BOOTDIR}/grub/themes/closure/fonts/jbm-bold15.pf2
# A theme is only drawn by gfxterm, and gfxterm only starts once a font is loaded.
if [ -z "\$gfxmode" ]; then set gfxmode=1366x768,1280x720,auto; fi
terminal_output gfxterm
set theme=(\$closure_boot)${BOOTDIR}/grub/themes/closure/\$closure_theme/theme.txt
export theme
set timeout_style=menu
set timeout=-1
EOF
}

entry() { # entry ID TITLE CLASS KERNEL INITRD "KERNEL OPTIONS" [gfxpayload]
    local id="$1" title="$2" class="$3" kernel="$4" initrd="$5" options="$6" payload="${7:-keep}"
    cat <<EOF
menuentry "${title}" --class ${class} --id ${id} {
    closure_mark ${id}
    load_video
    set gfxpayload=${payload}
    insmod gzio
    insmod part_gpt
    insmod part_msdos
    insmod ${FS}
    search --no-floppy --fs-uuid --set=root ${ROOT_UUID}
    echo "Loading ${title} ..."
    linux ${BOOTDIR}/${kernel} root=UUID=${ROOT_UUID} rw ${ROOTFLAGS} ${CMDLINE} ${options}
    initrd ${BOOTDIR}/${initrd}
}
EOF
}

closure() {
    need_root
    local name="Closure OS${VERSION:+ ${VERSION}}"
    entry closure "${name}" closure vmlinuz-linux-zen initramfs-linux-zen.img "${QUIET}"
    echo 'submenu "Closure OS Recovery" --class recovery --id closure-recovery {'
    local verbose="nosplash plymouth.enable=0 systemd.show_status=1 loglevel=6"
    entry closure-verbose "Verbose boot" recovery vmlinuz-linux-zen initramfs-linux-zen.img \
        "${verbose}"
    entry closure-safe "Safe graphics" recovery vmlinuz-linux-zen \
        "$(fallback zen)" "nomodeset ${verbose}" 1024x768x32,1024x768,auto
    entry closure-usb "USB enclosure fix" recovery vmlinuz-linux-zen \
        "$(fallback zen)" "module_blacklist=uas ${verbose}"
    if [[ -f "${BOOTFS}/vmlinuz-linux-lts" ]]; then
        entry closure-lts "LTS kernel" recovery vmlinuz-linux-lts initramfs-linux-lts.img "${QUIET}"
        entry closure-radeon "Old Radeon GPU" recovery vmlinuz-linux-lts \
            initramfs-linux-lts.img \
            "radeon.si_support=0 radeon.cik_support=0 amdgpu.si_support=1 amdgpu.cik_support=1 ${QUIET}"
    fi
    entry closure-console "Text console" recovery vmlinuz-linux-zen initramfs-linux-zen.img \
        "systemd.unit=multi-user.target ${verbose}"
    echo '}'
}

fallback() { # the image with every driver, when it was built
    if [[ -f "${BOOTFS}/initramfs-linux-$1-fallback.img" ]]; then
        echo "initramfs-linux-$1-fallback.img"
    else
        echo "initramfs-linux-$1.img"
    fi
}

systems() {
    cat <<EOF
# Other operating systems, looked up at every boot: this disk moves between computers
insmod part_gpt
insmod part_msdos
insmod fat
insmod ntfs
insmod chain
insmod regexp
# Fast-boot firmware may leave other disks unopened; open them all so Windows is not missed.
if [ "\$grub_platform" = efi ]; then
    if [ -f "\$prefix/\$grub_cpu-efi/connectefi.mod" ]; then
        insmod connectefi
        connectefi pciroot
    fi
fi
if [ "\$grub_platform" = efi ]; then
    set closure_windows=
    for closure_dev in (hd*,gpt*) (hd*,msdos*); do
        if [ -f "\$closure_dev/EFI/Microsoft/Boot/bootmgfw.efi" ]; then
            set closure_title="Windows Boot Manager"
            if [ -n "\$closure_windows" ]; then set closure_title="Windows Boot Manager \$closure_dev"; fi
            set closure_windows=1
            menuentry "\$closure_title" "\$closure_dev" --class windows --class os {
                closure_mark windows
                insmod chain
                regexp --set=closure_root '^\\((.*)\\)\$' "\$2"
                set root="\$closure_root"
                chainloader /EFI/Microsoft/Boot/bootmgfw.efi
            }
        fi
        for closure_vendor in ubuntu fedora debian arch manjaro opensuse Pop_OS linuxmint zorin kali EndeavourOS garuda nobara rocky almalinux; do
            set closure_loader=
            if [ -f "\$closure_dev/EFI/\$closure_vendor/shimx64.efi" ]; then
                set closure_loader=/EFI/\$closure_vendor/shimx64.efi
            elif [ -f "\$closure_dev/EFI/\$closure_vendor/grubx64.efi" ]; then
                set closure_loader=/EFI/\$closure_vendor/grubx64.efi
            fi
            if [ -n "\$closure_loader" ]; then
                menuentry "Linux (\$closure_vendor)" "\$closure_dev" "\$closure_loader" --class linux --class os {
                    closure_mark other-linux
                    insmod chain
                    regexp --set=closure_root '^\\((.*)\\)\$' "\$2"
                    set root="\$closure_root"
                    chainloader "\$3"
                }
            fi
        done
    done
else
    insmod ntldr
    for closure_dev in (hd*,msdos*) (hd*,gpt*); do
        if [ -f "\$closure_dev/bootmgr" ]; then
            menuentry "Windows Boot Manager \$closure_dev" "\$closure_dev" --class windows --class os {
                closure_mark windows
                insmod ntldr
                regexp --set=closure_root '^\\((.*)\\)\$' "\$2"
                set root="\$closure_root"
                ntldr /bootmgr
            }
        fi
    done
fi
# other Linux installations that keep their own grub.cfg (on Btrfs it sits inside the @ subvolume)
insmod btrfs
insmod ext2
for closure_dev in (hd*,gpt*) (hd*,msdos*); do
    # not this system itself, and not a live USB stick (only those carry a loopback.cfg)
    if [ "\$closure_dev" != "(\$closure_boot)" -a ! -f "\$closure_dev/boot/grub/loopback.cfg" ]; then
        for closure_cfg in /@/boot/grub/grub.cfg /boot/grub/grub.cfg /grub/grub.cfg; do
            if [ -f "\$closure_dev\$closure_cfg" ]; then
                set closure_title="Linux on \$closure_dev"
                if [ -f "\$closure_dev/@/usr/lib/closure-os/boot/grub-menu.sh" ]; then
                    set closure_title="Closure OS on \$closure_dev"
                fi
                menuentry "\$closure_title" "\$closure_dev" "\$closure_cfg" --class linux --class os {
                    closure_mark other-linux
                    configfile "\$2\$3"
                }
                break
            fi
        done
    fi
done
EOF
}

power() {
    cat <<'EOF'
if [ "$grub_platform" = efi ]; then
    menuentry "Firmware Settings" --class firmware --id uefi-firmware {
        fwsetup
    }
fi
menuentry "Reboot" --class reboot --id reboot {
    reboot
}
menuentry "Shutdown" --class shutdown --id shutdown {
    halt
}
EOF
}

case "${1:-}" in
    theme) theme ;;
    closure) closure ;;
    systems) systems ;;
    power) power ;;
    *) echo "usage: grub-menu.sh theme|closure|systems|power" >&2; exit 2 ;;
esac
