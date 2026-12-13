"""Watch a real all-CPU match via the app's control pipe. No model calls."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def exercise(game, preview=False):
    p = subprocess.Popen(
        [sys.executable, "-m", "party.studio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        cwd=root,
        env={**os.environ, "PARTY_WATCH_TEST": "1"},
    )

    def send(**fields):
        print(json.dumps(fields), file=p.stdin, flush=True)

    try:
        turns = 2 if preview else {1: 35, 2: 50, 3: 35}[game]
        send(
            game=game,
            index=0,
            turns=turns,
            mode="details",
            seats=[{"kind": "cpu"}] * 4,
            limit=10,
        )
        last = None
        frames = []
        deadline = time.time() + (900 if preview else 400)
        minigames = set()
        stopped_at = None
        for line in p.stdout:
            z = json.loads(line)
            assert "failure" not in z, z
            assert not any(s["error"] for s in z["players"].values()), z
            assert Path(z["path"]).is_file()
            assert z["total"] == turns and z["thoughts"] == {}
            key = (z["turn"], z["phase"], z["active"], z["activity"], z["paused"])
            if key != last:
                print(game, z["frame"], key, flush=True)
                last = key
            if not frames:
                send(action="pause")
            if len(frames) == 2:
                assert z["paused"] and z["frame"] == frames[-1]
                send(action="mode", value="move")
                send(action="resume")
            frames.append(z["frame"])
            if z["phase"] == "minigame":
                minigames.add(z["turn"])
            if preview and z["testComplete"]:
                assert minigames == {1, 2} and z["turn"] == 2
                assert z["paused"] and not z["active"] and not z["automatic"]
                if stopped_at is None:
                    stopped_at = z["frame"]
                    send(action="resume")
                else:
                    assert stopped_at == z["frame"]
                    print("Two-round test passed", game, flush=True)
                    return
            if (
                not preview
                and minigames
                and z["turn"] == 2
                and z["phase"] == "board"
                and z["active"]
            ):
                print("Passed", game, flush=True)
                return
            if len(frames) % 30 == 0:
                print("progress", z["frame"], flush=True)
            assert time.time() < deadline and z["frame"] < 64000, z
        raise AssertionError("Early exit")
    finally:
        if p.poll() is None:
            send(action="close")
            p.wait(timeout=10)


if __name__ == "__main__":
    exercise(int(sys.argv[1]), "--preview" in sys.argv)
