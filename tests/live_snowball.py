"""Run Chilly Waters Action Time on the real board using a staged Happening landing."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from party.session import Session
from party.timing import SNOWBALL


def exercise():
    a = Session(3)
    a.start("quick", False)
    e, s = a.e, a.s
    pl = s.player()
    assert a.info()["aiSlot"] == 0
    before = e.u8(pl + 1), e.u8(pl + 4)
    # Start next to the snowman's row and stage a roll of one. Once the
    # player reaches space 24, all event state and controls belong to the game.
    for j, v in enumerate((10, 2, 10, 3)):
        e.put(pl + 15 + j, v)
    e.put(0xCD069, 23)
    staged = False
    for frame in range(1000):
        if not staged and 0 < e.u32(0xD41C0) < 12:
            e.put(0xD41C3, 1)
            staged = True
        if e.u8(pl + 16) == 2 and frame < 140:
            e.put(pl + 17, 10)
            e.put(pl + 18, 3)
        a.step((int(frame < 8 or frame % 24 < 5), 0, 0))
        if a.running():
            break
    assert staged and s.action == SNOWBALL and a.running()
    assert e.u8(pl + 1) == 3 and e.u8(pl + 4) & 1
    seen = set()
    for _ in range(650):
        seen.add(e.u32(0x11FAF8))
        if not a.running():
            break
        a.background()
    assert e.u32(0x11FAF8) == 4, seen
    # Confirm the accepted jump survives resolution with the CPU released.
    for _ in range(110):
        a.step()
        seen.add(e.u32(0x11FAF8))
    assert 2 in seen and 4 in seen and 3 not in seen, seen
    assert (e.u8(pl + 1), e.u8(pl + 4)) == before
    assert a.stop == "timing_complete"
    print("Passed Chilly Waters jump", seen, s.history, flush=True)


if __name__ == "__main__":
    exercise()
