# Closure OS

**Closure OS** adalah sistem operasi **Dual-Profile (Workstation Desktop + Headless Server OS)** berbasis **Debian Minimal (Linux 6.14+)** yang dirancang ringan untuk perangkat keras terbatas (**Lenovo IdeaPad 330-14AST**: AMD A4-9125 Dual-Core, 8 GB DDR4, Radeon R3, 256 GB SSD), dilengkapi estetika *Pitch Black & Deep Crimson Red*, subsistem pengawas otonom **Cardinal SAO Full-Spectrum Self-Healing**, lapisan kompatibilitas **Proton (GE-Proton / UMU + DXVK + VKD3D-Proton + NTSYNC)**, daemon otomasi **MCP / Tool Calling (`closure-agentd`)** ber-guardrail, serta alur boot **6 Tahap + 1 Autentikasi → Desktop UI**.

---

## Arsitektur Inti

| Lapisan | Komponen Utama | Spesifikasi |
|---|---|---|
| **Lapisan 1: Kernel & Fondasi** | Debian Minimal, Linux 6.14+, `ntsync`, `cgroups v2`, PSI, `zram` (`zstd` 100%) + swapfile, `tcp_bbr` | Minim bloatware, tanpa Snapd/telemetri, profil dual-tuning untuk multitasking 8 GB RAM maupun Server OS |
| **Lapisan 2: Kompatibilitas Windows (Proton-First) & Linux** | **Proton / GE-Proton / UMU-Launcher** (`closure-proton`, `closure-install-proton`), DXVK, VKD3D-Proton, `/dev/ntsync` (`PROTON_USE_NTSYNC=1`), WoW64 fallback | Setiap aplikasi/game Windows berjalan di prefix Proton terisolasi (`~/.local/share/closure/proton-prefixes/<app>` / `STEAM_COMPAT_DATA_PATH`) di dalam `closure-proton.slice` |
| **Lapisan 3: Cardinal SAO (Full-Spectrum Self-Healing)** | Event-driven systemd daemon (`cardinal-sao.service`), PSI, `cgroups v2`, SHA-256 integrity checker, multi-layer recovery (`heal_core.sh`) | Mengawasi & memulihkan **seluruh isi OS**: unit & file inti OS, service Server Mode, widget Desktop UI (Dock/HUD/Companion/Picom), aplikasi Linux natif, serta **prefix Proton secara terisolasi** (bersihkan `wineserver` macet, `.lock` & shader cache DXVK/VKD3D rusak) dengan **whitelist proteksi data belum tersimpan** (VS Code, vim, LibreOffice, dll.) |
| **Lapisan 4: UI, Boot & Karakter** | Plymouth 6-stage + Auth Greeter (Stage 7), i3 tiling WM, Crimson Left Dock, Top-Right Telemetry HUD, Closure & Oktordus Companion | Palet `#000000` / `#0b0b0b`, aksen `#e60026` / `#ff1a3c`, teks `#ffffff`, logo resmi Closure di taskbar & seluruh sistem |
| **Lapisan 5: MCP & Tool Calling (`closure-agentd`)** | MCP `2024-11-05` JSON-RPC 2.0 (`stdio`, UNIX socket `/run/closure-agentd/mcp.sock`, loopback HTTP `127.0.0.1:7878`) | Tool standar ber-JSON Schema (`cardinal.heal`, `proton.probe`, `mode.switch`, dll.), `PolicyGuardrail` blokir shell injection & proteksi editor unsaved-data, dry-run, audit JSONL |
| **Lapisan 6: Dual-Profile Server OS (`closure-mode`)** | Switcher `closure-mode desktop|server`, `multi-user.target`, `99-closure-server-sysctl.conf` (TCP BBR + `fq` + `vm.swappiness=10`), OpenSSH hardened, `nftables` default-deny, `tlp-server.conf` | Mematikan GUI/Bluetooth untuk konsumsi RAM minimal, koneksi NIC/USB 24/7 tanpa sleep, firewall & SSH key-only siap produksi |

---

## Penggunaan Cepat Proton, Self-Healing, MCP, & Server OS Mode

```bash
# 1. Pasang GE-Proton terbaru secara one-click & jalankan aplikasi Windows dalam prefix terisolasi
sudo closure-install-proton
closure-proton --probe
closure-proton --prefix game-a /path/to/app.exe

# 2. Pindah ke Headless Server OS Mode (BBR + OpenSSH Hardened + nftables) atau kembali ke Desktop
sudo closure-mode status --json
sudo closure-mode server --json
sudo closure-mode desktop --json

# 3. Sambungkan AI Agent lokal ke Closure OS via MCP stdio / cek loopback daemon
closure-mcp
curl http://127.0.0.1:7878/health
```

---

## Struktur Repositori

```text
closureOS/
├── assets/                   # Logo resmi Closure (SVG), background, & sprite Closure/Oktordus
├── build/                    # packages.list, build-iso.sh (hybrid BIOS+UEFI), install-closure-os.sh
├── config/
│   ├── automation/           # policy.json (guardrail allowlist/denylist & unsaved-data whitelist)
│   ├── i3/, picom/, rofi/, alacritty/, lightdm/
│   ├── server/               # sshd_config.d/99-closure-hardening.conf & nftables-closure.conf
│   ├── systemd/              # cardinal-sao.service, closure-agentd.service, & cgroups v2 slices (apps/services/proton)
│   └── system/               # tlp.conf, tlp-server.conf, sysctl desktop & server, PipeWire, BlueZ, zram
├── os-release/               # Identitas OS (/etc/os-release)
├── plymouth/closure-boot/    # Tema Plymouth 6 tahap + animasi shutdown
├── scripts/                  # generate_assets.py, telemetry_monitor.sh, telemetry_report.py
├── src/
│   ├── automation/           # MCP Server (closure-agentd), PolicyGuardrail, & Tool Executors
│   ├── cardinal/             # Daemon Cardinal SAO Full-Spectrum Self-Healing (OS + UI + Apps + Server + Proton)
│   ├── compat/               # Proton-first runner (closure_proton_runner.py), GE-Proton installer, Control Hub
│   ├── server/               # closure_mode.py (Dual-Profile Desktop <-> Server OS Switcher)
│   ├── auth/                 # Stage 7 Authentication Greeter (GTK3 + PAM)
│   └── ui/                   # Left Crimson Dock, Top-Right HUD, System Monitor, Companion Closure & Oktordus
└── tests/
    ├── unit/                 # Unit & contract test Cardinal full-spectrum, Proton, aset, MCP guardrail, & Server OS
    └── e2e/                  # 10-fase Full E2E test di dalam QEMU (Boot → Auth → UI → Apps → Proton → HW → Full Self-Heal → Stress → MCP → Server Mode → Shutdown)
```
