"""End-to-end test with the official MCP client, real local ROMs and a software core.
Run with .venv/bin/python tests/live_mcp.py [1 2 3]. No input is sent to other apps.
"""

import asyncio
import json
import secrets
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


async def exercise(client, game):
    async def call(name, /, **args):
        reply = await client.call_tool(name, args)
        if reply.isError:
            raise AssertionError(f"{name}: {reply.content[0].text}")
        if args.get("picture", True) and name in (
            "observe",
            "show_move",
            "display_options",
            "start_game",
        ):
            assert reply.content[1].mimeType == "image/png"
        return json.loads(reply.content[0].text)

    print("Opening", game, flush=True)
    if game == 8:
        await call("start_tycoon", player="Astra", turns=50)
        snap = await call("tycoon_status")
        assert snap["dkBowser"] == "DK" and len(snap["board"]) == 118
        assert len(snap["hotels"]) == 7 and snap == await call("tycoon_status")
        assert (await client.call_tool("press", {"keys": ["A"]})).isError
        for _ in range(12):
            response = await call("tycoon_wait", seconds=30)
            if not response["running"]:
                break
        decision = response["decision"]
        assert decision["player"] == "Astra"
        snap = await call("tycoon_status")
        assert (
            snap["hotels"] == decision["hotels"] and snap["board"] == decision["board"]
        )
        assert response == await call("tycoon_wait", seconds=1)
        args = {
            "decision_id": response["decision_id"],
            "choice": decision["choices"][0],
        }
        assert (
            await client.call_tool("tycoon_choose", dict(args, choice=True))
        ).isError
        assert await call("tycoon_choose", **args) == {"accepted": args["choice"]}
        assert (await client.call_tool("tycoon_choose", args)).isError
        print(
            "Passed Wii status, choice, input isolation and duplicate rejection.",
            flush=True,
        )
        return
    z = await call("start_game", game=game, window=False)
    while z["running"]:
        z = await call("wait_for_board", seconds=15, picture=False)
    assert z["liveMap"] and z["star"]["targets"] == z["star"]["live"]
    print(z["board"], z["aiSlot"], z["star"]["targets"], flush=True)
    assert z["dicePrompt"] and z["promptControls"]["A"] == "Roll"
    x, y = z["playerAnchor"]
    assert 450 <= x <= 510 and 285 <= y <= 390
    original_mode = z["display"]
    slot = z["aiSlot"]
    assert len(z["players"]) == 4 and not z["players"][slot]["cpu"]
    old = z["players"][slot]["difficulty"]
    data = await call("board_map")
    assert data["index"] == z["index"]
    assert (await call("route"))["paths"]
    await call(
        "show_move", move="Roll the dice", reason="Advance toward the next junction."
    )
    raw = await client.call_tool("observe", {"clean": True})
    assert not raw.isError
    shown = await client.call_tool("observe", {})
    if original_mode != "off":
        assert raw.content[1].data != shown.content[1].data
    assert (
        json.loads(raw.content[0].text)["frame"]
        == json.loads(shown.content[0].text)["frame"]
    )
    test_slot = "Test" + secrets.token_hex(8)
    assert (await call("forecast_roll", roll=6))["outcomes"]
    brief = await call("turn_brief")
    assert len(brief["rolls"]) == 10 and brief["slot"] == slot
    saved = await call("checkpoint", name=test_slot)
    assert z["aiSlot"] == z["activeSlot"]
    menu = await call("press", keys=["Start"], after=155)
    assert menu["pauseMenu"] and not menu["dicePrompt"]
    options = await call("press", keys=["CUp"])
    assert options["optionsOpen"] and options["settingsMenu"]
    try:
        assert (await call("press", keys=["A"]))["display"] != original_mode
        assert (await call("press", keys=["Down"]))["optionsOpen"]
        changed = await call("press", keys=["A"])
        assert changed["captionStyle"] != z["captionStyle"]
        assert changed["display"] == "off" or original_mode == "off"
        paused = await call("press", keys=["B"])
        assert not paused["optionsOpen"] and paused["pauseMenu"]
        assert not (await call("press", keys=["Start"], after=155))["pauseMenu"]
    finally:
        await call("display_options", mode=z["captionStyle"], open_menu=False)
        if original_mode == "off":
            await call("display_options", mode="off")
    delegated = await call("checkpoint", name=test_slot, load=True)
    assert saved["turn"] == delegated["turn"]
    delegated = await call("delegate", frames=12)
    assert [e["event"] for e in delegated["events"]][-2:] == [
        "master_cpu",
        "ai_resumed",
    ]
    assert delegated["players"][slot]["difficulty"] == old
    await call("checkpoint", name=test_slot, load=True)
    (ROOT / ".local" / f"mp{game}-{test_slot}.state").unlink()
    # This input loop is only a test driver for a new match, never used by the server.
    for i in range(320):
        z = await call("press", keys=["A"], hold=5, after=15, picture=False)
        if z["running"]:
            break
    assert z["running"] and z["controller"] == "master_cpu", z
    print("CPU", game, z["phase"], z["scene"], z["frame"], flush=True)
    # Watch emulated progress. A slow host can take more than six minutes
    # while a valid game still advances towards the core's 24k frame guard.
    start_frame = z["frame"]
    while z["running"]:
        previous = z["frame"]
        z = await call("wait_for_board", seconds=10, picture=False)
        assert z["frame"] > previous or not z["running"], "Emulation stalled"
        assert z["frame"] - start_frame <= 24500, "Unexpected automatic play duration"
        print("progress", game, z["frame"], z["phase"], z["scene"], flush=True)
    assert z["phase"] == "board" and z["controller"] == "ai", z
    assert [e["event"] for e in z["events"]][-3:] == [
        "master_cpu",
        "ai_resumed",
        "board_returned",
    ]
    assert not z["players"][slot]["cpu"] and z["players"][slot]["difficulty"] == old
    assert z["events"][-3].get("activity")
    z = await call("observe")
    assert z["turn"] == 2
    assert z["liveMap"]
    print("Passed", game, z["board"], z["turn"], z["events"], flush=True)


async def run(games):
    server = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT
    )
    async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        print("tools", len((await client.list_tools()).tools), flush=True)
        for game in games:
            await exercise(client, game)
        assert not (await client.call_tool("close_game", {})).isError


if __name__ == "__main__":
    asyncio.run(run([int(i) for i in sys.argv[1:]] or [1, 2, 3]))
