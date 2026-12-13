"""Real Mario Party 3, two API seats, one Codex seat and an ordinary MCP seat.

Only external providers and the Codex executable are stubbed. This test
sends no prompts or screenshots to a network and uses no player credentials.
"""

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from party.players import NAMES, Profile, decide
from party.recovery import Protection
from party.room import Room
from party.session import Session


def exercise():
    a = Session(3)
    a.start("quick", False, 0)
    a.request("seats", names=NAMES, picture=False)
    # Both API seats need a real item decision to exercise their transports.
    for slot, player in enumerate(a.s.players):
        if a.s.pad(slot) in (0, 2):
            a.e.put(player + 24, 0)
    api = {
        name: Profile(key="test-" + name, model="mock", style="style-" + name)
        for name in ("Astra", "Terra")
    }
    room = Room(a, "0" * 16, "test-host", api, 100)
    thread_id = str(uuid4())
    room.join("Sol", thread_id=thread_id)
    tickets = {"Luna": room.join("Luna")["ticket"]}
    seen = set()
    wakes = []

    def wake(thread, code, name, ticket, model):
        assert thread == thread_id and name == "Sol"
        wakes.append(ticket)
        return SimpleNamespace(poll=lambda: None)

    def fake_api(profile, name, public, frame, history):
        def send(key, payload):
            assert key == "test-" + name
            assert all(h["move"] == name + " rolls" for h in history)
            assert public["state"]["turnPlayer"] == name
            assert public["brief"]["slot"] == public["state"]["aiSlot"]
            assert not payload["store"]
            assert not any(
                "style-" + other in payload["instructions"]
                for other in NAMES
                if other != name
            )
            assert payload["input"][0]["content"][1]["image_url"].startswith(
                "data:image/png;base64,"
            )
            move = {
                "move": name + " rolls",
                "reason": "Try to reach a Star.",
                "keys": ["A"],
                "hold": 5,
                "after": 15,
                "delegate": 0,
                "prompt_port": -1,
            }
            return {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": json.dumps(move)}],
                    }
                ],
            }

        return decide(profile, name, public, frame, history, send)

    with (
        tempfile.TemporaryDirectory() as folder,
        patch("party.recovery.SAVES", Path(folder)),
        patch("party.room.wake_codex", wake),
        patch("party.room.decide", fake_api),
    ):
        guard = Protection(
            room, {"game": 3, "index": 0, "turns": 20}, ["api", "codex", "api", "open"]
        )
        while a.e.frame < 12000:
            room.wake_at = 0
            room.tick()
            assert not guard.problem, guard.problem
            name = room.ready
            if not name:
                if a.autoplay and seen == set(NAMES):
                    break
                continue
            if name not in seen:
                print("Playing", name, room.seats[name].kind, a.e.frame, flush=True)
            seen.add(name)
            if name in api:
                assert not room.seats[name].error, room.seats[name].error
                if room.pending:
                    room.pending[-1].result(timeout=5)
                continue
            if name == "Sol" and wakes:
                tickets[name] = room.join(name, ticket=wakes.pop())["ticket"]
            if name not in tickets:
                continue  # Wait for the simulated CLI wake after the turn changes.
            room.request(
                "press",
                tickets[name],
                {
                    "keys": ["A"],
                    "hold": 5,
                    "after": 15,
                    "picture": False,
                    "epoch": room.epoch,
                },
            )
        saved = (guard.path / "match.state").read_bytes().split(b"\n", 1)[0]
        assert (
            b"test-Astra" not in saved
            and b"test-Terra" not in saved
            and thread_id.encode() not in saved
        )
        # The last API decision may precede frame 2000 if later seats only
        # need compulsory inputs. Verify the save against actual decisions.
        last_decision = max(
            event["frame"] for name in api for event in room.seats[name].history
        )
        assert a.e.frame > 2000 and guard.saved >= last_decision
    room.pool.shutdown()
    assert seen == set(NAMES) and a.autoplay
    assert all(room.seats[n].calls >= 1 for n in api)
    print(
        "Passed mixed room", [(n, s.calls) for n, s in room.seats.items()], flush=True
    )


if __name__ == "__main__":
    exercise()
