"""Exercise every output selection with the local core and real MP4 encoders."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from live_record import probe

from party.players import NAMES
from party.recording import MODES, Encoder
from party.room import Room
from party.session import Session
from party.voiceover import BLOCK, render


def test():
    a = Session(3)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    r = Room(a, "0" * 16, "test", {}, 10)
    for name in NAMES:
        r.join(name)
    while not r.ready and a.e.frame < 2500:
        r.tick()
    assert r.ready
    r.advance("plan", {"move": "Roll", "reason": "Buy a Star.", "picture": False})
    for bits, mode in enumerate(
        (
            "off",
            "clean",
            "commentary",
            "both",
            "share",
            "cleanShare",
            "commentaryShare",
            "all",
        )
    ):
        assert mode in MODES
        if not bits:
            continue
        with tempfile.TemporaryDirectory(dir=root / ".local") as base:
            folder = Path(base)
            encoder = Encoder(folder, mode)
            try:
                encoder.start(r)
                encoder.publish(r)
                for _ in range(20):
                    a.step()
                    encoder.capture(r)
            finally:
                encoder.finish()
            assert (folder / "Clean.mp4").exists() == bool(bits & 1)
            assert (folder / "Commentary.mp4").exists() == bool(bits & 2)
            assert (folder / "Source.mp4").exists() == (bits == 4)
            assert (folder / "Moves.jsonl").exists() == (bits != 1)
            if bits & 4:
                # Native UI test separately verifies actual synthesis and voice choice.
                with patch("party.voiceover.speech", return_value=bytes(30 * BLOCK)):
                    render(folder)
            files = list(folder.glob("*.mp4"))
            assert len(files) == bits.bit_count() + int(bits == 4)
            for p in files:
                assert probe(p) > 0
            print("Passed", mode, flush=True)
    r.pool.shutdown()


if __name__ == "__main__":
    test()
