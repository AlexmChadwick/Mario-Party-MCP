"""Real Wii autosaves, final scores and isolated model contexts with no paid requests."""

import argparse
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from party import wii_studio as w
from party.players import NAMES
from party.prepare8 import RNG_STATES
from party.studio import roster
from party.tycoon import CHARACTERS, decide


def run(root, turns):
    def config():
        return {
            "game": 8,
            "index": 0,
            "limit": 2000,
            "turns": turns,
            "record": "off",
            "folder": str(root),
            "seats": [
                {"kind": "api", "model": n, "key": "dummy-local-key"} for n in NAMES
            ],
        }

    calls = Counter()
    snapshots = []
    failed = []
    original = w.Studio.render

    def render(self, publication=False, preview_only=False):
        # Skip expensive display work between samples in this accelerated test.
        if publication or preview_only or self.d.frame % 600 == 0:
            original(self, publication, preview_only)

    def send(api_key, request):
        assert api_key == "dummy-local-key"
        public = json.loads(request["input"])
        history = public.pop("yourPreviousDecisions")
        character = public["player"]
        name = NAMES[CHARACTERS.index(character)]
        assert request["model"] == name and all(h["move"] == character for h in history)
        assert public["yourPlan"] == (f"Plan for {character}" if history else "")
        for turn, opponents in public["recentOpponentMoves"].items():
            assert 1 <= public["turn"] - int(turn) <= 2
            assert set(opponents) <= set(CHARACTERS) - {character}
            assert "Plan for" not in str(opponents) and "Test move." not in str(
                opponents
            )
        for turn, other, _, _ in calls:
            if name != other and 1 <= public["turn"] - turn <= 2:
                assert (
                    CHARACTERS[NAMES.index(other)]
                    in public["recentOpponentMoves"][str(turn)]
                )
        assert all("plan" not in entry for entry in history)
        assert [s["afterTurn"] for s in public["recentRounds"]] == list(
            range(max(1, public["turn"] - 5), public["turn"])
        )
        assert all(alias not in request["input"] for alias in NAMES)
        assert len(public["hotels"]) == 7 and len(public["board"]) == 118
        assert public["dkBowser"] in ("DK", "Bowser")
        assert all(set(h["invested"]) == set(CHARACTERS) for h in public["hotels"])
        key = (public["turn"], name, public["decision"], public["at"])
        if not failed:
            failed.append((key, public))
            raise TimeoutError
        if not calls:
            assert failed[0] == (key, public)
        calls[key] += 1
        assert calls[key] <= 2
        choices = public["choices"]
        # Small bids, alternate forks, spend Candy whenever possible.
        index = 0
        if public["decision"] == "invest":
            index = min(len(choices) - 1, 1 + sum(calls.values()) % 11)
        elif public["decision"] in ("candy", "shop", "discard"):
            index = 1
        elif public["decision"] == "route":
            index = public["turn"] % 2
        action = {
            "choice": choices[index],
            "move": character,
            "reason": "Test move.",
            "plan": f"Plan for {character}",
        }
        print("Decision", key, action["choice"], flush=True)
        content = [{"type": "output_text", "text": json.dumps(action)}]
        return {
            "status": "completed",
            "output": [{"type": "message", "content": content}],
        }

    def choose(profile, public, history):
        return decide(profile, public, history, send=send)

    def commands(self):
        if self.error:
            assert sum(self.attempts.values()) == 1
            assert self.retry_id and self.d.frame == snapshots[-1]["frame"]
            # Simulate one explicit retry, using the same error token as the UI.
            msg = (
                json.dumps({"action": "retry", "value": self.retry_id}).encode() + b"\n"
            )
            with (
                patch.object(w.select, "select", return_value=([0], [], [])),
                patch.object(w.os, "read", return_value=msg),
            ):
                w.Studio.commands(self)
        if self.finished or self.done:
            self.closed = True
        assert self.d.frame < turns * 60000
        if self.d.frame - getattr(self, "round_start", 0) > 60000:
            raise AssertionError("Stalled round")
        if self.completed != getattr(self, "last_round", -1):
            self.last_round = self.completed
            self.round_start = self.d.frame
            print(
                "Saved",
                self.completed,
                "frame",
                self.d.frame,
                "attempts",
                self.attempts,
                flush=True,
            )

    def emit(z):
        assert len(z["hotels"]) == 7
        assert all(set(h["invested"]) == set(NAMES) for h in z["hotels"])
        snapshots[:] = [z]

    class TestStudio(w.Studio):
        pass

    TestStudio.commands = commands
    cfg = config()
    with (
        w.Dolphin() as d,
        patch.object(w, "decide", choose),
        patch.object(w.Studio, "render", render),
        patch.object(w, "time", Mock(wraps=w.time, sleep=lambda _: None)),
    ):
        session = TestStudio(d, cfg, emit, roster(cfg)[1])
        session.run()
        assert session.done if turns == 2 else session.finished
        assert sum(calls.values()) + 1 == sum(session.attempts.values())
        assert session.completed == turns
        assert not session.control.bid
        assert set(session.path.glob("turns/*/info.json")) == {
            session.path / "turns" / str(t) / "info.json"
            for t in range(1, session.completed + 1)
        }
        print("Complete", turns, session.attempts, sum(calls.values()), flush=True)
        for t in sorted({1, session.completed - 1, session.completed}):
            cfg = config()
            recovered = w.Studio(d, cfg, emit, roster(cfg)[1])
            ref = f"{session.id}/turns/{t}"
            info = (w.SAVES / ref / "info.json").read_text()
            assert "dummy-local-key" not in info
            with patch("party.prepare8.secrets.randbelow", side_effect=AssertionError):
                recovered.restore(ref)
            assert not recovered.widescreen
            seeds = [d.read(address, 4) for address in RNG_STATES]
            recovered.restore(ref)
            assert seeds == [d.read(address, 4) for address in RNG_STATES]
            recovered.budget()
            recovered.observe()
            assert recovered.paused and recovered.completed == t
            assert recovered.finished == (turns != 2 and t == turns)
            assert recovered.attempts == session.attempts
            assert recovered.recent_rounds == json.loads(info)["recentRounds"]
            assert recovered.thoughts == json.loads(info)["thoughts"]
            for name in NAMES:
                assert recovered.history[name] == [
                    h for h in session.history[name] if h["turn"] <= t
                ]
            print("Rewind verified", t, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--turns", type=int, choices=[2, 20, 35, 50], default=2)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(dir=".local") as temp,
        patch.object(w, "SAVES", Path(temp).resolve()),
    ):
        run(w.SAVES, args.turns)
