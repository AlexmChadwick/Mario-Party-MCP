"""Optional cold-start Duel regression. Requires the local USA Mario Party 3 cartridge."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from party.session import Session


def run():
    session = Session(3)
    session.start("duel", window=False)
    while session.running():
        session.background()
    start = session.info()
    assert start.get("duel") and start["phase"] == "board" and start["liveMap"], start
    assert len(start["players"]) == 2 and all("hearts" in p for p in start["players"])
    slot = start["aiSlot"]
    assert slot is not None and not start["players"][slot]["cpu"]
    brief, _ = session.request("brief", slot=slot)
    assert "partnerSalary" in brief["budget"]
    print("Duel opening", start["board"], brief["player"], brief["budget"], flush=True)
    # Only for the test. Cover a range of prompt and turn-order timings.
    for _ in range(1200):
        session.play(["A"], 5, 15)
        if session.autoplay:
            break
    assert session.autoplay, session.info()
    while session.running():
        session.background()
    end = session.info()
    assert end["phase"] == "board" and end.get("duel") and end["liveMap"], end
    assert end["controller"] == "ai" and not end["players"][slot]["cpu"]
    assert end["players"][slot]["difficulty"] == start["players"][slot]["difficulty"]
    print("Passed", end["board"], end["events"], flush=True)


if __name__ == "__main__":
    run()
