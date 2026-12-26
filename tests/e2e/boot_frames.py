#!/usr/bin/env python3
"""Records what the screen shows while the ISO boots, so the Plymouth splash is seen, not assumed."""

from __future__ import annotations

from pathlib import Path
from typing import List

from PIL import Image, ImageChops, ImageStat

KEEP_LIMIT = 36
CHANGE_THRESHOLD = 1.5  # mean grey-level difference (0-255) that counts as a new frame


def _crimson_and_black(image: Image.Image) -> tuple[float, float]:
    """(share of rows in the middle half that hold crimson, share of black pixels)."""
    small = image.convert("RGB").resize((320, 200))
    pixels = small.load()
    crimson_rows = 0
    black = 0
    for y in range(200):
        row_hit = False
        for x in range(320):
            r, g, b = pixels[x, y]
            if r < 16 and g < 16 and b < 16:
                black += 1
            elif 80 <= x < 240 and r > 90 and g < 60 and b < 90:
                row_hit = True
        crimson_rows += row_hit
    return crimson_rows / 200.0, black / 64000.0


def is_splash(image: Image.Image) -> bool:
    """Crimson artwork that is tall, on a black screen. A boot menu only has thin crimson bars."""
    rows, black = _crimson_and_black(image)
    return rows >= 0.15 and black >= 0.75


class BootRecorder:
    """Takes a screendump on every tick and keeps the frames that differ from the previous one."""

    def __init__(self, qmp, shots_dir: Path) -> None:
        self.qmp = qmp
        self.dir = shots_dir / "boot"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.shots_dir = shots_dir
        self.kept: List[Path] = []
        self.splash: List[Path] = []
        self.ticks = 0
        self._last: Image.Image | None = None

    def capture(self) -> None:
        self.ticks += 1
        ppm = self.dir / "live.ppm"
        png = self.dir / "live.png"
        if not self.qmp.screendump(ppm, png, quiet_if_closed=True):
            return
        with Image.open(png) as frame:
            self.add(frame.convert("RGB"))
        png.unlink(missing_ok=True)

    def add(self, frame: Image.Image) -> None:
        small = frame.convert("L").resize((160, 100))
        if self._last is not None and ImageStat.Stat(ImageChops.difference(small, self._last)).mean[0] < CHANGE_THRESHOLD:
            return
        self._last = small
        splash = is_splash(frame)
        # splash frames are the point of the recording; other screens stop at the limit
        if len(self.kept) >= KEEP_LIMIT and not (splash and len(self.splash) < KEEP_LIMIT):
            return
        path = self.dir / f"boot_{self.ticks:04d}.png"
        frame.save(path, "PNG")
        self.kept.append(path)
        if splash:
            self.splash.append(path)

    def finish(self) -> dict:
        """Writes the headline screenshot and a contact sheet, and reports what was seen."""
        picks = self.splash or self.kept
        if picks:
            with Image.open(picks[len(picks) // 2]) as middle:
                middle.save(self.shots_dir / "01_boot_plymouth.png", "PNG")
        if self.kept:
            columns = 4
            width, height = 320, 200
            rows = (len(self.kept) + columns - 1) // columns
            sheet = Image.new("RGB", (columns * (width + 6), rows * (height + 6)), (70, 70, 70))
            for index, path in enumerate(self.kept):
                with Image.open(path) as frame:
                    sheet.paste(frame.resize((width, height)), ((index % columns) * (width + 6), (index // columns) * (height + 6)))
            sheet.save(self.shots_dir / "01_boot_sheet.png", "PNG")
        return {"ticks": self.ticks, "distinct_frames": len(self.kept), "splash_frames": len(self.splash), "splash_seen": bool(self.splash)}
