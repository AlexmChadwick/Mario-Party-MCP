"""Stage a two-space roll on Backtrack and check both players after the reversal."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from party.session import Session
from party.state import WALK_COUNT


def exercise():
    a = Session(3)
    a.start("quick", False, 11)
    e = a.e
    for n in range(250):
        if 0 < e.u32(WALK_COUNT[3]) <= 10:
            break
        a.step((int((n + 6) % 20 < 5), 0, 0))
    assert 0 < e.u32(WALK_COUNT[3]) <= 10
    before = a.info()
    assert before["activeSlot"] == 0
    e.put(WALK_COUNT[3] + 3, 2)
    path = a.request("forecast", slot=0, roll=None)[0]["outcomes"][0]
    assert (
        path["path"] == [21, 15, 16]
        and path["encounters"][-1]["event"] == "Backtrack reversal"
    )
    for n in range(500):
        a.step((int(n % 20 < 5), 0, 0))
        if e.u8(a.s.layout.players + 23) & 1:
            break
    after = a.info()
    for i, player in enumerate(after["players"]):
        assert not before["players"][i]["reverse"] and player["reverse"]
        assert before["players"][i]["front"] == player["back"]
        target = a.request("forecast", slot=i, roll=1)[0]["outcomes"][0]["space"]
        assert "queuedSpace" not in player and target == [15, 5][i]
    print("Passed Backtrack reversal and both partner swaps", flush=True)


if __name__ == "__main__":
    exercise()
