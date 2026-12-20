# Closure OS

**Closure OS** adalah sistem operasi **Dual-Profile (Workstation Desktop + Headless Server OS)** berbasis **Debian Minimal (Linux 6.14+)** yang dirancang untuk perangkat keras terbatas (**Lenovo IdeaPad 330-14AST**: AMD A4-9125 Dual-Core, 8 GB DDR4, Radeon R3, 256 GB SSD), dengan estetika *Pitch Black & Deep Crimson Red*, **pengalaman minim terminal (Zero-Terminal Admin GUI)**, subsistem **Proton terintegrasi langsung ke OS dengan pembaruan independen**, pengawas **Cardinal SAO Full-Spectrum Self-Healing**, daemon otomasi **MCP / Tool Calling (`closure-agentd`)**, serta alur boot **6 Tahap + 1 Autentikasi → Desktop UI**.

---

## Arsitektur Inti

| Lapisan | Komponen Utama | Spesifikasi |
|---|---|---|
| **Lapisan 1: Kernel & Fondasi** | Debian Minimal, Linux 6.14+, `ntsync`, `cgroups v2`, PSI, **`systemd-zram-generator`** (`zstd` 100%) + swapfile, `tcp_bbr`, `binfmt_misc`, `udisks2`/`gvfs` | Bebas bloatware (tanpa Snapd/telemetri), USB auto-mount, dual-tuning Desktop 8 GB RAM & Server OS |
| **Lapisan 2: Subsistem Proton Terintegrasi OS (Update Terpisah)** | **`binfmt_misc` (`MZ` PE handler)** + MIME `.exe`/`.msi` + `/var/lib/closure-os/proton/active` + **`closure-proton-update`** (timer mingguan + atomic slot & rollback) | Proton menyatu sebagai subsistem OS (`.exe` jalan langsung di prefix terisolasi `STEAM_COMPAT_DATA_PATH/pfx` dengan DXVK/VKD3D-Proton/NTSYNC), namun **pembaruan Proton sepenuhnya terpisah dari pembaruan OS (`apt`)** |
| **Lapisan 3: Cardinal SAO (Full-Spectrum Self-Healing)** | `cardinal-sao.service`, PSI, `cgroups v2` (`cgroup.freeze` Gaming Mode), SHA-256 integrity, `dpkg` package healer, `dunst` visual alerts | Mengawasi & memulihkan **seluruh isi OS**: unit & file inti OS, paket Debian (`dpkg`), service Server Mode, widget Desktop UI, aplikasi Linux natif (dengan **unsaved-data whitelist** untuk VS Code/vim/LibreOffice), dan **prefix Proton secara terisolasi** |
| **Lapisan 4: UI & Zero-Terminal Admin GUI** | Plymouth 6-stage + Stage 7 Auth Greeter, i3 tiling WM, **Top Bar Workspace `0–4`**, Left Crimson Dock, Top-Right HUD, **4-Category Rofi (`>_`)**, **7-Tab One-Stop Control Hub**, **GTK3 Graphical SSD Installer**, `lxpolkit` + Polkit policy, `blueman`, `pavucontrol`, `arandr`, `nm-connection-editor`, `brightnessctl`, Dunst, Closure (Act I–III) & Oktordus | Semua tugas harian (Wi-Fi, Bluetooth, Audio, Brightness, Monitor, Task & Service Manager, App Store/Paket, Proton Prefix & Update, USB Mount/Eject, Install OS ke SSD, Firewall & SSH Key) dikendalikan lewat GUI grafis tanpa wajib mengetik terminal; dilengkapi **9-Profile Chrome Memory Saver** otomatis |
| **Lapisan 5: MCP & Tool Calling (`closure-agentd`)** | MCP `2024-11-05` JSON-RPC 2.0 (`stdio`, UNIX socket, loopback `127.0.0.1:7878`) | Tool standar ber-JSON Schema (`cardinal.heal`, `cardinal.gaming_mode`, `proton.probe`, `proton.update_status`, `mode.switch`, dll.), `PolicyGuardrail` & audit JSONL |
| **Lapisan 6: Dual-Profile Server OS (`closure-mode`)** | Switcher `closure-mode desktop|server`, `multi-user.target`, TCP BBR + `fq`, `vm.swappiness=10`, OpenSSH hardened, `nftables` default-deny + `closure-firewall-helper` (memblokir eksposur port 7878), `tlp-server.conf` | Mematikan GUI/Bluetooth di mode server, NIC/USB 24/7 tanpa sleep, firewall & SSH key-only siap produksi |

---

## Penggunaan Cepat

```bash
# 1. Jalankan .exe langsung (otomatis ditangani binfmt_misc Proton) atau via CLI:
./MyWindowsApp.exe
closure-proton --prefix app-a /path/to/MyWindowsApp.exe

# 2. Pembaruan Proton independen (tidak menyentuh paket OS) & rollback instan:
closure-proton-update status
closure-proton-update check
sudo closure-proton-update update
sudo closure-proton-update rollback

# 3. Buka 7-Tab Zero-Terminal Control Hub atau Graphical SSD Installer:
python3 /usr/lib/closure-os/compat/closure_app_hub.py
closure-installer-gui

# 4. Switch Desktop Workstation <-> Headless Server OS Mode:
sudo closure-mode server --json
sudo closure-mode desktop --json

# 5. Hubungkan AI Agent lokal via MCP stdio:
closure-mcp
```
