"""Stage turn 50 with four offline API seats, then verify the recorded finish."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from party.players import NAMES, Action, Profile
from party.recovery import Protection
from party.room import Room
from party.session import Session
from party.voiceover import cues


def test(game):
    a = Session(game)
    board = 3 if game == 3 and "--woods" in sys.argv else 0
    a.start("quick", False, board)
    a.request("seats", names=NAMES, picture=False)
    # Keep a real use-or-roll decision for the API transport, memory and
    # narration tests. Empty bags are covered separately by live_woods_calls.
    if game in (2, 3):
        for player in a.s.players:
            a.e.put(player + (24 if game == 3 else 25), 0)
    counter = a.s.layout.system + (3 if game == 3 else 9)
    a.e.put(a.s.layout.system + (2 if game == 3 else 7), 50)
    profiles = {n: Profile(key="dummy", model="offline") for n in NAMES}
    r = Room(a, "e" * 16, "test", profiles, 2000)
    calls = []

    def respond(profile, name, public, image, history):
        state = public["state"]
        assert state["turn"] == 50 and not r.finale and not a.autoplay
        calls.append(name)
        roll = state.get("dicePrompt")
        return Action(
            keys=["A"],
            hold=5,
            after=15,
            delegate=0,
            prompt_port=-1,
            move="I’ll roll and try to collect a few more coins." if roll else "",
            reason="This is the last turn." if roll else "",
        )

    with (
        tempfile.TemporaryDirectory(dir=root / ".local") as tmp,
        patch("party.recovery.SAVES", Path(tmp) / "saves"),
        patch("party.room.decide", respond),
    ):
        cfg = {
            "game": game,
            "index": board,
            "turns": 50,
            "record": "all",
            "folder": tmp,
        }
        guard = Protection(r, cfg, ["api"] * 4)
        last = None
        boundary = None
        minigame = False
        try:
            for _ in range(32000):
                if a.e.frame == 120:
                    a.e.put(counter, 50)
                r.tick()
                if r.pending:
                    r.pending[2].result(10)
                assert not guard.problem and not any(
                    s.error for s in r.seats.values()
                ), (guard.problem, r.status())
                if last != a.s.scene():
                    last = a.s.scene()
                    print(
                        game,
                        a.e.frame,
                        last,
                        a.e.u8(counter),
                        r.finale,
                        len(calls),
                        flush=True,
                    )
                if a.autoplay and last in a.s.layout.minigames:
                    assert not r.pending and not r.ready
                    # A duel or an item game can still return to the board.
                    # The final round counter advances before the group game.
                    if a.e.u8(counter) > 50:
                        minigame = True
                if minigame or r.finale:
                    if boundary is None:
                        boundary = len(calls)
                    assert (
                        len(calls) == boundary
                        and not r.pending
                        and not r.ready
                        and not r.caption
                    ), (last, a.e.frame, a.e.u8(counter), a.stop, r.ready, len(calls))
                if r.paused:
                    break
            assert set(calls) == set(NAMES) and minigame and r.paused and r.finale
            assert last == {1: 0x40, 2: 0x51, 3: 0x55}[game]
            assert (
                guard.last_round == 50
                and (guard.path / "turns/50/match.state").is_file()
            )
            end = a.e.frame
            recorded = guard.encoder.frames
            for _ in range(90):
                r.tick()
            assert (
                a.e.frame == end
                and len(calls) == boundary
                and guard.encoder.frames == recorded
            )
        finally:
            guard.stop_encoder()
            r.pool.shutdown()
        assert {row["player"] for row in cues(guard.folder)} == set(NAMES)
        for label in ("Clean", "Commentary"):
            path = guard.folder / (label + ".mp4")
            meta = json.loads(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_streams",
                        "-of",
                        "json",
                        str(path),
                    ]
                )
            )
            v, s = meta["streams"]
            assert abs(float(v["duration"]) - float(s["duration"])) < 0.06
            assert abs(round(float(v["duration"]) * 30) - recorded) <= 1
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-sseof",
                    "-1",
                    "-i",
                    str(path),
                    "-frames:v",
                    "1",
                    str(root / f".local/studio/finish{game}-{label}.png"),
                ],
                check=True,
            )
        print(
            "Passed turn 50, final minigame, awards, checkpoint and recorded results",
            game,
            recorded,
            flush=True,
        )


if __name__ == "__main__":
    test(int(sys.argv[1]))
