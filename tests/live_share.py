"""Real 4:3 capture and two offline voiceovers. No models, keys or network."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from party.recovery import Protection
from party.room import NAMES, Room
from party.session import Session
from party.voiceover import VOICES, cues


def test():
    game = Session(3)
    game.start("quick", False, 0)
    game.request("seats", names=NAMES, picture=False)
    r = Room(game, secrets.token_hex(8), "test-host", {}, 10)
    for name in NAMES:
        r.join(name)
    while not r.ready and game.e.frame < 3000:
        r.tick()
    assert r.ready and game.info().get("dicePrompt")
    name = r.ready
    r.seats[name].model = "example-model"
    with (
        tempfile.TemporaryDirectory(dir=root / ".local") as d,
        patch("party.recovery.SAVES", Path(d) / "saves"),
    ):
        cfg = {"game": 3, "index": 0, "turns": 20, "record": "share", "folder": d}
        guard = Protection(r, cfg, ["open"] * 4)
        folder = guard.folder
        encoder = guard.encoder
        move = "I’ll skip the shop and save for the next Star."
        reason = (
            "I have 18 coins, and I’ll need at least two more to buy the next Star."
        )
        try:
            before = game.e.frame
            with patch("party.voiceover.speech") as voice:
                r.advance(
                    "plan",
                    {
                        "move": move,
                        "reason": reason,
                        "picture": False,
                    },
                )
                voice.assert_not_called()
            assert game.e.frame == before and encoder.frames == 49
            for _ in range(6):
                r.advance(
                    "press", {"keys": ["A"], "hold": 5, "after": 15, "picture": False}
                )
        finally:
            guard.stop_encoder()
            r.pool.shutdown()
        rows = cues(folder)
        assert (
            len(rows) == 1
            and rows[0]["model"] == "example-model"
            and rows[0]["player"] == name
        )
        assert rows[0]["frame"] == 48 and rows[0]["hold"] == 1
        assert (rows[0]["move"], rows[0]["reason"]) == (move, reason)
        source = (folder / "Source.mp4").read_bytes()
        assert b"test-host" not in (folder / "Moves.jsonl").read_bytes()
        outputs = []
        env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
        env["LANG"] = "en_US.UTF-8"
        for opts in [[], ["--models", "--voices", *reversed(VOICES)]]:
            lines = subprocess.check_output(
                [sys.executable, "-m", "party.voiceover", str(folder), *opts],
                cwd=root,
                env=env,
                text=True,
            )
            output = Path(lines.splitlines()[-1])
            assert output.is_file() and output not in outputs
            outputs.append(output)
            video, audio = json.loads(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-show_streams",
                        "-of",
                        "json",
                        str(output),
                    ]
                )
            )["streams"]
            assert (
                video["width"] == 960
                and video["height"] == 720
                and audio["channels"] == 2
            )
            assert abs(float(video["duration"]) - float(audio["duration"])) < 0.05
            samples = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-xerror",
                    "-i",
                    str(output),
                    "-t",
                    "1.5",
                    "-f",
                    "s16le",
                    "-",
                ]
            )
            assert any(samples)
            print("Passed post-only export", name, opts, video["duration"], flush=True)
        assert (folder / "Source.mp4").read_bytes() == source
        assert outputs[0].read_bytes() != outputs[1].read_bytes()


if __name__ == "__main__":
    test()
