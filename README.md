# Closure OS

**Closure OS** adalah sistem operasi workstation kustom berbasis **Debian Minimal (Linux 6.14+)** yang dirancang khusus untuk perangkat keras terbatas (**Lenovo IdeaPad 330-14AST**: AMD A4-9125 Dual-Core, 8 GB DDR4, Radeon R3, 256 GB SSD) dengan estetika *Pitch Black & Deep Crimson Red*, subsistem pengawas otonom **Cardinal SAO**, lapisan kompatibilitas **Wine/Proton + DXVK/VKD3D-Proton + NTSYNC**, dan alur boot **6 Tahap + 1 Autentikasi → Desktop UI**.

---

## Arsitektur Inti

| Lapisan | Komponen Utama | Spesifikasi |
|---|---|---|
| **Lapisan 1: Kernel & Fondasi** | Debian Minimal, Linux 6.14+, `ntsync`, `cgroups v2`, PSI, `zram` (`zstd` 100%) + swapfile | Minim bloatware, tanpa Snapd/telemetri, optimasi anti-freeze untuk 9 profil browser + IDE |
| **Lapisan 2: Kompatibilitas Windows & Linux** | Wine (WoW64), DXVK, VKD3D-Proton, `/dev/ntsync` + fallback `fsync/esync`, prefix terisolasi | Menjalankan aplikasi Linux natif dan aplikasi Windows (`.exe`) dalam prefix terpisah |
| **Lapisan 3: Cardinal SAO (Terkunci)** | Event-driven systemd daemon (`cardinal-sao.service`), PSI, cgroups v2, integrity checker, self-healing inti | Mengawasi & memulihkan **sistem utama saja** secara otonom. **Nol interferensi / nol auto-recovery** pada runtime Wine/Proton |
| **Lapisan 4: UI, Boot & Karakter** | Plymouth 6-stage + Auth Greeter (Stage 7), i3 tiling WM, Crimson Left Dock, Top-Right Telemetry HUD, Closure & Oktordus Companion | Palet `#000000` / `#0b0b0b`, aksen `#e60026` / `#ff1a3c`, teks `#ffffff`, logo resmi Closure di taskbar & seluruh sistem |
| **Subsistem Hardware** | PipeWire (48kHz / quantum 512), WirePlumber + BlueZ (A2DP SBC/AAC/aptX/LDAC & HFP/HSP), TLP (75/80 AC, 60/70 BAT), NetworkManager | Siap pakai harian laptop: Wi-Fi, kamera, mikrofon, speaker, Bluetooth, manajemen daya |

---

## Alur Boot 6 Tahap + 1 Autentikasi → Desktop UI

1. **Stage 01 — Init Slash (`01_init_slash`)**: Inisialisasi garis slash merah diagonal di dalam penanda kompas di atas latar hitam pekat (`#000000`).
2. **Stage 02 — Init Emblem (`02_init_emblem`)**: Pembentukan emblem sudut tajam merah crimson dengan aksen chevron putih di pusat layar.
3. **Stage 03 — Loading Bar (`03_loading_bar`)**: Emblem aktif di atas bilah progres horizontal putih-merah mengikuti progres inisialisasi `systemd`.
4. **Stage 04 — Reveal Starburst (`04_reveal_starburst`)**: Ledakan pecahan geometris merah crimson menyebar radial dari pusat layar dengan segitiga aksen putih.
5. **Stage 05 — Reveal Wide (`05_reveal_wide`)**: Sapuan bilah geometris merah melebar secara horizontal menuju tepi layar.
6. **Stage 06 — Desktop Frame Handoff (`06_handoff_desktop`)**: Transisi bingkai geometris merah & siluet jendela desktop menuju Display Manager.
7. **Stage 07 — Authentication / Lock Screen (`07_authentication`)**: Layar login/kunci PAM minimalis dengan latar terpisah `assets/bg/auth-geometric-red.png` (wireframe low-poly merah-hitam) dan logo Closure, lalu masuk mulus ke **Desktop UI**.

