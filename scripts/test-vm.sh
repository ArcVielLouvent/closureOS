#!/usr/bin/env bash
# Closure OS — boot-test the ISO in QEMU at 1366x768 (IdeaPad 330-14AST screen resolution).
#   scripts/test-vm.sh [path/to/closure-os.iso] [--bios] [--e2e-autologin] [--no-kvm]
# UEFI uses OVMF when available (edk2-ovmf / ovmf); --bios forces SeaBIOS + Syslinux.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

ISO=""
BIOS=0
AUTOLOGIN=0
KVM=1
for arg in "$@"; do
    case "${arg}" in
        --bios) BIOS=1 ;;
        --e2e-autologin) AUTOLOGIN=1 ;;
        --no-kvm) KVM=0 ;;
        -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
        *.iso) ISO="${arg}" ;;
        *) echo "Unknown argument: ${arg}" >&2; exit 2 ;;
    esac
done

if [[ -z "${ISO}" ]]; then
    ISO="$(ls -1t "${REPO_ROOT}"/dist/closure-os-*.iso 2>/dev/null | head -n1 || true)"
fi
[[ -n "${ISO}" && -f "${ISO}" ]] || { echo "ISO not found. Build it first: sudo build/build-iso.sh" >&2; exit 1; }
command -v qemu-system-x86_64 >/dev/null 2>&1 || { echo "qemu-system-x86_64 is not installed." >&2; exit 1; }

# shellcheck disable=SC2054
QEMU_ARGS=(
    -m 4096
    -smp 2
    -machine q35
    -cpu max
    -device "virtio-vga,xres=1366,yres=768"
    -display "${QEMU_DISPLAY:-gtk}"
    -device qemu-xhci -device usb-tablet -device usb-kbd
    -audiodev none,id=snd0 -device intel-hda -device hda-duplex,audiodev=snd0
    -netdev user,id=n0 -device virtio-net-pci,netdev=n0
    -drive "file=${ISO},media=cdrom,readonly=on"
    -boot d
)

if [[ "${KVM}" -eq 1 && -w /dev/kvm ]]; then
    QEMU_ARGS+=(-enable-kvm)
else
    echo "[test-vm] KVM unavailable or disabled — using TCG emulation (slow)." >&2
fi

if [[ "${BIOS}" -eq 0 ]]; then
    OVMF=""
    for cand in /usr/share/edk2/x64/OVMF_CODE.4m.fd /usr/share/edk2/x64/OVMF_CODE.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/ovmf/OVMF.fd /usr/share/qemu/OVMF.fd; do
        [[ -f "${cand}" ]] && { OVMF="${cand}"; break; }
    done
    if [[ -n "${OVMF}" ]]; then
        QEMU_ARGS+=(-drive "if=pflash,format=raw,readonly=on,file=${OVMF}")
    else
        echo "[test-vm] OVMF not found — boot BIOS (Syslinux)." >&2
    fi
fi

if [[ "${AUTOLOGIN}" -eq 1 ]]; then
    echo "[test-vm] --e2e-autologin: add 'closure.autologin=1' to the kernel line in the boot menu (press e)." >&2
fi

echo "[test-vm] ${ISO}"
exec qemu-system-x86_64 "${QEMU_ARGS[@]}"
