#!/usr/bin/env python3
"""Closure OS — asset pipeline (PRTS-Crimson).

Generates every visual asset used by GRUB, Plymouth, SDDM, labwc and Quickshell
from the sources in ``assets/source`` and ``assets/reference``:

  sprites     Auto-slice the 2D sprite sheet (3 Closure characters) and remove the black background
              -> assets/sprites/act{1,2,3}_*.png  (about 450 px tall, transparent)
  wallpapers  prts-wireframe-red.png   (GRUB + SDDM + lock screen, 1920x1080 and 1366x768)
              prts-obsidian-emblem.png (default desktop wallpaper on first install)
  icons       Closure's pet logo (emblem + mark) + 6 dock icons (SVG, single source of truth)
  plymouth    Boot sprites for the Init, Loading and Reveal phases of the boot storyboard

The output is committed, so ISO builds do not depend on this script.
Run it again only when the sources change:   python3 scripts/prepare-assets.py --all

Dependencies: python-pillow, python-numpy (scipy optional, used to fill alpha holes).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SHEET = ASSETS / "source" / "closure-sheet.png"
REF_WIREFRAME = ASSETS / "reference" / "wireframe-red.jpg"
PLY_SCRIPT = ROOT / "themes" / "plymouth-prts-crimson" / "prts-crimson.script"

CRIMSON = (230, 0, 38)
CRIMSON_LIGHT = (255, 26, 60)
CRIMSON_DEEP = (176, 22, 56)
SPRITE_HEIGHT = 450
SPRITE_NAMES = ("act1_launch", "act2_victoria", "act3_prts")
RESOLUTIONS: Dict[str, Tuple[int, int]] = {"": (1920, 1080), "-1366x768": (1366, 768)}


# --------------------------------------------------------------------------- sprites
def _column_runs(mask: np.ndarray, min_width: int = 40) -> List[Tuple[int, int]]:
    cols = mask.any(axis=0)
    runs: List[Tuple[int, int]] = []
    start = None
    for x, on in enumerate(cols):
        if on and start is None:
            start = x
        elif not on and start is not None:
            runs.append((start, x - 1))
            start = None
    if start is not None:
        runs.append((start, len(cols) - 1))
    return [r for r in runs if r[1] - r[0] >= min_width]


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    try:
        from scipy import ndimage  # type: ignore

        return ndimage.binary_fill_holes(mask)
    except Exception:  # pragma: no cover - fallback when scipy is unavailable
        img = Image.fromarray((mask * 255).astype("uint8"))
        img = img.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.MinFilter(7))
        return np.asarray(img) > 127


def slice_sprites(sheet: Path = SHEET, out_dir: Path = ASSETS / "sprites", height: int = SPRITE_HEIGHT) -> List[Path]:
    """Slice the 3 Closure characters out of the sheet and make the black backdrop transparent."""
    if not sheet.exists():
        raise FileNotFoundError(f"Sprite sheet not found: {sheet}")
    rgb = Image.open(sheet).convert("RGB")
    arr = np.asarray(rgb)
    h, w, _ = arr.shape
    luminance_peak = arr.max(axis=2)
    foreground = luminance_peak > 10
    # Text labels ("Act I/Launch", ...) sit at ~89-95% of the sheet height: exclude them.
    label_cut = int(h * 0.89)
    body_mask = foreground.copy()
    body_mask[label_cut:] = False
    runs = _column_runs(body_mask)
    if len(runs) != len(SPRITE_NAMES):
        raise RuntimeError(f"Expected {len(SPRITE_NAMES)} characters, detected {len(runs)} columns: {runs}")

    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    for name, (x0, x1) in zip(SPRITE_NAMES, runs):
        pad = 6
        x_lo, x_hi = max(0, x0 - pad), min(w, x1 + pad + 1)
        tile_rgb = arr[:label_cut, x_lo:x_hi]
        tile_mask = body_mask[:label_cut, x_lo:x_hi]
        rows = np.where(tile_mask.any(axis=1))[0]
        y_lo, y_hi = max(0, rows.min() - pad), min(tile_mask.shape[0], rows.max() + pad + 1)
        tile_rgb, tile_mask = tile_rgb[y_lo:y_hi], tile_mask[y_lo:y_hi]

        solid = _fill_holes(tile_mask)
        alpha_img = Image.fromarray((solid * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.8))
        alpha = np.asarray(alpha_img).astype("float32")
        alpha = np.clip((alpha - 40.0) * (255.0 / 175.0), 0, 255).astype("uint8")

        rgba = np.dstack([tile_rgb, alpha])
        sprite = Image.fromarray(rgba, "RGBA")
        bbox = sprite.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        if bbox:
            sprite = sprite.crop(bbox)
        scale = height / sprite.height
        target = (max(1, round(sprite.width * scale)), height)
        sprite = sprite.convert("RGBa").resize(target, Image.LANCZOS).convert("RGBA")
        dest = out_dir / f"{name}.png"
        sprite.save(dest, optimize=True)
        written.append(dest)
        print(f"[sprites] {dest.relative_to(ROOT)} {sprite.size}")
    return written


# --------------------------------------------------------------------------- companion layers
def split_companion(sprite_dir: Path = ASSETS / "sprites", out_dir: Path = ASSETS / "companion") -> Path:
    """Separate the free-floating drones from each Closure sprite so they can move on their own.

    Every blob of the alpha channel that does not touch the character becomes its own layer;
    companion.json stores where each layer sits on the original canvas.
    """
    from scipy import ndimage

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name in ("act1_launch", "act2_victoria", "act3_prts"):
        rgba = np.asarray(Image.open(sprite_dir / f"{name}.png").convert("RGBA"))
        labels, count = ndimage.label(rgba[..., 3] > 24, structure=np.ones((3, 3)))
        sizes = ndimage.sum(np.ones_like(labels), labels, range(1, count + 1))
        body_label = int(np.argmax(sizes)) + 1
        drones = [i + 1 for i, n in enumerate(sizes) if i + 1 != body_label and n > 400]
        entry = {"w": rgba.shape[1], "h": rgba.shape[0], "body": f"{name}_body.png", "drones": []}
        body = rgba.copy()
        for index, label in enumerate(drones):
            # keep the soft anti-aliased edge: grow the blob by two pixels, never into the character
            mask = ndimage.binary_dilation(labels == label, iterations=2) & (labels != body_label)
            ys, xs = np.nonzero(mask)
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            layer = rgba[y0:y1, x0:x1].copy()
            layer[..., 3] = np.where(mask[y0:y1, x0:x1], layer[..., 3], 0)
            body[..., 3] = np.where(mask, 0, body[..., 3])
            fname = f"{name}_drone{index}.png"
            Image.fromarray(layer, "RGBA").save(out_dir / fname, optimize=True)
            entry["drones"].append({"file": fname, "x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)})
        Image.fromarray(body, "RGBA").save(out_dir / entry["body"], optimize=True)
        manifest[name] = entry
    path = out_dir / "companion.json"
    path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    print(f"[companion] {sum(len(e['drones']) for e in manifest.values())} drone layers -> {out_dir.relative_to(ROOT)}")
    return path


# --------------------------------------------------------------------------- brand: Closure's pet
# The default Closure OS logo is Closure's pet (cat ears, hooked tail, bat wing).
#   assets/source/closure-pet.png       the artwork the logo was traced from
#   assets/source/closure-pet.path      potrace trace (first line: transform, rest: path data)
#   assets/source/closure-pet-mask.png  1191 px alpha mask of the same trace, for raster rendering
PET_PATH = ASSETS / "source" / "closure-pet.path"
PET_MASK = ASSETS / "source" / "closure-pet-mask.png"
DISC_CX, DISC_CY, DISC_R = 899.5, 895.5, 659.5  # disc of the traced artwork (1800 px space)
PET_BOX = (432, 370, 902, 1151)  # x, y, width, height of the pet in the same space
PET_SIDE = max(PET_BOX[2], PET_BOX[3]) + 40
PET_ORIGIN = (PET_BOX[0] + PET_BOX[2] / 2 - PET_SIDE / 2, PET_BOX[1] + PET_BOX[3] / 2 - PET_SIDE / 2)
PET_BODY_EXT = [(772, 1600), (778, 1495), (1040, 1495), (1046, 1600)]  # body continues to the disc edge


def _pet_group(fill: str) -> str:
    transform, d = PET_PATH.read_text(encoding="utf-8").split("\n", 1)
    return f'<g transform="{transform}" fill="{fill}"><path d="{d.strip()}"/></g>'


def emblem_svg() -> str:
    """App icon: black disc, crimson rim, white pet sitting on the lower edge."""
    r = DISC_R
    body = " ".join(f"{x},{y}" for x, y in PET_BODY_EXT)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{DISC_CX - r - 46} {DISC_CY - r - 46} {2 * r + 92} {2 * r + 92}">\n'
        '<defs><linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#ff1a3c"/><stop offset="1" stop-color="#7a0016"/></linearGradient>\n'
        f'<clipPath id="disc"><circle cx="{DISC_CX}" cy="{DISC_CY}" r="{r - 6}"/></clipPath></defs>\n'
        f'<circle cx="{DISC_CX}" cy="{DISC_CY}" r="{r}" fill="#0b0b0b"/>\n'
        f'<g clip-path="url(#disc)">{_pet_group("#ffffff")}<polygon points="{body}" fill="#ffffff"/></g>\n'
        f'<circle cx="{DISC_CX}" cy="{DISC_CY}" r="{r}" fill="none" stroke="url(#rim)" stroke-width="52"/>\n'
        f'<circle cx="{DISC_CX}" cy="{DISC_CY}" r="{r + 40}" fill="none" stroke="#e60026" stroke-width="10" '
        'stroke-dasharray="520 130 90 130" opacity="0.85"/>\n</svg>\n'
    )


def mark_svg(color: str = "#e60026") -> str:
    x, y = PET_ORIGIN
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {PET_SIDE} {PET_SIDE}">'
            f"{_pet_group(color)}</svg>\n")


def render_mark(size: int, color: Tuple[int, int, int] = CRIMSON) -> Image.Image:
    """Pet silhouette on a transparent square canvas."""
    alpha = Image.open(PET_MASK).convert("L").resize((size, size), Image.LANCZOS)
    img = Image.new("RGBA", (size, size), color + (0,))
    img.putalpha(alpha)
    return img


def render_emblem(size: int, ss: int = 4) -> Image.Image:
    """Raster version of emblem_svg()."""
    side = 2 * DISC_R + 92
    n = size * ss
    k = n / side
    ox, oy = DISC_CX - side / 2, DISC_CY - side / 2

    def box(radius: float) -> List[float]:
        return [(DISC_CX - radius - ox) * k, (DISC_CY - radius - oy) * k,
                (DISC_CX + radius - ox) * k, (DISC_CY + radius - oy) * k]

    disc = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(disc).ellipse(box(DISC_R), fill=(11, 11, 11, 255))
    pet = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    mark = render_mark(round(PET_SIDE * k), (255, 255, 255))
    pet.paste(mark, (round((PET_ORIGIN[0] - ox) * k), round((PET_ORIGIN[1] - oy) * k)), mark)
    ImageDraw.Draw(pet).polygon([((x - ox) * k, (y - oy) * k) for x, y in PET_BODY_EXT], fill=(255, 255, 255, 255))
    clip = Image.new("L", (n, n), 0)
    ImageDraw.Draw(clip).ellipse(box(DISC_R - 6), fill=255)
    disc.paste(pet, (0, 0), ImageChops.multiply(pet.getchannel("A"), clip))

    t = np.linspace(0, 1, n)
    t = ((t[None, :] + t[:, None]) / 2)[..., None]
    rim_rgb = (np.array(CRIMSON_LIGHT) * (1 - t) + np.array((122, 0, 22)) * t).astype("uint8")
    ring = Image.new("L", (n, n), 0)
    ImageDraw.Draw(ring).ellipse(box(DISC_R + 26), outline=255, width=round(52 * k))
    disc.paste(Image.fromarray(rim_rgb, "RGB").convert("RGBA"), (0, 0), ring)
    d = ImageDraw.Draw(disc)
    for a0, a1 in ((0, 130), (163, 253), (286, 330)):
        d.arc(box(DISC_R + 45), a0, a1, fill=CRIMSON + (220,), width=max(1, round(10 * k)))
    return disc.resize((size, size), Image.LANCZOS)


_ICON_HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48" '
    'fill="none" stroke="#ffffff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">\n'
)


def _icon(title: str, body: str) -> str:
    return f"{_ICON_HEAD}  <title>{title}</title>\n{body}\n</svg>\n"


DOCK_ICONS: Dict[str, str] = {
    "terminal": _icon(
        "Terminal",
        '  <rect x="5" y="8" width="38" height="32" rx="3"/>\n'
        '  <polyline points="13,19 21,25 13,31"/>\n  <line x1="25" y1="32" x2="35" y2="32"/>',
    ),
    "browser": _icon(
        "Browser",
        '  <circle cx="24" cy="24" r="18"/>\n  <ellipse cx="24" cy="24" rx="8" ry="18"/>\n'
        '  <line x1="6" y1="24" x2="42" y2="24"/>\n'
        '  <path d="M9.5 13.5 Q24 19 38.5 13.5"/>\n  <path d="M9.5 34.5 Q24 29 38.5 34.5"/>',
    ),
    "files": _icon(
        "File Manager",
        '  <path d="M5 13 a3 3 0 0 1 3-3 h10 l5 5 h17 a3 3 0 0 1 3 3 v18 a3 3 0 0 1-3 3 H8 a3 3 0 0 1-3-3 Z"/>\n'
        '  <line x1="5" y1="20" x2="43" y2="20"/>',
    ),
    "code": _icon(
        "Code editor",
        '  <polyline points="15,13 5,24 15,35"/>\n  <polyline points="33,13 43,24 33,35"/>\n'
        '  <line x1="28" y1="9" x2="20" y2="39"/>',
    ),
    "settings": _icon(
        "Settings",
        '  <circle cx="24" cy="24" r="6"/>\n'
        '  <path d="M24 4 v6 M24 38 v6 M4 24 h6 M38 24 h6 M9.9 9.9 l4.2 4.2 M33.9 33.9 l4.2 4.2 M9.9 38.1 l4.2-4.2 M33.9 14.1 l4.2-4.2"/>\n'
        '  <circle cx="24" cy="24" r="13"/>',
    ),
    "power": _icon(
        "Power",
        '  <path d="M14.5 11.5 a17 17 0 1 0 19 0"/>\n  <line x1="24" y1="5" x2="24" y2="23"/>',
    ),
}


# Icons used by the shell itself (quick panel, power menu, launcher, notifications).
UI_ICONS: Dict[str, str] = {
    'apps': _icon('Applications', '  <rect x="7" y="7" width="14" height="14" rx="2"/>\n  <rect x="27" y="7" width="14" height="14" rx="2"/>\n  <rect x="7" y="27" width="14" height="14" rx="2"/>\n  <path d="M34 27 v14 M27 34 h14"/>'),
    'store': _icon('Install apps', '  <path d="M24 7 v22"/>\n  <polyline points="15,21 24,30 33,21"/>\n  <path d="M8 32 v6 a3 3 0 0 0 3 3 h26 a3 3 0 0 0 3-3 v-6"/>'),
    'lock': _icon('Lock', '  <rect x="10" y="21" width="28" height="20" rx="3"/>\n  <path d="M16 21 v-6 a8 8 0 0 1 16 0 v6"/>\n  <line x1="24" y1="29" x2="24" y2="33"/>'),
    'logout': _icon('Log out', '  <path d="M20 8 H10 a2 2 0 0 0-2 2 v28 a2 2 0 0 0 2 2 h10"/>\n  <line x1="18" y1="24" x2="40" y2="24"/>\n  <polyline points="32,16 40,24 32,32"/>'),
    'restart': _icon('Restart', '  <path d="M38 17 a16 16 0 1 0 2 10"/>\n  <polyline points="39,6 39,18 27,18"/>'),
    'volume': _icon('Volume', '  <path d="M8 19 h7 l10-9 v28 l-10-9 H8 Z"/>\n  <path d="M31 17 a10 10 0 0 1 0 14"/>\n  <path d="M36 11 a18 18 0 0 1 0 26"/>'),
    'mute': _icon('Muted', '  <path d="M8 19 h7 l10-9 v28 l-10-9 H8 Z"/>\n  <path d="M31 18 l12 12 M43 18 l-12 12"/>'),
    'wifi': _icon('Wi-Fi', '  <path d="M5 18 a27 27 0 0 1 38 0"/>\n  <path d="M12 26 a17 17 0 0 1 24 0"/>\n  <path d="M18.5 33 a8 8 0 0 1 11 0"/>\n  <circle cx="24" cy="39" r="1.5"/>'),
    'ethernet': _icon('Wired network', '  <rect x="17" y="6" width="14" height="11" rx="1.5"/>\n  <rect x="5" y="31" width="14" height="11" rx="1.5"/>\n  <rect x="29" y="31" width="14" height="11" rx="1.5"/>\n  <path d="M24 17 v7 M12 31 v-7 h24 v7"/>'),
    'offline': _icon('Offline', '  <path d="M5 18 a27 27 0 0 1 38 0" opacity="0.35"/>\n  <path d="M12 26 a17 17 0 0 1 24 0" opacity="0.35"/>\n  <circle cx="24" cy="39" r="1.5"/>\n  <line x1="9" y1="7" x2="39" y2="41"/>'),
    'bluetooth': _icon('Bluetooth', '  <polyline points="14,15 34,32 24,42 24,6 34,16 14,33"/>'),
    'brightness': _icon('Brightness', '  <circle cx="24" cy="24" r="8"/>\n  <path d="M24 5 v5 M24 38 v5 M5 24 h5 M38 24 h5 M10.6 10.6 l3.5 3.5 M33.9 33.9 l3.5 3.5 M10.6 37.4 l3.5-3.5 M33.9 14.1 l3.5-3.5"/>'),
    'shield': _icon('Cardinal', '  <path d="M24 5 L40 11 v12 c0 10-7 17-16 20 C15 40 8 33 8 23 V11 Z"/>\n  <polyline points="16,24 22,30 33,18"/>'),
    'gamepad': _icon('Gaming mode', '  <path d="M15 14 h18 a11 11 0 0 1 11 12 c1 12-7 14-12 6 H16 c-5 8-13 6-12-6 a11 11 0 0 1 11-12 Z"/>\n  <path d="M15 20 v8 M11 24 h8"/>\n  <circle cx="32" cy="22" r="1.5"/>\n  <circle cx="36" cy="27" r="1.5"/>'),
    'bell': _icon('Notifications', '  <path d="M13 34 V22 a11 11 0 0 1 22 0 v12 l4 4 H9 Z"/>\n  <path d="M20 43 a4 4 0 0 0 8 0"/>'),
    'close': _icon('Close', '  <path d="M13 13 l22 22 M35 13 l-22 22"/>'),
}


def write_icons(out_dir: Path = ASSETS / "icons") -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, svg in {**DOCK_ICONS, **UI_ICONS}.items():
        p = out_dir / f"{name}.svg"
        p.write_text(svg, encoding="utf-8")
        written.append(p)
    (out_dir / "closure-emblem.svg").write_text(emblem_svg(), encoding="utf-8")
    (out_dir / "closure-mark.svg").write_text(mark_svg(), encoding="utf-8")
    (out_dir / "closure-mark-white.svg").write_text(mark_svg("#ffffff"), encoding="utf-8")
    written += [out_dir / "closure-emblem.svg", out_dir / "closure-mark.svg", out_dir / "closure-mark-white.svg"]
    for size in (48, 128, 256):
        render_emblem(size).save(out_dir / f"closure-emblem-{size}.png", optimize=True)
    print(f"[icons] {len(written)} SVG + PNG emblem files written to {out_dir.relative_to(ROOT)}")
    return written


# --------------------------------------------------------------------------- wallpapers
def _noise_overlay(size: Tuple[int, int], strength: int = 4, seed: int = 7) -> Image.Image:
    rng = np.random.default_rng(seed)
    n = rng.integers(-strength, strength + 1, size=(size[1], size[0]), dtype=np.int16)
    n = np.clip(n + 128, 0, 255).astype("uint8")
    return Image.fromarray(n, "L").convert("RGB")


def _add_noise(img: Image.Image, strength: int = 3) -> Image.Image:
    arr = np.asarray(img).astype("int16")
    rng = np.random.default_rng(11)
    arr += rng.integers(-strength, strength + 1, size=arr.shape[:2], dtype=np.int16)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")


def make_wireframe(size: Tuple[int, int], src: Path = REF_WIREFRAME) -> Image.Image:
    """Crimson wireframe: geometry bottom-left, dark right side for panels and the character."""
    w, h = size
    base = Image.open(src).convert("RGB")
    bg_color = tuple(int(v) for v in np.asarray(base.resize((16, 16)))[:3, -4:].reshape(-1, 3).mean(axis=0))
    scaled = base.resize((h, h), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.2, 90, 2))
    canvas = Image.new("RGB", size, bg_color)
    # fade the right edge so clipped wireframe lines leave no seam
    fade_w = int(h * 0.22)
    mask = Image.new("L", (h, h), 255)
    grad = Image.linear_gradient("L").rotate(90).resize((fade_w, h))  # 0 -> 255 left to right after rotation
    grad = ImageChops.invert(grad.transpose(Image.FLIP_LEFT_RIGHT)) if False else grad.transpose(Image.FLIP_LEFT_RIGHT)
    mask.paste(grad, (h - fade_w, 0))
    canvas.paste(scaled, (0, 0), mask)
    # vignette halus
    vig = Image.radial_gradient("L").resize(size)
    vig = ImageChops.invert(vig).point(lambda v: int(v * 0.35))
    canvas = Image.composite(Image.new("RGB", size, (0, 0, 0)), canvas, vig)
    return _add_noise(canvas, 2)


def _glow_line(layer: Image.Image, p0: Tuple[float, float], p1: Tuple[float, float], width: int, color, blur: float) -> None:
    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).line([p0, p1], fill=color + (255,), width=width * 5)
    glow = glow.filter(ImageFilter.GaussianBlur(blur))
    layer.alpha_composite(glow)
    ImageDraw.Draw(layer).line([p0, p1], fill=color + (255,), width=width)


def _emblem_frame(size: Tuple[int, int], center: Tuple[float, float], radius: float, ss: int = 4) -> Image.Image:
    """Concentric HUD rings around the pet, supersampled so every curve stays smooth."""
    half = int(radius * 1.5)
    side = half * 2
    big = Image.new("RGBA", (side * ss, side * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(big, "RGBA")
    mid = half * ss
    unit = max(1.0, size[1] / 768.0) * ss

    def box(r: float) -> List[float]:
        return [mid - r * ss, mid - r * ss, mid + r * ss, mid + r * ss]

    d.ellipse(box(radius), fill=(9, 9, 12, 232), outline=(230, 0, 38, 200), width=round(2 * unit))
    for step in range(60):
        angle = math.radians(step * 6)
        major = step % 5 == 0
        inner, outer = radius * 1.07, radius * (1.15 if major else 1.11)
        color = (255, 26, 60, 165) if major else (125, 127, 138, 90)
        d.line([(mid + math.cos(angle) * inner * ss, mid + math.sin(angle) * inner * ss),
                (mid + math.cos(angle) * outer * ss, mid + math.sin(angle) * outer * ss)],
               fill=color, width=round(1.4 * unit))
    for start in (20, 110, 200, 290):
        d.arc(box(radius * 1.23), start, start + 50, fill=(230, 0, 38, 150), width=round(3 * unit))
    d.ellipse(box(radius * 1.35), outline=(100, 102, 114, 70), width=round(1.2 * unit))

    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layer.alpha_composite(big.resize((side, side), Image.LANCZOS),
                          (int(center[0]) - half, int(center[1]) - half))
    return layer


def make_obsidian(size: Tuple[int, int]) -> Image.Image:
    """Desktop wallpaper: diagonal obsidian slabs, crimson line and a glowing 'C' mark."""
    w, h = size
    ss = 3  # draw the flat geometry large and downscale, so no edge is jagged
    # gradien dasar
    ys = np.linspace(0, 1, h)[:, None]
    xs = np.linspace(0, 1, w)[None, :]
    base = 10 + 9 * (1 - ys) * (0.6 + 0.4 * xs)
    arr = np.dstack([base, base, base + 2, np.full_like(base, 255)]).astype("uint8")
    img = Image.fromarray(arr, "RGBA")

    def P(nx: float, ny: float) -> Tuple[float, float]:
        return nx * w, ny * h

    geo = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(geo, "RGBA")

    def Q(nx: float, ny: float) -> Tuple[float, float]:
        return nx * w * ss, ny * h * ss

    slabs = [
        ([(0.470, 0), (0.545, 0), (0.230, 1), (0.150, 1)], (30, 31, 36, 255)),
        ([(0.545, 0), (0.735, 0), (0.425, 1), (0.230, 1)], (21, 22, 26, 255)),
        ([(0.735, 0), (0.915, 0), (0.640, 1), (0.425, 1)], (27, 28, 32, 255)),
        ([(0.915, 0), (1.000, 0), (1.000, 0.18), (0.760, 1), (0.640, 1)], (17, 18, 21, 255)),
        ([(0.150, 1), (0.230, 1), (0.000, 1), (0.000, 0.60)], (14, 14, 17, 255)),
    ]
    for pts, fill in slabs:
        d.polygon([Q(*p) for p in pts], fill=fill)
    # highlight tepi pelat
    for (a, b) in (((0.470, 0), (0.150, 1)), ((0.545, 0), (0.230, 1)), ((0.735, 0), (0.425, 1))):
        d.line([Q(*a), Q(*b)], fill=(58, 60, 68, 120), width=max(1, h // 540) * ss)
    img.alpha_composite(geo.resize(size, Image.LANCZOS))

    cx, cy = 0.385, 0.53
    radius = 0.165 * h

    # glowing diagonal crimson line (left slab edge)
    line_layer = Image.new("RGBA", size, (0, 0, 0, 0))
    a, b = P(0.455, 0.12), P(0.195, 0.94)
    _glow_line(line_layer, a, b, max(2, h // 300), CRIMSON_DEEP, h * 0.012)
    fade = Image.linear_gradient("L").resize((1, h)).resize(size)
    fade = np.asarray(fade).astype("float32") / 255.0
    fade = np.clip(1.0 - np.abs(fade - 0.5) * 2.2, 0, 1)
    la = np.asarray(line_layer).copy().astype("float32")
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.hypot(xx - cx * w, yy - cy * h)
    # the line stops short of the emblem instead of cutting through it
    la[..., 3] *= fade * np.clip((dist - radius * 1.42) / (radius * 0.25), 0, 1)
    img.alpha_composite(Image.fromarray(la.astype("uint8"), "RGBA"))

    # glow radial merah + emblem
    r2 = (dist / (0.21 * h)) ** 2
    glow = np.exp(-r2 * 1.5)
    glow_rgba = np.zeros((h, w, 4), dtype="uint8")
    glow_rgba[..., 0] = 200
    glow_rgba[..., 1] = 8
    glow_rgba[..., 2] = 30
    glow_rgba[..., 3] = (glow * 100).astype("uint8")
    img.alpha_composite(Image.fromarray(glow_rgba, "RGBA"))
    img.alpha_composite(_emblem_frame(size, (cx * w, cy * h), radius))
    mark = render_mark(int(h * 0.17), CRIMSON_LIGHT)
    # pad before blurring, otherwise the halo is clipped to the mark's box and shows as a square
    pad = int(h * 0.02 * 4)
    padded = Image.new("RGBA", (mark.width + 2 * pad, mark.height + 2 * pad), CRIMSON_LIGHT + (0,))
    padded.alpha_composite(mark, (pad, pad))
    halo = padded.filter(ImageFilter.GaussianBlur(h * 0.02))
    px, py = int(cx * w - mark.width / 2), int(cy * h - mark.height / 2)
    img.alpha_composite(halo, (px - pad, py - pad))
    img.alpha_composite(mark, (px, py))

    # vignette
    vig = Image.radial_gradient("L").resize(size)
    vig = ImageChops.invert(vig).point(lambda v: int(v * 0.45))
    out = Image.composite(Image.new("RGBA", size, (0, 0, 0, 255)), img, vig).convert("RGB")
    return _add_noise(out, 2)


def write_wallpapers(out_dir: Path = ASSETS / "wallpapers") -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for suffix, size in RESOLUTIONS.items():
        for stem, fn in (("prts-wireframe-red", make_wireframe), ("prts-obsidian-emblem", make_obsidian)):
            p = out_dir / f"{stem}{suffix}.png"
            fn(size).save(p, optimize=True)
            written.append(p)
            print(f"[wallpapers] {p.relative_to(ROOT)} {size}")
    return written


# --------------------------------------------------------------------------- plymouth sprites
# Boot storyboard (assets/reference/boot-storyboard.jpg). Full-screen geometry is authored in a
# 1366x768 reference space; prts-crimson.script stretches it to the real screen.
PLY_W, PLY_H = 1366, 768
PLY_CRIMSON = (161, 23, 48)  # sampled from the storyboard
# Reveal polygons, traced from the two "03 Reveal" panels (1528x920 space)
STAR_W, STAR_H = 1528, 920
BLADES_B = [  # final star: upper-left, upper-right, lower-left, lower-right
    [(322, 0), (776, 462), (470, 270)],
    [(1242, 0), (970, 165), (776, 462)],
    [(318, 920), (586, 760), (776, 462)],
    [(1218, 920), (776, 462), (1075, 652)],
]
BLADES_A = [  # first burst: wider and flatter
    [(0, 0), (776, 462), (300, 250)],
    [(1528, 0), (1120, 140), (776, 462)],
    [(0, 920), (215, 690), (776, 462)],
    [(1528, 920), (776, 462), (1315, 690)],
]
TRIS_B = [
    [(780, 8), (848, 62), (780, 142)], [(772, 780), (704, 860), (772, 916)],
    [(310, 460), (366, 390), (444, 460)], [(4, 466), (122, 466), (4, 586)],
    [(1105, 466), (1240, 466), (1180, 536)], [(1404, 460), (1524, 340), (1524, 460)],
]
TRIS_A = [
    [(4, 340), (150, 460), (4, 460)], [(942, 190), (1052, 108), (1074, 214)],
    [(472, 700), (590, 672), (512, 800)], [(1380, 466), (1524, 466), (1524, 590)],
]


def _to_screen(poly: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    return [(x * PLY_W / STAR_W, y * PLY_H / STAR_H) for x, y in poly]


def _poly_sprite(poly: List[Tuple[float, float]], color: Tuple[int, int, int], ss: int = 4) -> Tuple[Image.Image, int, int]:
    """Anti-aliased polygon cropped to its bounding box; returns (image, x, y) in reference space."""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, y0 = math.floor(min(xs)), math.floor(min(ys))
    w, h = math.ceil(max(xs)) - x0, math.ceil(max(ys)) - y0
    big = Image.new("RGBA", (w * ss, h * ss), color + (0,))
    ImageDraw.Draw(big).polygon([((x - x0) * ss, (y - y0) * ss) for x, y in poly], fill=color + (255,))
    return big.resize((w, h), Image.LANCZOS), x0, y0


def _script_geometry(name: str, items: List[Tuple[int, int, int, int]]) -> str:
    rows = [f"{name}_n = {len(items)};"]
    for i, (x, y, w, h) in enumerate(items):
        rows.append(f"{name}_x[{i}] = {x}; {name}_y[{i}] = {y}; {name}_w[{i}] = {w}; {name}_h[{i}] = {h};")
    return "\n".join(rows)


def write_plymouth(out_dir: Path = ASSETS / "plymouth", script: Path = PLY_SCRIPT) -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("*.png"):
        old.unlink()
    written: List[Path] = []

    def save(img: Image.Image, name: str) -> None:
        p = out_dir / name
        img.save(p, optimize=True)
        written.append(p)

    # 01 Init: diagonal slash + compass ticks
    w, h = 560, 530
    ss = 4
    slash = Image.new("RGBA", (w * ss, h * ss), PLY_CRIMSON + (0,))
    p0, p1 = (4 * ss, (h - 4) * ss), ((w - 4) * ss, 4 * ss)
    nx, ny = p1[1] - p0[1], -(p1[0] - p0[0])
    ln = math.hypot(nx, ny)
    nx, ny = nx / ln * 9 * ss, ny / ln * 9 * ss
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    ImageDraw.Draw(slash).polygon([p0, (mx + nx, my + ny), p1, (mx - nx, my - ny)], fill=PLY_CRIMSON + (255,))
    save(slash.resize((w, h), Image.LANCZOS), "init-slash.png")

    ticks = Image.new("RGBA", (300 * ss, 300 * ss), (240, 240, 240, 0))
    d = ImageDraw.Draw(ticks)
    c = 150 * ss
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        d.line([(c + dx * 104 * ss, c + dy * 104 * ss), (c + dx * 134 * ss, c + dy * 134 * ss)],
               fill=(240, 240, 240, 255), width=5 * ss)
    for ang in (45, 135, 225, 315):
        a = math.radians(ang)
        d.line([(c + math.cos(a) * 112 * ss, c + math.sin(a) * 112 * ss),
                (c + math.cos(a) * 130 * ss, c + math.sin(a) * 130 * ss)], fill=(128, 128, 132, 255), width=3 * ss)
    save(ticks.resize((300, 300), Image.LANCZOS), "init-ticks.png")

    # 01b / 02: the pet (assembles from two halves, then sits above the loading bar)
    pet = render_mark(360, PLY_CRIMSON)
    pet = pet.crop(pet.getbbox())
    save(pet, "emblem.png")
    half = pet.width // 2
    left = Image.new("RGBA", pet.size, (0, 0, 0, 0))
    right = left.copy()
    left.paste(pet.crop((0, 0, half, pet.height)), (0, 0))
    right.paste(pet.crop((half, 0, pet.width, pet.height)), (half, 0))
    save(left, "emblem-left.png")
    save(right, "emblem-right.png")
    for i, poly in enumerate(([(0, 0), (30, 22), (0, 44)], [(30, 0), (0, 22), (30, 44)])):
        save(_poly_sprite(poly, (250, 250, 250))[0], f"init-wing-{i}.png")

    bar_w, bar_h = 400, 6
    save(Image.new("RGBA", (bar_w, bar_h), (48, 48, 52, 255)), "progress-bg.png")
    save(Image.new("RGBA", (bar_w, bar_h), (255, 255, 255, 255)), "progress-fill.png")
    save(Image.new("RGBA", (4, 4), PLY_CRIMSON + (255,)), "px-crimson.png")
    save(Image.new("RGBA", (10, 10), (255, 255, 255, 255)), "bullet.png")

    # 03 Reveal
    geometry = []
    for name, polys, color in (("blade_a", BLADES_A, PLY_CRIMSON), ("tri_a", TRIS_A, (252, 252, 252)),
                               ("blade_b", BLADES_B, PLY_CRIMSON), ("tri_b", TRIS_B, (252, 252, 252))):
        boxes = []
        for i, poly in enumerate(polys):
            img, x, y = _poly_sprite(_to_screen(poly), color)
            save(img, f"{name.replace('_', '-')}-{i}.png")
            boxes.append((x, y, img.width, img.height))
        geometry.append(_script_geometry(name, boxes))

    # thin diagonal of the first burst
    img, x, y = _poly_sprite(_to_screen([(1000, 140), (1003, 143), (600, 800), (597, 797)]), PLY_CRIMSON)
    save(img, "diagonal.png")
    geometry.append(_script_geometry("diag", [(x, y, img.width, img.height)]))

    if script.exists():
        text = script.read_text(encoding="utf-8")
        head, rest = text.split("# >>> geometry (generated by scripts/prepare-assets.py)\n")
        _, tail = rest.split("# <<< geometry\n")
        script.write_text(head + "# >>> geometry (generated by scripts/prepare-assets.py)\n" + "\n".join(geometry)
                          + "\n# <<< geometry\n" + tail, encoding="utf-8")
    print(f"[plymouth] {len(written)} sprites written to {out_dir.relative_to(ROOT)}")
    return written


# --------------------------------------------------------------------------- entry
def main() -> int:
    ap = argparse.ArgumentParser(description="Closure OS asset pipeline")
    ap.add_argument("--all", action="store_true", help="run all stages (default)")
    ap.add_argument("--sprites", action="store_true")
    ap.add_argument("--wallpapers", action="store_true")
    ap.add_argument("--icons", action="store_true")
    ap.add_argument("--plymouth", action="store_true")
    ap.add_argument("--sheet", type=Path, default=SHEET)
    ap.add_argument("--height", type=int, default=SPRITE_HEIGHT)
    args = ap.parse_args()
    run_all = args.all or not (args.sprites or args.wallpapers or args.icons or args.plymouth)
    if run_all or args.sprites:
        slice_sprites(args.sheet, height=args.height)
        split_companion()
    if run_all or args.icons:
        write_icons()
    if run_all or args.wallpapers:
        write_wallpapers()
    if run_all or args.plymouth:
        write_plymouth()
    return 0


if __name__ == "__main__":
    sys.exit(main())