---

## Struktur Repositori

```text
closureOS/
├── assets/
│   ├── logo/                 # Logo resmi Closure (SVG taskbar & sistem)
│   ├── bg/                   # Wallpaper desktop & background fase autentikasi (drop-in didukung)
│   └── characters/           # Sprite Closure (Act I, II, III) & Oktordus
├── build/
│   ├── packages.list         # Daftar paket Debian minimal
│   ├── build-iso.sh          # Builder ISO hybrid BIOS+UEFI deterministik (debootstrap + squashfs + xorriso)
│   └── install-closure-os.sh # Installer SSD bare-metal di dalam Live ISO
├── config/
│   ├── i3/                   # Tiling WM config (border merah #e60026, gaps, autostart)
│   ├── picom/                # Compositor ringan
│   ├── rofi/                 # Launcher & Command Palette (>_)
│   ├── alacritty/            # Terminal Pitch Black & Crimson
│   ├── lightdm/              # Integrasi Stage 7 Auth Greeter
│   ├── systemd/              # cardinal-sao.service + cgroups v2 slices
│   └── system/               # TLP, PipeWire, WirePlumber BlueZ, zram, sysctl
├── os-release/               # Identitas OS (/etc/os-release & branding)
├── plymouth/closure-boot/    # Tema Plymouth 6 tahap + animasi shutdown
├── scripts/
│   ├── generate_assets.py    # Generator aset deterministik (menghormati aset asli drop-in)
│   ├── telemetry_monitor.sh  # Pemantau RAM, CPU, Daya, & Penyimpanan per job CI
│   └── telemetry_report.py   # Generator laporan & grafik telemetri lintas job
├── src/
│   ├── cardinal/             # Daemon Cardinal SAO (State Observer, Integrity, Containment, Recovery)
│   ├── auth/                 # Stage 7 Authentication Greeter (GTK3 + PAM)
│   ├── compat/               # Wine/Proton isolated prefix runner & Closure App Hub
│   └── ui/                   # Left Crimson Dock, Top-Right HUD, System Monitor, Companion Closure & Oktordus
└── tests/
    ├── unit/                 # Unit & contract test Cardinal, konfigurasi, aset, logo
    └── e2e/                  # Full E2E test di dalam QEMU Closure OS (Boot → Auth → UI → Apps → HW → Stress → Shutdown)
```

---

## Alur CI/CD & Pengujian End-to-End

Pipeline GitHub Actions (`.github/workflows/closure-os-ci-iso.yml`) menjalankan:
1. **Job 1 — Asset, Logo, & Unit Verification**: Validasi kontrak arsitektur Cardinal SAO, konfigurasi TLP/PipeWire/BlueZ, logo, dan generator aset.
2. **Job 2 — Build Candidate ISO**: Membangun ISO bootable BIOS+UEFI `closure-os-candidate.iso` lengkap beserta semua komponen OS.
3. **Job 3 — Full E2E Inside Closure OS (QEMU)**: Menyalakan ISO di dalam QEMU lengkap dengan perangkat virtual (Wi-Fi `mac80211_hwsim`, Kamera `vivid`/`v4l2loopback`, Speaker & Mikrofon PipeWire loopback, Bluetooth `vhci`, Daya/TLP AC-BAT), menangkap tangkapan layar boot → auth → desktop → stress → shutdown, menjalankan aplikasi Linux & Windows (`.exe` via Wine), menguji self-healing inti Cardinal + nol interferensi Wine/Proton, serta menjalankan **Full Stress Test**.
4. **Job 4 — Telemetry Aggregation & Release Gate**: Menggabungkan profil perubahan RAM, CPU, daya, dan penyimpanan dari setiap job, lalu **hanya jika semua tes lulus**, mempublikasikan artefak final **`closure-os-release-iso`** siap pakai beserta checksum SHA-256.
