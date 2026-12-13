"""Check live display and capture geometry independently of the Wii driver."""

import tempfile
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from party.recording import WII_LAYOUT, gameplay_filter
from party.tycoon import results_visible
from party.wii_studio import Studio, game_picture


def source(widescreen):
    # Red edges are gameplay in 4:3 and side panels in older 16:9 states.
    frame = Image.new("RGB", (640, 480), "red")
    frame.paste("green", (80, 0, 560, 480))
    radius = 60 if widescreen else 80
    frame.paste("white", (320 - radius, 160, 320 + radius, 320))
    return frame


class WiiVideo(unittest.TestCase):
    def test_strategy_note_never_reaches_captions_or_recorded_sidebar(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            d = Mock()
            d.image.return_value = source(False)
            enc = Mock(width=1280, cues=root / "Moves.jsonl", frames=30)
            state = SimpleNamespace(
                preview=root / "frame.jpg",
                widescreen=False,
                d=d,
                encoder=enc,
                turn=7,
                total=50,
                active="Astra",
                awards=SimpleNamespace(frames=0),
                api={"Astra": SimpleNamespace(model="local-test")},
                scores=[
                    {
                        "name": "Astra",
                        "character": "Mario",
                        "port": 1,
                        "stars": 2,
                        "coins": 23,
                    }
                ],
                thoughts={
                    "Astra": {
                        "turn": 7,
                        "move": "Roll.",
                        "reason": "Save coins.",
                        "plan": "Target the center.",
                    }
                },
            )
            with patch(
                "party.wii_studio.sidebar", return_value=Image.new("RGB", (320, 720))
            ) as render:
                Studio.render(state, publication=True)
            for text in [enc.cues.read_text(), str(render.call_args)]:
                self.assertIn("Save coins.", text)
                self.assertNotIn("Target the center.", text)

    def test_gameplay_is_square_pixel_and_borderless(self):
        for wide in (False, True):
            picture = game_picture(source(wide), widescreen=wide)
            self.assertEqual(picture.size, (960, 720))
            edge = (0, 128, 0) if wide else (255, 0, 0)
            self.assertEqual(picture.getpixel((0, 0)), edge)
            self.assertEqual(picture.getpixel((959, 719)), edge)
            mask = picture.getchannel("B").point(lambda v: 255 if v >= 128 else 0)
            self.assertEqual(mask.getbbox(), (360, 240, 600, 480))

    def test_results_require_both_buttons_in_the_same_layout(self):
        for left, right in ((108, 584), (161, 518)):
            frame = Image.new("RGB", (640, 480))
            frame.putpixel((left, 416), (27, 28, 120))
            self.assertFalse(results_visible(frame))
            frame.putpixel((right, 433), (165, 109, 140))
            self.assertTrue(results_visible(frame))
            frame.putpixel((left, 416), (0, 0, 0))
            self.assertFalse(results_visible(frame))

    def test_preview_and_recording_share_the_same_playfield(self):
        with tempfile.TemporaryDirectory() as folder:
            d = Mock()
            d.sound.return_value = bytes(6400)
            for width, wide in product((960, 1280), (False, True)):
                d.image.return_value = source(wide)
                enc = Mock(width=width)
                obj = SimpleNamespace(
                    preview=Path(folder) / "frame.jpg",
                    widescreen=wide,
                    d=d,
                    encoder=enc,
                    scores=[],
                    turn=1,
                    total=50,
                    active=None,
                )
                Studio.render(obj)
                with Image.open(obj.preview) as image:
                    self.assertEqual(image.size, (960, 720))
                    self.assertEqual(image.getpixel((5, 10))[0] > 240, not wide)
                picture, sound = enc.write.call_args.args
                result = Image.frombytes("RGB", (width, 720), picture)
                self.assertEqual(
                    result.crop((0, 0, 960, 720)).tobytes(),
                    game_picture(source(wide), widescreen=wide).tobytes(),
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
