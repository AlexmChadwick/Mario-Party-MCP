"""Capture a local four-seat opening round with scripted public captions, offline."""

import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from party.recovery import Protection
from party.room import NAMES, Room
from party.session import Session

plans = {
    "Sol": (
        "I want that first Star.",
        "I need 10 more coins. A blue space gets me three.",
    ),
    "Astra": (
        "Come on, lucky seven!",
        "If I land on the bank, I get the whole pot.",
    ),
    "Terra": ("Give me blue!", "I'd rather have three coins than a trip to the bank."),
    "Luna": (
        "Time to catch up!",
        "I'm going straight for the ice. Let's see who follows.",
    ),
}


def main():
    a = Session(3)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    a.display.mode = "off"
    r = Room(a, secrets.token_hex(8), "example", {}, 10)
    for name in NAMES:
        r.join(name)
    while not r.ready and a.e.frame < 3000:
        r.tick()
    assert r.ready and a.info().get("dicePrompt")
    base = root / ".local" / "example"
    base.mkdir(parents=True, exist_ok=True)
    cfg = {"game": 3, "index": 0, "turns": 20, "folder": str(base), "record": "both"}
    with (
        tempfile.TemporaryDirectory(dir=base) as saves,
        patch("party.recovery.SAVES", Path(saves)),
    ):
        guard = Protection(r, cfg, ["open"] * 4)
        print(guard.folder, flush=True)
        played = set()
        try:
            for _ in range(2400):
                assert not guard.problem, guard.problem
                if a.autoplay:
                    break
                if not r.ready:
                    r.tick()
                    continue
                if r.ready not in played and a.info().get("dicePrompt"):
                    name = r.ready
                    move, reason = plans[name]
                    print(name, guard.encoder.frames / 30, flush=True)
                    r.advance(
                        "plan", {"move": move, "reason": reason, "picture": False}
                    )
                    played.add(name)
                r.advance(
                    "press", {"keys": ["A"], "hold": 5, "after": 15, "picture": False}
                )
            assert len(played) == 4 and a.autoplay and not r.ready
            assert any(e.get("ports") == [1, 2, 3, 4] for e in a.info()["events"])
            print("All four CPUs active", guard.encoder.frames / 30, flush=True)
            for _ in range(200):
                r.tick()
                assert not r.ready and not guard.problem
        finally:
            guard.stop_encoder()
            r.pool.shutdown()


if __name__ == "__main__":
    main()
