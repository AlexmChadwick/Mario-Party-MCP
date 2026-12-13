"""Drive Wario's first cannon without any pad input during the landing selector."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from party.session import Session
from party.state import WALK_COUNT
from party.timing import CANNON


def exercise():
    a = Session(1)
    a.start("quick", False, 3)
    e, s = a.e, a.s
    for frame in range(1200):
        a.step((int((frame + 6) % 20 < 5), 0, 0))
        if s.scene() == 0x39 and 0 < e.u32(WALK_COUNT[1]) <= 10:
            break
    assert s.scene() == 0x39 and 0 < e.u32(WALK_COUNT[1]) <= 10
    # Place port 1 on the first moving player and arrange one remaining step
    # after the cannon. No further changes to player records or game state.
    first = s.layout.players
    other = s.player()
    for field in (3, 7):
        value = e.u8(first + field)
        e.put(first + field, e.u8(other + field))
        e.put(other + field, value)
    e.put(WALK_COUNT[1] + 3, 5)
    assert s.player() == first
    before = [e.u8(first + k) for k in (1, 2, 7)]
    for _ in range(2000):
        if s.action == CANNON:
            break
        if a.running():
            a.background()
        else:
            a.step()
    assert s.action == CANNON and a.running()
    assert e.u8(first + 7) & 1 and e.u8(first + 1) == s.layout.level
    for _ in range(500):
        if not a.running():
            break
        a.background()
    assert a.stop == "timing_complete" and not a.running()
    assert [e.u8(first + k) for k in (1, 2, 7)] == before
    assert e.u32(WALK_COUNT[1]) == 1
    for _ in range(300):
        if not e.u32(WALK_COUNT[1]):
            break
        a.step()
    assert e.u32(WALK_COUNT[1]) == 0 and e.u16(first + 14) == 3
    print("Passed Wario cannon", s.history, flush=True)


if __name__ == "__main__":
    exercise()
