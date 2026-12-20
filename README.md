# Closure OS

**Closure OS** adalah sistem operasi **Dual-Profile (Workstation Desktop + Headless Server OS)** berbasis **Debian Minimal (Linux 6.14+)** yang dirancang ringan untuk perangkat keras terbatas (**Lenovo IdeaPad 330-14AST**: AMD A4-9125 Dual-Core, 8 GB DDR4, Radeon R3, 256 GB SSD), dilengkapi estetika *Pitch Black & Deep Crimson Red*, subsistem pengawas otonom **Cardinal SAO**, lapisan kompatibilitas **Wine/Proton + DXVK/VKD3D-Proton + NTSYNC**, daemon otomasi **MCP / Tool Calling (`closure-agentd`)** ber-guardrail, serta alur boot **6 Tahap + 1 Autentikasi → Desktop UI**.

---

## Arsitektur Inti

| Lapisan | Komponen Utama | Spesifikasi |
|---|---|---|
| **Lapisan 1: Kernel & Fondasi** | Debian Minimal, Linux 6.14+, `ntsync`, `cgroups v2`, PSI, `zram` (`zstd` 100%) + swapfile, `tcp_bbr` | Minim bloatware, tanpa Snapd/telemetri, profil dual-tuning untuk multitasking 8 GB RAM maupun Server OS |
| **Lapisan 2: Kompatibilitas Windows & Linux** | Wine (WoW64), DXVK, VKD3D-Proton, `/dev/ntsync` + fallback `fsync/esync`, prefix terisolasi | Menjalankan aplikasi Linux natif dan aplikasi Windows (`.exe`) dalam prefix terpisah |
| **Lapisan 3: Cardinal SAO (Terkunci)** | Event-driven systemd daemon (`cardinal-sao.service`), PSI, `cgroups v2`, integrity checker, self-healing inti | Mengawasi & memulihkan **sistem utama saja** secara otonom. **Nol interferensi / nol auto-recovery** pada runtime Wine/Proton |
| **Lapisan 4: UI, Boot & Karakter** | Plymouth 6-stage + Auth Greeter (Stage 7), i3 tiling WM, Crimson Left Dock, Top-Right Telemetry HUD, Closure & Oktordus Companion | Palet `#000000` / `#0b0b0b`, aksen `#e60026` / `#ff1a3c`, teks `#ffffff`, logo resmi Closure di taskbar & seluruh sistem |
| **Lapisan 5: MCP & Tool Calling (`closure-agentd`)** | MCP `2024-11-05` JSON-RPC 2.0 (`stdio`, UNIX socket `/run/closure-agentd/mcp.sock`, loopback HTTP `127.0.0.1:7878`) | 11 tool standar ber-JSON Schema, `PolicyGuardrail` allowlist/denylist, blokir shell injection & Wine tamper, dry-run, audit JSONL |
| **Lapisan 6: Dual-Profile Server OS (`closure-mode`)** | Switcher `closure-mode desktop|server`, `multi-user.target`, `99-closure-server-sysctl.conf` (TCP BBR + `fq` + `vm.swappiness=10`), OpenSSH hardened, `nftables` default-deny, `tlp-server.conf` | Mematikan GUI/Bluetooth untuk konsumsi RAM minimal, koneksi NIC/USB 24/7 tanpa sleep, firewall & SSH key-only siap produksi |

---

## Penggunaan Cepat Tool Calling (MCP) & Server OS Mode

```bash
# 1. Cek mode aktif dan pindah ke Headless Server OS Mode (BBR + OpenSSH Hardened + nftables)
sudo closure-mode status --json
sudo closure-mode server --json

# 2. Kembali ke Workstation Desktop Mode (LightDM + i3 + PipeWire + Bluetooth)
sudo closure-mode desktop --json

# 3. Sambungkan AI Agent lokal ke Closure OS via MCP stdio
closure-mcp

# 4. Cek kesehatan daemon lokal (loopback-only)
curl http://127.0.0.1:7878/health
```

---

## Alur Boot 6 Tahap + 1 Autentikasi → Desktop UI

1. **Stage 01 — Init Slash (`01_init_slash`)**: Inisialisasi garis slash merah diagonal di dalam penanda kompas di atas latar hitam pekat (`#000000`).
2. **Stage 02 — Init Emblem (`02_init_emblem`)**: Pembentukan emblem sudut tajam merah crimson dengan aksen chevron putih di pusat layar.
3. **Stage 03 — Loading Bar (`03_loading_bar`)**: Emblem aktif di atas bilah progres horizontal putih-merah mengikuti progres inisialisasi `systemd`.
4. **Stage 04 — Reveal Starburst (`04_reveal_starburst`)**: Ledakan pecahan geometris merah crimson menyebar radial dari pusat layar dengan segitiga aksen putih.
5. **Stage 05 — Reveal Wide (`05_reveal_wide`)**: Sapuan bilah geometris merah melebar secara horizontal menuju tepi layar.
6. **Stage 06 — Desktop Frame Handoff (`06_handoff_desktop`)**: Transisi bingkai geometris merah & siluet jendela desktop menuju Display Manager.
7. **Stage 07 — Authentication / Lock Screen (`07_authentication`)**: Layar login/kunci PAM minimalis dengan latar terpisah `assets/bg/auth-geometric-red.png` (wireframe low-poly merah-hitam) dan logo Closure, lalu masuk mulus ke **Desktop UI**.

*(GRUB juga menyediakan opsi boot langsung ke **Headless Server Mode (`systemd.unit=multi-user.target`)** tanpa menjalankan server grafis.)*

---

## Struktur Repositori

```text
closureOS/
├── assets/                   # Logo resmi Closure (SVG), background, & sprite Closure/Oktordus
├── build/                    # packages.list, build-iso.sh (hybrid BIOS+UEFI), install-closure-os.sh
├── config/
│   ├── automation/           # policy.json (guardrail allowlist/denylist MCP)
│   ├── i3/, picom/, rofi/, alacritty/, lightdm/
│   ├── server/               # sshd_config.d/99-closure-hardening.conf & nftables-closure.conf
│   ├── systemd/              # cardinal-sao.service, closure-agentd.service, & cgroups v2 slices
│   └── system/               # tlp.conf, tlp-server.conf, 99-closure-sysctl.conf, 99-closure-server-sysctl.conf, PipeWire, BlueZ, zram
├── os-release/               # Identitas OS (/etc/os-release)
├── plymouth/closure-boot/    # Tema Plymouth 6 tahap + animasi shutdown
├── scripts/                  # generate_assets.py, telemetry_monitor.sh, telemetry_report.py
├── src/
│   ├── automation/           # MCP Server (closure-agentd), PolicyGuardrail, & 11 Tool Executors
│   ├── cardinal/             # Daemon Cardinal SAO (State Observer, Integrity, Containment, Recovery)
│   ├── server/               # closure_mode.py (Dual-Profile Desktop <-> Server OS Switcher)
│   ├── auth/                 # Stage 7 Authentication Greeter (GTK3 + PAM)
│   ├── compat/               # Wine/Proton isolated prefix runner & Closure App Hub
│   └── ui/                   # Left Crimson Dock, Top-Right HUD, System Monitor, Companion Closure & Oktordus
└── tests/
    ├── unit/                 # Unit & contract test Cardinal, aset, MCP guardrail, & Server OS configs
    └── e2e/                  # 10-fase Full E2E test di dalam QEMU (Boot → Auth → UI → Apps → HW → Stress → MCP → Server Mode → Shutdown)
```
