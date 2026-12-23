#!/usr/bin/env bash
# shellcheck disable=SC2034
# Closure OS — archiso profile. build/build-iso.sh fills in the @...@ placeholders.
iso_name="closure-os"
iso_label="CLOSURE_OS_1_0"
iso_publisher="Closure OS <https://github.com/ArcVielLouvent/closureOS>"
iso_application="Closure OS @CLOSURE_VERSION@ (PRTS-Crimson) — Arch Linux Minimal"
iso_version="@CLOSURE_VERSION@"
install_dir="arch"
buildmodes=('iso')
bootmodes=('bios.syslinux' 'uefi.grub')
arch="x86_64"
pacman_conf="pacman.conf"
airootfs_image_type="squashfs"
airootfs_image_tool_options=@SQUASHFS_OPTS@
bootstrap_tarball_compression=('zstd' '-c' '-T0' '--auto-threads=logical' '--long' '-19')
file_permissions=(
  ["/etc/sudoers.d/closure"]="0:0:440"
  ["/usr/libexec/closure-os/firstboot-init.sh"]="0:0:755"
  ["/usr/libexec/closure-os/heal_core.sh"]="0:0:755"
  ["/usr/libexec/closure-os/proton-binfmt-exec"]="0:0:755"
  ["/usr/libexec/closure-os/closure-firewall-helper"]="0:0:755"
  ["/usr/lib/closure-os/ui/closure_launcher.py"]="0:0:755"
  ["/usr/lib/closure-os/auth/closure_auth_check.py"]="0:0:755"
  ["/usr/local/bin/install-closure-os"]="0:0:755"
  ["/usr/local/bin/closure-installer-gui"]="0:0:755"
  ["/usr/local/bin/closure-ws"]="0:0:755"
  ["/usr/local/bin/closure-proton"]="0:0:755"
  ["/usr/local/bin/closure-proton-update"]="0:0:755"
  ["/usr/local/bin/closure-install-proton"]="0:0:755"
  ["/usr/local/bin/closure-mode"]="0:0:755"
  ["/usr/local/bin/closure-mcp"]="0:0:755"
  ["/etc/xdg/labwc/autostart"]="0:0:755"
  ["/etc/xdg/quickshell/prts/scripts/sysinfo.sh"]="0:0:755"
  ["/opt/closure-os/tests/guest_e2e_suite.py"]="0:0:755"
)
