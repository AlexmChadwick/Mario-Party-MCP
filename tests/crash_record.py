"""Terminate only this test's CPU match mid-recording. Resume in a clean process."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

root = Path(__file__).resolve().parents[1]


def launch(cfg):
    p = subprocess.Popen(
        [sys.executable, "-m", "party.studio"],
        cwd=root,
        env={**os.environ, "PARTY_WATCH_TEST": "1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    print(json.dumps(cfg), file=p.stdin, flush=True)
    return p


def next_state(p):
    packet = p.stdout.readline()
    assert packet, "Process ended unexpectedly"
    state = json.loads(packet)
    assert "failure" not in state, state
    return state


def test():
    with tempfile.TemporaryDirectory(dir=root / ".local") as folder:
        cfg = {
            "game": 1,
            "index": 0,
            "turns": 20,
            "mode": "details",
            "record": "clean",
            "folder": folder,
            "seats": [{"kind": "cpu"}] * 4,
            "limit": 5,
        }
        p = launch(cfg)
        deadline = monotonic() + 120
        try:
            while True:
                status = next_state(p)
                assert monotonic() < deadline
                if status["saved"] > 500:
                    break
        finally:
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)
        print("Interrupted", status["frame"], "saved", status["saved"], flush=True)
        dead_socket = root / ".local" / "rooms" / status["code"]
        if dead_socket.is_socket():
            dead_socket.unlink()
        p = launch(cfg | {"resume": status["code"]})
        try:
            recovered = next_state(p)
            assert recovered["paused"] and recovered["frame"] == status["saved"]
            assert recovered["recording"] != status["recording"]
            print('{"action":"resume"}', file=p.stdin, flush=True)
            while next_state(p)["frame"] < recovered["frame"] + 100:
                assert monotonic() < deadline
        finally:
            if p.poll() is None:
                print('{"action":"close"}', file=p.stdin, flush=True)
                assert p.wait(timeout=20) == 0
        for directory in (status["recording"], recovered["recording"]):
            clip = Path(directory) / "Clean.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-xerror", "-i", clip, "-f", "null", "-"],
                check=True,
            )
        print("Passed hard interruption, paused recovery and both MP4 decodes")


if __name__ == "__main__":
    test()
