#!/usr/bin/env bash
# Closure OS — Arch Linux Minimal First-Boot Initializer
# Safely creates default live user (with Arch `autologin` + `wheel` + `sshusers` groups),
# configures OpenSSH drop-in Include, generates SSH host keys, and sets deterministic shell prompt.
set -euo pipefail

groupadd -f sshusers
groupadd -f autologin

if ! id -u closure >/dev/null 2>&1; then
    useradd -m -s /bin/bash -G wheel,autologin,audio,video,storage,optical,rfkill,sshusers closure
else
    usermod -aG wheel,autologin,audio,video,storage,optical,rfkill,sshusers closure
fi

echo "closure:closure" | chpasswd
echo "root:closure" | chpasswd

# Ensure deterministic root prompt for serial console diagnostics & QEMU E2E
cat > /root/.bashrc <<'EOF'
export PS1='root@closure-os:\w# '
EOF

# Populate default desktop & Proton prefix directories for live user
mkdir -p /home/closure/.config/i3 \
         /home/closure/.config/alacritty \
         /home/closure/.local/share/closure/proton-prefixes/default/pfx
cp -n /etc/closure-os/i3/config /home/closure/.config/i3/config || true
cp -n /etc/closure-os/alacritty/alacritty.toml /home/closure/.config/alacritty/alacritty.toml || true
chown -R closure:closure /home/closure

# Ensure Arch /etc/ssh/sshd_config loads our hardened drop-in before first sshd start
if [[ -f /etc/ssh/sshd_config ]] && ! grep -Eq '^Include[[:space:]]+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config; then
    sed -i '1i Include /etc/ssh/sshd_config.d/*.conf' /etc/ssh/sshd_config
fi
ssh-keygen -A >/dev/null 2>&1 || true

# Refresh MIME associations for integrated Proton .exe/.msi handler & Control Hub desktop entries
update-desktop-database /usr/share/applications 2>/dev/null || true

mkdir -p /var/lib/closure-os
touch /var/lib/closure-os/.initialized
