"""Compare actual movement with forecasts. Run live_boards.py first for the openings."""

import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from party.control import Switch
from party.engine import Engine
from party.rom import NAMES, board
from party.selection import board_cache
from party.state import WALK_COUNT, live_codes, summary, transfer_pattern
from party.tactics import live_forecast


def check(e, i):
    g = e.game
    b = board(g, i)
    e.load(zlib.decompress(board_cache(g, i).read_bytes()))
    s = Switch(e)
    slot = None
    paths = []
    walk = []
    previous = None
    last = None
    for frame in range(3200):
        if s.scene() == s.layout.boards[i]:
            remaining = e.u32(WALK_COUNT[g])
            # The current chain and offset change together. Only extract full
            # state when the token or the remaining move changes.
            addr = s.layout.players + {1: 14, 2: 16, 3: 15}[g]
            position = e.u16(addr) if g == 3 else e.u32(addr)
            marker = position, remaining
            if marker != last and (paths or 1 <= remaining <= 30):
                last = marker
                state = summary(s)
                if slot is None:
                    slot = state["activeSlot"]
                    assert slot == 0, state
                    projected = live_forecast(
                        state, slot, None, live_codes(s, b), transfer_pattern(s, b)
                    )
                    assert projected["roll"] == remaining
                    paths = [p["path"] for p in projected["outcomes"]]
                    previous = remaining
                assert state["activeSlot"] == slot
                assert state[
                    "movementCounter"
                ] == remaining and previous - remaining in (0, 1)
                previous = remaining
                space = state["players"][slot]["space"]
                if not walk or walk[-1] != space:
                    walk.append(space)
                assert any(p[: len(walk)] == walk for p in paths), (g, i, walk, paths)
                if remaining == 0:
                    assert walk in paths, (g, i, walk, paths)
                    print("PASS", g, i, b["name"], walk, flush=True)
                    return
        elif paths and s.scene() not in {1: {0x35}, 2: {0x3D}, 3: {0x47, 0x5A}}[g]:
            assert len(walk) > 1 and s.scene() in {0x50, 0x5A, 0x5E}, (
                g,
                i,
                walk,
                s.scene(),
            )
            assert s.original is not None
            print("PASS to handoff", g, i, b["name"], walk, hex(s.scene()), flush=True)
            return
        s.tick((int(frame > 6 and frame % 20 < 5), 0, 0))
    raise AssertionError((g, i, walk, summary(s)))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for game in (1, 2, 3):
            subprocess.run([sys.executable, __file__, str(game)], check=True)
    else:
        engine = Engine(int(sys.argv[1]))
        for _ in range(29):
            engine.advance()
        for index in (
            range(len(NAMES[engine.game]))
            if len(sys.argv) == 2
            else map(int, sys.argv[2:])
        ):
            check(engine, index)
