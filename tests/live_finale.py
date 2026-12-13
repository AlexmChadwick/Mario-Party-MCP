"""Stage the last round on the local board and verify the awards run without paid seats."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from party.recovery import Protection
from party.room import NAMES, Room, Seat
from party.session import Session


def test(game):
    a = Session(game)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    r = Room(a, "e" * 16, "", {}, 1)
    for i, n in enumerate(NAMES):
        a.s.set_cpu(i)
        r.seats[n] = Seat("cpu")
    r.refresh()
    with tempfile.TemporaryDirectory() as tmp, patch("party.recovery.SAVES", Path(tmp)):
        guard = Protection(r, {"turns": 20, "index": 0, "game": game}, ["cpu"] * 4)
        last = None
        for _ in range(32000):
            if a.e.frame == 120:
                a.e.put(a.s.layout.system + (3 if game == 3 else 9), 20)
            r.tick()
            if last != a.s.scene():
                last = a.s.scene()
                print(game, a.e.frame, last, r.finale, flush=True)
            if r.finale:
                assert r.ready is None and a.s.presentation
                if r.finale % 900 == 0 or r.finale == 160:
                    a.e.image().save(
                        root / f".local/studio/awards{game}-{r.finale}.jpg"
                    )
                if r.finale == 500:
                    guard.save()
                    assert guard.saved == a.e.frame
                if r.paused:
                    assert a.s.scene() == {1: 0x40, 2: 0x51, 3: 0x55}[game], a.s.scene()
                    a.e.image().save(root / f".local/studio/result{game}.jpg")
                    print("Passed", game, r.finale, flush=True)
                    return
        raise AssertionError("Results not reached")


if __name__ == "__main__":
    test(int(sys.argv[1]))
