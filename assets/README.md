# Aset Visual & Pengelompokan Closure OS

Seluruh aset visual Closure OS dikelompokkan dalam **4 grup resmi** sesuai dokumen rancangan:

1. **Logo (`assets/logo/`)**
   - `closure-logo.svg` — Logo lingkaran hitam dengan siluet putih bertanduk + sayap kelelawar kecil + ekor melengkung (sesuai desain kaos Closure) untuk identitas OS, GRUB, Plymouth, About, dan aplikasi.
   - `closure-logo-taskbar.svg` — Varian kontras tinggi dengan ring Deep Crimson (`#e60026`) untuk taskbar/dock vertikal kiri dan status bar.

2. **Background (`assets/bg/`)**
   - `desktop-default.jpg` / `desktop-default.png` — Wallpaper default desktop (geometris low-poly hitam pekat / arang gelap dengan aksen diagonal dan emblem crimson tengah).
   - `auth-geometric-red.jpg` / `auth-geometric-red.png` — Latar belakang terpisah khusus fase autentikasi / layar kunci (jaring wireframe low-poly merah crimson menyala di atas hitam pekat).

3. **Animasi Boot (`assets/boot/` -> dibundel ke `plymouth/closure-boot/`)**
   - 6 tahap visual (`01_init_slash`, `02_init_emblem`, `03_loading_bar`, `04_reveal_starburst`, `05_reveal_wide`, `06_handoff_desktop`) + tahap ke-7 Autentikasi (`src/auth/closure_greeter.py`).

4. **Karakter & Oktordus (`assets/characters/`)**
   - `closure-act1.png` (Act I / Launch)
   - `closure-act2.png` (Act II / Victoria Arc)
   - `closure-act3.png` (Act III / PRTS Arc)
   - `oktordus.png` (Drone melayang Oktordus)

## Drop-In Aset Raster Asli

Skrip `scripts/generate_assets.py` secara otomatis:
- **Memprioritaskan** file gambar asli jika Anda mengunggahnya ke `assets/raw/` (`desktop-default.jpg`, `auth-geometric-red.jpg`, `closure-spritesheet.png`, `boot-storyboard.jpg`, `logo-source.png`).
- **Membangun secara deterministik** aset resolusi tinggi (1920×1080) dari SVG & procedural vector renderer apabila file biner mentah belum diunggah, sehingga pipeline ISO dan E2E test di GitHub Actions selalu lulus dan konsisten 100%.
