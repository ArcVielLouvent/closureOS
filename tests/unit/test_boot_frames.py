import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "e2e"))

from PIL import Image, ImageDraw  # noqa: E402

import boot_frames  # noqa: E402

CRIMSON = (160, 22, 46)


def _screen() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (640, 480), (0, 0, 0))
    return image, ImageDraw.Draw(image)


def _boot_menu() -> Image.Image:
    image, draw = _screen()
    draw.rectangle((44, 175, 596, 335), outline=(200, 0, 40))
    draw.rectangle((48, 215, 592, 231), fill=(220, 0, 40))
    draw.rectangle((208, 376, 424, 390), fill=(220, 0, 40))
    return image


def _emblem() -> Image.Image:
    image, draw = _screen()
    draw.ellipse((270, 150, 370, 270), fill=CRIMSON)
    return image


class BootFramesTest(unittest.TestCase):
    def test_boot_menu_is_not_mistaken_for_the_splash(self) -> None:
        self.assertFalse(boot_frames.is_splash(_boot_menu()))
        self.assertFalse(boot_frames.is_splash(_screen()[0]))

    def test_emblem_on_black_is_the_splash(self) -> None:
        self.assertTrue(boot_frames.is_splash(_emblem()))

    def test_frames_of_the_boot_animation_are_detected_on_real_screens(self) -> None:
        script = (ROOT / "themes" / "plymouth-prts-crimson" / "prts-crimson.script").read_text()
        place = {int(n): (int(x), int(y)) for n, x, y in re.findall(r"fx\[(\d+)\] = (\d+); fy\[\d+\] = (\d+);", script)}
        for n in (30, 60, 100, 134):  # intro, and the loading stretch a boot spends the most time in
            with Image.open(ROOT / "assets" / "plymouth" / f"frame-{n}.png") as frame:
                drawn = Image.new("RGB", (1366, 768))
                drawn.paste(frame.convert("RGB"), place[n])
            for width, height in ((1280, 800), (1366, 768), (1920, 1080), (1024, 768)):
                k = min(width / 1366, height / 768)
                shown = drawn.resize((int(1366 * k), int(768 * k)))
                screen = Image.new("RGB", (width, height))
                screen.paste(shown, ((width - shown.width) // 2, (height - shown.height) // 2))
                self.assertTrue(boot_frames.is_splash(screen), f"frame {n} at {width}x{height}")

    def test_recorder_drops_repeats_and_reports_the_splash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            recorder = boot_frames.BootRecorder(None, Path(tmp))
            for frame in (_boot_menu(), _boot_menu(), _emblem(), _emblem()):
                recorder.ticks += 1
                recorder.add(frame)
            report = recorder.finish()
            self.assertEqual(report["distinct_frames"], 2)
            self.assertEqual(report["splash_frames"], 1)
            self.assertTrue(report["splash_seen"])
            self.assertTrue((Path(tmp) / "01_boot_plymouth.png").exists())
            self.assertTrue((Path(tmp) / "01_boot_sheet.png").exists())


if __name__ == "__main__":
    unittest.main()
