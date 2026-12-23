#!/usr/bin/env python3
"""Closure OS — asset pipeline (PRTS-Crimson).

Generates every visual asset used by GRUB, Plymouth, SDDM, labwc and Quickshell
from the sources in ``assets/source`` and ``assets/reference``:

  sprites     Auto-slice the 2D sprite sheet (3 Closure characters) and remove the black background
              -> assets/sprites/act{1,2,3}_*.png  (about 450 px tall, transparent)
  wallpapers  prts-wireframe-red.png   (GRUB + SDDM + lock screen, 1920x1080 and 1366x768)
              prts-obsidian-emblem.png (default desktop wallpaper on first install)
  icons       PRTS emblem + mark + 6 dock icons (SVG, single source of truth)
  plymouth    Boot sprites for the Init, Emblem/Loading and Reveal (shards) phases

The output is committed, so ISO builds do not depend on this script.
Run it again only when the sources change:   python3 scripts/prepare-assets.py --all

Dependencies: python-pillow, python-numpy (scipy optional, used to fill alpha holes).
"""

from __future__ import annotations

import argparse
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


# --------------------------------------------------------------------------- brand geometry
# PRTS emblem (butterfly): single source of truth for both SVG and raster.
EMBLEM_VIEWBOX = (328, 410)
_WING = {
    "body": [(0, 2), (157, 173), (0, 360)],
    "hollow_top": [(37, 92), (92, 168), (37, 168)],
    "hollow_bottom": [(37, 254), (92, 178), (37, 178)],
    "slit": [(92, 169), (157, 173), (92, 177)],
}
EMBLEM_V = [(70, 298), (164, 378), (258, 298)]
EMBLEM_V_WIDTH = 34
EMBLEM_MID_X = 164


def v_polygon() -> List[Tuple[float, float]]:
    """Chevron polygon 'V' (square-cut ends, sharp miter joint)."""
    (x0, y0), (x1, y1), (x2, y2) = EMBLEM_V
    hw = EMBLEM_V_WIDTH / 2

    def unit(ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        return dx / ln, dy / ln

    d1 = unit(x0, y0, x1, y1)
    d2 = unit(x1, y1, x2, y2)
    n1 = (d1[1], -d1[0])  # normal pointing "up" (inside of the V)
    n2 = (d2[1], -d2[0])
    nm = (n1[0] + n2[0], n1[1] + n2[1])
    nl = math.hypot(*nm)
    nm = (nm[0] / nl, nm[1] / nl)
    miter = hw / (nm[0] * n1[0] + nm[1] * n1[1])
    top = [(x0 + n1[0] * hw, y0 + n1[1] * hw), (x1 + nm[0] * miter, y1 + nm[1] * miter), (x2 + n2[0] * hw, y2 + n2[1] * hw)]
    bot = [(x2 - n2[0] * hw, y2 - n2[1] * hw), (x1 - nm[0] * miter, y1 - nm[1] * miter), (x0 - n1[0] * hw, y0 - n1[1] * hw)]
    return top + bot


def _mirror(points: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    return [(2 * EMBLEM_MID_X - x, y) for x, y in points]


def emblem_svg(color: str = "#e60026") -> str:
    def poly(points: List[Tuple[float, float]]) -> str:
        return "M" + " L".join(f"{x:g},{y:g}" for x, y in points) + " Z"

    path = []
    for pts in (_WING["body"], _WING["hollow_top"], _WING["hollow_bottom"], _WING["slit"]):
        path.append(poly(pts))
        path.append(poly(_mirror(pts)))
    path.append(poly(v_polygon()))
    w, h = EMBLEM_VIEWBOX
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n'
        f'  <title>Closure PRTS Emblem</title>\n'
        f'  <path fill="{color}" fill-rule="evenodd" d="{" ".join(path)}"/>\n'
        f"</svg>\n"
    )


def render_emblem(height: int, color: Tuple[int, int, int] = CRIMSON, ss: int = 4) -> Image.Image:
    w0, h0 = EMBLEM_VIEWBOX
    scale = height / h0 * ss
    size = (round(w0 * scale), round(h0 * scale))
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)

    def tp(points):
        return [(x * scale, y * scale) for x, y in points]

    for key in ("body",):
        d.polygon(tp(_WING[key]), fill=255)
        d.polygon(tp(_mirror(_WING[key])), fill=255)
    for key in ("hollow_top", "hollow_bottom", "slit"):
        d.polygon(tp(_WING[key]), fill=0)
        d.polygon(tp(_mirror(_WING[key])), fill=0)
    d.polygon(tp(v_polygon()), fill=255)
    mask = mask.resize((round(w0 * height / h0), height), Image.LANCZOS)
    img = Image.new("RGBA", mask.size, color + (0,))
    img.putalpha(mask)
    return img


