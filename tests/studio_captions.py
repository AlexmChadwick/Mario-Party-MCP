"""Four local room connections publish sample moves for the macOS UI test."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from party.room import NAMES, rpc

examples = (
    ("Save my coins", "I want enough for the next Star."),
    ("Roll the dice", "I need 10 more coins for a Star."),
    ("Take the upper path", "I can pass the shop on the way."),
    ("Watch the ice", "Two players can break the center ice."),
)


def run(code):
    tickets = {name: rpc(code, "join", name=name)["data"]["ticket"] for name in NAMES}
    first = rpc(code, "sleep", tickets["Sol"], seconds=50)["data"]
    assert first["yourTurn"]

    def act(name, command, **kw):
        ticket = tickets[name]
        status = rpc(code, "status", ticket)["data"]
        assert status["yourTurn"]
        assert "thoughts" not in status
        rpc(code, command, ticket, epoch=status["epoch"], picture=False, **kw)

    for i in (0, 2, 3, 1):
        if i != 1:
            act("Sol", "prompt", port=i + 1)
        move, reason = examples[i]
        act(NAMES[i], "plan", move=move, reason=reason)
        if i != 1:
            act(NAMES[i], "prompt", port=0)


if __name__ == "__main__":
    run(sys.argv[1])
