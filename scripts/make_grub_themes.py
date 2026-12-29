#!/usr/bin/env python3
"""Builds the three Closure OS boot menu themes from the artwork in assets/grub.

    python3 scripts/make_grub_themes.py            # writes themes/grub-closure/

The artwork carries the frame, header and key hints; GRUB draws only the menu entries, the selection
bar and the icons on top of it. Nothing in a background may promise a countdown: the menu waits.
Needs Pillow, grub-mkfont, JetBrains Mono, EB Garamond and Noto Sans CJK (all free fonts).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "assets" / "grub"
OUT = ROOT / "themes" / "grub-closure"
W, H = 1366, 768

JBM = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-{}.ttf"
SERIF = "/usr/share/fonts/opentype/ebgaramond/EBGaramond12-Regular.otf"
CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"


def mono(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(JBM.format(weight), size)


def cover(path: Path) -> Image.Image:
    """Scale and centre-crop to the 16:9 boot resolution."""
    im = Image.open(path).convert("RGB")
    scale = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left, top = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((left, top, left + W, top + H)).convert("RGBA")


def frost(im: Image.Image, box: tuple, tint: tuple, radius: int) -> None:
    """A translucent panel: whatever is behind it is blurred away."""
    region = im.crop(box).filter(ImageFilter.GaussianBlur(radius))
    region.alpha_composite(Image.new("RGBA", region.size, tint))
    im.paste(region, box[:2])


def overlay(im: Image.Image, paint) -> None:
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    paint(ImageDraw.Draw(layer))
    im.alpha_composite(layer)


def erase(im: Image.Image, box: tuple, threshold: int) -> None:
    """Remove light lettering on a dark ground inside box (inpainted, so no visible patch is left)."""
    rgb = np.array(im.crop(box).convert("RGB"))
    mask = (cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY) > threshold).astype(np.uint8) * 255
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=2)
    clean = cv2.inpaint(rgb, mask, 5, cv2.INPAINT_TELEA)
    im.paste(Image.fromarray(clean).convert("RGBA"), box[:2])


def shade_left(im: Image.Image, width: int, alpha: int) -> None:
    def paint(d):
        for x in range(width):
            d.line([(x, 0), (x, H)], fill=(4, 8, 12, int(alpha * (1 - (x / width) ** 1.6))))
    overlay(im, paint)


def brackets(d: ImageDraw.ImageDraw, box: tuple, size: int, color: tuple, width: int = 2) -> None:
    x0, y0, x1, y1 = box
    for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        d.line([(cx, cy), (cx + dx * size, cy)], fill=color, width=width)
        d.line([(cx, cy), (cx, cy + dy * size)], fill=color, width=width)


def amiya() -> Image.Image:
    cyan, white, grey = (20, 200, 240, 255), (244, 248, 250, 255), (178, 190, 198, 255)
    im = cover(ART / "amiya.jpg")
    erase(im, (0, 14, 210, 172), 62)  # the artist's link block, which the header would sit on
    shade_left(im, 640, 225)
    panel = (44, 190, 524, 648)
    frost(im, panel, (8, 14, 20, 172), 7)
    frost(im, (0, 692, W, H), (8, 14, 20, 205), 5)

    def paint(d):
        d.text((44, 46), "CLOSURE OS //", font=mono(31, "Bold"), fill=white)
        d.text((44 + d.textlength("CLOSURE OS // ", font=mono(31, "Bold")), 46), "GNU GRUB",
               font=mono(31, "Bold"), fill=cyan)
        d.text((45, 90), "RHODES ISLAND // BOOTLOADER", font=mono(15), fill=grey)
        d.line([(44, 114), (340, 114), (362, 96), (500, 96)], fill=(150, 170, 182, 150), width=1)
        d.text((45, 128), "[ SYSTEM: READY // KERNEL: ZEN ]", font=mono(11), fill=grey)
        for x in range(panel[0] + 22, panel[2], 30):
            for y in range(panel[1] + 22, panel[3], 30):
                d.point((x, y), fill=(160, 200, 215, 60))
        d.rectangle(panel, outline=(130, 160, 175, 95))
        brackets(d, (panel[0] + 7, panel[1] + 7, panel[2] - 7, panel[3] - 7), 10, cyan)
        d.line([(panel[0], 182), (panel[0] + 128, 182)], fill=cyan, width=2)
        d.line([(panel[0] + 128, 182), (panel[2], 182)], fill=(150, 170, 182, 90), width=1)
        d.line([(panel[0], 654), (panel[0] + 46, 654)], fill=cyan, width=2)
        x = 44
        for key, word in (("[↑↓]", "Select"), ("[Enter]", "Boot"), ("[E]", "Edit"), ("[C]", "Console")):
            d.text((x, 704), f"{key} {word}", font=mono(15), fill=white)
            x += d.textlength(f"{key} {word}", font=mono(15)) + 32
        d.text((W - 44, 704), "Waiting for your choice", font=mono(15), fill=cyan, anchor="ra")
        d.line([(0, 737), (W, 737)], fill=(150, 170, 182, 70))
        d.text((44, 746), "STAGE_01 // PRTS-CRIMSON // GRUB_X86_64", font=mono(10), fill=grey)
        d.text((W - 44, 746), "CLOSURE OS // NO AUTO-BOOT", font=mono(10), fill=grey, anchor="ra")

    overlay(im, paint)
    return im


def ember() -> Image.Image:
    orange, white, grey = (255, 126, 66, 255), (238, 234, 228, 255), (168, 166, 164, 255)
    im = Image.open(ART / "ember.jpg").convert("RGBA")
    panel = (36, 36, 650, 732)
    frost(im, panel, (16, 17, 20, 140), 28)

    def paint(d):
        d.rectangle(panel, outline=(190, 190, 190, 70))
        brackets(d, panel, 22, (205, 205, 205, 165))
        brackets(d, (panel[0] + 8, panel[1] + 8, panel[2] - 8, panel[3] - 8), 12, (205, 205, 205, 90), 1)
        d.line([(266, 36), (274, 43), (410, 43), (418, 36)], fill=(190, 190, 190, 130))
        d.text((70, 72), "CLOSURE OS // GNU GRUB", font=mono(28, "Bold"), fill=white)
        d.text((71, 114), "PRTS-CRIMSON // MEMORY OF EMBERS // X86_64", font=mono(12), fill=grey)
        d.line([(70, 140), (616, 140)], fill=(255, 126, 66, 170), width=1)
        d.line([(70, 650), (616, 650)], fill=(190, 190, 190, 80))
        x = 70
        for key, word in (("[↑↓]", "Select"), ("[Enter]", "Boot"), ("[E]", "Edit"), ("[C]", "Console")):
            d.text((x, 666), f"{key} {word}", font=mono(13), fill=grey)
            x += d.textlength(f"{key} {word}", font=mono(13)) + 24
        d.text((70, 694), "Waiting for your choice", font=mono(13), fill=orange)

    overlay(im, paint)
    return im


def veil() -> Image.Image:
    cream, blue = (230, 220, 200, 255), (74, 116, 204, 255)
    im = Image.open(ART / "veil.jpg").convert("RGBA")
    panel = (28, 132, 424, 638)
    frost(im, panel, (10, 24, 48, 236), 16)

    erase(im, (20, 12, 300, 50), 90)      # "GNU GRUB 2.12"
    erase(im, (1180, 696, 1352, 726), 90)  # "Booting in 5s..."

    def paint(d):
        d.text((28, 16), "CLOSURE OS", font=ImageFont.truetype(SERIF, 27), fill=cream)
        d.text((200, 24), "// GNU GRUB", font=mono(13), fill=cream)
        d.text((W - 29, 702), "Waiting for your choice", font=mono(14), fill=cream, anchor="ra")
        d.rectangle(panel, outline=(120, 140, 180, 110))
        d.rectangle((panel[0] + 8, panel[1] + 8, panel[2] - 8, panel[3] - 8), outline=(230, 220, 200, 90))
        d.text((54, 160), "// BOOTLOADER SELECTION", font=mono(12), fill=cream)
        d.text((53, 176), "SELECT OPERATING SYSTEM", font=ImageFont.truetype(SERIF, 24), fill=cream)
        d.line([(54, 214), (382, 214)], fill=(230, 220, 200, 120))
        for cx in (314, 332, 350, 368):
            d.line([(cx - 4, 210), (cx + 4, 218)], fill=blue, width=2)
            d.line([(cx - 4, 218), (cx + 4, 210)], fill=blue, width=2)
        for x0, y0, x1, y1 in ((22, 162, 60, 128), (392, 128, 430, 162), (22, 608, 60, 642), (392, 642, 430, 608)):
            for t in (0.2, 0.45, 0.7):
                x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                d.line([(x - 4, y - 4), (x + 4, y + 4)], fill=blue, width=1)
            d.line([(x0, y0), (x1, y1)], fill=blue, width=1)
        d.line([(54, 588), (382, 588)], fill=(230, 220, 200, 90))
        d.text((54, 596), "HOST: CLOSURE-OS // KERNEL: LINUX-ZEN", font=mono(11), fill=cream)
        d.text((54, 612), "SYSTEM STATUS: READY", font=mono(11), fill=cream)
        # the Chinese line on the paper card, as it is written in the original artwork
        d.rectangle((540, 619, 700, 635), fill=(206, 199, 193, 255))
        d.line([(545, 626), (554, 626)], fill=(150, 62, 48, 255), width=2)
        d.text((560, 618), "一片花瓣替白昼打结。", font=ImageFont.truetype(CJK, 12), fill=(48, 46, 50, 255))

    overlay(im, paint)
    return im


THEMES = {
    "amiya": {"art": amiya, "menu": (58, 214, 452, 414), "item": "#dfe8ee", "selected": "#ffffff",
              "accent": (20, 200, 240), "fill": (12, 150, 190, 110)},
    "ember": {"art": ember, "menu": (70, 168, 546, 468), "item": "#e8e2da", "selected": "#ffffff",
              "accent": (255, 126, 66), "fill": (170, 72, 32, 105)},
    "veil": {"art": veil, "menu": (40, 232, 372, 348), "item": "#e6dcc8", "selected": "#fff6e4",
             "accent": (214, 204, 180), "fill": (36, 66, 140, 240)},
}
ITEM_HEIGHT = 36
WEST = 26  # room for the marker left of the selected entry
FONTS = (("Regular", 15), ("Bold", 15), ("Regular", 14))


def selection(folder: Path, accent: tuple, fill: tuple) -> None:
    line = (*accent, 255)
    pieces = {"n": (4, 1), "s": (4, 1), "nw": (WEST, 1), "sw": (WEST, 1), "ne": (8, 1), "se": (8, 1)}
    for name, size in pieces.items():
        Image.new("RGBA", size, line).save(folder / f"select_{name}.png")
    Image.new("RGBA", (4, ITEM_HEIGHT), fill).save(folder / "select_c.png")
    west = Image.new("RGBA", (WEST, ITEM_HEIGHT), fill)
    d = ImageDraw.Draw(west)
    d.line([(0, 0), (0, ITEM_HEIGHT)], fill=line, width=1)
    mid = ITEM_HEIGHT // 2
    d.polygon([(9, mid - 6), (19, mid), (9, mid + 6)], fill=line)
    west.save(folder / "select_w.png")
    east = Image.new("RGBA", (8, ITEM_HEIGHT), fill)
    ImageDraw.Draw(east).line([(7, 0), (7, ITEM_HEIGHT)], fill=line, width=1)
    east.save(folder / "select_e.png")


def icons(folder: Path, accent: tuple) -> None:
    """One 16px glyph per kind of entry; GRUB picks it by the menuentry --class."""
    folder.mkdir(exist_ok=True)
    c = (*accent, 255)

    def make(names: tuple, paint) -> None:
        big = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        paint(ImageDraw.Draw(big))
        for name in names:
            big.resize((16, 16), Image.LANCZOS).save(folder / f"{name}.png")

    def arrow_circle(d):
        d.arc((12, 12, 52, 52), 300, 210, fill=c, width=7)
        d.polygon([(34, 4), (56, 14), (38, 26)], fill=c)

    def power(d):
        d.arc((12, 14, 52, 54), 300, 240, fill=c, width=7)
        d.line([(32, 6), (32, 30)], fill=c, width=7)

    def gear(d):
        for a, b in (((28, 4), (36, 60)), ((4, 28), (60, 36))):
            d.rectangle((*a, *b), fill=c)
        d.ellipse((14, 14, 50, 50), fill=c)
        d.ellipse((25, 25, 39, 39), fill=(0, 0, 0, 0))

    def panes(d):
        for x in (10, 36):
            for y in (10, 36):
                d.rectangle((x, y, x + 18, y + 18), fill=c)

    def shield(d):
        d.polygon([(32, 6), (54, 16), (50, 44), (32, 58), (14, 44), (10, 16)], outline=c, width=7)

    def clock(d):
        d.ellipse((8, 8, 56, 56), outline=c, width=7)
        d.line([(32, 18), (32, 33), (44, 40)], fill=c, width=7)

    def terminal(d):
        d.rectangle((6, 12, 58, 52), outline=c, width=6)
        d.line([(16, 24), (26, 32), (16, 40)], fill=c, width=6)
        d.line([(32, 42), (46, 42)], fill=c, width=6)

    make(("closure",), lambda d: d.polygon([(10, 58), (10, 8), (24, 22), (40, 22), (54, 8), (54, 58)], fill=c))
    make(("windows",), panes)
    make(("linux", "gnu-linux", "gnu", "os"), terminal)
    make(("recovery",), shield)
    make(("snapshots", "submenu"), clock)
    make(("firmware", "uefi-firmware"), gear)
    make(("reboot",), arrow_circle)
    make(("shutdown",), power)


def rgb_hex(color: tuple) -> str:
    return "#%02x%02x%02x" % color[:3]


def theme_txt(name: str, spec: dict) -> str:
    x, y, w, h = spec["menu"]

    def pct(value: int, full: int) -> str:
        # GRUB only parses whole percentages ("4.25%" is an error that drops the whole theme): write the
        # remainder as a pixel offset measured on the 1366x768 panel the artwork was made for.
        whole = value * 100 // full
        rest = value - whole * full // 100
        return f"{whole}%+{rest}" if rest else f"{whole}%"

    return f'''# Closure OS boot menu — "{name}" (generated by scripts/make_grub_themes.py)
title-text: ""
desktop-image: "background.png"
desktop-image-scale-method: "stretch"
desktop-color: "#000000"
terminal-font: "JetBrains Mono Regular 14"

+ boot_menu {{
    left = {pct(x, W)}
    top = {pct(y, H)}
    width = {pct(w, W)}
    height = {pct(h, H)}
    item_font = "JetBrains Mono Regular 15"
    selected_item_font = "JetBrains Mono Bold 15"
    item_color = "{spec["item"]}"
    selected_item_color = "{spec["selected"]}"
    item_height = {ITEM_HEIGHT}
    item_spacing = 6
    item_padding = 6
    icon_width = 16
    icon_height = 16
    item_icon_space = 12
    selected_item_pixmap_style = "select_*.png"
    scrollbar = true
    scrollbar_width = 3
}}
'''


def fonts(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for weight, size in FONTS:
        out = folder / f"jbm-{weight.lower()}{size}.pf2"
        flags = ["-b"] if weight == "Bold" else []
        subprocess.run(["grub-mkfont", "-s", str(size), "-n", "JetBrains Mono", *flags,
                        "-r", "0x20-0x7e,0xa0-0xff,0x2013-0x2026,0x2190-0x2193,0x25a0-0x25c0",
                        "-o", str(out), JBM.format(weight)], check=True)


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    fonts(OUT / "fonts")
    for name, spec in THEMES.items():
        folder = OUT / name
        folder.mkdir(parents=True)
        spec["art"]().convert("RGB").save(folder / "background.png", optimize=True)
        selection(folder, spec["accent"], spec["fill"])
        icons(folder / "icons", spec["accent"])
        (folder / "theme.txt").write_text(theme_txt(name, spec), encoding="utf-8")
    print(f"themes written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