# "C" mark (double chevron) for the wallpaper centre and HUD icon.
MARK_VIEWBOX = (100, 100)
MARK_POLYS = [
    [(58, 8), (74, 8), (38, 50), (74, 92), (58, 92), (22, 50)],
    [(78, 26), (92, 26), (68, 50), (92, 74), (78, 74), (54, 50)],
]


def mark_svg(color: str = "#e60026") -> str:
    paths = " ".join("M" + " L".join(f"{x},{y}" for x, y in p) + " Z" for p in MARK_POLYS)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">\n'
        "  <title>Closure Mark</title>\n"
        f'  <path fill="{color}" d="{paths}"/>\n</svg>\n'
    )


def render_mark(size: int, color: Tuple[int, int, int] = CRIMSON, ss: int = 4) -> Image.Image:
    scale = size / MARK_VIEWBOX[0] * ss
    mask = Image.new("L", (round(100 * scale), round(100 * scale)), 0)
    d = ImageDraw.Draw(mask)
    for poly in MARK_POLYS:
        d.polygon([(x * scale, y * scale) for x, y in poly], fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    img = Image.new("RGBA", mask.size, color + (0,))
    img.putalpha(mask)
    return img


# --------------------------------------------------------------------------- icons (SVG)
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
        '  <circle cx="24" cy="24" r="18"/>\n  <circle cx="24" cy="24" r="7"/>\n'
        '  <line x1="24" y1="17" x2="41" y2="17"/>\n  <line x1="17.9" y1="27.5" x2="9.5" y2="42"/>\n'
        '  <line x1="30.1" y1="27.5" x2="21.6" y2="41.9"/>',
    ),
    "files": _icon(
        "File Manager",
        '  <path d="M5 13 a3 3 0 0 1 3-3 h10 l5 5 h17 a3 3 0 0 1 3 3 v18 a3 3 0 0 1-3 3 H8 a3 3 0 0 1-3-3 Z"/>\n'
        '  <line x1="5" y1="20" x2="43" y2="20"/>',
    ),
    "code": _icon(
        "VS Code",
        '  <polyline points="33,7 10,27 33,41"/>\n  <polyline points="33,7 42,11 42,37 33,41"/>\n'
        '  <line x1="33" y1="7" x2="33" y2="41"/>\n  <line x1="10" y1="22" x2="10" y2="32"/>',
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


def write_icons(out_dir: Path = ASSETS / "icons") -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, svg in DOCK_ICONS.items():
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


def make_obsidian(size: Tuple[int, int]) -> Image.Image:
    """Desktop wallpaper: diagonal obsidian slabs, crimson line and a glowing 'C' mark."""
    w, h = size
    ss = 1
    img = Image.new("RGBA", size, (11, 11, 14, 255))
    # gradien dasar
    ys = np.linspace(0, 1, h)[:, None]
    xs = np.linspace(0, 1, w)[None, :]
    base = 10 + 9 * (1 - ys) * (0.6 + 0.4 * xs)
    arr = np.dstack([base, base, base + 2, np.full_like(base, 255)]).astype("uint8")
    img = Image.fromarray(arr, "RGBA")
    d = ImageDraw.Draw(img, "RGBA")

    def P(nx: float, ny: float) -> Tuple[float, float]:
        return nx * w, ny * h

    slabs = [
        ([(0.470, 0), (0.545, 0), (0.230, 1), (0.150, 1)], (30, 31, 36, 255)),
        ([(0.545, 0), (0.735, 0), (0.425, 1), (0.230, 1)], (21, 22, 26, 255)),
        ([(0.735, 0), (0.915, 0), (0.640, 1), (0.425, 1)], (27, 28, 32, 255)),
        ([(0.915, 0), (1.000, 0), (1.000, 0.18), (0.760, 1), (0.640, 1)], (17, 18, 21, 255)),
        ([(0.150, 1), (0.230, 1), (0.000, 1), (0.000, 0.60)], (14, 14, 17, 255)),
    ]
    for pts, fill in slabs:
        d.polygon([P(*p) for p in pts], fill=fill)
    # highlight tepi pelat
    for (a, b) in (((0.470, 0), (0.150, 1)), ((0.545, 0), (0.230, 1)), ((0.735, 0), (0.425, 1))):
        d.line([P(*a), P(*b)], fill=(58, 60, 68, 120), width=max(1, h // 540))

    # low-poly facets around the emblem
    cx, cy = 0.372, 0.615
    rnd = random.Random(42)
    ring = []
    for i in range(9):
        ang = i / 9 * math.tau + 0.3
        rad = 0.11 + rnd.random() * 0.07
        ring.append((cx + math.cos(ang) * rad * 0.62, cy + math.sin(ang) * rad))
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        shade = 20 + rnd.randint(0, 20)
        d.polygon([P(cx, cy), P(*a), P(*b)], fill=(shade, shade + 1, shade + 5, 235))
        d.line([P(*a), P(*b)], fill=(70, 72, 82, 70), width=1)

    # glowing diagonal crimson line (left slab edge)
    line_layer = Image.new("RGBA", size, (0, 0, 0, 0))
    a, b = P(0.455, 0.12), P(0.195, 0.94)
    _glow_line(line_layer, a, b, max(2, h // 300), CRIMSON_DEEP, h * 0.012)
    fade = Image.linear_gradient("L").resize((1, h)).resize(size)
    fade = np.asarray(fade).astype("float32") / 255.0
    fade = np.clip(1.0 - np.abs(fade - 0.5) * 2.2, 0, 1)
    la = np.asarray(line_layer).copy().astype("float32")
    la[..., 3] *= fade
    img.alpha_composite(Image.fromarray(la.astype("uint8"), "RGBA"))

    # glow radial merah + emblem
    glow = np.zeros((h, w), dtype="float32")
    yy, xx = np.mgrid[0:h, 0:w]
    r2 = ((xx - cx * w) / (0.19 * h)) ** 2 + ((yy - cy * h) / (0.19 * h)) ** 2
    glow = np.exp(-r2 * 1.6)
    glow_rgba = np.zeros((h, w, 4), dtype="uint8")
    glow_rgba[..., 0] = 200
    glow_rgba[..., 1] = 8
    glow_rgba[..., 2] = 30
    glow_rgba[..., 3] = (glow * 140).astype("uint8")
    img.alpha_composite(Image.fromarray(glow_rgba, "RGBA"))
    mark = render_mark(int(h * 0.17), CRIMSON_LIGHT)
    halo = mark.filter(ImageFilter.GaussianBlur(h * 0.02))
    px, py = int(cx * w - mark.width / 2), int(cy * h - mark.height / 2)
    img.alpha_composite(halo, (px, py))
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
def _glow(img: Image.Image, radius: float, strength: float = 1.0) -> Image.Image:
    pad = int(radius * 3)
    canvas = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (0, 0, 0, 0))
    canvas.alpha_composite(img, (pad, pad))
    blurred = canvas.filter(ImageFilter.GaussianBlur(radius))
    if strength != 1.0:
        a = blurred.getchannel("A").point(lambda v: min(255, int(v * strength)))
        blurred.putalpha(a)
    blurred.alpha_composite(canvas)
    return blurred


def write_plymouth(out_dir: Path = ASSETS / "plymouth") -> List[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []

    def save(img: Image.Image, name: str) -> None:
        p = out_dir / name
        img.save(p, optimize=True)
        written.append(p)

    # Phase 1 — Init: red diagonal slash + compass cross ticks
    size = 520
    ss = 3
    slash = Image.new("RGBA", (size * ss, size * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(slash)
    p0, p1 = (size * ss * 0.04, size * ss * 0.96), (size * ss * 0.96, size * ss * 0.04)
    nx, ny = (p1[1] - p0[1]), -(p1[0] - p0[0])
    ln = math.hypot(nx, ny)
    nx, ny = nx / ln, ny / ln
    wmax = 5 * ss
    d.polygon([p0, ((p0[0] + p1[0]) / 2 + nx * wmax, (p0[1] + p1[1]) / 2 + ny * wmax), p1,
               ((p0[0] + p1[0]) / 2 - nx * wmax, (p0[1] + p1[1]) / 2 - ny * wmax)], fill=CRIMSON + (255,))
    slash = slash.resize((size, size), Image.LANCZOS)
    save(_glow(slash, 6, 0.9), "init-slash.png")

    ticks = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(ticks)
    c = 130
    for (x0, y0, x1, y1) in ((c, c - 78, c, c - 60), (c, c + 60, c, c + 78), (c - 78, c, c - 60, c), (c + 60, c, c + 78, c)):
        d.line([(x0, y0), (x1, y1)], fill=(245, 245, 245, 255), width=3)
    for ang in (45, 135, 225, 315):
        r0, r1 = 70, 82
        a = math.radians(ang)
        d.line([(c + math.cos(a) * r0, c + math.sin(a) * r0), (c + math.cos(a) * r1, c + math.sin(a) * r1)],
               fill=(150, 150, 150, 200), width=2)
    save(ticks, "init-ticks.png")

    # Phase 2 — Emblem + progress bar
    save(_glow(render_emblem(300, CRIMSON_DEEP), 10, 0.55), "emblem.png")
    bar_w, bar_h = 400, 4
    save(Image.new("RGBA", (bar_w, bar_h), (52, 52, 56, 255)), "progress-bg.png")
    save(Image.new("RGBA", (bar_w, bar_h), (255, 255, 255, 255)), "progress-fill.png")
    save(Image.new("RGBA", (4, 4), CRIMSON + (255,)), "px-crimson.png")

    # Phase 3 — Reveal: slim spokes (base at the bottom, tip on top) + white shards
    def spoke(length: int, half_w: int) -> Image.Image:
        """Pointed spoke on a symmetric canvas (centre pivot) so Plymouth Rotate() stays centred."""
        s = Image.new("RGBA", (half_w * 2 + 8, length * 2), (0, 0, 0, 0))
        dd = ImageDraw.Draw(s)
        cx = half_w + 4
        dd.polygon([(cx, 0), (cx + half_w, int(length * 0.62)), (cx + half_w * 0.15, length), (cx - half_w * 0.15, length),
                    (cx - half_w, int(length * 0.62))], fill=CRIMSON_DEEP + (255,))
        return s

    # Plymouth's Image.Rotate() keeps the original canvas size and clips rotated shapes,
    # so every spoke and shard is pre-rotated here on a square canvas.
    for i in range(8):
        length, half_w, angle = (420, 36, 45 + i * 90) if i < 4 else (280, 28, 22.5 + (i - 4) * 90)
        src = spoke(length, half_w)
        canvas = Image.new("RGBA", (length * 2, length * 2), (0, 0, 0, 0))
        canvas.alpha_composite(src, ((canvas.width - src.width) // 2, 0))
        save(canvas.rotate(angle, resample=Image.BICUBIC), f"reveal-spoke-{i}.png")
    shard = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(shard).polygon([(16, 16), (48, 16), (16, 48)], fill=(250, 250, 250, 255))
    for i in range(6):
        save(shard.rotate(i * 60, resample=Image.BICUBIC), f"reveal-shard-{i}.png")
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
    if run_all or args.icons:
        write_icons()
    if run_all or args.wallpapers:
        write_wallpapers()
    if run_all or args.plymouth:
        write_plymouth()
    return 0


if __name__ == "__main__":
    sys.exit(main())
