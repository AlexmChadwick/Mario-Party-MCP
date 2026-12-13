"""Check Woody Woods API dispatches with an offline player on a disposable board."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from party.decisions import BOWSER_SPIN, DIE_WAIT, WOODS_FRUIT, prompt
from party.players import NAMES, Action, Profile
from party.room import Room
from party.session import Session
from party.state import ITEMS, WALK_COUNT

# Chain and offset one step before each event. The model stand-in should
# never be called for a notice, entry fee, cinematic or VS confirmation.
LANDINGS = {
    "bowser": (12, 2),
    "battle": (1, 5),
    "poor": (1, 5),
    "duel": (1, 11),
    "duel_empty": (1, 11),
    "duel_no_targets": (1, 11),
    "duel_blocked": (1, 11),
    "game_guy": (1, 0),
    "full": (1, 4),
    "last": (1, 4),
    "item": (1, 4),
    "tree": (9, 2),
    "evil": (13, 3),
    "tree_left": (9, 2),
    "evil_left": (13, 3),
    "sign": (2, 5),
    "fullshop": (2, 1),
}


def exercise(event):
    a = Session(3)
    a.native_menus_enabled = False
    a.start("quick", False, 3)
    a.request("seats", names=NAMES, picture=False)
    e = a.e
    profiles = {n: Profile(key="offline", model="test") for n in NAMES}
    r = Room(a, "0" * 16, "test", profiles, 20)
    if event in LANDINGS:
        for i in range(1300):
            if 0 < e.u32(WALK_COUNT[3]) <= 10:
                break
            a.step((int(i > 6 and i % 20 < 5), 0, 0))
        assert 0 < e.u32(WALK_COUNT[3]) <= 10
        p = a.s.player()
        c, k = LANDINGS[event]
        for j, v in enumerate((c, k, c, k + 1, c, max(k - 1, 0))):
            e.put(p + 15 + j, v)
        e.put(WALK_COUNT[3] + 3, 1)
        e.put(p + 11, 28 if event == "bowser" else 35)
        if event.startswith("duel"):
            e.put(a.s.layout.system + 2, 50)
            e.put(a.s.layout.system + 3, 48)
            for o in a.s.players[1:3]:
                e.put(o + 15, c)
                e.put(o + 16, k + 1)
                if event == "duel_no_targets":
                    e.put(o + 11, 0)
            if event == "duel_empty":
                e.put(p + 11, 0)
        if event == "last":
            e.put(a.s.layout.system + 3, e.u8(a.s.layout.system + 2))
        if event in ("full", "fullshop"):
            for i in range(3):
                e.put(p + 24 + i, i)
        if event == "poor":
            for other in a.s.players:
                e.put(other + 11, 4)
        r.guide = 0
        r.refresh()
        expected = {
            "bowser": [(BOWSER_SPIN, "A")],
            "duel": [(0x8005E31C, "Down"), (0x8005E31C, "A"), (0x800FB3A0, "A")],
            "duel_blocked": [(0x8005E31C, "A")] * 4,
            "item": [(0x8005E31C, "A")],
            "tree": [(WOODS_FRUIT, "Right")],
            "evil": [(WOODS_FRUIT, "Right")],
            "tree_left": [(WOODS_FRUIT, "Left"), (0x800D72CC, "A")],
            "evil_left": [(WOODS_FRUIT, "Left")],
        }.get(event, [])
    elif event == "empty":
        expected = []
    elif event == "lamp":
        p = a.s.layout.players
        e.put(p + 24, ITEMS[3].index("Magic Lamp"))
        e.put(p + 11, 40)
        expected = [(DIE_WAIT, "B"), (DIE_WAIT, "A"), (0x8005E31C, "A")]
    else:
        p = a.s.layout.players
        for i, item in enumerate(("Warp Block", "Warp Block", "Boo Bell")):
            e.put(p + 24 + i, ITEMS[3].index(item))
        e.put(p + 11, 30)
        expected = [(DIE_WAIT, key) for key in ("B", "Right", "Right", "A")]
        if event == "boo":
            expected += [(0x8005E31C, key) for key in ("A", "Down", "Down", "A")]
        else:
            expected = expected[:1] + [(DIE_WAIT, "A")]
        expected.append((DIE_WAIT, "A"))  # First roll after the item resolves.
    calls = []
    defended = False

    def respond(profile, name, public, image, history):
        sites = prompt(e)
        assert len(calls) < len(expected), (e.frame, sites, calls)
        site, key = expected[len(calls)]
        if site == 0x800FB3A0:
            assert public["state"]["promptControls"]["A"] == "Confirm wager"
        allowed = site if isinstance(site, set) else {site}
        assert name == NAMES[0] and len(sites) == 1 and sites <= allowed, (
            e.frame,
            name,
            sites,
            calls,
        )
        calls.append(key)
        return Action(
            keys=[key], hold=5, after=25, move="", reason="", delegate=0, prompt_port=-1
        )

    try:
        with patch("party.room.decide", respond):
            for _ in range(4000):
                r.tick()
                defended |= a.s.action == "Boo coin defense"
                if r.pending:
                    r.pending[2].result(timeout=5)
                if event == "duel_blocked" and r.seats[NAMES[0]].error:
                    assert "Four attempts" in r.seats[NAMES[0]].error
                    break
                assert not any(s.error for s in r.seats.values()), r.status()
                if event == "tree_left" and len(calls) == 2:
                    # The extra roll has reached a genuine fork.
                    break
                if event in ("battle", "duel", "game_guy"):
                    if a.autoplay:
                        assert a.s.original is not None
                        break
                elif event == "lamp":
                    if r.animation == "Moving" and e.u8(p + 14) == 1:
                        assert e.u8(p + 24) == 255
                        break
                elif event in LANDINGS:
                    if a.s.owner() != 0:
                        break
                elif event == "empty":
                    if r.animation == "Moving":
                        seat = r.seats[NAMES[0]]
                        assert seat.turn_starts[0]["items"] == []
                        assert not seat.commentary and not seat.history
                        break
                elif len(calls) == len(expected):
                    assert e.u8(p + 26) == 255, "Item did not resolve"
                    break
            else:
                raise AssertionError((event, e.frame, r.animation, calls))
        assert len(calls) == len(expected) and r.seats[NAMES[0]].calls == len(calls)
        assert defended == (event == "boo")
        print(event, "passed", calls)
    finally:
        r.pool.shutdown()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        import subprocess

        for item in ("empty", *LANDINGS, "lamp", "boo", "warp"):
            subprocess.run([sys.executable, __file__, item], check=True)
    else:
        exercise(sys.argv[1])
