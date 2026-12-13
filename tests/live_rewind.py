"""Rewind the real emulator after two rounds, compare the entire next API input offline."""

import hashlib
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from party.players import NAMES, Action, Profile, observations
from party.recovery import Protection
from party.room import Room
from party.session import Session


def run(game):
    a = Session(game)
    board = 3 if game == 3 and "--woods" in sys.argv else 0
    a.start("quick", False, board)
    a.request("seats", names=NAMES, picture=False)
    # Keep a real use-or-roll decision for the API transport, memory and
    # narration tests. Empty bags are covered separately by live_woods_calls.
    seeded = game in (2, 3) and "--empty" not in sys.argv
    if seeded:
        for player in a.s.players:
            a.e.put(player + (24 if game == 3 else 25), 0)
    profiles = {
        name: Profile(key="offline-test", model=f"mock-{i}")
        for i, name in enumerate(NAMES)
    }
    cfg = {"game": game, "index": board, "turns": 2, "limit": 2000}
    packets = []

    def respond(profile, name, public, image, history):
        state = public["state"]
        turn = state["turn"]
        packets.append(
            (
                name,
                observations(public),
                hashlib.sha256(image.tobytes()).digest(),
                history,
            )
        )
        caption = state.get("dicePrompt")
        return Action(
            keys=["A"],
            hold=5,
            after=15,
            delegate=0,
            prompt_port=-1,
            objective=f"{name} goal {turn}",
            move=f"{name} turn {turn}" if caption else "",
            reason="Roll" if caption else "",
        )

    with (
        tempfile.TemporaryDirectory() as temp,
        patch("party.recovery.SAVES", Path(temp)),
        patch("party.room.decide", respond),
    ):
        r = Room(a, "e" * 16, "local", profiles, 2000, preview_turns=2)
        guard = Protection(r, cfg, ["api"] * 4)
        last = None
        while not r.test_complete and a.e.frame < 64000:
            r.tick()
            trace = (a.s.scene(), guard.last_round, r.ready, a.stop)
            if trace != last:
                print(a.e.frame, trace, [a.s.pad(i) for i in range(4)], flush=True)
                last = trace
            if any(s.error for s in r.seats.values()):
                state = a.info()
                print(
                    {
                        k: state.get(k)
                        for k in [
                            "turn",
                            "activeSlot",
                            "aiSlot",
                            "turnPort",
                            "stop",
                            "phase",
                            "dicePrompt",
                            "players",
                        ]
                    },
                    flush=True,
                )
            if r.pending:
                r.pending[2].result(timeout=10)
            assert not guard.problem and not any(s.error for s in r.seats.values()), (
                r.status()
            )
        assert r.test_complete and guard.last_round == 2, (guard.last_round, a.stop)
        r.pool.shutdown()
        print("Completed both rounds", game, a.e.frame, guard.attempts, flush=True)
        first = next(i for i, p in enumerate(packets) if p[1]["state"]["turn"] == 2)
        future = list(packets[first:])
        packets_before_rewind = packets[:first]
        original = guard.path / "turns/01/match.state"
        digest = hashlib.sha256(original.read_bytes()).digest()
        assert (guard.path / "turns/02/match.state").is_file()
        packets.clear()
        new = Room(a, "f" * 16, "other", profiles, 2000, preview_turns=2)
        rewind = Protection(new, cfg | {"resume": r.code + "/turns/01"}, ["api"] * 4)
        assert new.paused and not new.test_complete and not new.pending
        assert rewind.attempts == guard.attempts
        for n in NAMES:
            prior = [p for p in packets_before_rewind if p[0] == n]
            assert new.seats[n].objective == (f"{n} goal 1" if prior else "")
            assert new.seats[n].calls == len(prior)
            assert new.seats[n].calls <= guard.attempts[n]
            assert all(h["turn"] == 1 for h in new.seats[n].turn_starts)
            if seeded:
                assert new.seats[n].publication["turn"] == 1
            elif not prior:
                assert not new.seats[n].history and not new.seats[n].publication
        rewind.resume()
        for _ in range(6000):
            new.tick()
            if new.pending:
                new.pending[2].result(timeout=10)
            if len(packets) >= 3:
                break
        new.pool.shutdown()
        assert packets and packets[0] == future[0], [
            (x[0], x[2].hex()[:8], x[1]["state"]["turn"])
            for x in (packets[0], future[0])
        ]
        assert (
            original.exists()
            and hashlib.sha256(original.read_bytes()).digest() == digest
        )
        print(
            "Passed exact next player, visible state, plan, history and frame",
            game,
            flush=True,
        )


if __name__ == "__main__":
    run(int(sys.argv[1]))
