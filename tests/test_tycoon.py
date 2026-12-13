"""No game or network required. Synthetic Wii menus deliberately persist across ticks."""

import json
import struct
import unittest
from unittest.mock import Mock, patch

from party.dolphin import Dolphin
from party.players import NAMES, DecisionError, Profile
from party.prepare8 import BOARD, CAST, CONF, PLAYER, RNG_STATES, SCENE, SYSTEM, start
from party.tycoon import (
    FORK,
    NATIVE_BASE,
    PRE_ROLL,
    QUESTIONS,
    REFERENCE_BASE,
    SLIDER,
    BoardControl,
    Mismatch,
    SingleSeat,
    decide,
    hotels,
    legal_bids,
    players,
)
from party.wii_studio import Studio, Waiting


class Guest:
    def __init__(self):
        self.mem = {}
        self.frame = 0
        self.stack = {}
        self.base = REFERENCE_BASE
        self.tasks = Mock(side_effect=lambda: (self.base, self.stack))
        self.set(SCENE, BOARD)
        self.write(SYSTEM + 12, bytes([4, 50, 0, 0, 4, 0, 0]))
        for i, c in enumerate(reversed(CAST)):
            self.write(CONF + 10 * i, struct.pack(">5H", c, 3 - i, 3, i, 1))
            row = PLAYER + i * 280
            self.write(row, bytes([0xE0 | c << 1]))
            self.write(row + 6, b"\xff" * 3)
            self.write(row + 16, struct.pack(">H20xH16xH", 6, 10, 0))

    def read(self, a, n):
        return bytes(self.mem.get(a + i, 0) for i in range(n))

    def write(self, a, b):
        self.mem.update(enumerate(b, a))

    def set(self, a, v):
        self.write(a, struct.pack(">I", v))


