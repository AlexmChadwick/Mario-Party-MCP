"""No game or network required. Synthetic Wii menus deliberately persist across ticks."""

import json
import struct
import unittest
from unittest.mock import Mock, patch

from party.dolphin import Dolphin
from party.players import NAMES, DecisionError, Profile
from party.prepare8 import BOARD, CAST, CONF, PLAYER, RNG_STATES, SCENE, SYSTEM, start
from party.tycoon import (
    CHARACTERS,
    DISCARD,
    FORK,
    MOVING,
    NATIVE_BASE,
    PICKUP,
    PRE_ROLL,
    QUESTIONS,
    REFERENCE_BASE,
    SHOP_OPEN,
    SHOP_VISIT,
    SLIDER,
    SLOWGO_READY,
    BoardControl,
    Mismatch,
    SingleSeat,
    SlowgoRoll,
    api_observations,
    decide,
    hotels,
    legal_bids,
    opponent_moves,
    players,
    public_move,
    round_snapshot,
    selected_candy,
    shop_options,
    strategy_note,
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

    def shop(self, stock=(9, 0, 0)):
        d = self.d
        q, obj = 0x90100000, 0x90200000
        d.stack = {SHOP_VISIT: q + 128, SHOP_OPEN: q, 0x80415D10: q - 16}
        d.write(PLAYER + 16, struct.pack(">H", 40))
        d.set(q - 8, obj)
        d.set(obj, 0x80598C1C)
        d.set(obj + 16, 3)
        d.set(obj + 24, obj + 256)
        d.set(obj + 12, obj + 512)
        d.write(obj + 512, struct.pack(">3I", *stock))
        return q, obj

    def test_shop_only_affordable_distinct_options_and_public_context(self):
        q, obj = self.shop()
        self.ask.return_value = 1
        self.ticks()
        self.ask.assert_called_once()
        data = api_observations(self.ask.call_args.args[0], [])
        self.assertEqual(data["decision"], "shop")
        self.assertEqual(data["choices"], [0, 1])
        self.assertEqual(data["shopStock"][0], {"candy": "Bowlo", "price": 15})
        self.assertEqual(
            data["shopOptions"], {"1": {"candy": "Twice", "price": 5, "discard": None}}
        )
        for name in NAMES:
            self.assertNotIn(name, json.dumps(data))
        self.assertEqual(self.d.read(obj + 0x3C, 4), struct.pack(">I", 1))
        self.assertEqual(self.d.read(q + 8, 1), b"\x01")
        self.d.stack = {}
        self.d.write(PLAYER + 6, b"\x00")
        self.d.write(PLAYER + 38, b"\0\x05")
        self.ticks()
        self.assertIsNone(self.ctrl.change)

    def test_shop_discount_counts_strictly_higher_standings_and_unique_drops(self):
        rows = players(self.d)
        rows[1]["stars"] = 1
        rows[2]["coins"] = 11
        offers, options, actions = shop_options((1, 6, 9), [4, 4, 5], rows, 0)
        self.assertEqual([o["price"] for o in offers], [15, 10, 5])
        self.assertEqual(len(options), 4)
        self.assertEqual(actions[4], (2, 5, 5))
        rows[2]["coins"] = 10
        offers, _, actions = shop_options((1, 6, 9), [], rows, 0)
        self.assertEqual([o["price"] for o in offers], [20, 15, 15])
        self.assertFalse(actions)

    def test_shop_full_bag_retry_and_wrong_checkout(self):
        self.shop()
        d = self.d
        d.write(PLAYER + 6, bytes([4, 4, 5]))
        self.ask.side_effect = [Waiting(), 2]
        with self.assertRaises(Waiting):
            self.ticks(1)
        self.assertFalse(self.ctrl.seen)
        self.assertEqual(d.read(PLAYER + 6, 3), bytes([4, 4, 5]))
        self.ticks()
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(self.ask.call_args_list[0], self.ask.call_args_list[1])
        self.assertEqual(d.read(PLAYER + 6, 3), bytes([4, 4, 255]))
        self.assertEqual(self.ctrl.change.inventory, [4, 4, 0])
        d.stack = {}
        with self.assertRaises(Mismatch):
            self.ticks(1)

    def test_no_affordable_offer_passes_once_and_unknown_stock_stops(self):
        q, _ = self.shop((1, 5, 9))
        self.d.write(q + 8, b"\x01")
        self.ticks()
        self.ask.assert_not_called()
        self.assertEqual(self.d.read(q + 8, 1), b"\0")
        self.assertEqual(len(self.ctrl.seen), 1)
        self.d.stack = {}
        self.ticks(1)
        self.d.write(SYSTEM + 12, bytes([5]))
        self.shop((1, 5, 99))
        with self.assertRaises(Mismatch):
            self.ticks(1)
        self.ask.assert_not_called()

    def test_shop_ignored_for_cpu_final_turn_transform_and_too_few_coins(self):
        self.shop()
        d = self.d
        self.ctrl.models = ()
        self.ticks(1)
        self.ctrl.models = NAMES
        d.write(SYSTEM + 12, bytes([50]))
        self.ticks(1)
        d.write(SYSTEM + 12, bytes([49]))
        d.write(PLAYER + 26, b"\0\x09")
        self.ticks(1)
        d.write(PLAYER + 26, b"\xff\xff")
        d.write(PLAYER + 38, b"\0\x04")
        self.ticks(1)
        self.ask.assert_not_called()
        self.assertFalse(self.ctrl.seen)

    def test_approach_restores_com_even_if_step_fails(self):
        d = self.d
        d.stack = {MOVING: 123}
        d.write(PLAYER + 20, b"\0\x5c")
        flag = d.read(PLAYER, 1)
        self.ctrl.tick()

        def fail(n):
            self.assertEqual(n, 2)
            self.assertFalse(d.read(PLAYER, 1)[0] & 0x20)
            raise OSError

        d.step = fail
        with self.assertRaises(OSError):
            self.ctrl.step()
        self.assertEqual(d.read(PLAYER, 1), flag)
        self.ask.assert_not_called()

    def test_free_candy_keep_or_replace_once(self):
        d = self.d
        q, obj = 0x90100000, 0x90200000
        d.stack = {PRE_ROLL: q, DISCARD: 1, PICKUP: 2}
        d.write(PLAYER + 6, bytes([4, 4, 6]))
        d.write(PLAYER + 16, b"\0\x02")
        d.set(q - 24, obj)
        d.set(obj, 0x80595540)
        d.set(obj + 0xDC, 4)
        d.set(obj + 0xD8, q + 256)
        d.write(q + 256, struct.pack(">4I", 4, 4, 4, 6))
        self.ask.return_value = 3
        self.ticks()
        self.ask.assert_called_once()
        data = api_observations(self.ask.call_args.args[0], [])
        self.assertEqual(data["newCandy"], "Springo")
        self.assertEqual(data["discardOptions"], {"0": "Springo", "3": "Vampire"})
        self.assertEqual(data["choices"], [0, 3])
        self.assertEqual(self.ctrl.change.inventory, [4, 4, 4])
        d.write(PLAYER + 6, bytes([4, 4, 4]))
        menu = d.stack
        d.stack = {}
        self.ticks(1)
        d.stack = menu
        d.write(SYSTEM + 12, bytes([5]))
        d.write(q + 256, struct.pack(">4I", 4, 4, 4, 4))
        self.ticks()
        self.assertEqual(d.read(obj + 0xF8, 13), struct.pack(">iiiB", 0, 4, 0, 1))
        self.ask.assert_called_once()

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

    def test_one_candy_call_includes_all_slowgo_targets_and_an_ordinary_roll(self):
        d = self.d
        q, menu = 0x90100000, 0x90200000
        d.stack = {PRE_ROLL: q, 0x8046D8D4: q}
        d.write(PLAYER + 6, bytes([4, 2, 2]))
        d.write(PLAYER + 15, b"\xff")
        d.set(q - 24, menu)
        d.set(menu, 0x80595620)
        d.set(menu + 0xDC, 3)
        d.set(menu + 0xD8, q + 256)
        d.write(q + 256, struct.pack(">III", 4, 2, 2))
        self.ask.return_value = 13
        self.ticks()
        public = self.ask.call_args.args[0]
        self.assertEqual(public["choices"], [0, 1, 11, 12, 13, 14, 15])
        self.assertEqual(public["candyOptions"]["13"], "Slowgo: roll 3")
        self.assertEqual(d.read(menu + 0xF8, 13), struct.pack(">iiiB", 1, 2, 1, 1))
        self.assertEqual(self.ctrl.slowgo, SlowgoRoll(4, 0, 3))
        self.ask.assert_called_once()

    def test_target_only_sets_timing_and_checks_actual_result(self):
        d = self.d
        q, die, actor = 0x90100000, 0x90200000, 0x90300000
        d.stack = {SLOWGO_READY: q, 0x8047AA38: q + 0x200}
        d.write(PLAYER + 15, b"\xff")
        d.write(PLAYER + 26, b"\0\x02")
        d.set(q + 0x118, die)
        d.set(q + 0x158, actor)
        d.set(q + 0x154, 3)
        d.set(q + 0x11C, 5)
        d.set(die, 0x80592940)
        d.set(die + 0x34, actor)
        d.set(die + 0x2C, 5)
        self.ticks()
        self.assertEqual(d.read(die + 0x2C, 4), struct.pack(">I", 5))
        self.ctrl.slowgo = SlowgoRoll(4, 0, 1)
        d.set(actor + 0x70, 1)
        with self.assertRaises(Mismatch):
            self.ticks(1)
        d.set(actor + 0x70, 0)
        self.ticks()
        self.assertEqual(d.read(die + 0x2C, 4), struct.pack(">I", 1))
        self.assertEqual(d.read(PLAYER + 15, 1), b"\xff")
        d.stack = {}
        d.write(PLAYER + 15, b"\x02")
        with self.assertRaises(Mismatch):
            self.ticks(1)
        d.write(PLAYER + 15, b"\x01")
        self.ticks(1)
        self.assertIsNone(self.ctrl.slowgo)
        self.ask.assert_not_called()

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

    def test_api_removes_old_aliases_without_changing_saved_history_or_monitor(self):
        self.hotel()
        self.d.write(SYSTEM + 0x64, bytes([3, 0, 5, 7, 0, 0, 0, 9]))
        self.ticks()
        public = self.ask.call_args.args[0]
        public["models"] = ["gpt-6-luna"]
        history = [
            {
                "turn": 1,
                "decision": "invest",
                "at": "southwest",
                "choice": 0,
                "move": "I decline to invest.",
                "reason": "Luna has 10 invested.",
            },
            {
                "turn": 2,
                "decision": "invest",
                "at": "southwest",
                "choice": 23,
                "move": "SOL can't outbid me.",
                "reason": "I claim two stars.",
            },
            {
                "turn": 3,
                "decision": "route",
                "at": 35,
                "choice": 34,
                "move": "gpt-6.2-sol",
                "reason": "Test.",
            },
        ]
        before = json.dumps([public, history])
        data = api_observations(public, history)
        self.assertEqual(before, json.dumps([public, history]))
        self.assertEqual(data["player"], "Daisy")
        self.assertEqual(
            [p["character"] for p in data["playersInTurnOrder"]],
            list(reversed(CHARACTERS)),
        )
        self.assertEqual(len(data["hotels"]), 7)
        west, east = data["hotels"][-2:]
        self.assertEqual(
            west["invested"], {"Daisy": 3, "Peach": 0, "Luigi": 5, "Mario": 7}
        )
        self.assertEqual(east["invested"]["Mario"], 9)
        self.assertEqual(west["owner"], "Mario")
        self.assertIsNone(data["hotels"][0]["owner"])
        self.assertEqual(
            [e["choice"] for e in data["yourPreviousDecisions"]], [0, 23, 34]
        )
        for label in (*NAMES, "gpt", "port", "models"):
            self.assertNotIn(label.lower(), json.dumps(data).lower())

    def test_public_memory_uses_only_completed_rounds_and_latest_personal_plan(self):
        rows = players(self.d)
        self.d.write(SYSTEM + 0x64, bytes([0, 0, 7, 0, 1, 2, 3, 4]))
        ledger = hotels(self.d, rows)
        rounds = [round_snapshot(t, rows, ledger) for t in range(1, 8)]
        for r in rounds:
            r["futureRoll"] = 5
            r["scores"]["Daisy"]["plan"] = "Secret"
        public = {
            "player": "Luna",
            "playersInTurnOrder": rows,
            "hotels": ledger,
            "turn": 8,
            "recentRounds": rounds,
        }
        event = {
            "turn": 6,
            "decision": "candy",
            "at": 49,
            "choice": 11,
            "move": "Roll one.",
            "reason": "Lucky space ahead.",
        }
        history = [dict(event, plan="Old idea"), dict(event, plan="Keep 25 coins.")]
        data = api_observations(public, history)
        self.assertEqual(data["yourPlan"], "Keep 25 coins.")
        self.assertEqual(
            [r["afterTurn"] for r in data["recentRounds"]], [3, 4, 5, 6, 7]
        )
        self.assertEqual(data["recentRounds"][-1]["invested"]["west lucky"]["Luigi"], 7)
        for forbidden in ("Secret", "futureRoll", "Old idea", *NAMES):
            self.assertNotIn(forbidden, json.dumps(data))
        public["turn"] = 7
        history.append(dict(event, plan=""))
        self.assertEqual(api_observations(public, history)["yourPlan"], "")
        self.assertEqual(
            api_observations(public, [])["recentRounds"][-1]["afterTurn"], 6
        )
        for plan in ("Target Sol", "gpt-6.2", None, "x" * 200):
            self.assertEqual(strategy_note(plan), "")

    def test_two_completed_rounds_of_game_actions_only(self):
        rows = players(self.d)
        history = {n: [] for n in NAMES}

        def add(name, turn, kind, at, choice, **details):
            history[name].append(
                {
                    "turn": turn,
                    "decision": kind,
                    "at": at,
                    "choice": choice,
                    "move": "Save Slowgo to beat Luna.",
                    "reason": "Secret reason",
                    "plan": "Private note",
                    "model": "gpt-example",
                    **details,
                }
            )

        add("Astra", 1, "invest", "center", 99)
        add("Luna", 2, "route", 35, 93)
        add("Sol", 2, "candy", 8, 0)
        add("Sol", 2, "invest", "west lucky", 4)
        add("Sol", 2, "invest", "west lucky", 0)
        add("Astra", 2, "route", 65, 85)
        add("Terra", 3, "candy", 49, 11)
        add("Astra", 3, "shop", 40, 0)
        add("Sol", 4, "candy", 15, 14)
        add("Astra", 5, "invest", "center", 55)
        # Exercise saved JSON with a reordered cast and a rewind.
        history = json.loads(json.dumps(history))
        moves = opponent_moves(4, "Luna", rows, history)
        self.assertEqual(
            moves,
            {
                "2": {
                    "Luigi": ["roll", "invest 4 at west lucky", "pass at west lucky"],
                    "Mario": ["route 65 to 85"],
                },
                "3": {"Peach": ["Slowgo 1"], "Mario": ["skip shop 40"]},
            },
        )
        self.assertEqual(list(moves["2"]), ["Luigi", "Mario"])
        self.assertEqual(opponent_moves(1, "Luna", rows, history), {})
        self.assertEqual(
            opponent_moves(2, "Luna", rows, history),
            {"1": {"Mario": ["invest 99 at center"]}},
        )
        self.assertEqual(
            opponent_moves(6, "Luna", rows, history)["4"], {"Luigi": ["Slowgo 4"]}
        )

    def test_only_selected_menu_items_become_opponent_moves(self):
        def display(kind, choice, **fields):
            p = {"decision": kind, **fields}
            return public_move(
                {
                    "at": 40,
                    "decision": kind,
                    "choice": choice,
                    **selected_candy(p, choice),
                }
            )

        self.assertEqual(
            display("candy", 2, candyOptions={"1": "Springo", "2": "Twice"}),
            "use Twice",
        )
        self.assertEqual(
            display(
                "shop",
                1,
                shopOptions={
                    "1": {"candy": "Slowgo", "price": 10, "discard": "Bowlo"},
                    "2": {"candy": "Thrice", "price": 15, "discard": "Springo"},
                },
            ),
            "buy Slowgo for 10 at 40, discard Bowlo",
        )
        self.assertEqual(
            display("discard", 2, newCandy="Thrice", discardOptions={"2": "Vampire"}),
            "replace Vampire with Thrice",
        )
        self.assertEqual(
            display("discard", 0, newCandy="Twice", discardOptions={"0": "Twice"}),
            "decline Twice",
        )
        old = {"at": 92, "decision": "shop", "choice": 1, "move": "Target Sol."}
        self.assertEqual(public_move(old), "buy Candy at 92")
        self.assertEqual(
            public_move({**old, "candy": "Secret plan", "discard": "Sol"}),
            "buy Candy at 92",
        )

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
        rows = players(self.d)
        for name, character in zip(NAMES, CHARACTERS):
            public = {
                "player": name,
                "playersInTurnOrder": rows,
                "hotels": hotels(self.d, rows),
                "choices": [0, 3],
            }
            history = [
                {
                    "turn": 1,
                    "decision": "invest",
                    "at": "center",
                    "choice": 0,
                    "move": f"I'm {character}.",
                    "reason": "Save.",
                }
            ]
            decide(p, public, history, send)
        self.assertEqual(
            len({c.args[1]["instructions"] for c in send.call_args_list}), 1
        )
        for character, c in zip(CHARACTERS, send.call_args_list):
            payload = c.args[1]
            self.assertFalse(payload["store"])
            for alias in NAMES:
                self.assertNotIn(alias, json.dumps(payload))
            data = json.loads(payload["input"])
            self.assertEqual(data["player"], character)
            self.assertEqual(
                data["yourPreviousDecisions"][0]["move"], f"I'm {character}."
            )
            props = payload["text"]["format"]["schema"]["properties"]
            self.assertEqual(set(props), {"choice", "move", "reason", "plan"})
            self.assertEqual(props["choice"]["enum"], [0, 3])
        for v in [True, "3", 5, -1]:
            with self.assertRaises(DecisionError):
                decide(p, public, [], Mock(return_value=reply(v)))

    def test_unavailable_api_stays_on_same_frame(self):
        s = Mock()
        s.api = {"Luna": Mock()}
        s.history = {"Luna": []}
        s.turn = 1
        s.encoder = None
        with patch("party.wii_studio.decide", side_effect=TimeoutError) as api:
            with self.assertRaises(Waiting):
                Studio.ask(s, {"player": "Luna", "playersInTurnOrder": players(self.d)})
            api.assert_called_once()
        self.assertTrue(s.error)
        s.d.step.assert_not_called()
