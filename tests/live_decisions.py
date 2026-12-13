"""Exercise Chilly Waters and Western Land with the real core, four offline seats and no network."""

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from party.decisions import prompt
from party.players import NAMES, Action, Profile
from party.room import Room, Seat
from party.session import Session


def run(scenario):
    a = Session(2 if scenario == "boo" else 3)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    r = Room(a, "c" * 16, "offline", {}, 100)
    r.seats = {n: Seat("mcp") for n in NAMES}
    r.refresh()
    while not r.ready:
        r.tick()
    e = a.e
    # Seed only this disposable game. The last scripted input precedes
    # the animation being tested. All subsequent presses come from Room.
    for i in range({"boo": 523, "shop": 162, "roulette": 1468, "fork": 135}[scenario]):
        if scenario == "boo" and i == 135:
            player = a.s.player()
            for j, value in enumerate((22, 1, 22, 2)):
                e.put(player + 16 + j * 2, 0)
                e.put(player + 17 + j * 2, value)
            for p in a.s.players:
                e.put(p + 9, 25 if p == player else 40)
        if scenario == "shop" and i == 135:
            player = a.s.player()
            for j, value in enumerate((15, 3, 15, 4)):
                e.put(player + 15 + j, value)
            e.put(0xCD069, 2)
            e.put(0xD41C3, 6)
            e.put(player + 11, 32)
        tap = i > 6 and i % 20 < 5 if scenario == "roulette" else i > 23 and i % 72 < 5
        a.step((int(tap), 0, 0))
    assert not a.running()
    r.api = {n: Profile(key="offline", model="test") for n in NAMES}
    r.seats = {n: Seat("api") for n in NAMES}
    r.refresh()
    calls = []
    labels = set()

    def respond(profile, name, public, image, history):
        calls.append((e.frame, prompt(e), image.tobytes()))
        return Action(
            keys=["A"],
            hold=5,
            after=100,
            move=f"Choice {len(calls)}",
            reason="",
            delegate=0,
            prompt_port=-1,
        )

    try:
        with patch("party.room.decide", respond):
            for _ in range(1100):
                r.tick()
                labels.add(r.animation)
                if r.pending:
                    r.pending[2].result(10)
                assert not any(s.error for s in r.seats.values())
                if scenario in ("roulette", "boo") and a.autoplay:
                    break
                if (
                    scenario == "shop"
                    and "Shop animation" in labels
                    and r.animation == "Moving"
                ):
                    break
                if (
                    scenario == "fork"
                    and "Route animation" in labels
                    and r.animation in ("Moving", "Landing")
                ):
                    break
        print(
            scenario,
            labels,
            [(f, list(map(hex, sites))) for f, sites, _ in calls],
            flush=True,
        )
        if scenario == "roulette":
            assert "Minigame selection" in labels and a.autoplay and not calls
            assert a.s.original is not None and not r.pending
        elif scenario == "boo":
            assert "Boo warning" in labels and a.autoplay and not calls
            assert a.s.action == "Boo coin defense"
        elif scenario == "shop":
            assert "Shop animation" in labels and r.animation == "Moving"
            assert [sites for _, sites, _ in calls] == [{0x8005E31C}] * 2
            assert calls[0][2] != calls[1][2]
        else:
            assert "Bank animation" in labels and "Route animation" in labels
            assert [sites for _, sites, _ in calls] == [{0x800D72CC}]
        spoken = [m["move"] for seat in r.seats.values() for m in seat.commentary]
        assert spoken == [f"Choice {n + 1}" for n in range(len(calls))], spoken
        print("Passed", scenario, spoken, flush=True)
    finally:
        r.pool.shutdown()


if __name__ == "__main__":
    run(sys.argv[1])
