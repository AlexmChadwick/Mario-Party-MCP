"""Check live display and capture geometry independently of the Wii driver."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from party.recording import WII_LAYOUT, gameplay_filter
from party.wii_studio import Studio, game_picture


def source():
    # Anamorphic frame with a square when displayed at the intended 16:9.
    frame = Image.new("RGB", (640, 480), "red")
    frame.paste("green", (80, 0, 560, 480))
    frame.paste("white", (260, 160, 380, 320))
    return frame


class WiiVideo(unittest.TestCase):
    def test_gameplay_is_square_pixel_and_borderless(self):
        picture = game_picture(source())
        self.assertEqual(picture.size, (960, 720))
        self.assertEqual(picture.getpixel((0, 0)), (0, 128, 0))
        self.assertEqual(picture.getpixel((959, 719)), (0, 128, 0))
        mask = picture.getchannel("B").point(lambda v: 255 if v >= 128 else 0)
        self.assertEqual(mask.getbbox(), (360, 240, 600, 480))

    def test_preview_keeps_banners_but_capture_excludes_them(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Mock()
            d.image.return_value = source()
            d.sound.return_value = bytes(6400)
            for width in (960, 1280):
                enc = Mock(width=width)
                obj = SimpleNamespace(
                    preview=Path(folder) / "frame.jpg",
                    d=d,
                    encoder=enc,
                    scores=[],
                    turn=1,
                    total=50,
                    active=None,
                )
                Studio.render(obj)
                with Image.open(obj.preview) as image:
                    self.assertEqual(image.width * 9, image.height * 16)
                    self.assertGreater(image.getpixel((5, 10))[0], 240)
                picture, sound = enc.write.call_args.args
                result = Image.frombytes("RGB", (width, 720), picture)
                self.assertEqual(
                    result.crop((0, 0, 960, 720)).tobytes(),
                    game_picture(source()).tobytes(),
                )
                self.assertEqual(len(sound), 6400)
                if width == 1280:
                    self.assertNotEqual(result.getpixel((970, 20)), (0, 128, 0))

    def test_narration_only_corrects_legacy_wii_captures_once(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            wii = base / "Party Watch 2026-01-01 00.00.00 MP8 demo_123"
            wii.mkdir()
            normal = "crop=960:720:0:0"
            self.assertEqual(
                gameplay_filter(base / "Party Watch 2026-01-01 00.00.00 MP3 test"),
                normal,
            )
            self.assertTrue(
                gameplay_filter(wii).startswith("crop=720:720:120:0,scale=960:720")
            )
            (wii / WII_LAYOUT).touch()
            self.assertEqual(gameplay_filter(wii), normal)