class TestTycoon(unittest.TestCase):
    def setUp(self):
        self.d = d = Guest()
        self.ask = Mock(return_value=7)
        self.ctrl = BoardControl(d, NAMES, self.ask)
        self.ctrl.map = []

    def ticks(self, count=200):
        for _ in range(count):
            self.ctrl.tick()
            self.d.frame += 2

    def test_new_match_seeds_both_streams_before_the_order_roll(self):
        d = Mock()
        d.read.side_effect = lambda addr, size: {
            CONF: b"".join(struct.pack(">H8x", c) for c in CAST),
            SYSTEM + 16: b"\4",
        }.get(addr, bytes(size))
        with (
            patch("party.prepare8.check"),
            patch("party.prepare8.secrets.randbelow", side_effect=range(4)),
        ):
            for expected in [(1, 2), (3, 4)]:
                d.reset_mock()
                start(d, 20)
                seeds = [
                    (a, int.from_bytes(v, "big"))
                    for a, v in (call.args for call in d.write.call_args_list)
                    if a in RNG_STATES
                ]
                self.assertEqual(seeds, list(zip(RNG_STATES, expected)))
                self.assertEqual(d.step.call_args.args[0], 28)

    def test_outdated_runner_and_unknown_board_stop_before_play(self):
        d = Mock()
        d._request.return_value = struct.pack("<II", FORK, 123)
        with self.assertRaisesRegex(RuntimeError, "rebuild|Rebuild"):
            Dolphin.tasks(d)
        self.d.base = 0x803C0000
        with self.assertRaises(Mismatch):
            self.ticks(1)
        self.ask.assert_not_called()

    def test_slot_identity_and_public_ledger(self):
        d = self.d
        d.write(SYSTEM + 0x50, bytes([8, 3, 9, 0, 10, 0, 40, 0]))
        rows = players(d)
        self.assertEqual([p["name"] for p in rows], list(reversed(NAMES)))
        self.assertEqual(rows[0]["character"], "Daisy")
        ledger = hotels(d, rows)
        self.assertEqual([h["value"] for h in ledger], [2, 3, 1, 1, 1, 3, 3])
        self.assertEqual(ledger[1]["owner"], "Sol")
        self.assertEqual(
            set(rows[0]),
            {"port", "space", "coins", "stars", "character", "name", "candy"},
        )

    def test_bid_bounds(self):
        self.assertEqual(legal_bids(20, [97, 99, 0, 0], 0), [0, 1, 3])
        self.assertEqual(legal_bids(1, [0, 1, 0, 0], 0), [0])
        self.assertEqual(legal_bids(55, [0, 0, 100, 0], 0), [0])

    def test_every_deposit_and_face_refresh_without_advancing(self):
        d = self.d
        seat = SingleSeat(d, "Luna")
        seat.control.map = [
            [15, 1, 1, "DK/Bowser", [76]],
            [61, 2, 3, "DK/Bowser", [25]],
        ]
        d.write(SYSTEM + 0x50, bytes(range(28)))
        d.write(SYSTEM + 0x1C2, bytes([0x94]))
        before = seat.status()
        self.assertEqual(before["dkBowser"], "DK")
        self.assertEqual([s[3] for s in before["board"]], ["DK", "DK"])
        self.assertEqual(len(before["hotels"]), 7)
        for i, row in enumerate(before["hotels"]):
            self.assertEqual(
                row["invested"], dict(zip(reversed(NAMES), range(i * 4, i * 4 + 4)))
            )
            self.assertEqual(row["owner"], "Astra")
            self.assertEqual(row["total"], 16 * i + 6)
        self.assertEqual(
            [(r["space"], r["luckySpace"], r["value"]) for r in before["hotels"][-2:]],
            [(268, 20, 3), (258, 21, 3)],
        )
        d.write(SYSTEM + 0x1C2, bytes([0x14]))
        d.write(SYSTEM + 0x64, bytes([100, 0, 2, 0, 1, 10, 3, 0]))
        after = seat.status()
        self.assertEqual([s[3] for s in after["board"]], ["Bowser", "Bowser"])
        self.assertEqual([s[3] for s in before["board"]], ["DK", "DK"])
        west, east = after["hotels"][-2:]
        self.assertTrue(west["locked"])
        self.assertEqual((west["owner"], east["owner"]), ("Luna", "Terra"))
        self.assertEqual(d.frame, 0)
        self.assertIsNone(seat.id)
        self.assertEqual(seat.control.seen, set())
        d.tasks.assert_not_called()

    def test_request_and_monitor_share_dynamic_public_state(self):
        self.hotel()
        self.ctrl.map = [[15, 1, 1, "DK/Bowser", [76]], [6, 2, 2, "path", [7]]]
        self.d.write(SYSTEM + 0x64, bytes([3, 0, 5, 7, 0, 0, 0, 9]))
        self.ticks()
        request = self.ask.call_args.args[0]
        self.assertEqual(request["dkBowser"], "Bowser")
        self.assertEqual(request["board"][0][3], "Bowser")
        self.assertEqual(request["hotels"][-1]["invested"]["Astra"], 9)
        self.assertEqual(request["hotels"][-2]["invested"]["Luna"], 3)
        self.assertEqual(len(request["hotels"]), 7)
        self.ask.assert_called_once()

    def test_no_implicit_controller_requests(self):
        self.ticks(1000)
        self.d.stack = {PRE_ROLL: 123, 0x8046D8D4: 123}
        self.ticks()
        self.d.set(SCENE, 97)
        self.d.stack = {FORK: 123, 0x8046E310: 123, SLIDER: 123}
        self.ticks()
        self.d.set(SCENE, 1)
        self.ticks()
        self.ask.assert_not_called()

    def test_candy_dart_transition_and_reappearing_menu(self):
        d = self.d
        q = 0x90100000
        menu = 0x90200000
        d.write(PLAYER + 6, bytes([4, 4, 6]))
        d.set(q - 24, menu)
        d.set(menu, 0x80595620)
        d.set(menu + 0xDC, 3)
        d.set(menu + 0xD8, q + 256)
        d.write(q + 256, struct.pack(">III", 4, 4, 6))
        self.ask.return_value = 1
        for _ in range(5):
            d.stack = {PRE_ROLL: q, 0x8046D8D4: q}
            self.ticks(10)
            d.stack = {0x804D2374: q, 0x804C97D0: q}
            self.ticks(300)
        self.ask.assert_called_once()
        self.assertEqual(self.ask.call_args.args[0]["choices"], [0, 1, 3])
        self.assertEqual(d.read(menu + 0xF8, 13), struct.pack(">iiiB", 0, 4, 0, 1))

    def hotel(self, pc=0x803DDBE0):
        d = self.d
        q = 0x90100000
        h = q + QUESTIONS[pc]
        d.stack = {pc: q}
        for a, v in [
            (q, q + 0x300),
            (q + 0x304, 0x803DC6B4),
            (q + 0x260, q + 1024),
            (q + 1024 + 0x27C, 0x802287A8),
            (q + 0x268, 1),
            (h, 0x80595D50),
            (h + 4, q + 2048),
            (q + 2048 + 124, q + 3072),
            (q + 3072, 0x80595470),
            (q + 3072 + 0xD8, q + 4096),
            (q + 4096 + 0x68, 16),
        ]:
            d.set(a, v)
        return q

    def test_single_investment_including_slider_and_repeated_dialogue(self):
        d = self.d
        q = self.hotel()
        self.ticks()
        d.stack = {SLIDER: q}
        d.set(q - 8, q + 8192)
        d.set(q + 0x304, 0x803DF8D0)
        d.set(q + 8192, 0x8058FD18)
        self.ticks()
        self.assertEqual(d.read(q + 8192 + 0x1EC, 4), struct.pack(">I", 7))
        d.write(SYSTEM + 0x54, bytes([7]))
        d.stack = {}
        self.ticks()
        self.hotel(0x803DD9B0)
        self.ticks()
        self.ask.assert_called_once()
        self.assertIsNone(self.ctrl.bid)

    def test_native_hotel_and_route_after_relocation(self):
        d = self.d
        d.base = NATIVE_BASE
        delta = NATIVE_BASE - REFERENCE_BASE
        q = self.hotel()
        d.stack = {0x803DDBE0 + delta: q}
        d.set(q + 0x304, 0x803DC6B4 + delta)
        d.set(q + 0x128, 0x80595D50 + delta)
        d.set(q + 3072, 0x80595470 + delta)
        self.ticks()
        self.ask.assert_called_once()
        d.stack = {SLIDER + delta: q}
        d.set(q - 8, q + 8192)
        d.set(q + 0x304, 0x803DF8D0 + delta)
        d.set(q + 8192, 0x8058FD18 + delta)
        self.ticks()
        self.assertEqual(d.read(q + 8192 + 0x1EC, 4), struct.pack(">I", 7))
        d.write(SYSTEM + 0x54, bytes([7]))
        d.stack = {FORK + delta: q, 0x8046E310 + delta: q}
        d.set(q + 0x304, 0x8046E310 + delta)
        d.set(q + 0xC8, 65)
        d.set(q + 0xCC, 43)
        d.set(q + 0xD0, 0xFFFFFFFF)
        d.write(PLAYER + 16, struct.pack(">H", 65))
        self.ask.return_value = 85
        self.ticks()
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(d.read(q + 0xCC, 4), struct.pack(">I", 85))

    def test_native_candy_once_before_cpu_darts(self):
        d = self.d
        d.base = NATIVE_BASE
        delta = NATIVE_BASE - REFERENCE_BASE
        q, menu = 0x90100000, 0x90200000
        d.stack = {PRE_ROLL + delta: q, 0x8046D8D4 + delta: q}
        d.write(PLAYER + 6, bytes([4, 255, 255]))
        d.set(q - 24, menu)
        d.set(menu, 0x80595620 + delta)
        d.set(menu + 0xDC, 1)
        d.set(menu + 0xD8, q + 256)
        d.set(q + 256, 4)
        self.ask.return_value = 1
        self.ticks()
        self.ask.assert_called_once()
        self.assertEqual(self.ask.call_args.args[0]["candyOptions"], {"1": "Springo"})
        self.assertEqual(d.read(menu + 0xF8, 13), struct.pack(">iiiB", 0, 4, 0, 1))

    def test_unexpected_investment_slider_stops_model_seats_only(self):
        self.d.stack = {SLIDER: 0x90100000}
        with self.assertRaises(Mismatch):
            self.ticks(1)
        self.ctrl.models = {"Astra"}
        self.ticks(1)
        self.ask.assert_not_called()

    def test_unrecognized_candy_never_delegates_a_model_choice(self):
        self.d.stack = {PRE_ROLL: 123, 0x8046D8D4: 123}
        self.d.write(PLAYER + 6, bytes([4, 250, 255]))
        with self.assertRaises(Mismatch):
            self.ticks(1)
        self.ask.assert_not_called()

    def test_bad_menu_stops_before_request(self):
        q = self.hotel()
        self.d.set(q + 0x268, 6)
        with self.assertRaises(Mismatch):
            self.ticks()
        self.ask.assert_not_called()

    def test_only_a_full_lap_can_repeat_a_location(self):
        key = (3, "Astra", "route", 35)
        self.ctrl.seen.add(self.ctrl.visit(*key, 29))
        for steps in [29, 28, 7, 4, 255]:
            self.assertIsNone(self.ctrl.visit(*key, steps))
        again = self.ctrl.visit(*key, 3)
        self.assertIsNotNone(again)
        self.ctrl.seen.add(again)
        self.assertIsNone(self.ctrl.visit(*key, 3))
        self.assertIsNone(self.ctrl.visit(*key, 0))
        self.assertIsNotNone(self.ctrl.visit(3, "Sol", "route", 35, 3))
        self.assertIsNotNone(self.ctrl.visit(4, "Astra", "route", 35, 3))

    def test_retry_is_bound_to_one_error(self):
        studio = Studio.__new__(Studio)
        studio.error = "Timeout"
        studio.buffer = b""
        studio.retry_id = "current"
        studio.paused = True

        def retry(token):
            msg = json.dumps({"action": "retry", "value": token}).encode() + b"\n"
            with (
                patch("party.wii_studio.select.select", return_value=([0], [], [])),
                patch("party.wii_studio.os.read", return_value=msg),
            ):
                studio.commands()

        retry("stale")
        self.assertEqual(studio.error, "Timeout")
        retry("current")
        self.assertFalse(studio.paused or studio.error or studio.retry_id)
        studio.error = "Second failure"
        studio.retry_id = "next"
        retry("current")
        self.assertEqual(studio.error, "Second failure")

    def test_mcp_cannot_change_timing_or_replay(self):
        self.hotel()
        s = SingleSeat(self.d, "Luna")
        s.control.map = []
        s.control.tick()
        self.d.frame = 30
        p = s.wait(1)
        self.assertEqual(p, s.wait(0))
        for value in (True, 99, {"keys": ["A"]}):
            with self.assertRaises(ValueError):
                s.choose(p["decision_id"], value)
        s.choose(p["decision_id"], 0)
        with self.assertRaises(ValueError):
            s.choose(p["decision_id"], 1)

    def test_api_enum_and_isolated_context(self):
        def reply(v):
            return {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {"choice": v, "move": "Pass.", "reason": "Save."}
                                ),
                            }
                        ],
                    }
                ],
            }

        send = Mock(return_value=reply(0))
        p = Profile(key="local-test", model="test")
        for name in NAMES:
            decide(p, {"player": name, "choices": [0, 3]}, [{"move": name}], send)
        self.assertEqual(
            len({c.args[1]["instructions"] for c in send.call_args_list}), 1
        )
        for name, c in zip(NAMES, send.call_args_list):
            payload = c.args[1]
            self.assertFalse(payload["store"])
            self.assertEqual(
                json.loads(payload["input"])["yourPreviousDecisions"], [{"move": name}]
            )
            props = payload["text"]["format"]["schema"]["properties"]
            self.assertEqual(set(props), {"choice", "move", "reason"})
            self.assertEqual(props["choice"]["enum"], [0, 3])
        for v in [True, "3", 5, -1]:
            with self.assertRaises(DecisionError):
                decide(p, {"choices": [0, 3]}, [], Mock(return_value=reply(v)))

    def test_unavailable_api_stays_on_same_frame(self):
        s = Mock()
        s.api = {"Luna": Mock()}
        s.history = {"Luna": []}
        s.encoder = None
        with patch("party.wii_studio.decide", side_effect=TimeoutError) as api:
            with self.assertRaises(Waiting):
                Studio.ask(s, {"player": "Luna"})
            api.assert_called_once()
        self.assertTrue(s.error)
        s.d.step.assert_not_called()
