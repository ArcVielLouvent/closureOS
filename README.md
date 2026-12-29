# Closure OS

**Closure OS** is a dual-profile (**Workstation Desktop + Headless Server**) operating system built on **Arch Linux Minimal** (`linux-zen` 6.14+, `[multilib]`), designed to stay light and stable on limited hardware (**Lenovo IdeaPad 330-14AST**: AMD A4-9125 dual-core, 8 GB DDR4, Radeon R3 / Mesa RADV Vulkan, SATA SSD). It combines a *pitch black and deep crimson* **PRTS-Crimson** identity on **labwc + Quickshell (Wayland)**, a 7-tab zero-terminal admin GUI (with unrestricted `Alacritty` / `wheel` access), OS-level Proton with independent updates, the **Cardinal SAO** supervisor, the `closure-agentd` MCP daemon, and a five-phase boot flow: **Init → Loading → Reveal → Authentication → Desktop UI**.

## Core architecture

| Layer | Main components | Notes |
|---|---|---|
| 1. Kernel and foundation | Arch Linux Minimal, `linux-zen`, `amd-ucode`, `ntsync`, cgroups v2, PSI, `zram-generator` (zstd) + 6 GB swapfile, `tcp_bbr`, `binfmt_misc`, archiso | No Snapd, no telemetry, separate desktop and server memory tuning |
| 2. Proton subsystem | `binfmt_misc` PE handler, `.exe`/`.msi` MIME, `closure-proton-update` (atomic slots and rollback), Mesa RADV, Wine | Isolated prefixes; Proton updates are separate from `pacman -Syu` |
| 3. Cardinal SAO | `cardinal-sao.service`, PSI, cgroups v2 freeze (Gaming Mode), SHA-256 integrity, `pacman -Qkk`, dunst notifications | Recovers core OS units, files, packages, desktop UI and Linux apps (unsaved-data whitelist). **Wine/Proton is never recovered or reset**, only contained |
| 4. PRTS-Crimson UI | GRUB theme, Plymouth, SDDM (Qt6), labwc (10 px gap, edge snapping), Quickshell (dock, HUD, workspaces 0-4, Closure companion, `>_` launcher), swaybg, swaylock, Control Hub, GTK3 installer, 9-profile Chrome | Daily tasks are GUI-driven |
| 5. MCP and tool calling | MCP `2024-11-05` JSON-RPC 2.0 over stdio, UNIX socket and loopback `127.0.0.1:7878` | Policy guardrail and JSONL audit (applies to AI/MCP only) |
| 6. Server profile | `closure-mode desktop|server`, BBR + fq, hardened OpenSSH, default-deny nftables | GUI and Bluetooth off in server mode |

## Quick start

```bash
# Run a Windows program
./MyWindowsApp.exe
closure-proton --prefix app-a /path/to/MyWindowsApp.exe

# Proton updates and rollback
closure-proton-update status
sudo closure-proton-update update
sudo closure-proton-update rollback

# Control Hub and graphical installer
python3 /usr/lib/closure-os/compat/closure_app_hub.py
closure-installer-gui

# Desktop <-> server
sudo closure-mode server --json
sudo closure-mode desktop --json

# Build and test the ISO (uses an archlinux:latest container on Ubuntu CI)
sudo ./build/build-iso.sh
scripts/test-vm.sh

# Install
sudo install-closure-os /dev/sdX                                    # full disk
sudo install-closure-os --mode partition --efi /dev/sda1 /dev/sda5  # one partition (dual boot)

# Local AI agent over MCP stdio
closure-mcp
```

## Repository layout

```
assets/        wallpapers, sprites (Act I-III), icons, boot animation (video + frames), source sheet and design references
themes/        grub-, plymouth-, sddm-, labwc-prts-crimson
shell/         Quickshell (/etc/xdg/quickshell/prts): shell.qml, Theme.qml, modules/, scripts/
installer/     install-closure-os.sh (full disk and partition only)
archiso/       profiledef.sh, packages.x86_64, grub/, syslinux/, airootfs/ (overlay)
scripts/       prepare-assets.py, test-vm.sh
src/, config/  Cardinal SAO, MCP, server mode, Proton, Control Hub, system configuration
```

Regenerate assets (needs `python-pillow`, `python-numpy`, optionally `python-scipy`): `python3 scripts/prepare-assets.py --all`.

## Keyboard shortcuts

`Super+Return` terminal · `Super+Space` command palette · `Super+0..4` workspace · `Super+Shift+0..4` move window ·
`Super+arrows` snap · `Super+Q` close · `Super+L` lock · `Super+Esc` power menu. Live ISO login: user `closure`, password `closure`.
