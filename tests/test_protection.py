"""No-network failure injection for recording, billing and recovery."""

import json
import ssl
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from party.control import LAYOUTS
from party.players import NAMES, Action, Profile, RetryableDecision, http_failure
from party.recording import GIB, RecordingError, needed
from party.recovery import Protection
from party.room import Room


class TestProtection(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.patch = patch("party.recovery.SAVES", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.cfg = {"game": 3, "index": 0, "turns": 20, "limit": 5}
        self.kinds = ["api"] * 4
        self.reply = Action(
            move="Save",
            reason="Buy a Star",
            keys=["A"],
            hold=5,
            after=30,
            delegate=0,
            prompt_port=-1,
        )
        self.r = self.room()
        self.guard = Protection(self.r, self.cfg, self.kinds)

    def room(self, code="a"):
        game = MagicMock()
        game.game = 3
        game.index = 0
        game.stop = "step_complete"
        game.running.return_value = False
        game.display.focus = None
        game.display.in_settings = game.display.paused = False
        game.display.visible.return_value = True
        game.e.frame = 120
        game.e.save.return_value = b"save"
        game.e.u8.return_value = 1
        game.e.image.return_value = Image.new("RGB", (1, 1))
        game.s.original = None
        game.s.prompt_port = None
        game.s.owner.return_value = 0
        game.info.return_value = {"phase": "board"}
        game.request.return_value = ({"turn": 1}, None)
        r = Room(
            game,
            code * 16,
            "private-host",
            {
                name: Profile(
                    key="private-test-key", model="test", style="private-test-style"
                )
                for name in NAMES
            },
            5,
        )
        self.addCleanup(r.pool.shutdown)
        return r

    def resume(self):
        new = self.room("b")
        guard = Protection(new, self.cfg | {"resume": self.r.code}, self.kinds)
        self.assertTrue(new.paused)
        guard.resume()
        return new

    def test_automatic_minigame_suspends_requests_and_wakes(self):
        self.assertEqual(self.r.ready, "Astra")
        self.r.game.running.return_value = True
        with (
            patch.object(self.r.pool, "submit") as send,
            patch("party.room.wake_codex") as wake,
        ):
            for kind in ("api", "codex"):
                self.r.seats["Astra"].kind = kind
                self.r.refresh()
                self.r.dispatch()
                self.assertIsNone(self.r.ready)
            send.assert_not_called()
            wake.assert_not_called()
        self.assertEqual(sum(seat.calls for seat in self.r.seats.values()), 0)
        self.r.game.running.return_value = False
        self.r.refresh()
        self.assertEqual(self.r.ready, "Astra")

    def test_preview_keeps_second_minigame_then_locks_all_players(self):
        for game, scene in [(1, 0x35), (2, 0x3D), (3, 0x47)]:
            with self.subTest(game=game):
                r = self.room(str(game))
                a = r.game
                a.game = a.s.game = game
                a.s.layout = LAYOUTS[game]
                a.s.scene.return_value = a.s.layout.boards[0]
                a.e.u8.return_value = 2
                r.preview_turns = 2
                r.refresh()
                self.assertEqual(r.ready, "Astra")
                cfg = self.cfg | {"turns": 2, "game": game}
                guard = Protection(r, cfg, self.kinds)
                a.e.u8.return_value = 3
                a.s.scene.return_value = scene
                with (
                    patch.object(r.pool, "submit") as send,
                    patch("party.room.wake_codex") as wake,
                ):
                    r.refresh()
                    self.assertTrue(r.coast)
                    self.assertFalse(r.paused)
                    self.assertIsNone(r.ready)
                    r.dispatch()
                    a.running.return_value = True
                    r.tick()
                    a.background.assert_called_once()
                    self.assertFalse(r.test_complete)
                    a.running.return_value = False
                    a.s.scene.return_value = a.s.layout.boards[0]
                    r.coast = 0
                    r.refresh()
                    self.assertTrue(r.status()["testComplete"])
                    guard.resume()
                    r.request("manage", r.host, {"action": "resume"})
                    for kind in ("api", "codex", "cpu", "mcp"):
                        r.seats["Astra"].kind = kind
                        r.tick()
                        self.assertTrue(r.paused)
                        self.assertIsNone(r.ready)
                    send.assert_not_called()
                    wake.assert_not_called()
                    a.step.assert_not_called()
                guard.save()
                info = json.loads((guard.path / "info.json").read_text())
                self.assertTrue(info["testComplete"])
                self.assertEqual(info["turn"], 2)
                with self.assertRaisesRegex(ValueError, "test has finished"):
                    guard.restore(r.code)

    def test_normal_game_allows_third_turn(self):
        self.r.game.e.u8.return_value = 3
        self.r.refresh()
        self.assertEqual(self.r.ready, "Astra")
        self.assertFalse(self.r.test_complete)

    @patch("party.room.phase", return_value="board")
    def test_plans_and_spoken_history_survive_silent_actions_and_relaunch(self, _phase):
        r = self.r
        first = self.reply.model_copy(
            update={"objective": "Reach the shop with 20 coins."}
        )
        silent = self.reply.model_copy(update={"move": "", "reason": ""})
        r.seats["Sol"].objective = "Other goal"
        r.seats["Sol"].turn_starts.append({"turn": 1, "coins": 7})
        for i in range(14):
            r.game.e.frame += 1
            f = Future()
            f.set_result(first if i == 0 else silent)
            r.pending = (r.epoch, r.game.e.frame, f)
            r.finish_api()
            if r.caption:
                r.caption = (*r.caption[:3], 0)
                r.finish_api()
        new = self.resume()
        self.assertEqual(len(new.seats["Astra"].history), 8)
        self.assertEqual(new.seats["Sol"].objective, "Other goal")
        self.assertEqual(new.seats["Sol"].turn_starts[0]["coins"], 7)
        self.assertFalse(new.seats["Sol"].commentary)
        self.assertNotIn(first.objective, str(new.status("Sol")))
        self.assertNotIn(first.objective, str(new.seats["Astra"].publication))
        with patch.object(new.pool, "submit", return_value=Future()) as submit:
            new.dispatch()
            context = submit.call_args.args[3]
            self.assertEqual(context["yourObjective"], first.objective)
            self.assertEqual(
                context["yourPreviousCommentary"][0]["reason"], first.reason
            )
            self.assertNotIn("Other goal", str(context))
        different = self.room("c")
        different.api["Astra"] = Profile(model="different", key="private-test-key")
        Protection(different, self.cfg | {"resume": r.code}, self.kinds)
        self.assertFalse(different.seats["Astra"].objective)
        self.assertFalse(different.seats["Astra"].history)
        self.assertFalse(different.seats["Astra"].commentary)
        self.assertEqual(different.seats["Sol"].objective, "Other goal")

    def test_mismatched_controller_does_not_cost_a_call(self):
        self.r.game.info.return_value = {
            "phase": "board",
            "liveMap": True,
            "aiSlot": 0,
            "players": [{"port": 2}],
        }
        with patch.object(self.r.pool, "submit") as submit:
            self.r.dispatch()
            submit.assert_not_called()
        self.assertEqual(self.r.seats["Astra"].calls, 0)
        self.assertIn("assignment", self.r.seats["Astra"].error)

    def test_request_is_reserved_before_submit_and_interruption_requires_retry(self):
        def interrupted(*_):
            with self.guard.path.joinpath("match.state").open("rb") as saved:
                data = saved.read()
                for forbidden in (
                    b"private-host",
                    b"private-test-key",
                    b"private-test-style",
                ):
                    self.assertNotIn(forbidden, data)
            return Future()

        with patch.object(self.r.pool, "submit", interrupted):
            self.r.dispatch()
        new = self.resume()
        with patch.object(new.pool, "submit") as send:
            new.dispatch()
            send.assert_not_called()
        self.assertEqual(new.seats["Astra"].calls, 1)
        self.assertIn("billed", new.seats["Astra"].error)

    def test_certificate_failure_survives_restore_without_auto_retry(self):
        failed = Future()
        failed.set_exception(ssl.SSLCertVerificationError("private detail"))
        with patch.object(self.r.pool, "submit", return_value=failed) as send:
            self.r.dispatch()
            self.r.finish_api()
            self.r.dispatch()
            send.assert_called_once()
        self.assertIsNone(self.guard.waiting_for)
        new = self.resume()
        self.assertIn("certificate", new.seats["Astra"].error)
        self.assertNotIn("private detail", str(new.status()))
        with patch.object(new.pool, "submit") as send:
            new.dispatch()
            send.assert_not_called()
            new.request("manage", new.host, {"action": "retry"})
            new.dispatch()
            send.assert_called_once()

    def test_five_retries_on_same_frame_no_sixth_retry(self):
        self.r.limit = 2000
        seat = self.r.seats["Astra"]
        with (
            patch.object(self.r.pool, "submit") as send,
            patch("party.room.time.monotonic", return_value=20) as clock,
        ):
            for attempt in range(6):
                future = Future()
                future.set_exception(RetryableDecision("Invalid move."))
                send.return_value = future
                self.r.dispatch()
                self.assertEqual(send.call_count, attempt + 1)
                self.r.finish_api()
                self.r.dispatch()
                self.assertEqual(send.call_count, attempt + 1)
                if attempt < 5:
                    self.assertEqual(seat.retries, attempt + 1)
                    self.assertEqual(seat.retry_at, clock.return_value + 2**attempt)
                    clock.return_value = seat.retry_at
            self.assertIn("5 retries", seat.error)
            self.assertEqual(seat.calls, 6)
            self.r.request("manage", self.r.host, {"action": "retry"})
            self.assertFalse(seat.error)
            self.assertEqual(seat.retries, 0)

    def test_retry_budget_and_permanent_errors(self):
        for i, exc in enumerate(
            [
                TimeoutError(),
                http_failure(401, b""),
                http_failure(429, b'{"error":{"code":"insufficient_quota"}}'),
            ]
        ):
            r = self.room(str(i))
            if i == 0:
                r.limit = 1
            f = Future()
            f.set_exception(exc)
            with patch.object(r.pool, "submit", return_value=f) as send:
                r.dispatch()
                r.finish_api()
                r.dispatch()
                send.assert_called_once()
                self.assertTrue(r.seats["Astra"].error)
                self.assertEqual(r.seats["Astra"].retries, 0)

    def test_retry_resume_pause_and_reset_after_success(self):
        f = Future()
        f.set_exception(TimeoutError())
        with patch.object(self.r.pool, "submit", return_value=f):
            self.r.dispatch()
            self.r.finish_api()
        new = self.resume()
        self.assertEqual(new.seats["Astra"].retries, 1)
        f = Future()
        f.set_result(self.reply)
        with (
            patch.object(new.pool, "submit", return_value=f) as send,
            patch("party.room.phase", return_value="board"),
        ):
            new.protection.pause()
            new.seats["Astra"].retry_at = 0
            new.tick()
            send.assert_not_called()
            new.protection.resume()
            new.dispatch()
            new.finish_api()
            new.caption = (*new.caption[:3], 0)
            new.finish_api()
            self.assertEqual(new.seats["Astra"].retries, 0)
            self.assertEqual(new.seats["Astra"].calls, 2)

    def test_recovered_answer_plays_without_second_charge(self):
        f = Future()
        f.set_result(self.reply)
        with patch.object(self.r.pool, "submit", return_value=f):
            self.r.dispatch()
            self.r.finish_api()
        new = self.resume()
        with (
            patch.object(new.pool, "submit") as send,
            patch("party.room.phase", return_value="board"),
        ):
            new.dispatch()
            self.assertEqual(new.caption[2], self.reply)
            new.caption = (*new.caption[:3], 0)
            new.finish_api()
            self.assertEqual(new.seats["Astra"].calls, 1)
            self.assertEqual(new.seats["Astra"].history[0]["move"], "Save")
            send.assert_not_called()

    def test_pause_in_flight_preserves_answer(self):
        f = Future()
        with patch.object(self.r.pool, "submit", return_value=f) as send:
            self.r.dispatch()
            self.guard.pause()
            f.set_result(self.reply)
            self.r.finish_api()
            self.guard.resume()
            self.r.finish_api()
            self.r.dispatch()
            self.assertEqual(self.r.caption[2], self.reply)
            self.assertEqual(send.call_count, 1)

    def test_failed_encoder_and_failed_save_stop_before_billing(self):
        with patch.object(self.r.pool, "submit") as send:
            self.guard.encoder = MagicMock()
            self.guard.encoder.check.side_effect = RecordingError("encoder failed")
            self.r.dispatch()
            self.assertTrue(self.r.paused)
            self.guard.resume()
            with patch("party.recovery.atomic", side_effect=OSError("full")):
                self.r.dispatch()
            self.assertTrue(self.r.paused)
            self.assertEqual(self.r.seats["Astra"].calls, 0)
            send.assert_not_called()

    def test_low_storage_and_budget(self):
        a = needed({"turns": 20, "record": "clean"})
        b = needed({"turns": 20, "record": "both"})
        self.assertEqual(b - GIB, 2 * (a - GIB))
        with (
            patch("party.recording.shutil.disk_usage") as usage,
            patch("party.recovery.Encoder") as enc,
        ):
            usage.return_value.free = GIB
            self.guard.mode = "both"
            self.guard.cfg["record"] = "both"
            self.assertRaises(RecordingError, self.guard.start, str(self.root))
            enc.assert_not_called()

    def test_unchanged_screen_blocks_fifth_api_request(self):
        for _ in range(4):
            self.assertTrue(self.guard.before("Astra", True))
        with patch.object(self.r.pool, "submit") as send:
            self.r.dispatch()
            send.assert_not_called()
        self.assertIn("unchanged screen", self.r.seats["Astra"].error)

    def test_awards_stop_requests_and_pause_on_standings(self):
        for game, scene, hold in [(1, 0x40, 540), (2, 0x51, 330), (3, 0x55, 400)]:
            with (
                self.subTest(game=game),
                patch.object(self.r.pool, "submit") as send,
                patch.object(self.guard, "encoder") as encoder,
            ):
                r = self.r
                r.paused = False
                r.game.game = game
                r.finale = 1799
                r.game.s.scene.return_value = scene
                r.score_frames = hold - 2
                r.tick()
                self.assertIsNone(r.ready)
                self.assertFalse(r.paused)
                r.tick()
                self.assertTrue(r.paused)
                r.game.step.assert_called_with((0, 0, 0))
                r.tick()
                encoder.hold.assert_called_once_with(r, 120)
                send.assert_not_called()

    def test_raise_limit_without_replaying_or_unpausing(self):
        from party.studio import Watch

        r = self.r
        r.limit = 1
        watcher = Watch(None)
        with patch.object(r.pool, "submit") as send:
            fail = Future()
            fail.set_exception(TimeoutError())
            send.return_value = fail
            r.dispatch()
            r.finish_api()
            self.assertIn("limit", r.seats["Astra"].error)
            r.seats["Luna"].error = "Invalid key"
            self.guard.pause()
            for invalid in ("0", "1", "10001"):
                with self.assertRaises(ValueError):
                    watcher.command(r, {"action": "limit", "value": invalid})
            watcher.command(r, {"action": "limit", "value": "2500"})
            self.assertEqual(r.limit, 2500)
            self.assertFalse(r.seats["Astra"].error)
            self.assertEqual(r.seats["Luna"].error, "Invalid key")
            self.assertTrue(r.paused)
            self.assertEqual(send.call_count, 1)
            self.guard.resume()
            send.return_value = Future()
            r.dispatch()
            self.assertEqual(send.call_count, 2)
            self.assertEqual(r.game.e.frame, 120)
            self.assertEqual(self.guard.attempts["Astra"], 2)
            self.assertEqual(
                json.loads((self.guard.path / "info.json").read_bytes())["limit"], 2500
            )

    def test_raised_limit_survives_interrupt_during_cpu_play(self):
        self.r.game.running.return_value = True
        self.guard.increase_limit(3000)
        self.assertEqual(self.resume().limit, 3000)

    @patch("party.recovery.phase", return_value="board")
    def test_turn_checkpoint_rolls_back_context_and_preserves_usage(self, _phase):
        r = self.r
        a = r.game
        a.stop = "back_on_board"
        a.e.u8.return_value = 2
        first = r.seats["Astra"]
        first.objective = "Goal on turn one"
        first.history.append({"frame": 48})
        first.turn_starts.append({"turn": 1})
        first.commentary.append({"move": "Roll"})
        first.publication = {"move": "Roll", "turn": 1}
        self.guard.boundary()
        point = r.code + "/turns/01"
        saved = self.root / point / "match.state"
        initial = saved.read_bytes()
        first.objective = "Future objective"
        first.commentary.append({"move": "Future"})
        first.turn_starts.append({"turn": 2})
        a.e.frame = 300
        self.guard.boundary()
        with patch.object(r.pool, "submit", return_value=Future()):
            r.dispatch()
        self.assertEqual(saved.read_bytes(), initial)
        other = self.room("c")
        other.api["Astra"] = Profile(key="dummy", model="other")
        with self.assertRaisesRegex(ValueError, "original model"):
            Protection(other, self.cfg | {"resume": point}, self.kinds)
        new = self.room("b")
        guard = Protection(new, self.cfg | {"resume": point}, self.kinds)
        self.assertTrue(new.paused)
        self.assertEqual(new.game.e.frame, 120)
        self.assertEqual(guard.attempts["Astra"], 1)
        self.assertEqual(new.seats["Astra"].calls, 0)
        self.assertEqual(new.seats["Astra"].objective, "Goal on turn one")
        self.assertEqual(list(new.seats["Astra"].commentary), [{"move": "Roll"}])
        self.assertEqual(new.seats["Astra"].publication, {"move": "Roll", "turn": 1})
        self.assertEqual(list(new.seats["Astra"].history), [{"frame": 48}])
        self.assertEqual(list(new.seats["Astra"].turn_starts), [{"turn": 1}])
        self.assertFalse(
            new.pending or new.caption or guard.answer or guard.waiting_for
        )
        self.assertIsNone(new.ready)
        guard.resume()
        new.limit = 1
        with patch.object(new.pool, "submit") as send:
            new.dispatch()
            send.assert_not_called()
            self.assertIn("limit", new.seats["Astra"].error)
        saved.write_bytes(initial + b"damaged")
        with self.assertRaisesRegex(ValueError, "damaged"):
            Protection(self.room("d"), self.cfg | {"resume": point}, self.kinds)

    def test_rejects_unsafe_checkpoint_path(self):
        with self.assertRaises(ValueError):
            self.guard.restore(self.r.code + "/turns/../../01")

    def test_final_turn_is_saved_at_awards(self):
        self.r.finale = 1
        self.guard.boundary()
        self.assertTrue((self.guard.path / "turns/20/match.state").is_file())

    def test_pre_caption_fix_checkpoint_restores_with_same_protocol(self):
        # A 1.6.1 snapshot includes the old presentation lengths in its hash.
        old = "4f4d2f9a0a0986ad013c5a1795a6bdf09d9959c1f8aca2bbf6cef820510579ce"
        self.r.finale = 1
        with patch("party.recovery.protocol_id", return_value=old):
            self.guard.boundary()
        cfg = self.cfg | {"resume": self.r.code + "/turns/20"}
        restored = Protection(self.room("b"), cfg, self.kinds)
        self.assertEqual(restored.last_round, 20)
        with (
            patch("party.recovery.protocol_id", return_value="changed"),
            self.assertRaisesRegex(ValueError, "Incompatible turn"),
        ):
            Protection(self.room("c"), cfg, self.kinds)

    def test_one_core_snapshot_per_frame_even_while_retrying(self):
        game = self.r.game
        game.e.frame += 20
        game.e.save.reset_mock()
        response = Future()
        response.set_exception(TimeoutError())
        with patch.object(self.r.pool, "submit", return_value=response):
            self.r.dispatch()
            self.r.finish_api()
            self.guard.increase_limit(3000)
            self.r.seats["Astra"].retry_at = 0
            self.r.dispatch()
        game.e.save.assert_called_once()
        self.assertEqual(self.r.seats["Astra"].calls, 2)

    def test_serialization_that_changes_player_skips_old_request(self):
        game = self.r.game
        game.e.frame += 10

        def changed():
            game.s.owner.return_value = 2
            return b"checkpoint"

        game.e.save.side_effect = changed
        with patch.object(self.r.pool, "submit") as submit:
            self.r.dispatch()
            submit.assert_not_called()
        self.assertFalse(self.r.seats["Astra"].error)
        self.assertEqual(self.r.seats["Astra"].calls, 0)
        self.assertIsNone(self.r.ready)
        self.assertEqual(self.r.coast, 270)

    def test_legacy_memory_dropped_before_resume(self):
        self.r.seats["Astra"].calls = 3
        self.r.seats["Astra"].objective = "old hint"
        self.r.seats["Astra"].publication = {"move": "old hint"}
        self.r.seats["Astra"].turn_starts.append({"turn": 1})
        self.r.seats["Astra"].commentary.append({"move": "old hint"})
        self.r.seats["Astra"].history.append({"move": "old hint"})
        self.guard.received("Astra", self.reply)
        state = self.guard.path / "match.state"
        head, raw = state.read_bytes().split(b"\n", 1)
        header, data = json.loads(head)
        data.pop("publicBoardOnly")
        state.write_bytes(json.dumps([header, data]).encode() + b"\n" + raw)
        new = self.resume()
        seat = new.seats["Astra"]
        self.assertEqual(seat.calls, 3)
        self.assertFalse(
            seat.objective
            or seat.publication
            or seat.history
            or seat.turn_starts
            or seat.commentary
            or new.protection.answer
        )
        self.assertIn("previous board view", seat.error)
