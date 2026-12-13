"""Deterministic regression checks. Map tests use local cartridges but no emulator."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from party.camera import project
from party.control import LAYOUTS, Switch
from party.display import Display, native_options, thought
from party.engine import controls
from party.maps import forecast, position, routes, topology
from party.rom import NAMES, board, cartridge, normalize, rom_path
from party.selection import select, validate
from party.state import (
    WALK_COUNT,
    horror_clock,
    movement,
    phase,
    star_info,
    transfer_pattern,
)
from party.tactics import encounters, live_forecast, turn_brief
from party.timing import BOO, SCHEDULER


class Memory:
    def __init__(self, game):
        self.game = game
        self.frame = 0
        self.scene = LAYOUTS[game].boards[0]
        self.memory = {}
        self.inputs = []
        self.s = Switch(self)
        for i, port in enumerate((3, 2, 0, 1)):
            base = self.s.layout.players + self.s.layout.stride * i
            self.put(base + self.s.port, port)
            self.put(base + self.s.flag, 0x80 if not port else 1)
            self.put(base + 1, 1)
            if game != 3:
                self.put(base + 2, 2)
        self.human = self.s.player()

    def put(self, addr, v):
        self.memory[addr] = v

    def u8(self, addr):
        return self.memory.get(addr, 0)

    def u32(self, addr):
        if addr == self.s.layout.scene:
            return self.scene
        return (self.u16(addr) << 16) | self.u16(addr + 2)

    def u16(self, addr):
        return (self.u8(addr) << 8) | self.u8(addr + 1)

    def put32(self, addr, v):
        for i, b in enumerate(v.to_bytes(4, "big")):
            self.put(addr + i, b)

    def advance(self, *keys):
        self.inputs.append(keys)
        self.frame += 1


class Handoff(unittest.TestCase):
    def test_party_one_boo_visit_is_a_board_event(self):
        e = Memory(1)
        e.scene = 0x65
        self.assertEqual(phase(e.s), "board_event")

    def test_all_scene_changes(self):
        for game, l in LAYOUTS.items():
            e = Memory(game)
            s = e.s
            original = e.memory.copy()
            self.assertEqual(e.human, l.players + 2 * l.stride)
            for scene in (*l.instructions, *l.minigames):
                with self.subTest(game=game, scene=scene):
                    e.scene = scene
                    self.assertIn(phase(s), ("minigame", "instructions"))
                    s.tick((1, 300, 300))
                    self.assertEqual(
                        e.inputs[-1], (8 if scene in l.instructions else 0, 0, 0)
                    )
                    self.assertEqual(
                        e.u8(e.human + 1),
                        3 if game == 2 and 1 <= scene <= 60 else l.level,
                    )
                    self.assertEqual(e.u8(e.human + s.flag), 0x81)
                    e.scene = l.boards[-1]
                    s.tick((1, 0, 0))
                    self.assertEqual(e.inputs[-1], (1, 0, 0))
                    self.assertEqual(e.memory, original)
                    self.assertIsNone(s.original)

    def test_lease_does_not_undo_other_changes(self):
        e = Memory(3)
        s = e.s
        s.lease = 2
        s.tick()
        e.put(e.human + s.flag, 0x85)
        s.tick()
        self.assertEqual(e.u8(e.human + s.flag), 0x84)
        self.assertEqual([v["event"] for v in s.history], ["master_cpu", "ai_resumed"])

    def test_lease_crosses_into_minigame(self):
        e = Memory(1)
        s = e.s
        s.lease = 2
        s.tick()
        e.scene = 0x6F
        s.tick()
        self.assertEqual(s.lease, 0)
        self.assertIsNotNone(s.original)
        e.scene = 0x7C
        s.tick()
        self.assertIsNone(s.original)

    def test_existing_cpu_and_ambiguous_port(self):
        e = Memory(2)
        s = e.s
        e.scene = 1
        e.put(e.human + s.flag, 1)
        self.assertFalse(s.sync())
        e.put(e.human + s.flag, 0)
        e.put(s.layout.players + s.port, 0)
        self.assertFalse(s.sync())
        self.assertIsNone(s.player())
        self.assertFalse(s.history)


class TimedEvents(unittest.TestCase):
    def stage(self, g, i):
        e = Memory(g)
        top, sleep, vsleep = SCHEDULER[g]
        e.scene = e.s.layout.boards[i]
        e.put32(top, 0x80230000)
        e.put32(0x230000, 0x80230000)  # exercise cycle rejection
        e.put32(0x230030, sleep)
        e.put32(0x23002C, 0x80240000)
        e.put32(0x240014, vsleep)
        e.put32(0x240028, BOO[g][i] if g in BOO else 0x800F8768)
        e.put32(0x230044, 2)
        e.put32(0x24009C, 26 if g == 2 else 14)
        return e

    def test_cannon_only_during_live_selector(self):
        e = self.stage(1, 3)
        e.put(0xF9AD8, 255)
        e.put(0xF9AD9, 255)
        e.s.tick()
        self.assertIsNone(e.s.action)
        e.put(0xED5DD, 2)
        e.s.tick()
        self.assertEqual(e.s.action, "Cannon landing")
        e.put(0xF9AD8, 0)
        e.put(0xF9AD9, 11)
        e.s.tick()
        self.assertIsNone(e.s.original)

    def test_snowball_player_and_input(self):
        e = self.stage(3, 0)
        e.put32(0x240028, 0x80119288)
        e.put32(0x23008C, 0x80220000)
        e.put32(0x230038, 0x800D1108 + 2 * 56)
        e.put32(0x11FAF8 + 8, 2)
        e.s.tick()
        self.assertIsNone(e.s.action)  # another token's work record
        e.put32(0x220000, 2)
        for cue, button in [(1, 0), (2, 1), (4, 0)]:
            e.put32(0x11FAF8 + 8, cue)
            e.frame += 1
            e.s.tick()
            self.assertEqual(e.inputs[-1], (button, 0, 0))
            self.assertEqual(e.s.original is None, cue == 4)

    def test_big_boo_active_targets(self):
        e = self.stage(2, 2)
        e.put32(0x240028, 0x8010B3FC)
        e.put32(0x230048, 0x80240048)
        e.put32(0x230040, 1)
        e.put32(0x24008C, 0xFFFF0000)
        e.s.tick()
        self.assertIsNone(e.s.action)
        e.put32(0x24008C, 0x00020000)
        e.put(0xF93C7, 2)
        e.s.tick()
        self.assertIsNone(e.s.action)
        e.put(0xF93C7, 0)
        e.s.tick()
        self.assertEqual(e.s.action, "Big Boo coin defense")
        e.put32(0x230040, 151)
        e.s.tick()
        self.assertIsNone(e.s.original)

    def test_horror_clock(self):
        e = Memory(2)
        for tick in range(4):
            e.put(0xF8CE5, tick)
            clock = horror_clock(e)
            self.assertEqual(clock["phase"], "night" if tick >= 2 else "day")
            self.assertEqual(clock["bigBooAwake"], tick >= 2)
            self.assertEqual(clock["turnsUntilNormalChange"], [2, 1, 2, 1][tick])
        e.put(0xF8CE5, 4)
        self.assertIsNone(horror_clock(e))

    def test_defense_and_return(self):
        for g in BOO:
            for i in range(6):
                with self.subTest(game=g, index=i):
                    e = self.stage(g, i)
                    s = e.s
                    original = e.memory.copy()
                    s.tick((1, 0, 0))
                    self.assertEqual(s.action, "Boo coin defense")
                    self.assertEqual(e.inputs[-1], (0, 0, 0))
                    self.assertEqual(e.u8(e.human + 1), s.layout.level)
                    e.put32(0x240028, BOO[g][i] + 4)
                    e.frame += 1
                    s.tick((1, 0, 0))
                    self.assertEqual(e.inputs[-1], (1, 0, 0))
                    self.assertIsNone(s.original)
                    self.assertEqual(e.u8(e.human + s.flag), original[e.human + s.flag])
                    self.assertEqual(e.u8(e.human + 1), original[e.human + 1])
                    self.assertEqual(len(s.history), 2)

    def test_defense_ignores_unrelated_input(self):
        for g in BOO:
            for offset, value in [
                (0x230044, 0),
                (0x24009C, 0),
                (0x23002C, 0x803FFFF0),
                (0x240028, BOO[g][4]),
                (0x240014, 0),
                (0x23001C, 0x30000),
            ]:
                e = self.stage(g, 0)
                e.put32(offset, value)
                e.s.tick((1, 0, 0))
                self.assertEqual(e.inputs[-1], (1, 0, 0))
                self.assertIsNone(e.s.action)
                self.assertEqual(e.s.history, [])


class Economics(unittest.TestCase):
    def test_event_order_and_budget(self):
        state = {
            "game": 3,
            "index": 0,
            "duel": False,
            "players": [{"slot": 0, "coins": 23}, {"slot": 1, "space": 4}],
            "bankCoins": 10,
            "star": {"targets": [3], "mirage": 2},
            "hiddenBlockCandidates": {"item": 4},
        }
        events = encounters(
            state, 0, {"path": [0, 1, 2, 3, 4], "unspent": 0}, [1, 7, 14, 14, 1]
        )
        self.assertEqual(
            [event["event"] for event in events],
            ["bank", "Star", "shared landing"],
        )
        self.assertEqual(events[1]["shortfall"], 2)
        self.assertIsNone(events[1]["afterPurchase"])
        self.assertEqual(state["players"][0]["coins"], 23)
        self.assertEqual(state["bankCoins"], 10)
        landing = encounters(state, 0, {"path": [0, 1], "unspent": 0}, [1, 7])
        self.assertEqual(landing[0]["coinChange"], 10)
        self.assertEqual(landing[0]["bankAfter"], 0)
        state.update(game=2, index=5)
        self.assertEqual(
            encounters(state, 0, {"path": [0, 1], "unspent": 0}, [1, 7])[0]["event"],
            "Bowser Bank",
        )

    def test_duel_encounter(self):
        state = {
            "game": 3,
            "index": 6,
            "duel": True,
            "players": [
                {"slot": 0, "coins": 23},
                {"slot": 1, "space": 4, "hearts": 3, "front": {"attack": 2}},
            ],
        }
        events = encounters(state, 0, {"path": [0, 4, 7], "unspent": 0}, [])
        self.assertFalse(events[0]["landing"])
        self.assertEqual(events[0]["front"]["attack"], 2)


class Selection(unittest.TestCase):
    def test_all_board_choices(self):
        for g, names in NAMES.items():
            for i in range(len(names)):
                s = Memory(g).s
                self.assertFalse(select(s, i))
                s.e.scene = {1: 0x35, 2: 0x3D, 3: 0x47 if i < 6 else 0x5A}[g]
                self.assertTrue(select(s, i))
                self.assertEqual(
                    s.e.u8(s.layout.system + (1 if g == 3 else 3)),
                    i % 6 if g == 3 else i,
                )
        for args in [
            (3, "manual", 1),
            (1, "quick", 8),
            (3, "duel", 4),
            (2, "duel", None),
        ]:
            self.assertRaises(ValueError, validate, *args)

    def test_tower_seller(self):
        for value, expected in ((0, [60]), (1, []), (8, [])):
            s = SimpleNamespace(game=1, e=SimpleNamespace(u16=lambda addr, v=value: v))
            self.assertEqual(star_info(s, {"index": 5}, [0] * 64)["targets"], expected)

    def test_camera_pan_and_clipping(self):
        camera = [0, 0, 10, 0, 0, 0, 0, 1, 0, 640, 480, 511, 640, 480, 511, 0, 90]
        self.assertEqual(project(camera, [0, 0, 0])[:2], (480, 360))
        self.assertEqual(project(camera, [1, 1, 0])[:2], (516, 324))
        self.assertIsNone(project(camera, [0, 0, 11]))
        self.assertIsNone(project(camera, [100, 0, 0]))
        camera[12] -= 80
        self.assertEqual(project(camera, [0, 0, 0])[:2], (420, 360))


class Reader(unittest.TestCase):
    def test_movement_uses_active_slot(self):
        for g in (1, 2, 3):
            e = Memory(g)
            e.put32(WALK_COUNT[g], 5)
            self.assertEqual(movement(e, g, 2)["movementCounter"], 5)
            self.assertEqual(movement(e, g, 4), {})
            e.put32(WALK_COUNT[g], 31)
            self.assertEqual(movement(e, g, 1), {})
        e.put32(WALK_COUNT[3], 4)
        e.put(0xCDBD5, 9)
        for i, v in enumerate((0, 4, 0, 1)):
            e.put(0xCDBD5 + 2 * 0x4C + i, v)
        self.assertEqual(
            movement(e, 3, 2),
            {"movementCounter": 4},
        )
        self.assertEqual(movement(e, 3, 1, True), {"movementCounter": 4})
        self.assertEqual(movement(e, 3, 2, True), {})
        e.put32(WALK_COUNT[3], 0)
        self.assertEqual(movement(e, 3, 2), {"movementCounter": 0})

    def test_byte_orders(self):
        raw = bytes.fromhex("8037124001020304")
        for src in ("3780401202010403", "4012378004030201", "8037124001020304"):
            self.assertEqual(normalize(bytearray.fromhex(src)), raw)

    def test_revision_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dummy.n64"
            path.write_bytes(b"invalid")
            with (
                patch("party.rom.rom_path", return_value=path),
                self.assertRaises(ValueError),
            ):
                cartridge.__wrapped__(3)

    def test_controller(self):
        self.assertEqual(
            controls(["Up", "A", "CUp"], y=-10), (1 + (1 << 18), 0, -32500)
        )
        self.assertEqual(controls(["Right", "Left", "Start"]), (8, 0, 0))


@unittest.skipUnless(
    all(rom_path(g).is_file() for g in NAMES), "Three USA cartridges required"
)
class Maps(unittest.TestCase):
    def test_battle_royal_starts(self):
        for i, start in enumerate([107, 103, 109, 102, 108, 107]):
            c = 11 if i == 1 else 0
            result = forecast(3, i, (c, 0), 1)
            self.assertEqual([p["path"] for p in result["outcomes"]], [[start, 0]])
            b = topology(3, i)
            entry = next(
                (n, ch.index(0)) for n, ch in enumerate(b["chains"]) if 0 in ch
            )
            reverse = forecast(3, i, entry, 1, reverse=True)
            self.assertTrue(reverse["outcomes"])
            self.assertFalse(any(start in p["path"] for p in reverse["outcomes"]))

    def test_every_board(self):
        counts = {
            1: [134, 87, 79, 108, 119, 64, 82, 100],
            2: [182, 126, 142, 144, 113, 154],
            3: [148, 138, 143, 144, 152, 154, 39, 43, 39, 38, 42, 34],
        }
        for g, names in NAMES.items():
            self.assertEqual(len(names), len(counts[g]))
            for i, name in enumerate(names):
                with self.subTest(board=name):
                    b = topology(g, i)
                    self.assertEqual(len(b["spaces"]), counts[g][i])
                    chains = b["chains"]
                    walkable = {s for c in chains for s in c}
                    self.assertTrue(walkable <= set(range(counts[g][i])))
                    self.assertEqual(len(chains), len(b["links"]))
                    for link in b["links"]:
                        for dest in link["exits"]:
                            self.assertIn(dest["space"], walkable)
                    for branch in b["eventBranches"]:
                        self.assertIn(branch["at"], walkable)
                        self.assertTrue(set(branch["additionalExits"]) <= walkable)
                    self.assertNotIn("starCandidates", b)
                    self.assertNotIn("code", b["spaces"][0])
                    for ids in b["landmarks"].values():
                        self.assertTrue(set(ids) <= set(range(len(b["spaces"]))))
                    for c, chain in enumerate(chains):
                        self.assertEqual(position(b, c, 0), chain[0])
                        result = forecast(g, i, (c, 0), 10)
                        for out in result["outcomes"]:
                            self.assertEqual(out["path"][0], chain[0])
                            self.assertIn(out["space"], walkable)
                            self.assertLessEqual(out["unspent"], 10)

    def test_active_movement_and_roll_choices(self):
        b = topology(3, 0)
        codes = [sp["code"] & 255 for sp in board(3, 0)["spaces"]]
        start, bank, star, landing = b["chains"][1][:4]
        codes[bank], codes[star], codes[landing] = 7, 14, 1
        state = {
            "game": 3,
            "index": 0,
            "phase": "board",
            "activeSlot": 0,
            "movementCounter": 2,
            "duel": False,
            "players": [
                {
                    "slot": 0,
                    "character": "A",
                    "space": start,
                    "chain": 1,
                    "offset": 0,
                    "coins": 22,
                }
            ],
            "star": {"targets": [star]},
            "strategy": "",
        }
        table = turn_brief(state, 0, codes, None)
        self.assertEqual(table["remainingMovement"], 2)
        self.assertNotIn(1, table["starRolls"]["possible"])
        self.assertIn(2, table["starRolls"]["allModeledPaths"])
        self.assertNotIn(2, table["starRolls"]["affordableOnSomePath"])
        out = live_forecast(state, 0, None, codes, None)["outcomes"][0]
        self.assertEqual(out["space"], landing)
        self.assertEqual(out["encounters"][-1]["shortfall"], 3)
        state["activeSlot"] = 1
        self.assertRaises(ValueError, live_forecast, state, 0, None, codes, None)

    def test_branches_and_reverse(self):
        for g, c in [(1, 0), (2, 1), (3, 1)]:
            b = topology(g, 0)
            start = (c, len(b["chains"][c]) - 1)
            out = forecast(g, 0, start, 1)["outcomes"]
            self.assertGreaterEqual(len({p["path"][1] for p in out}), 2)
            goal = out[0]["space"]
            self.assertTrue(routes(g, 0, start, goal)["paths"])
        reverse = forecast(3, 0, (1, 2), 1, reverse=True)
        self.assertEqual(
            reverse["outcomes"][0]["space"], topology(3, 0)["chains"][1][1]
        )

    def test_warp_column_and_key_gate(self):
        e = Memory(1)
        e.scene = e.s.layout.boards[7]
        e.put(0xFD173, 1)
        e.put(0xED173, 2)
        self.assertIsNone(transfer_pattern(e.s, {"index": 7}))
        self.assertIsNone(transfer_pattern(e.s, {"index": 3}))
        for column, expected in enumerate((5, 10, 19)):
            b = topology(1, 7, pattern=column)
            self.assertEqual(b["links"][4]["exits"][0]["chain"], expected)
        self.assertFalse(routes(3, 4, (7, 3), 49, allow_conditional=False)["paths"])
        self.assertTrue(routes(3, 4, (7, 3), 49)["paths"])
        self.assertTrue(routes(3, 4, (0, 0), 92)["paths"])
        self.assertTrue(routes(3, 5, (0, 0), 47)["paths"])

    def test_island_transfers(self):
        for pattern, expected in [(0, [3]), (1, [1, 8, 3])]:
            live = routes(1, 3, (2, 0), 91, pattern=pattern)["transferPlan"]
            self.assertEqual(live["currentOrder"], expected)
            self.assertEqual(
                topology(1, 3, pattern=pattern)["transfers"]["destinationByCannon"][
                    101
                ],
                expected[0],
            )
        plan = routes(1, 3, (2, 0), 91)["transferPlan"]
        self.assertEqual(plan["listedOrder"], [3])
        self.assertEqual(plan["oppositeOrder"], [1, 8, 3])
        self.assertEqual(plan["cannon"], 101)
        jump = routes(2, 4, (1, 0), 46)["transferPlan"]
        self.assertEqual(jump["reachableHappenings"][0]["space"], 42)

    def test_unresolved_cannon(self):
        out = forecast(1, 3, (2, 15), 5)["outcomes"][0]
        self.assertEqual(out["unspent"], 1)
        self.assertEqual(out["path"], [88, 53, 54, 57, 55, 101])
        self.assertEqual(out["passes"], [[101, "cannon"]])
        self.assertFalse(routes(1, 3, (2, 15), 104)["paths"])

    def test_space_land_joins_the_loop(self):
        out = forecast(2, 3, (0, 0), 5)["outcomes"][0]
        self.assertEqual(out["path"], [132, 10, 21, 32, 43, 54])

    def test_duel_bases_and_mover_side_paths(self):
        for board_index, c, n, expected in [
            (7, 1, 5, [13, 29, 0, 10, 21]),
            (7, 0, 5, [2, 30, 3, 4, 5]),
            (10, 1, 2, [16, 17, 10, 12]),
            (10, 4, 2, [26, 27, 11, 22]),
        ]:
            result = forecast(3, board_index, (c, n), 3)
            self.assertEqual([o["path"] for o in result["outcomes"]], [expected])


@unittest.skipUnless(
    all(rom_path(g).is_file() for g in NAMES), "Cartridge lettering required"
)
class Options(unittest.TestCase):
    def test_settings_pointer_survives_native_navigation(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("party.display.LOCAL", Path(folder)),
        ):
            for game in (1, 2, 3):
                frame = Image.new("RGB", (960, 720))
                engine = SimpleNamespace(
                    game=game,
                    directory=SimpleNamespace(name=folder),
                    image=lambda frame=frame: frame.copy(),
                )
                d = Display(engine)
                state = {"phase": "board", "settingsMenu": True}
                box = (90, 60, 155, 112) if game == 3 else (281, 170, 315, 196)
                frame.paste("white", box)
                d.compose(state)
                self.assertIsNotNone(d.hand)
                d.playfield = Image.new("RGB", (960, 720))
                d.focus = 1
                expected = d.compose(state)
                frame.paste("black", box)
                self.assertEqual(d.compose(state).tobytes(), expected.tobytes())

    def test_thought_bubble_stays_in_frame(self):
        for game in (1, 2, 3):
            for slot in range(4):
                for move, reason in (
                    ("Roll", ""),
                    ("W" * 40, "W" * 62),
                    ("Save for the Star", "I need ten coins."),
                ):
                    image = thought(
                        Image.new("RGB", (960, 720)), game, move, reason, slot, False
                    )
                    left, top, right, bottom = image.getbbox()
                    self.assertGreaterEqual(top, 164)
                    self.assertLess(bottom, 480)
                    self.assertGreaterEqual(left, 48)
                    self.assertLessEqual(right, 912)

    def test_modes_and_persistence(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("party.display.LOCAL", Path(folder)),
        ):
            e = SimpleNamespace(
                directory=SimpleNamespace(name=folder),
                game=3,
                image=lambda: Image.new("RGB", (960, 720)),
            )
            d = Display(e)
            d.caption = ("Save coins", "I need ten more for a Star.")
            state = {
                "phase": "board",
                "liveMap": True,
                "players": [{"coins": 10, "cpu": False}],
                "aiSlot": 0,
                "activeSlot": 0,
                "playerAnchor": (482, 348),
                "duel": False,
            }
            frame = d.compose(state)
            self.assertEqual(frame.size, (960, 720))
            self.assertIsNotNone(frame.getbbox())
            self.assertIsNone(d.compose(dict(state, playerAnchor=None)).getbbox())
            self.assertIsNone(d.compose(dict(state, stop="board_intro")).getbbox())
            self.assertIsNone(d.compose(dict(state, activeSlot=1)).getbbox())
            self.assertIsNone(d.compose(dict(state, phase="minigame")).getbbox())
            self.assertIsNone(d.compose(dict(state, advancing=True)).getbbox())
            d.option("Options")
            d.option("Detail")
            self.assertEqual(d.mode, "move")
            self.assertEqual(d.compose({}).height, 720)
            d.option("OnOff")
            d.option("B")
            self.assertIsNone(d.compose(state).getbbox())
            self.assertFalse(native_options(e.image(), 3))
            reopened = Display(e)
            self.assertEqual(reopened.mode, "off")
            reopened.option("Options")
            reopened.option("A")
            self.assertEqual(reopened.mode, "move")
            reopened.option("B")
            self.assertNotEqual(reopened.compose(state).tobytes(), frame.tobytes())
            self.assertIsNone(reopened.focus)
            e.game = 1
            self.assertEqual(Display(e).mode, "details")
