"""Open every board over MCP, caching any missing local openings. Pass --fresh to rebuild."""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from party.tactics import planning_map


async def run(client, fresh):
    async def call(name, **args):
        result = await client.call_tool(name, args)
        assert not result.isError, (name, args, result.content[0].text)
        return json.loads(result.content[0].text)

    totals = [0, 0, 0]
    for game in (await call("list_boards"))["games"]:
        g = game["game"]
        if g == 8:
            continue  # Separate Dolphin test in live_tycoon.py
        for row in game["boards"]:
            i = row["index"]
            z = await call(
                "start_game",
                game=g,
                board_index=i,
                mode="fresh" if fresh else "quick",
                window=False,
            )
            while z["running"]:
                z = await call("wait_for_board", seconds=25, picture=False)
            assert z["board"] == row["name"] and z["liveMap"] and z["turn"] == 1, (
                g,
                i,
                z["stop"],
            )
            assert z["duel"] == row["duel"] and len(z["players"]) == (
                2 if z["duel"] else 4
            )
            data = await call("board_map")
            layout = planning_map(data)
            for link in data["links"]:
                src = link["fromChain"]
                assert [
                    layout["chains"][c][n] for c, n in layout["exitsByChain"][src]
                ] == [dest["space"] for dest in link["exits"]]
            assert layout["tilesBySpace"] == [s["liveType"] for s in data["spaces"]]
            check = data["liveComparison"]
            assert check["verified"], (g, i, check)
            if (g, i) == (1, 3):
                assert data["transfers"]["destinationByCannon"]["101"] in (1, 3)
            if (g, i) == (1, 7):
                assert "pattern" not in data["transfers"]
            if z["duel"]:
                assert all(not player["reverse"] for player in z["players"])
            for p in z["players"]:
                assert data["chains"][p["chain"]][p["offset"]] == p["space"]
            assert z["players"][z["aiSlot"]]["port"] == 1
            if not z["duel"]:
                star = z["star"]
                assert "cycle" not in star and "candidates" not in star
                assert "hiddenBlockCandidates" not in z and "minigameIndex" not in z
                if (g, i) != (3, 2):
                    assert star["targets"], (g, i, star)
                if star["live"]:
                    assert set(star["targets"]) <= set(star["live"])
                if (g, i) == (3, 2):
                    assert (
                        len(star["live"]) == 2
                        and not star["targets"]
                        and "mirage" not in star
                    )
                    assert "starRoutes" not in z and all(
                        "estimatedToStar" not in p for p in z["players"]
                    )
                if (g, i) == (1, 5):
                    assert star["tower"] == "Toad" and star["targets"] == [60]
                for target in star["targets"]:
                    path = await call("route", target=target)
                    assert path["destination"] == target
            brief = await call("turn_brief")
            assert (
                len(brief["rolls"]) == 10
                and brief["space"] == z["players"][z["aiSlot"]]["space"]
            )
            projected = await call("forecast_roll", roll=6)
            assert projected["outcomes"] and projected["slot"] == z["aiSlot"]
            for outcome in projected["outcomes"]:
                assert all("mapDirection" in fork for fork in outcome["decisions"])
                assert "encounters" in outcome
            if (g, i) == (3, 2):
                assert brief["starRolls"] is None
            elif not z["duel"]:
                assert (6 in brief["starRolls"]["possible"]) == any(
                    set(o["path"][1:]) & set(star["targets"])
                    for o in projected["outcomes"]
                )
            assert (
                await client.call_tool(
                    "start_game", {"game": 2, "board_index": 9, "window": False}
                )
            ).isError
            same = await call("observe", picture=False)
            assert same["frame"] == z["frame"] and same["board"] == z["board"]
            totals[0] += 1
            totals[1] += check["coordinatesChecked"]
            totals[2] += check["chainsChecked"]
            print(
                "PASS",
                g,
                i,
                z["board"],
                check["coordinatesChecked"],
                check["chainsChecked"],
                flush=True,
            )
    assert totals == [26, 2748, 327], totals
    print("Verified boards, spaces, chains", totals, flush=True)
    await client.call_tool("close_game", {})


async def main():
    params = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT
    )
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        await run(client, "--fresh" in sys.argv)


if __name__ == "__main__":
    asyncio.run(main())
