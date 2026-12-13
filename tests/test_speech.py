"""Offline Realtime speech transport, cache and failure tests."""

import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import ImageDraw

from party.players import MOVE_LIMIT, REASON_LIMIT
from party.recording import RecordingError, sidebar
from party.speech import OPENAI_VOICES, cached_line, generate
from party.voiceover import card, spoken


class SpeechTests(unittest.TestCase):
    def test_final_round_sidebar_keeps_last_playable_turn(self):
        self.assertEqual(
            sidebar(51, 50, None, ()).tobytes(),
            sidebar(50, 50, None, ()).tobytes(),
        )

    def test_full_caption_fits_both_layouts(self):
        row = {
            "player": "Luna",
            "character": "Daisy",
            "turn": 2,
            "move": "W" * MOVE_LIMIT,
            "reason": "M" * REASON_LIMIT,
        }
        original = ImageDraw.ImageDraw.text
        drawn = []
        bounds = []

        def measure(canvas, xy, text, *args, **kwargs):
            if text and (set(text) == {"W"} or set(text) == {"M"}):
                drawn.append(text)
                bounds.append(canvas.textbbox(xy, text, font=kwargs["font"]))
            return original(canvas, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", measure):
            sidebar.cache_clear()
            sidebar(2, 20, "Astra", ((0, 18, row["move"], row["reason"], "Daisy", 2),))
            self.assertEqual("".join(drawn), row["move"] + row["reason"])
            self.assertTrue(all(x <= 295 and y <= 58 + 151 for _, _, x, y in bounds))
            drawn.clear()
            bounds.clear()
            bottom = card(row, False, True).height - 7
            self.assertLess(bottom, 640)
            self.assertEqual("".join(drawn), row["move"] + row["reason"])
            self.assertTrue(all(x <= 818 and y <= bottom for _, _, x, y in bounds))

    def test_isolated_voice_and_cached_audio(self):
        block = b"\x00\x08" * 4800
        events = [
            {"type": "session.created"},
            {
                "type": "response.output_audio.delta",
                "delta": base64.b64encode(block).decode(),
            },
            {"type": "response.done", "response": {"status": "completed"}},
        ]
        with (
            tempfile.TemporaryDirectory() as d,
            patch("party.speech.connect") as connect,
        ):
            ws = connect.return_value.__enter__.return_value
            ws.recv.side_effect = [json.dumps(event) for event in events] * 4
            text = spoken({"move": "W" * MOVE_LIMIT, "reason": "M" * REASON_LIMIT})
            self.assertEqual(text, "W" * MOVE_LIMIT + ". " + "M" * REASON_LIMIT)
            for voice in OPENAI_VOICES:
                path = cached_line(Path(d), "dummy", voice, text)
                self.assertEqual(path.read_bytes(), block)
                self.assertEqual(path, cached_line(Path(d), "dummy", voice, text))
                packet = json.loads(ws.send.call_args.args[0])["response"]
                self.assertEqual(packet["conversation"], "none")
                self.assertEqual(packet["audio"]["output"]["voice"], voice)
                self.assertEqual(
                    packet["input"][0]["content"],
                    [{"type": "input_text", "text": text}],
                )
                self.assertNotIn("dummy", str(packet))
            self.assertEqual(connect.call_count, 4)
            self.assertEqual(len(list(Path(d).rglob("*.pcm"))), 4)

    def test_voice_error_does_not_leak_provider_details_or_retry(self):
        with patch("party.speech.connect") as connect:
            ws = connect.return_value.__enter__.return_value
            ws.recv.side_effect = [
                '{"type":"session.created"}',
                '{"type":"error","message":"provider detail"}',
            ]
            with self.assertRaises(RecordingError) as error:
                generate("dummy", "marin", "Test.")
            self.assertNotIn("provider detail", str(error.exception))
            connect.assert_called_once()
