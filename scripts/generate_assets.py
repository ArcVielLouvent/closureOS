#!/usr/bin/env python3
"""
Closure OS Deterministic Asset & Media Pipeline Generator
Generates high-resolution visual assets matching the 4 official Closure OS asset groups:
  1. Official Logo (system-wide + taskbar variants across all standard icon sizes)
  2. Backgrounds (Desktop default geometric obsidian/crimson + separate Auth geometric red wireframe)
  3. 6-Stage Boot Animation PNG frames for Plymouth (+ Stage 7 Auth backdrop)
  4. Closure Character (Act I, Act II, Act III) & Oktordus drone sprites

If original drop-in raster files exist in assets/raw/, they are automatically preferred,
cropped/scaled, and packaged alongside the vector logos.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
RAW_DIR = ASSETS_DIR / "raw"
BUILD_ASSETS_DIR = ROOT / "build" / "generated_assets"

# Official Closure OS Color Palette
PITCH_BLACK = (0, 0, 0)
OBSIDIAN = (11, 11, 11)
DARK_CHARCOAL = (24, 24, 28)
CRIMSON = (230, 0, 38)
NEON_CRIMSON = (255, 26, 60)
DEEP_CRIMSON = (115, 10, 24)
CLEAN_WHITE = (255, 255, 255)
MUTED_GRAY = (160, 160, 160)


def ensure_dirs() -> dict[str, Path]:
    dirs = {
        "root": BUILD_ASSETS_DIR,
        "icons": BUILD_ASSETS_DIR / "icons",
        "bg": BUILD_ASSETS_DIR / "bg",
        "plymouth": BUILD_ASSETS_DIR / "plymouth",
        "characters": BUILD_ASSETS_DIR / "characters",
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def render_svg_to_png(svg_path: Path, out_path: Path, size: int) -> None:
    """Render SVG faithfully via cairosvg/rsvg-convert/inkscape, falling back to exact Pillow geometry."""
    # Try rsvg-convert (fast, native on Linux)
    if shutil.which("rsvg-convert"):
        subprocess.run(
            ["rsvg-convert", "-w", str(size), "-h", str(size), str(svg_path), "-o", str(out_path)],
            check=True,
        )
        return
    # Try cairosvg Python package
    try:
        import cairosvg  # type: ignore

        cairosvg.svg2png(url=str(svg_path), write_to=str(out_path), output_width=size, output_height=size)
        return
    except Exception:
        pass
    # Fallback pure-Pillow high-SSAA renderer of Closure's exact circular horned mascot logo
    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.04)
    is_taskbar = "taskbar" in svg_path.name
    draw.ellipse([pad, pad, s - pad, s - pad], fill=(11, 11, 11, 255) if is_taskbar else (0, 0, 0, 255))
    if is_taskbar:
        draw.ellipse([pad, pad, s - pad, s - pad], outline=(*CRIMSON, 255), width=max(2, int(s * 0.04)))

    # Horned silhouette body scaled to canvas
    def pt(x: float, y: float) -> Tuple[int, int]:
        return (int(x / 512.0 * s), int(y / 512.0 * s))

    # Head & ears
    draw.ellipse([pt(138, 130), pt(354, 360)], fill=(255, 255, 255, 255))
    draw.polygon([pt(142, 220), pt(172, 86), pt(228, 148)], fill=(255, 255, 255, 255))
    draw.polygon([pt(262, 132), pt(314, 62), pt(354, 198)], fill=(255, 255, 255, 255))
    # Neck/Torso merging into bottom circle edge
    draw.polygon([pt(222, 340), pt(296, 340), pt(306, 488), pt(230, 488)], fill=(255, 255, 255, 255))
    # Curled devil tail (left)
    draw.arc([pt(138, 354), pt(226, 422)], start=20, end=215, fill=(255, 255, 255, 255), width=max(3, int(s * 0.035)))
    # Bat wing (right)
    draw.polygon(
        [
            pt(296, 396),
            pt(345, 364),
            pt(394, 372),
            pt(424, 404),
            pt(382, 422),
            pt(360, 412),
            pt(336, 424),
            pt(306, 418),
        ],
        fill=(255, 255, 255, 255),
    )

    # Mask to outer circle cleanly
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse([pad, pad, s - pad, s - pad], fill=255)
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    out = out.resize((size, size), Image.Resampling.LANCZOS)
    out.save(out_path, "PNG")


def generate_logos(icons_dir: Path) -> list[str]:
    generated = []
    main_svg = ASSETS_DIR / "logo" / "closure-logo.svg"
    taskbar_svg = ASSETS_DIR / "logo" / "closure-logo-taskbar.svg"

    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        p_main = icons_dir / f"closure-logo-{size}.png"
        p_task = icons_dir / f"closure-logo-taskbar-{size}.png"
        render_svg_to_png(main_svg, p_main, size)
        render_svg_to_png(taskbar_svg, p_task, size)
        generated.extend([str(p_main), str(p_task)])

    shutil.copy2(icons_dir / "closure-logo-256.png", icons_dir / "closure-os.png")
    shutil.copy2(icons_dir / "closure-logo-taskbar-64.png", icons_dir / "closure-taskbar.png")
    return generated


def generate_desktop_wallpaper(bg_dir: Path, w: int = 1920, h: int = 1080) -> Path:
    """Wallpaper 1: Dark obsidian/charcoal angular low-poly with crimson diagonal slash & center diamond."""
    out_path = bg_dir / "desktop-default.png"
    for ext in ("jpg", "jpeg", "png"):
        raw = RAW_DIR / f"desktop-default.{ext}"
        if raw.exists():
            Image.open(raw).convert("RGB").resize((w, h), Image.Resampling.LANCZOS).save(out_path, "PNG")
            return out_path

    img = Image.new("RGB", (w, h), OBSIDIAN)
    draw = ImageDraw.Draw(img)

    # Low-poly dark obsidian/charcoal diagonal planes (matching 1001498652.jpg)
    facets = [
        ([(0, 0), (w * 0.48, 0), (w * 0.14, h), (0, h)], (24, 25, 29)),
        ([(w * 0.48, 0), (w * 0.56, 0), (w * 0.22, h), (w * 0.14, h)], (14, 14, 17)),
        ([(w * 0.56, 0), (w * 0.88, 0), (w * 0.54, h), (w * 0.22, h)], (8, 8, 10)),
        ([(w * 0.88, 0), (w, 0), (w, h), (w * 0.54, h)], (18, 19, 23)),
        ([(w * 0.25, h * 0.55), (w * 0.50, h * 0.18), (w * 0.64, h * 0.62)], (16, 16, 20)),
        ([(w * 0.40, h * 0.68), (w * 0.68, h * 0.42), (w * 0.82, h * 0.88)], (12, 12, 15)),
    ]
    for poly, color in facets:
        draw.polygon([(int(x), int(y)) for x, y in poly], fill=color)

    # Subtle glowing crimson diagonal accent beam
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.line([(int(w * 0.46), 0), (int(w * 0.12), h)], fill=(*CRIMSON, 170), width=8)
    gdraw.line([(int(w * 0.50), 0), (int(w * 0.16), h)], fill=(*DEEP_CRIMSON, 120), width=18)

    # Center crimson angular C-diamond emblem
    cx, cy = int(w * 0.37), int(h * 0.50)
    r = 68
    gdraw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], outline=(*NEON_CRIMSON, 230), width=10)
    gdraw.polygon(
        [(cx, cy - int(r * 0.6)), (cx + int(r * 0.6), cy), (cx, cy + int(r * 0.6)), (cx - int(r * 0.6), cy)],
        outline=(*CRIMSON, 200),
        width=6,
    )
    glow_blurred = glow.filter(ImageFilter.GaussianBlur(radius=18))

    composed = Image.alpha_composite(img.convert("RGBA"), glow_blurred)
    composed = Image.alpha_composite(composed, glow)
    composed.convert("RGB").save(out_path, "PNG")
    return out_path


def generate_auth_wallpaper(bg_dir: Path, w: int = 1920, h: int = 1080) -> Path:
    """Wallpaper 2: Separate Authentication / Lock Screen crimson low-poly wireframe mesh on pitch black."""
    out_path = bg_dir / "auth-geometric-red.png"
    for ext in ("jpg", "jpeg", "png"):
        raw = RAW_DIR / f"auth-geometric-red.{ext}"
        if raw.exists():
            Image.open(raw).convert("RGB").resize((w, h), Image.Resampling.LANCZOS).save(out_path, "PNG")
            return out_path

    img = Image.new("RGB", (w, h), PITCH_BLACK)
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    sharp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sharp)

    # Deterministic low-poly crimson mesh vertices matching 1001498651.jpg
    pts = [
        (0.00, 0.22), (0.14, 0.36), (0.35, 0.16), (0.20, 0.56), (0.00, 0.66),
        (0.42, 0.54), (0.58, 0.32), (0.74, 0.24), (0.64, 0.58), (0.58, 0.74),
        (0.32, 0.76), (0.14, 0.88), (0.48, 0.94), (0.78, 0.72), (0.86, 0.58),
        (0.76, 0.96), (0.98, 0.98), (0.28, 0.64), (0.68, 0.44),
    ]
    P = [(int(x * w), int(y * h)) for x, y in pts]
    triangles = [
        (0, 1, 3, (110, 8, 18, 90)),
        (1, 2, 3, (90, 6, 15, 70)),
        (3, 4, 11, (140, 10, 22, 110)),
        (3, 17, 5, (150, 12, 26, 120)),
        (5, 6, 8, (130, 10, 22, 100)),
        (6, 7, 18, (80, 6, 14, 65)),
        (5, 8, 9, (120, 10, 20, 95)),
        (9, 10, 12, (145, 12, 24, 115)),
        (8, 13, 14, (135, 10, 22, 110)),
        (9, 13, 15, (160, 14, 28, 125)),
        (13, 15, 16, (125, 10, 20, 95)),
        (10, 11, 12, (100, 8, 18, 85)),
    ]

    for a, b, c, fill in triangles:
        gdraw.polygon([P[a], P[b], P[c]], fill=fill)
        sdraw.polygon([P[a], P[b], P[c]], outline=(*CRIMSON, 210), width=2)
        gdraw.polygon([P[a], P[b], P[c]], outline=(*NEON_CRIMSON, 180), width=6)

    blurred = glow.filter(ImageFilter.GaussianBlur(radius=28))
    composed = Image.alpha_composite(img.convert("RGBA"), blurred)
    composed = Image.alpha_composite(composed, sharp)
    composed.convert("RGB").save(out_path, "PNG")
    return out_path


def _draw_emblem(draw: ImageDraw.ImageDraw, cx: int, cy: int, scale: float, with_white_ticks: bool = False) -> None:
    """Draws the crimson angular butterfly/fox boot emblem seen in storyboard 1001498650.jpg."""
    s = scale
    left_wing = [
        (cx - 6 * s, cy - 10 * s),
        (cx - 56 * s, cy - 66 * s),
        (cx - 56 * s, cy + 44 * s),
        (cx - 6 * s, cy + 6 * s),
    ]
    right_wing = [
        (cx + 6 * s, cy - 10 * s),
        (cx + 56 * s, cy - 66 * s),
        (cx + 56 * s, cy + 44 * s),
        (cx + 6 * s, cy + 6 * s),
    ]
    bottom_v = [
        (cx - 34 * s, cy + 38 * s),
        (cx, cy + 72 * s),
        (cx + 34 * s, cy + 38 * s),
    ]
    draw.polygon([(int(x), int(y)) for x, y in left_wing], outline=CRIMSON, width=max(4, int(10 * s)))
    draw.polygon([(int(x), int(y)) for x, y in right_wing], outline=CRIMSON, width=max(4, int(10 * s)))
    draw.line([(int(x), int(y)) for x, y in bottom_v], fill=CRIMSON, width=max(4, int(10 * s)))

    if with_white_ticks:
        draw.polygon(
            [(int(cx - 46 * s), int(cy - 4 * s)), (int(cx - 32 * s), int(cy - 14 * s)), (int(cx - 32 * s), int(cy + 6 * s))],
            fill=CLEAN_WHITE,
        )
        draw.polygon(
            [(int(cx + 46 * s), int(cy - 4 * s)), (int(cx + 32 * s), int(cy - 14 * s)), (int(cx + 32 * s), int(cy + 6 * s))],
            fill=CLEAN_WHITE,
        )


def generate_plymouth_6_stages(ply_dir: Path, w: int = 1280, h: int = 720) -> list[str]:
    """Generates all 6 boot storyboard stages matching 1001498650.jpg."""
    cx, cy = w // 2, h // 2
    files = []

    # Stage 01: Init Slash (diagonal crimson slash inside circular compass ticks)
    img1 = Image.new("RGB", (w, h), PITCH_BLACK)
    d1 = ImageDraw.Draw(img1)
    d1.polygon(
        [(cx - 190, cy + 190), (cx + 190, cy - 190), (cx + 178, cy - 170), (cx - 178, cy + 170)],
        fill=CRIMSON,
    )
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        r1, r2 = 88, 108
        d1.line(
            [(cx + int(r1 * math.cos(rad)), cy + int(r1 * math.sin(rad))),
             (cx + int(r2 * math.cos(rad)), cy + int(r2 * math.sin(rad)))],
            fill=CLEAN_WHITE,
            width=3,
        )
    p1 = ply_dir / "stage-01-init-slash.png"
    img1.save(p1, "PNG")
    files.append(str(p1))

    # Stage 02: Init Emblem (emblem with white chevron accents)
    img2 = Image.new("RGB", (w, h), PITCH_BLACK)
    d2 = ImageDraw.Draw(img2)
    _draw_emblem(d2, cx, cy, scale=1.55, with_white_ticks=True)
    p2 = ply_dir / "stage-02-init-emblem.png"
    img2.save(p2, "PNG")
    files.append(str(p2))

    # Stage 03: Loading Bar (emblem over horizontal progress bar background)
    img3 = Image.new("RGB", (w, h), PITCH_BLACK)
    d3 = ImageDraw.Draw(img3)
    _draw_emblem(d3, cx, cy - 55, scale=1.45, with_white_ticks=False)
    bar_w, bar_h = 520, 8
    d3.rectangle([cx - bar_w // 2, cy + 125, cx + bar_w // 2, cy + 125 + bar_h], fill=(55, 55, 60))
    d3.rectangle([cx - bar_w // 2, cy + 125, cx + int(bar_w * 0.15), cy + 125 + bar_h], fill=CLEAN_WHITE)
    p3 = ply_dir / "stage-03-loading.png"
    img3.save(p3, "PNG")
    files.append(str(p3))

    # Stage 04: Reveal Starburst (crimson geometric shards bursting radially + white accents)
    img4 = Image.new("RGB", (w, h), PITCH_BLACK)
    d4 = ImageDraw.Draw(img4)
    d4.line([(0, cy), (w, cy)], fill=CRIMSON, width=3)
    d4.line([(cx, 0), (cx, h)], fill=CRIMSON, width=3)
    blades4 = [
        [(cx, cy), (cx - 320, 0), (cx - 210, 0)],
        [(cx, cy), (cx + 210, 0), (cx + 320, 0)],
        [(cx, cy), (cx - 320, h), (cx - 210, h)],
        [(cx, cy), (cx + 210, h), (cx + 320, h)],
    ]
    for blade in blades4:
        d4.polygon(blade, fill=CRIMSON)
    white_shards4 = [
        [(0, cy), (0, cy + 56), (62, cy)],
        [(w, cy), (w, cy - 56), (w - 62, cy)],
        [(cx, 0), (cx + 42, 48), (cx, 88)],
        [(cx, h), (cx - 42, h - 48), (cx, h - 88)],
    ]
    for shard in white_shards4:
        d4.polygon(shard, fill=CLEAN_WHITE)
    p4 = ply_dir / "stage-04-reveal-starburst.png"
    img4.save(p4, "PNG")
    files.append(str(p4))

    # Stage 05: Reveal Wide (wide horizontal geometric crimson fracture sweep)
    img5 = Image.new("RGB", (w, h), PITCH_BLACK)
    d5 = ImageDraw.Draw(img5)
    d5.line([(0, cy), (w, cy)], fill=CRIMSON, width=4)
    blades5 = [
        [(cx, cy), (0, 0), (160, 0)],
        [(cx, cy), (w - 160, 0), (w, 0)],
        [(cx, cy), (0, h), (160, h)],
        [(cx, cy), (w - 160, h), (w, h)],
    ]
    for blade in blades5:
        d5.polygon(blade, fill=CRIMSON)
    d5.polygon([(0, cy - 42), (82, cy), (0, cy)], fill=CLEAN_WHITE)
    d5.polygon([(w, cy + 42), (w - 82, cy), (w, cy)], fill=CLEAN_WHITE)
    p5 = ply_dir / "stage-05-reveal-wide.png"
    img5.save(p5, "PNG")
    files.append(str(p5))

    # Stage 06: Desktop UI Frame Handoff (crimson shards framing the red-bordered desktop window)
    img6 = Image.new("RGB", (w, h), OBSIDIAN)
    d6 = ImageDraw.Draw(img6)
    d6.polygon([(0, 0), (420, 0), (180, h), (0, h)], fill=CRIMSON)
    d6.polygon([(w, h), (w - 360, h), (w, h - 420)], fill=CRIMSON)
    d6.polygon([(220, 0), (310, 0), (110, 260)], fill=CLEAN_WHITE)
    # Top bar silhouette
    d6.rectangle([0, 0, w, 34], fill=(16, 16, 20))
    # Centered red-bordered window frame
    wx1, wy1, wx2, wy2 = int(w * 0.20), int(h * 0.16), int(w * 0.80), int(h * 0.84)
    d6.rectangle([wx1, wy1, wx2, wy2], fill=(22, 22, 26), outline=CRIMSON, width=3)
    d6.line([(wx1, wy1 + 32), (wx2, wy1 + 32)], fill=CRIMSON, width=2)
    p6 = ply_dir / "stage-06-handoff-desktop.png"
    img6.save(p6, "PNG")
    files.append(str(p6))

    # Progress bar sprites for dynamic Plymouth Stage 3 rendering
    pb_bg = Image.new("RGBA", (520, 8), (55, 55, 60, 255))
    pb_fg = Image.new("RGBA", (520, 8), (*CRIMSON, 255))
    pb_bg.save(ply_dir / "progress-bar-bg.png", "PNG")
    pb_fg.save(ply_dir / "progress-bar-fg.png", "PNG")

    return files


def generate_character_sprites(char_dir: Path) -> list[str]:
    """Generates Closure (Act I, II, III) & Oktordus companion sprites (or slices raw spritesheet if provided)."""
    raw_sheet = RAW_DIR / "closure-spritesheet.png"
    out_files = []
    acts = [
        ("closure-act1.png", "ACT I / LAUNCH", (245, 245, 245), CRIMSON),
        ("closure-act2.png", "ACT II / VICTORIA ARC", (42, 46, 42), CRIMSON),
        ("closure-act3.png", "ACT III / PRTS ARC", (22, 24, 30), NEON_CRIMSON),
    ]

    if raw_sheet.exists():
        sheet = Image.open(raw_sheet).convert("RGBA")
        sw, sh = sheet.size
        seg = sw // 3
        for idx, (fname, _, _, _) in enumerate(acts):
            crop = sheet.crop((idx * seg, 0, (idx + 1) * seg, int(sh * 0.88)))
            crop.thumbnail((420, 640), Image.Resampling.LANCZOS)
            out = char_dir / fname
            crop.save(out, "PNG")
            out_files.append(str(out))
    else:
        logo_png = BUILD_ASSETS_DIR / "icons" / "closure-logo-128.png"
        logo_im = Image.open(logo_png).convert("RGBA") if logo_png.exists() else None
        for fname, label, shirt_col, trim_col in acts:
            img = Image.new("RGBA", (320, 480), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            # Stylized Closure silhouette card (obsidian jacket, crimson inner lining, emblem)
            d.polygon([(70, 150), (250, 150), (285, 385), (35, 385)], fill=(18, 20, 26, 245), outline=(*trim_col, 255), width=3)
            d.polygon([(115, 165), (205, 165), (218, 345), (102, 345)], fill=(*shirt_col, 245))
            # Head & dark hair + crimson highlights
            d.ellipse([116, 44, 204, 134], fill=(246, 232, 224, 255))
            d.polygon([(108, 95), (124, 36), (198, 36), (212, 95), (204, 150), (192, 90), (128, 90), (116, 150)], fill=(14, 15, 22, 255))
            # Crimson eyes
            d.ellipse([136, 86, 148, 98], fill=(*CRIMSON, 255))
            d.ellipse([172, 86, 184, 98], fill=(*CRIMSON, 255))
            # Closure t-shirt logo centered on torso
            if logo_im:
                mini = logo_im.resize((68, 68), Image.Resampling.LANCZOS)
                img.paste(mini, (126, 206), mini)
            # Tag bar at bottom
            d.rectangle([40, 412, 280, 448], fill=(11, 11, 11, 235), outline=(*trim_col, 255), width=2)
            out = char_dir / fname
            img.save(out, "PNG")
            out_files.append(str(out))

    # Oktordus floating bat-winged cube/orb drone sprite
    okt = Image.new("RGBA", (180, 140), (0, 0, 0, 0))
    od = ImageDraw.Draw(okt)
    # Left & right bat wings
    od.polygon([(54, 62), (10, 32), (24, 78), (44, 74)], fill=(24, 26, 32, 240), outline=(*CRIMSON, 255), width=2)
    od.polygon([(126, 62), (170, 32), (156, 78), (136, 74)], fill=(24, 26, 32, 240), outline=(*CRIMSON, 255), width=2)
    # Armored cube drone body
    od.rounded_rectangle([52, 34, 128, 108], radius=10, fill=(20, 22, 28, 255), outline=(*CRIMSON, 255), width=3)
    od.ellipse([78, 58, 102, 82], fill=(*NEON_CRIMSON, 255))
    okt_path = char_dir / "oktordus.png"
    okt.save(okt_path, "PNG")
    out_files.append(str(okt_path))
    return out_files


def main() -> int:
    dirs = ensure_dirs()
    manifest = {
        "os": "Closure OS",
        "palette": {
            "background": "#000000",
            "surface": "#0b0b0b",
            "accent": "#e60026",
            "accent_bright": "#ff1a3c",
            "text": "#ffffff",
        },
        "groups": {
            "logos": generate_logos(dirs["icons"]),
            "backgrounds": {
                "desktop_default": str(generate_desktop_wallpaper(dirs["bg"])),
                "auth_geometric_red": str(generate_auth_wallpaper(dirs["bg"])),
            },
            "boot_animation_6_stages": generate_plymouth_6_stages(dirs["plymouth"]),
            "characters_and_oktordus": generate_character_sprites(dirs["characters"]),
        },
    }
    manifest_path = dirs["root"] / "asset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[Closure OS] Generated all 4 asset groups -> {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
