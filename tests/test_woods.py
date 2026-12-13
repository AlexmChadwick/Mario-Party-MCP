"""Woody Woods public context, routing, and decision boundaries."""

import itertools
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from party.control import LAYOUTS
from party.decisions import (
    DIE_TRANSITION,
    DIE_WAIT,
    EXTRA_DIE,
    WOODS_BANK,
    WOODS_FRUIT,
    WOODS_SHOP,
    WOODS_SIGNS,
    classify,
    woods_die_wait,
)
from party.maps import board, forecast, links, position, routes, topology
from party.players import observations
from party.state import transfer_pattern
from party.tactics import encounters, planning_map
from party.woods import SIGNS, Woods, node_for


class WoodyWoodsTests(unittest.TestCase):
    def setUp(self):
        self.b = board(3, 3)
        self.pattern = Woods(("left", "right", "right"), has_key=False)

    def paths(self, start, n, pattern=None, reverse=False):
        return forecast(
            3,
            3,
            node_for(self.b, start),
            n,
            reverse=reverse,
            pattern=pattern or self.pattern,
        )["outcomes"]

    def test_eight_sign_combinations_and_current_map(self):
        for directions in itertools.product(("left", "right"), repeat=3):
            p = Woods(directions)
            layout = planning_map(topology(3, 3, pattern=p))
            for sign, d in zip(SIGNS, directions):
                dest = getattr(sign, d)
                (exit_,) = layout["exitsByChain"][sign.chain]
                self.assertEqual(position(self.b, *exit_), dest)
                self.assertNotIn(sign.chain, layout["conditionalChains"])
                (outcome,) = self.paths(sign.switch, 1, p)
                self.assertEqual(outcome["path"], [sign.switch, sign.junction, dest])
                self.assertFalse(outcome["decisions"])
            for fork in (103, 108, 114, 142):
                choices = self.paths(fork, 1, p)
                self.assertEqual(len(choices), 2)
                self.assertTrue(
                    all(not o["decisions"][0]["conditional"] for o in choices)
                )

    def test_public_selectors_only_and_off_board_fallback(self):
        reader = Mock(side_effect=[1, 0, 17])
        s = SimpleNamespace(
            game=3, layout=LAYOUTS[3], scene=lambda: 0x4B, e=SimpleNamespace(s16=reader)
        )
        pat = transfer_pattern(s, self.b)
        self.assertEqual(pat.arrows, ("left", "right", "unknown"))
        self.assertEqual(
            [c.args[0] for c in reader.call_args_list], [0xCD096, 0xCD098, 0xCD09A]
        )
        self.assertEqual({o["space"] for o in self.paths(59, 1, pat)}, {26, 27})
        self.assertTrue(
            all(o["decisions"][0]["conditional"] for o in self.paths(59, 1, pat))
        )
        data = observations(
            {
                "state": {"woodyWoods": pat.public(), "boardEventData": 123},
                "brief": {"woodyWoods": pat.public()},
            }
        )
        self.assertEqual(data, {"state": {"woodyWoods": pat.public()}, "brief": {}})
        self.assertIsNone(data["state"]["woodyWoods"]["signs"][2]["forwardTo"])
        s.scene = lambda: 0x48
        self.assertIsNone(transfer_pattern(s, self.b))
        self.assertEqual(reader.call_count, 3)
        self.assertTrue(list(links(3, 3))[2][0])

    def test_recorded_luna_position_recomputes_after_flip(self):
        start = node_for(self.b, 90)
        before = Woods(("right", "left", "left"), has_key=False)
        for p, distance, via in (
            (before, 16, 80),
            (self.pattern, 23, 78),
            (before, 16, 80),
        ):
            path = routes(3, 3, start, 53, pattern=p)["paths"][0]
            self.assertEqual(path["estimatedRoll"], distance)
            self.assertIn(via, path["spaces"])
            self.assertNotEqual(path["firstBranch"][0], 116)

    def test_reverse_and_mushroom_preserve_alternatives(self):
        for s in SIGNS:
            for start in (s.right, s.left):
                self.assertIn(
                    s.switch, [o["space"] for o in self.paths(start, 1, reverse=True)]
                )
            p = self.pattern.for_player({"reverseMushroom": True})
            self.assertEqual(
                {o["space"] for o in self.paths(s.switch, 1, p)}, {s.left, s.right}
            )

    def test_gate_return_and_use_are_distinct(self):
        for start, ret, through in (
            (92, [92, 112, 92, 114, 15], 87),
            (58, [58, 105, 58, 57], 23),
        ):
            (outcome,) = self.paths(start, 2)
            self.assertEqual(outcome["path"], ret)
            key = self.pattern.for_player({"items": ["Skeleton Key"]})
            self.assertEqual(
                {o["space"] for o in self.paths(start, 2, key)}, {ret[-1], through}
            )
            self.assertEqual(self.paths(start, 2)[0]["path"], ret)

    def test_all_nine_happenings_trigger_only_on_landing(self):
        state = {
            "game": 3,
            "index": 3,
            "players": [{"slot": 0, "coins": 10}],
            "duel": False,
        }
        codes = [s["code"] & 255 for s in self.b["spaces"]]
        events = {
            79: "flip sign",
            12: "flip sign",
            59: "flip sign",
            63: "Woody",
            73: "Woody",
            74: "Woody",
            31: "Evil Woody",
            33: "Evil Woody",
            34: "Evil Woody",
        }
        self.assertEqual(set(events), {i for i, c in enumerate(codes) if c == 4})
        for sid, event in events.items():
            landing = {"path": [0, sid], "unspent": 0}
            self.assertEqual(encounters(state, 0, landing, codes)[0]["event"], event)
            self.assertEqual(
                encounters(state, 0, dict(landing, path=[0, sid, 10]), codes), []
            )

    def test_animation_sites_cannot_override_choices(self):
        for site in WOODS_BANK | WOODS_SHOP | WOODS_SIGNS | {EXTRA_DIE, DIE_TRANSITION}:
            self.assertTrue(classify(3, 3, {site}))
            self.assertFalse(classify(3, 1, {site}))
            for control in WOODS_FRUIT | {0x8005E31C, 0x800D72CC, DIE_WAIT}:
                self.assertFalse(classify(3, 3, {site, control}))

    def test_mushroom_continuation_uses_stage_and_count_only(self):
        memory = {0x108C: 0x80002000, 0x2000: 1, 0x2004: 1, 0xCD067: 1, 0xCDBD8 + 76: 0}
        e = SimpleNamespace(u32=memory.__getitem__, u8=memory.__getitem__)
        self.assertEqual(woods_die_wait(e, 0x1000), DIE_WAIT)
        for count in (1, 2):
            memory[0xCDBD8 + 76] = count
            self.assertEqual(woods_die_wait(e, 0x1000), EXTRA_DIE)
        for stage in (0, 2, 3):
            memory[0x2004] = stage
            self.assertEqual(woods_die_wait(e, 0x1000), DIE_TRANSITION)
        memory[0xCD067] = 0
        self.assertEqual(woods_die_wait(e, 0x1000), DIE_WAIT)
