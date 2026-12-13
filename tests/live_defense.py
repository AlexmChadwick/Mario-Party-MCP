"""Exercise the actual Boo handlers without relying on a lucky opponent roll.

Run in an isolated core. Only the temporary starting positions and balances
are staged. The board runs its own movement, choices, theft and CPU defense.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from party.session import Session


def exercise(game):
    session = Session(game)
    session.start("quick", False)
    state = session.info()
    s, e = session.s, session.e
    victim = state["aiSlot"]
    assert state["index"] == 0 and victim == state["activeSlot"] and victim in (0, 1)
    opponent = victim + 1
    for slot in range(4):
        player = s.layout.players + s.layout.stride * slot
        coins = player + (8 if game == 2 else 10)
        e.put(coins, 0)
        e.put(coins + 1, 99 if slot == victim else 25 if slot == opponent else 0)
        if slot == opponent:
            if game == 2:
                # Western Land, one step short of Boo on space 180.
                for j, value in enumerate([22, 1, 22, 2]):
                    e.put(player + 16 + j * 2, 0)
                    e.put(player + 17 + j * 2, value)
            else:
                # Chilly Waters, one step short of Boo on space 146.
                for j, value in enumerate([14, 2, 14, 3]):
                    e.put(player + 15 + j, value)
    human = s.player()

    def identity():
        return [e.u8(human + i) for i in ([1, 2, 7] if game == 2 else [1, 4])]

    before = identity()
    for _ in range(140):
        session.play(["A"], 5, 15)
        if session.running():
            break
    z = session.info()
    assert z.get("activity") == "Boo coin defense", (
        z["phase"],
        z.get("activity"),
        z["events"],
    )
    assert z["activeSlot"] == opponent and z["players"][victim]["cpu"]
    assert z["players"][victim]["difficulty"] == s.layout.level
    assert z["events"][-1]["event"] == "master_cpu"
    first = z["frame"]
    while session.running() and e.frame - first < 450:
        session.background()
    assert session.stop == "timing_complete" and not session.running()
    assert identity() == before
    assert [x["event"] for x in s.history] == [
        "master_cpu",
        "ai_resumed",
        "board_returned",
    ]
    assert 150 <= e.frame - first <= 320
    print(
        "Passed",
        game,
        z["board"],
        "CPU defended slot",
        victim,
        "for",
        e.frame - first,
        "frames",
        flush=True,
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        exercise(int(sys.argv[1]))
    else:
        for g in (2, 3):
            subprocess.run([sys.executable, __file__, str(g)], check=True)
