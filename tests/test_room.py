"""Seat isolation, scheduling and deterministic API tests. No external calls."""

import json
import ssl
import tempfile
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

from PIL import Image

from party.players import (
    API_INSTRUCTIONS,
    NAMES,
    Action,
    Profile,
    RetryableDecision,
    api_context,
    api_request,
    decide,
    decision_failure,
    observations,
    parse_move,
    profiles,
    wake_codex,
)
from party.room import Room, address


def action():
    return Action(
        move="Roll",
        reason="Get closer.",
        keys=["A"],
        hold=5,
        after=30,
        delegate=0,
        prompt_port=-1,
    )


class RoomTests(unittest.TestCase):
    def test_api_verifies_host_even_without_system_roots(self):
        empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with patch("party.players.ssl.create_default_context", return_value=empty):
            context = api_context.__wrapped__()
        self.assertGreater(context.cert_store_stats()["x509_ca"], 0)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        with patch("party.players.http.client.HTTPSConnection") as connect:
            response = connect.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"status":"completed"}'
            self.assertEqual(api_request("dummy", {})["status"], "completed")
            connect.assert_called_once_with(
                "api.openai.com", timeout=100, context=api_context()
            )
            connect.return_value.close.assert_called_once()

    def test_api_explains_errors_without_echoing_server_text(self):
        for status, code, expected in [
            (400, "model_not_found", "Model unavailable"),
            (401, "invalid_api_key", "authentication"),
            (403, None, "Access denied"),
            (429, "credit_balance_exhausted", "billing"),
            (429, "rate_limit_exceeded", "rate limit"),
            (503, None, "service error"),
        ]:
            with (
                self.subTest(status=status, code=code),
                patch("party.players.http.client.HTTPSConnection") as connect,
            ):
                response = connect.return_value.getresponse.return_value
                response.status = status
                response.read.return_value = json.dumps(
                    {"error": {"code": code, "message": "private provider text"}}
                ).encode()
                with self.assertRaises(ValueError) as raised:
                    api_request("dummy", {})
                message = decision_failure(raised.exception)
                self.assertIn(expected, message)
                self.assertNotIn("private", message)
                connect.return_value.request.assert_called_once()
                connect.return_value.close.assert_called_once()

    def setUp(self):
        self.game = MagicMock()
        self.game.stop = "step_complete"
        self.game.running.return_value = False
        self.game.display.focus = None
        self.game.display.paused = self.game.display.in_settings = False
        self.game.s.owner.return_value = 0
        self.game.e.frame = 10
        self.game.e.image.return_value = Image.new("RGB", (4, 3))
        self.game.info.return_value = {"phase": "board", "players": []}
        self.game.request.return_value = ({}, None)
        self.room = Room(self.game, "0" * 16, "test-host", {}, 2)
        self.addCleanup(self.room.pool.shutdown)
        self.thread = str(uuid4())
        self.first = self.room.join("Astra", thread_id=self.thread)
        self.room.join("Luna")
        self.room.join("Terra")

    def test_lobby_capabilities_and_turn_revision(self):
        r = self.room
        self.assertIsNone(r.ready)
        self.assertRaises(ValueError, r.join, "Sol", thread_id=self.thread)
        second = r.join("Sol")
        self.assertEqual(r.ready, "Astra")
        self.assertRaises(ValueError, r.join, "Astra")
        self.assertRaises(ValueError, r.join, "Sol", ticket=self.first["ticket"])
        self.assertRaises(
            ValueError, r.request, "manage", second["ticket"], {"action": "close"}
        )
        self.assertRaises(
            ValueError, r.request, "press", second["ticket"], {"epoch": r.epoch}
        )
        old = r.epoch
        for cmd in ("pause", "resume"):
            r.request("manage", "test-host", {"action": cmd})
        self.assertRaises(
            ValueError, r.request, "press", self.first["ticket"], {"epoch": old}
        )
        self.game.request.assert_not_called()
        r.release("Luna")
        self.assertIsNone(r.ready)

    def test_exactly_one_wake_per_turn(self):
        r = self.room
        r.join("Sol")
        r.wake_at = 0
        with patch("party.room.wake_codex") as wake:
            wake.return_value.poll.return_value = None
            r.dispatch()
            r.dispatch()
            wake.assert_called_once()
            thread, code, name, ticket, _ = wake.call_args.args
            self.assertEqual((thread, code, name), (self.thread, r.code, "Astra"))
            public = json.dumps(r.status())
            for private in (ticket, self.thread, self.first["ticket"], "test-host"):
                self.assertNotIn(private, public)
            self.assertTrue(r.join("Astra", ticket=ticket)["yourTurn"])
            self.assertRaises(ValueError, r.join, "Astra", ticket=ticket)
            wake.return_value.poll.return_value = 1
            r.dispatch()
            self.assertTrue(r.seats["Astra"].error)
            self.assertEqual(wake.call_count, 1)
            r.request("manage", "test-host", {"action": "retry"})
            r.dispatch()
            self.assertEqual(wake.call_count, 2)
            self.game.s.owner.return_value = 1
            r.refresh()
            self.assertIsNone(r.seats["Astra"].ticket)

    def test_wake_uses_only_registered_thread(self):
        with patch("party.players.subprocess.Popen") as spawn:
            wake_codex(
                self.thread, self.room.code, "Astra", "turn-ticket", "example-model"
            )
            cmd = spawn.call_args.args[0]
            self.assertEqual(cmd[-2:], [self.thread, "-"])
            self.assertNotIn("turn-ticket", cmd)
            self.assertNotIn("OPENAI_API_KEY", spawn.call_args.kwargs["env"])
            self.assertNotIn("CODEX_THREAD_ID", spawn.call_args.kwargs["env"])
            self.assertIn(
                b"turn-ticket", spawn.return_value.stdin.write.call_args.args[0]
            )

    def test_api_drops_stale_and_failed_results(self):
        r = self.room
        r.join("Sol")
        future = Future()
        r.pending = (r.epoch, 10, future)
        self.game.e.frame = 11
        future.set_result(action())
        r.finish_api()
        self.game.request.assert_not_called()
        failed = Future()
        failed.set_exception(ValueError("private provider text"))
        r.pending = (r.epoch, 11, failed)
        r.finish_api()
        self.assertTrue(r.seats["Astra"].error)
        self.assertNotIn("private provider", json.dumps(r.status()))
        self.game.request.assert_not_called()

    def test_shared_room_addresses(self):
        for bad in ["", "../outside", "Z" * 16, "0" * 30]:
            self.assertRaises(ValueError, address, bad)

    def test_api_rejected_move_can_be_retried(self):
        r = self.room
        r.join("Sol")
        seat = r.seats["Astra"]
        seat.kind = "api"
        self.game.request.side_effect = ValueError(
            "Delegate only during a board action."
        )
        invalid = action().model_copy(update={"keys": [], "delegate": 50})
        r.caption = (r.epoch, 10, invalid, 0)
        r.finish_api()
        self.assertFalse(seat.error)
        self.assertEqual(seat.retries, 1)
        self.assertFalse(seat.history)
        self.assertIsNone(r.caption)

    def test_overlong_commentary_preserves_input_and_rejects_invalid_buttons(self):
        def parse(**fields):
            data = action().model_dump() | fields
            return parse_move(
                {
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {"type": "output_text", "text": json.dumps(data)}
                            ],
                        }
                    ],
                }
            )

        move = "I’ll skip the shop and save for the next Star."
        reason = (
            "I have 18 coins, and I’ll need at least two more to buy the next Star."
        )
        result = parse(move=move, reason=reason)
        self.assertEqual((result.move, result.reason), (move, reason))
        result = parse(move="I’ll skip the shop. " + "x" * 100, reason="x" * 150)
        self.assertEqual(result.keys, ["A"])
        self.assertEqual((result.move, result.reason), ("I’ll skip the shop.", ""))
        for ending in ("…", "..."):
            result = parse(
                move="I’ll save for the" + ending, reason="I have 18. I need" + ending
            )
            self.assertEqual(
                (result.move, result.reason, result.keys), ("", "I have 18.", ["A"])
            )
        with self.assertRaisesRegex(RetryableDecision, "invalid keys"):
            parse(keys=["Start"])
        with self.assertRaisesRegex(RetryableDecision, "invalid after"):
            parse(after=0)

    def test_api_public_fields_only(self):
        info = {
            "hiddenBlockCandidates": {"star": 56},
            "boardEventData": [56],
            "minigameIndex": 3,
            "star": {"live": [8, 9], "targets": [], "mirage": 8, "cycle": [9, 11, 4]},
            "players": [{"queuedSpace": 23, "coins": 3, "landed": {}, "name": "Astra"}],
        }
        self.assertEqual(
            observations({"state": info})["state"],
            {"star": {"live": [8, 9], "targets": []}, "players": [{"coins": 3}]},
        )

    def test_menu_locks_viewer_but_allows_player_to_exit(self):
        r = self.room
        r.join("Sol")
        self.game.display.focus = 0
        r.refresh()
        self.assertIsNone(r.ready)
        self.assertTrue(r.status()["viewerMenu"])
        self.game.display.focus = None
        r.refresh()
        self.assertEqual(r.ready, "Astra")

        def open_menu(*args, **kwargs):
            self.game.display.focus = 0
            return {}, None

        self.game.request.side_effect = open_menu
        with patch("party.room.phase", return_value="board"):
            r.request(
                "press", self.first["ticket"], {"keys": ["CUp"], "epoch": r.epoch}
            )
        self.assertEqual(r.ready, "Astra")
        self.assertFalse(r.status()["viewerMenu"])

    def test_window_close_pauses_automatic_calls(self):
        r = self.room
        r.join("Sol")
        r.window_open = True
        self.game.display.visible.return_value = False
        r.tick()
        self.assertTrue(r.paused)
        self.assertIsNone(r.ready)
        r.request("manage", "test-host", {"action": "show"})
        self.assertTrue(r.paused)
        self.game.display.show.assert_called_once()

    def test_api_cap_and_prompt_transfer(self):
        r = self.room
        r.join("Sol")
        seat = r.seats["Astra"]
        seat.kind = "api"
        seat.calls = 2
        r.dispatch()
        self.assertTrue(seat.error)
        self.assertIsNone(r.pending)
        seat.error = ""
        result = Future()
        result.set_result(
            action().model_copy(update={"keys": [], "move": "", "prompt_port": 3})
        )
        r.pending = (r.epoch, self.game.e.frame, result)
        r.finish_api()
        self.game.request.assert_called_once_with("prompt", port=3, picture=False)

    def test_thread_cannot_switch_identities(self):
        self.room.release("Astra")
        self.assertRaises(ValueError, self.room.join, "Sol", thread_id=self.thread)

    def test_all_api_follow_game_order_and_remember_only_own_moves(self):
        profiles_by_name = {
            name: Profile(model="example", key="test-" + name) for name in NAMES
        }
        r = Room(self.game, "0" * 16, "host", profiles_by_name, 3)
        self.addCleanup(r.pool.shutdown)
        self.game.display.visible.return_value = False
        calls = []

        def respond(profile, name, public, frame, history):
            calls.append((name, profile.key, [h["move"] for h in history]))
            return action().model_copy(update={"move": name})

        order = [2, 0, 3, 1] * 2
        with (
            patch("party.room.decide", respond),
            patch("party.room.phase", return_value="board"),
        ):
            for port in order:
                self.game.s.owner.return_value = port
                r.refresh()
                r.dispatch()
                r.pending[2].result(timeout=2)
                r.finish_api()
        self.assertEqual(
            calls,
            [
                (NAMES[i], "test-" + NAMES[i], [] if j < 4 else [NAMES[i]])
                for j, i in enumerate(order)
            ],
        )
        self.assertTrue(all(s.calls == 2 for s in r.seats.values()))

    def test_all_codex_wake_only_corresponding_thread(self):
        r = Room(self.game, "0" * 16, "host", {}, 3)
        self.addCleanup(r.pool.shutdown)
        ids = {name: str(uuid4()) for name in NAMES}
        for name, thread in ids.items():
            r.join(name, thread_id=thread)
        with patch("party.room.wake_codex") as wake:
            wake.return_value.poll.return_value = None
            for port in (3, 1, 2, 0):
                self.game.s.owner.return_value = port
                r.refresh()
                r.wake_at = 0
                r.dispatch()
                r.dispatch()
                thread, _, name, ticket, _ = wake.call_args.args
                self.assertEqual(name, NAMES[port])
                self.assertEqual(thread, ids[name])
                self.assertTrue(r.join(name, ticket=ticket)["yourTurn"])
            self.assertEqual(wake.call_count, 4)


