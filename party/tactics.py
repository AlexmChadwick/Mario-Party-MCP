"""Summarize one player's walking options without changing emulator state."""

from .events import landmarks
from .maps import board, forecast, routes, transfers
from .woods import EVIL_WOODY, HUTS, RETURNS, SIGNS, WOODY, Woods, player_pattern


def planning_map(data):
    """Forward links and live tiles without the full 3D map payload."""
    return {
        "chains": data["chains"],
        "exitsByChain": [
            [[exit_["chain"], exit_["offset"]] for exit_ in link["exits"]]
            for link in data["links"]
        ],
        "conditionalChains": [
            link["fromChain"] for link in data["links"] if link["conditional"]
        ],
        "eventBranches": data["eventBranches"],
        "tilesBySpace": [s.get("liveType", s["type"]) for s in data["spaces"]],
        "guide": "Follow space IDs along each forward chain. End exits are [chain, offset]. Conditional exits depend on events. Empty exits may require transport. Use forecasts for movement cost and reversals.",
    }


def bearing(b, start, end):
    x, _, z = b["spaces"][start]["xyz"]
    tx, _, tz = b["spaces"][end]["xyz"]
    dx, dz = tx - x, tz - z
    if abs(dx) + abs(dz) < 0.01:
        return "overlapping"
    heading = []
    if abs(dz) > abs(dx) * 0.414:
        heading.append("up" if dz < 0 else "down")
    if abs(dx) > abs(dz) * 0.414:
        heading.append("left" if dx < 0 else "right")
    return "-".join(heading)


