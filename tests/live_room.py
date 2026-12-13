"""Four real MCP clients. No model, credential or Codex session is used."""

import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
NAMES = ("Astra", "Sol", "Terra", "Luna")


async def call(client, tool, fail=False, **kw):
    result = await client.call_tool(tool, kw)
    assert bool(result.isError) == fail, (tool, result.content[0].text[:160])
    if not fail:
        return json.loads(result.content[0].text)


async def run(game):
    async with AsyncExitStack() as stack:
        clients = {}
        params = StdioServerParameters(
            command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT
        )
        for name in (*NAMES, "host"):
            rx, tx = await stack.enter_async_context(stdio_client(params))
            c = await stack.enter_async_context(ClientSession(rx, tx))
            await c.initialize()
            clients[name] = c
        host = clients["host"]
        r = await call(host, "create_room", game=game, window=False)
        code = r["code"]

        async def manage(action):
            return await call(
                host, "manage_room", code=code, host_key=r["hostKey"], action=action
            )

        try:
            for name in NAMES:
                seat = await call(clients[name], "join_room", name=name, code=code)
                assert seat["seat"] == name and "ticket" in seat
            state = await call(host, "room_status", code=code)
            while state["automatic"]:
                await asyncio.sleep(0.3)
                state = await call(host, "room_status", code=code)
            assert "ticket" not in str(state) and "hostKey" not in state
            first = state["active"]
            info = await call(clients[first], "observe", picture=False)
            assert info["dicePrompt"], (info["frame"], info["phase"], info["stop"])
            order = [p["name"] for p in info["players"]]
            assert order[0] == first and set(order) == set(NAMES)
            assert not any(p["cpu"] for p in info["players"])
            await call(clients[order[1]], "press", keys=["A"], fail=True)
            await manage("pause")
            await call(clients[first], "press", keys=["A"], fail=True)
            await manage("resume")
            assert (await call(clients[first], "wait_for_turn"))["yourTurn"]
            # A separate explicit prompt must wake only the invited player.
            target = clients[order[1]]
            task = asyncio.create_task(call(target, "wait_for_turn", seconds=20))
            await asyncio.sleep(0.2)
            assert not task.done()
            await call(clients[first], "give_prompt", port=NAMES.index(order[1]) + 1)
            assert (await task)["yourTurn"]
            await call(target, "give_prompt", port=0)
            assert (await call(clients[first], "wait_for_turn"))["yourTurn"]
            print("Joined", game, order, "out-of-turn wake passed", flush=True)
            played = set()
            rolls = set()
            for _ in range(600):
                status = await call(host, "room_status", code=code)
                who = status["active"]
                if not who:
                    await asyncio.sleep(0.5)
                    continue
                client = clients[who]
                assert (await call(client, "wait_for_turn", seconds=1))["yourTurn"]
                z = await call(client, "observe", picture=False)
                assert z["turnPlayer"] == who
                if z.get("turn") == 2 and z.get("phase") == "board":
                    assert played == set(NAMES) and rolls == played
                    assert all(not p["cpu"] for p in z["players"])
                    assert any(a.get("ports") == [1, 2, 3, 4] for a in z["events"])
                    print("Passed", game, order, z["events"], flush=True)
                    return
                if who not in played:
                    print("Woke", who, z["frame"], flush=True)
                    played.add(who)
                if z.get("dicePrompt") and who not in rolls:
                    brief = await call(client, "turn_brief")
                    assert brief["slot"] == z["activeSlot"] == z["aiSlot"]
                    caption = await call(
                        client, "show_move", move="Roll", reason="Try for a Star."
                    )
                    assert caption["room"]["yourTurn"]
                    rolls.add(who)
                await call(client, "press", keys=["A"], hold=5, after=15, picture=False)
            raise AssertionError("Room did not reach turn two")
        finally:
            assert (await manage("close"))["closed"]


if __name__ == "__main__":
    asyncio.run(run(int(sys.argv[1]) if len(sys.argv) > 1 else 3))
