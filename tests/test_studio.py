"""App launch configuration and spectator-only publication."""

import unittest
from concurrent.futures import Future
from unittest.mock import MagicMock, patch
from uuid import uuid4

from PIL import Image

from party.display import native_settings
from party.players import Action
from party.room import Room
from party.session import Session
from party.studio import roster


class StudioTests(unittest.TestCase):
    def test_scoreboard_cannot_suspend_automated_play(self):
        frame = Image.new("RGB", (960, 720))
        # Woody Woods scoreboard, 678 and 495 bright pixels in the two probes.
        frame.paste("white", (450, 460, 483, 480))
        frame.paste("white", (450, 480, 468, 481))
        frame.paste("white", (762, 460, 795, 475))
        self.assertTrue(native_settings(frame, 3))
        with (
            patch("party.session.Engine") as engine,
            patch("party.session.Switch"),
            patch("party.session.Display"),
            patch("party.session.summary", side_effect=lambda *_: {"phase": "board"}),
        ):
            engine.return_value.image.return_value = frame
            game = Session(3)
            self.assertTrue(game.info()["settingsMenu"])
            game.native_menus_enabled = False
            state = game.info()
            self.assertFalse(state["settingsMenu"] or state["pauseMenu"])

    def test_shared_key_keeps_profiles_separate_and_leaves_config(self):
        rows = [
            {"kind": "shared", "model": f"model-{i}", "style": f"style-{i}", "key": ""}
            for i in range(4)
        ]
        cfg = {"limit": 25, "seats": rows, "sharedKey": "test-only"}
        cpu, api, threads = roster(cfg)
        self.assertFalse(cpu or threads)
        self.assertNotIn("sharedKey", cfg)
        self.assertEqual(len({id(profile) for profile in api.values()}), 4)
        for i, profile in enumerate(api.values()):
            self.assertEqual(profile.key, "test-only")
            self.assertEqual(profile.model, f"model-{i}")
            self.assertNotIn("style", profile.model_dump())
        self.assertRaises(ValueError, roster, cfg)

    def test_credentials_are_rejected_in_saved_model_names(self):
        rows = [{"kind": "shared", "model": "sk-dummy"}] * 4
        with self.assertRaisesRegex(ValueError, "Check the OpenAI model"):
            roster({"limit": 2000, "seats": rows, "sharedKey": "test-only"})

    def test_mixed_launch(self):
        thread = str(uuid4())
        setup = {
            "seats": [
                {
                    "kind": "api",
                    "model": "sample",
                    "key": "local-test",
                    "style": "slow",
                },
                {"kind": "open"},
                {"kind": "cpu"},
                {"kind": "codex", "thread": thread},
            ],
            "limit": 20,
        }
        cpu, api, threads = roster(setup)
        self.assertEqual(cpu, [2])
        self.assertEqual(list(api), ["Astra"])
        self.assertEqual(threads, {"Luna": thread})
        setup["seats"][1] = setup["seats"][3]
        self.assertRaises(ValueError, roster, setup)
        setup["limit"] = 0
        self.assertRaises(ValueError, roster, setup)

    def test_invalid_key_never_in_error(self):
        row = {
            "kind": "api",
            "model": "invalid id",
            "key": "sample-private-key",
            "style": "",
        }
        with self.assertRaises(ValueError) as ctx:
            roster({"seats": [row] * 4, "limit": 5})
        self.assertNotIn(row["key"], str(ctx.exception))

    def test_api_move_goes_only_to_spectator_publication(self):
        game = MagicMock()
        game.stop = "step_complete"
        game.running.return_value = False
        game.e.frame = 10
        game.display.focus = None
        game.display.in_settings = game.display.paused = False
        game.display.visible.return_value = True
        game.s.owner.return_value = 0
        game.request.return_value = ({"turn": 3}, None)
        r = Room(game, "0" * 16, "host", {"Astra": None}, 10)
        self.addCleanup(r.pool.shutdown)
        for name in ("Luna", "Terra", "Sol"):
            r.join(name)
        future = Future()
        future.set_result(
            Action(
                move="Take the left path",
                reason="Reach Boo",
                keys=["A"],
                hold=5,
                after=20,
                delegate=0,
                prompt_port=-1,
            )
        )
        r.pending = (r.epoch, 10, future)
        r.finish_api()
        self.assertEqual(
            r.seats["Astra"].publication,
            {"move": "Take the left path", "reason": "Reach Boo", "turn": 3},
        )
        self.assertNotIn("Reach Boo", str(r.status("Luna")))
        self.assertIsNone(r.seats["Luna"].publication)
        r.release("Astra")
        r.join("Astra")
        self.assertIsNone(r.seats["Astra"].publication)