def turn_brief(state, slot, codes, pattern):
    g, i = state["game"], state["index"]
    b = board(g, i)
    p = state["players"][slot]
    pattern = player_pattern(pattern, p)
    start = (p["chain"], p["offset"])
    reverse = p.get("reverse", False)
    destinations = {}
    for name, spaces in landmarks(g, i).items():
        for space in spaces:
            destinations[space] = name
    for s in b["spaces"]:
        code = codes[s["id"]] if codes else s["code"] & 255
        if b["duel"] and code in (7, 9, 10):
            destinations[s["id"]] = {7: "red base", 9: "blue base", 10: "power up"}[
                code
            ]
        elif code == 7 and g >= 2 and not b["duel"]:
            destinations[s["id"]] = "bank"
    for space in state.get("star", {}).get("targets", []):
        destinations[space] = "Star target"
    for other in state["players"]:
        if other["slot"] != slot and other["space"] is not None:
            dest = other["space"]
            destinations[dest] = ", ".join(
                filter(None, [destinations.get(dest), other["character"]])
            )
    options = []
    unreachable = []
    transfers_to_star = []
    for target, name in destinations.items():
        if target == p["space"]:
            options.append(
                {
                    "space": target,
                    "name": name,
                    "estimatedRoll": 0,
                    "firstBranch": [],
                    "mapDirection": None,
                    "conditionsAt": [],
                }
            )
            continue
        star = target in state.get("star", {}).get("targets", [])
        comparison = routes(
            g, i, start, target, codes, True, reverse, pattern, plan_transfers=star
        )
        paths = comparison["paths"]
        if comparison.get("transferPlan"):
            transfers_to_star.append({"target": target, **comparison["transferPlan"]})
        if not paths:
            unreachable.append(
                {
                    "space": target,
                    "name": name,
                    "chains": [
                        j for j, chain in enumerate(b["chains"]) if target in chain
                    ],
                }
            )
            continue
        best = paths[0]
        fork = best["firstBranch"]
        options.append(
            {
                "space": target,
                "name": name,
                "estimatedRoll": best["estimatedRoll"],
                "firstBranch": fork,
                "mapDirection": bearing(b, *fork) if fork else None,
                "conditionsAt": best["conditionsAt"],
            }
        )
    options.sort(key=lambda a: a["estimatedRoll"])
    rolls = {}
    targets = state.get("star", {}).get("targets", [])
    star_rolls = {
        "possible": [],
        "allModeledPaths": [],
        "affordableOnSomePath": [],
        "uncertain": [],
    }
    if codes is None:
        codes = [sp["code"] & 255 for sp in b["spaces"]]
    for roll in range(1, 11):
        result = forecast(g, i, start, roll, codes, reverse, pattern)
        if targets:
            paths = result["outcomes"]
            reaches = [any(k in targets for k in path["path"][1:]) for path in paths]
            incomplete = result["truncated"] or any(path["unspent"] for path in paths)
            if incomplete:
                star_rolls["uncertain"].append(roll)
            if any(reaches):
                star_rolls["possible"].append(roll)
                if not incomplete and all(reaches):
                    star_rolls["allModeledPaths"].append(roll)
                if any(
                    event.get("shortfall") == 0
                    for path in paths
                    for event in encounters(state, slot, path, codes)
                ):
                    star_rolls["affordableOnSomePath"].append(roll)
        rolls[roll] = {
            "landings": sorted(
                {
                    (o["space"], o["tile"])
                    for o in result["outcomes"]
                    if not o["unspent"]
                }
            ),
            "unresolvedAt": sorted(
                {o["space"] for o in result["outcomes"] if o["unspent"]}
            ),
            "truncated": result["truncated"],
        }
    if b["duel"]:
        salary = sum(p[side]["salary"] for side in ("front", "back") if side in p)
        budget = {"partnerSalary": salary, "afterOneSalary": p["coins"] - salary}
    else:
        budget = {
            "afterStandardStar": p["coins"] - 20,
            "coinsNeeded": max(0, 20 - p["coins"]),
        }
    return {
        "board": b["name"],
        **({"woodyWoods": pattern.public()} if isinstance(pattern, Woods) else {}),
        **({"horrorClock": state["horrorClock"]} if state.get("horrorClock") else {}),
        "slot": slot,
        "player": p["character"],
        "space": p["space"],
        "budget": budget,
        "nearby": options,
        "noKnownWalk": unreachable,
        "starTransfers": transfers_to_star,
        "rolls": rolls,
        "starRolls": star_rolls if targets else None,
        "remainingMovement": state.get("movementCounter")
        if slot == state.get("activeSlot")
        and 1 <= state.get("movementCounter", 0) <= 30
        else None,
        "transfers": transfers(g, i, pattern),
        "strategy": state["strategy"],
        "guide": "Map directions use board coordinates. Match the exit to the on-screen arrow before moving. Estimates assume static players and no changes to tolls, gates or items. Negative budget means a shortfall. Use forecast_roll for the path to a landing.",
    }


