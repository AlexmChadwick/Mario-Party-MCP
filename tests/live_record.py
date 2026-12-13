"""Real encoder, real core, no network. A short run uses a smaller duration estimate."""

import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from party.players import Action, Profile
from party.recording import GIB
from party.recovery import Protection
from party.room import NAMES, Room, Seat
from party.session import Session


def probe(path):
    result = subprocess.check_output(
        ["ffprobe", "-loglevel", "error", "-show_streams", "-of", "json", path]
    )
    video, audio = json.loads(result)["streams"]
    assert video["width"] == (1280 if path.stem == "Commentary" else 960)
    assert video["height"] == 720 and audio["channels"] == 2
    assert abs(float(video["duration"]) - float(audio["duration"])) < 0.06
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"], check=True
    )
    return float(video["duration"])


def test(full):
    a = Session(3)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    a.display.embedded = True
    kinds = ["cpu"] * 4

    def new_room():
        r = Room(a, secrets.token_hex(8), "host", {}, 50)
        for i, name in enumerate(NAMES):
            a.s.set_cpu(i)
            r.seats[name] = Seat("cpu")
        r.refresh()
        return r

    with (
        tempfile.TemporaryDirectory(dir=root / ".local") as base,
        patch("party.recovery.SAVES", Path(base) / "saves"),
        patch("party.recovery.needed", return_value=GIB + 200_000_000),
    ):
        r = new_room()
        cfg = {"game": 3, "index": 0, "turns": 20, "record": "both", "folder": base}
        guard = Protection(r, cfg, kinds)
        encoder = guard.encoder
        r.seats["Sol"].publication = {"move": "Roll", "reason": "Save for a Star."}
        guard.plan()
        seen = False
        while a.e.frame < (20000 if full else 330):
            r.tick()
            assert not guard.problem
            if a.e.frame % 30 == 0:
                assert guard.check()
            if a.e.frame % 1000 == 0:
                print(a.e.frame, flush=True)
            if a.autoplay:
                seen = True
            if seen and r.ready and a.info().get("turn") == 2:
                break
        if full:
            assert seen and a.info()["turn"] == 2
        guard.save()
        before = (a.e.frame, a.e.image().tobytes(), a.info()["turn"])
        guard.stop_encoder()
        durations = [probe(path) for path in encoder.files]
        assert (
            len(set(durations)) == 1 and abs(durations[0] - encoder.frames / 30) < 0.04
        )
        print("Passed dual MP4 decode", durations, flush=True)
        a.step()
        restored = new_room()
        guard = Protection(
            restored, cfg | {"resume": r.code, "record": "commentary"}, kinds
        )
        assert restored.paused
        assert before == (a.e.frame, a.e.image().tobytes(), a.info()["turn"])
        assert restored.seats["Sol"].publication["move"] == "Roll"
        guard.resume()
        guard.encoder.p.kill()
        guard.encoder.p.wait()
        assert not guard.check() and restored.paused
        frame = a.e.frame
        for _ in range(5):
            restored.tick()
        assert a.e.frame == frame
        guard.resume()
        assert not restored.paused
        for _ in range(60):
            restored.tick()
        assert a.e.frame > frame
        guard.stop_encoder()
        print("Passed restore, encoder death, pause and restart", flush=True)
        answer = Action(
            move="Roll",
            reason="Win",
            keys=["A"],
            hold=3,
            after=20,
            delegate=0,
            prompt_port=-1,
        )
        restored.seats["Sol"].calls = 8
        restored.api = {"Sol": Profile(model="dummy", key="test")}
        restored.seats["Sol"].kind = "api"
        guard.received("Sol", answer)
        third = new_room()
        third.api = {"Sol": Profile(model="dummy", key="test")}
        third.seats["Sol"] = Seat("api")
        saved = Protection(
            third, cfg | {"resume": restored.code, "record": "off"}, kinds
        )
        assert third.seats["Sol"].calls == 8 and saved.answer["name"] == "Sol"
        print("Passed persisted call count and decision")


if __name__ == "__main__":
    test("--full" in sys.argv)
