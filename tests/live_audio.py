"""Compare both MP4 audio streams byte for byte to an emulator-only AAC encode.

An unrelated tone runs concurrently in a separate process. It never plays
through the speakers. No Mac audio capture or input permissions are needed.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from party.players import NAMES
from party.recording import Encoder
from party.room import Room
from party.session import Session

FF = ["ffmpeg", "-v", "error", "-nostdin"]


def test():
    game = Session(3)
    game.start("quick", False, 0)
    game.request("seats", names=NAMES, picture=False)
    room = Room(game, "0" * 16, "test-host", {}, 10)
    for name in NAMES:
        room.join(name)
    with tempfile.TemporaryDirectory(dir=root / ".local") as d:
        folder = Path(d)
        other = folder / "other.pcm"
        noise = subprocess.Popen(
            [
                *FF,
                "-re",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=1337:sample_rate=44100",
                "-ac",
                "2",
                "-f",
                "s16le",
                str(other),
            ]
        )
        enc = Encoder(folder, "both")
        pcm = bytearray()
        try:
            # Read directly from the libretro callback independently of the
            # encoder's audio path. Each video frame carries 1,470 stereo samples.
            for i in range(180):
                game.step()
                pcm.extend(game.e.sound())
                # The core delivers variable-sized batches. Silence belongs
                # at the deadline where a batch came up short, not at EOF.
                if i % 2:
                    due = ((i + 1) // 2) * 1470 * 4
                    if len(pcm) < due:
                        pcm.extend(bytes(due - len(pcm)))
                enc.capture(room)
            assert noise.poll() is None
        finally:
            noise.terminate()
            noise.wait(timeout=5)
            enc.finish()
            room.pool.shutdown()
        assert any(other.read_bytes()) and any(pcm)
        length = enc.frames * 1470 * 4
        assert abs(len(pcm) - length) < 1470 * 4
        reference = subprocess.check_output(
            [
                *FF,
                "-f",
                "s16le",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-i",
                "pipe:0",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-f",
                "adts",
                "-",
            ],
            input=pcm[:length].ljust(length, b"\0"),
        )
        for path in enc.files:
            audio = subprocess.check_output(
                [
                    *FF,
                    "-i",
                    str(path),
                    "-map",
                    "0:a:0",
                    "-c:a",
                    "copy",
                    "-f",
                    "adts",
                    "-",
                ]
            )
            assert audio == reference, (path.name, len(audio), len(reference))
            print(path.name, "matches emulator-only AAC", len(audio), "bytes")


if __name__ == "__main__":
    test()