def encounters(state, slot, outcome, codes):
    """Walk a candidate path in order. Keep a conditional budget through the first Star."""
    g, i = state["game"], state["index"]
    me = state["players"][slot]
    coins = me["coins"]
    bank = state.get("bankCoins", 0)
    star = state.get("star", {})
    targets = star.get("targets", [])
    path = outcome["path"]
    duel = state["duel"]
    events = []
    visited = False
    for step, space in enumerate(path[1:], 1):
        landing = step == len(path) - 1 and not outcome["unspent"]
        entry = {"space": space, "stepInPath": step, "landing": landing}
        if duel:
            if codes and codes[space] in (7, 9):
                events.append(
                    dict(
                        entry,
                        event="red base" if codes[space] == 7 else "blue base",
                        movementCost=0,
                    )
                )
            if i == 11 and landing and codes[space] == 5:
                events.append(
                    dict(
                        entry,
                        event="Backtrack reversal",
                        effect="Both players turn around and swap front and back partners. Replan after the swap.",
                    )
                )
            for other in state["players"]:
                if other["slot"] != slot and other["space"] == space:
                    events.append(
                        dict(
                            entry,
                            event="opponent",
                            slot=other["slot"],
                            hearts=other["hearts"],
                            front=other.get("front"),
                            back=other.get("back"),
                        )
                    )
            continue
        if (g, i) == (3, 3):
            if space in RETURNS:
                events.append(
                    dict(
                        entry,
                        event="Skeleton Key gate",
                        returning=path[step + 1 : step + 2] == [RETURNS[space][1]],
                    )
                )
            if space in HUTS:
                events.append(
                    dict(entry, event="Monty hut", costToFlipAll=5, coinsBefore=coins)
                )
            if landing and codes[space] == 4:
                if space in WOODY or space in EVIL_WOODY:
                    events.append(
                        dict(
                            entry,
                            event="Woody" if space in WOODY else "Evil Woody",
                            action="Choose fruit on screen",
                        )
                    )
                for sign in SIGNS:
                    if sign.switch == space:
                        events.append(dict(entry, event="flip sign", at=sign.junction))
        if (g, i) == (3, 2) and space in star.get("live", []):
            events.append(dict(entry, event="unverified Star marker"))
        if (g, i) == (2, 2) and space == 21 and state.get("horrorClock"):
            events.append(
                dict(
                    entry,
                    event="Big Boo",
                    awake=state["horrorClock"]["bigBooAwake"],
                    coinsBefore=coins,
                )
            )
        if space in targets and not visited:
            visited = True
            if (g, i) == (1, 7):
                events.append(
                    dict(entry, event="Star dice challenge", coinsBefore=coins)
                )
            else:
                events.append(
                    dict(
                        entry,
                        event="Star",
                        coinsBefore=coins,
                        shortfall=max(0, 20 - coins),
                        afterPurchase=coins - 20 if coins >= 20 else None,
                    )
                )
        if g >= 2 and codes[space] == 7:
            if (g, i) == (2, 5):
                events.append(dict(entry, event="Bowser Bank", checkPrompt=True))
                continue
            delta = bank if landing else -min(5, coins)
            coins += delta
            bank -= delta
            events.append(dict(entry, event="bank", coinChange=delta, bankAfter=bank))
        if landing:
            for other in state["players"]:
                if other["slot"] != slot and other["space"] == space:
                    events.append(
                        dict(entry, event="shared landing", slot=other["slot"])
                    )
    return events


def live_forecast(state, slot, roll, codes, pattern):
    if not codes or state["phase"] != "board":
        raise ValueError("Wait for a live board before forecasting a move.")
    g, i = state["game"], state["index"]
    b = board(g, i)
    p = state["players"][slot]
    pattern = player_pattern(pattern, p)
    if roll is None:
        if (
            slot != state.get("activeSlot")
            or not 1 <= state.get("movementCounter", 0) <= 30
        ):
            raise ValueError(
                "No active movement count for this player. Supply a roll from 1 to 30."
            )
        roll = state["movementCounter"]
    result = forecast(
        g, i, (p["chain"], p["offset"]), roll, codes, p.get("reverse", False), pattern
    )
    for outcome in result["outcomes"]:
        outcome["encounters"] = encounters(state, slot, outcome, codes)
        if (g, i) == (1, 3) and outcome["unspent"]:
            destinations = transfers(g, i, pattern)["destinationByCannon"] or {}
            if outcome["space"] in destinations:
                outcome["encounters"].append(
                    {
                        "event": "cannon",
                        "space": outcome["space"],
                        "destinationChain": destinations[outcome["space"]],
                        "replanAfterLanding": True,
                    }
                )
        for fork in outcome["decisions"]:
            fork["mapDirection"] = bearing(b, fork["at"], fork["toward"])
    result["slot"] = slot
    result["assumptions"] = (
        "Paths start at the current token. Star budgets include ordinary bank deposits before the first seller. Check tolls, purchases, specials, changing targets and forced moves on screen. Step indexes count markers too."
    )
    return result
