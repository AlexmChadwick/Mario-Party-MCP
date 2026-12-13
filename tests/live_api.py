"""Real four-player board and CPU handoff with a local API transport, no network."""

import base64
import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from party.decisions import DIE_WAIT, animation, prompt
from party.players import API_INSTRUCTIONS, NAMES, Profile, decide
from party.room import Room
from party.session import Session


def run(game, opening_only=False, preview=False, board=0):
    a = Session(game)
    a.start("quick", False, board)
    a.request("seats", names=NAMES, picture=False)
    # Keep a real use-or-roll decision for the API transport, memory and
    # narration tests. Empty bags are covered separately by live_woods_calls.
    if game in (2, 3):
        for player in a.s.players:
            a.e.put(player + (24 if game == 3 else 25), 0)
    profiles = {
        name: Profile(key="dummy", model="identical-model", style=f"ignore-{i}")
        for i, name in enumerate(NAMES)
    }
    r = Room(a, "0" * 16, "test", profiles, 600, preview_turns=2 if preview else 0)
    rolled = set()
    second_players = set()
    minigames = set()
    first = None
    ready_after_cpu = False
    seen_cpu = False
    moving = set()
    skipped = set()

    def stub(profile, name, public, frame, history):
        def respond(key, packet):
            nonlocal first, ready_after_cpu
            assert packet["instructions"] == API_INSTRUCTIONS
            assert not packet["store"] and "previous_response_id" not in packet
            content = packet["input"][0]["content"]
            data = json.loads(content[0]["text"])
            context = data["game"]
            state = context["state"]
            port = NAMES.index(name) + 1
            slot = state["aiSlot"]
            me = state["players"][slot]
            assert me["port"] == port == state["turnPort"]
            assert len(state["players"]) == 4 and all(
                "name" not in p for p in state["players"]
            )
            assert "turnPlayer" not in state and "ignore-" not in str(packet)
            assert not state["running"] and state["phase"] not in (
                "instructions",
                "minigame",
            )
            assert state["turns"] >= state["turn"] >= 1
            if preview:
                assert state["turn"] <= 2 and state["turns"] == 20
                if state["turn"] == 2 and state["phase"] == "board":
                    second_players.add(port)
            assert all(
                k in me for k in ("space", "coins", "stars", "items", "character")
            )
            assert all(
                k in state for k in ("standings", "strategy", "star", "landmarks")
            )
            assert not any(
                key in content[0]["text"]
                for key in (
                    "hiddenBlockCandidates",
                    "possible hidden block",
                    "bonusLeaders",
                    "queuedSpace",
                    "boardEventData",
                    "minigameIndex",
                    '"cycle"',
                )
            )
            assert "objective" in packet["text"]["format"]["schema"]["required"]
            if (
                state["liveMap"]
                and state["phase"] == "board"
                and me["space"] is not None
            ):
                brief = context["brief"]
                assert (
                    brief["slot"] == slot
                    and brief["space"] == me["space"]
                    and len(brief["rolls"]) == 10
                )
                if (
                    state.get("movementCounter") in range(1, 31)
                    and state["activeSlot"] == slot
                ):
                    assert context["remaining"]["slot"] == slot
                    moving.add(port)
            assert context["yourObjective"] == (
                f"goal-{port}" if port in rolled else ""
            )
            assert all(
                x["reason"] == f"reason-{port}"
                for x in context["yourPreviousCommentary"]
            )
            roll = state.get("dicePrompt") and port not in rolled
            if board == 3 and game == 3 and state.get("liveMap"):
                signs = state["woodyWoods"]["signs"]
                assert len(signs) == 3 and all(
                    sign["direction"] in ("left", "right")
                    and sign["forwardTo"] == sign[sign["direction"]]
                    for sign in signs
                )
                if "boardMap" in context and not (
                    me["reverse"] or me["reverseMushroom"]
                ):
                    layout = context["boardMap"]
                    for sign in signs:
                        i = next(
                            i
                            for i, c in enumerate(layout["chains"])
                            if c[-1] == sign["at"]
                        )
                        ((chain, offset),) = layout["exitsByChain"][i]
                        assert layout["chains"][chain][offset] == sign["forwardTo"]
            if roll:
                layout = context["boardMap"]
                assert layout["chains"][me["chain"]][me["offset"]] == me["space"]
                assert len(layout["tilesBySpace"]) > 50
                decoded = Image.open(
                    io.BytesIO(base64.b64decode(content[1]["image_url"].split(",")[1]))
                )
                assert decoded.tobytes() == a.e.image().tobytes()
                assert (
                    state["star"]["targets"] and state["promptControls"]["A"] == "Roll"
                )
                if first is None:
                    first = port
                rolled.add(port)
                print(game, "roll", port, me["character"], state["board"], flush=True)
            if state["turn"] == 2 and port == first and state.get("dicePrompt"):
                assert len(context["yourTurnStarts"]) == 2
                assert context["yourPreviousCommentary"][0]["move"] == f"move-{port}"
                assert (
                    seen_cpu
                    and rolled == {1, 2, 3, 4}
                    and all(not p["cpu"] for p in state["players"])
                )
                ready_after_cpu = True
            answer = {
                "move": f"move-{port}" if roll else "",
                "reason": f"reason-{port}" if roll else "",
                "objective": f"goal-{port}" if roll else "",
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
                        "content": [
                            {"type": "output_text", "text": json.dumps(answer)}
                        ],
                    }
                ],
            }

        return decide(profile, name, public, frame, history, respond)

    try:
        with patch("party.room.decide", stub):
            while a.e.frame < 64000 and not (
                r.test_complete if preview else ready_after_cpu
            ):
                previous, elapsed = r.animation, r.animation_frames
                r.tick()
                if r.animation:
                    assert not r.pending
                    skipped.add(r.animation)
                if r.pending:
                    if game == 3 and board == 3:
                        assert prompt(a.e), ("unexpected Woods dispatch", a.e.frame)
                    # Re-evaluate the same temporal gate that dispatched this
                    # frame. A green background can obscure the B icon even
                    # after the roll menu has been open for 15 frames.
                    assert not animation(a, previous, elapsed)
                    if animation(a) == "Roll display":
                        assert previous == "Roll display" and elapsed >= 15
                        assert prompt(a.e) == {DIE_WAIT} and a.info()["dicePrompt"]
                    r.pending[2].result(timeout=10)
                    if opening_only and rolled:
                        print("Passed roll map and API request", game, flush=True)
                        return
                assert not any(s.error for s in r.seats.values()), r.status()
                if a.autoplay:
                    assert r.ready is None and not r.pending
                    if a.s.scene() in a.s.layout.minigames:
                        minigames.add(r.preview_round)
                    if not seen_cpu and any(
                        e.get("ports") == [1, 2, 3, 4] for e in a.info()["events"]
                    ):
                        seen_cpu = True
                        print(game, "CPU on all controllers", flush=True)
            assert (
                ready_after_cpu
                and {"Rolling", "Moving", "Minigame selection"} <= skipped
            ), skipped
            if preview:
                assert second_players == {1, 2, 3, 4} and {1, 2} == minigames, (
                    second_players,
                    minigames,
                )
                assert a.stop == "back_on_board" and a.s.scene() in a.s.layout.boards
                assert r.test_complete and r.paused and not r.pending and not r.ready
                frame = a.e.frame
                r.request("manage", r.host, {"action": "resume"})
                r.tick()
                assert (
                    r.paused
                    and a.e.frame == frame
                    and r.ready is None
                    and not r.pending
                )
                print("Passed two-round cutoff", game, frame, flush=True)
            print(
                game,
                "passed turn two, memory, attribution and forecasts",
                sorted(moving),
                flush=True,
            )
    finally:
        r.pool.shutdown()


if __name__ == "__main__":
    run(
        int(sys.argv[1]),
        "--opening" in sys.argv,
        "--preview" in sys.argv,
        3 if "--woods" in sys.argv else 0,
    )