class ApiTests(unittest.TestCase):
    def test_only_real_controller_actions_get_voiceover(self):
        profile = Profile(model="vision-test", key="dummy")
        line = action().model_copy(
            update={
                "move": "Come on, lucky seven!",
                "reason": "If I land on the bank, I get the whole pot.",
            }
        )
        for update in (
            {},
            {"keys": [], "hold": 0, "after": 90},
            {"keys": [], "hold": 0, "prompt_port": 2},
            {"keys": [], "hold": 0, "delegate": 120},
        ):
            reply = line.model_copy(update=update)
            send = MagicMock(
                return_value={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {"type": "output_text", "text": reply.model_dump_json()}
                            ],
                        }
                    ],
                }
            )
            result = decide(
                profile,
                "Astra",
                {"state": {"phase": "board"}},
                Image.new("RGB", (4, 3)),
                [],
                send,
            )
            send.assert_called_once()
            expected = (
                reply
                if reply.keys
                else reply.model_copy(update={"move": "", "reason": ""})
            )
            self.assertEqual(result, expected)

    def test_private_requests(self):
        requests = []

        def respond(key, payload):
            requests.append((key, payload))
            return {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": action().model_dump_json()}
                        ],
                    }
                ],
            }

        for name in NAMES:
            profile = Profile(
                model="vision-test", key="key-" + name, style="private-style-" + name
            )
            result = decide(
                profile,
                name,
                {
                    "state": {
                        "turnPlayer": name,
                        "players": [
                            {"name": n, "port": i + 1} for i, n in enumerate(NAMES)
                        ],
                    }
                },
                Image.new("RGB", (4, 3)),
                [{"move": "note-" + name}],
                respond,
            )
            self.assertEqual(result, action())
        for name, (key, payload) in zip(NAMES, requests):
            prompt = payload["instructions"]
            self.assertIn("public voiceover", prompt)
            self.assertIn("first person", prompt)
            self.assertIn("40 characters", prompt)
            self.assertIn("62 characters", prompt)
            self.assertIn("yourRecentActions", prompt)
            self.assertEqual(prompt, API_INSTRUCTIONS)
            self.assertEqual(payload["text"], requests[0][1]["text"])
            schema = payload["text"]["format"]["schema"]
            self.assertEqual(set(schema["required"]), set(schema["properties"]))
            self.assertNotIn("default", schema["properties"]["objective"])
            for n in NAMES:
                self.assertNotIn(n, prompt)
            self.assertFalse(payload["store"])
            self.assertNotIn("previous_response_id", payload)
            self.assertEqual(key, "key-" + name)
            self.assertTrue(payload["text"]["format"]["strict"])
            text = json.dumps(payload)
            self.assertIn("data:image/png;base64,", text)
            self.assertNotIn("key-" + name, text)
            for n in NAMES:
                self.assertNotIn("private-style-" + n, text)
                self.assertEqual("note-" + n in text, name == n)

    def test_identical_state_produces_identical_requests_across_seats(self):
        bodies = []

        def send(key, packet):
            bodies.append(json.dumps(packet))
            return {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": action().model_dump_json()}
                        ],
                    }
                ],
            }

        for name in NAMES:
            state = {
                "turnPlayer": name,
                "players": [{"name": name, "port": 1}],
                "aiSlot": 0,
                "turnPort": 1,
            }
            profile = Profile(key="dummy", model="test", style="legacy-" + name)
            decide(profile, name, {"state": state}, Image.new("RGB", (4, 3)), [], send)
            self.assertEqual(state["players"][0]["name"], name)
        self.assertEqual(len(set(bodies)), 1)
        for name in NAMES:
            self.assertNotIn(name, bodies[0])

    def test_profile_file_and_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "profiles.json"
            p.write_text('{"Astra":{"model":"example","key":"dummy"}}')
            p.chmod(0o644)
            self.assertRaises(ValueError, profiles, ["Astra"], p)
            p.chmod(0o600)
            self.assertEqual(profiles(["Astra"], p)["Astra"].model, "example")
            self.assertRaises(ValueError, profiles, ["Terra"], p)
            self.assertEqual(profiles([], p), {})

    def test_reject_invalid_inputs(self):
        for update in [
            {"keys": ["Start"]},
            {"keys": ["Other"]},
            {"hold": 200},
            {"delegate": 40},
            {"prompt_port": 4},
            {"after": -1},
            {"extra": 1},
        ]:
            self.assertRaises(
                ValueError, Action.model_validate, action().model_dump() | update
            )
