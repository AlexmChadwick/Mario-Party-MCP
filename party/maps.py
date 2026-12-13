"""Directed board graph. Keep a (chain, offset) node even for shared physical spaces."""

import heapq
import struct
from functools import lru_cache

from .events import landmarks
from .rom import TYPES, board, cartridge
from .woods import SIGNS, Woods, gate_exits

# End-of-chain event destinations, in cartridge chain order. A colon enters partway
# through another chain. A question mark requires a board event or condition.
# A dash stops pathfinding at an unresolved event or scenery-only chain.
EXITS = {
    1: [
        "1,3 10,11 0:1 14,15 8,16 7 7 9 9 2 9:1 2 - - 4 4 5,6 -",
        "1:1 ?0,2 ?0",
        "?3,5 2 6:1 0 ?0 ?2 ?1,4",
        "- - 2:1 - - - - - -",
        "?5 ?5 0 ?5 ?5 8:1 6:1 ?2,6 9,10 12 12 0 ?13,11,7 ?14,15 ?5 14:1",
        "1,2 3 3 4,5 6 6 ?8 - 0:1",
        "?1,3 ?2,5 3 ?4,8 5 ?6,7 8 8 0:1 - -",
        "?13 ?2 3,4 ?19,5,6 ?5,10,19 7 7 8,9 ?16,19,10 ?10,20,17 11,12 ?20,16 ?17,16 14,15 ?19,6,5 ?6,19 ?19 - 0,1 18:2 ?19",
    ],
    2: [
        "1 2,8 3 4 5,23 6 22,16 1 9,11 10,12 3 13 13 ?14,15 4 23:3 ?17,18 22:3 7 - - - 7 6",
        "1 ?2,12 ?3,10 ?4,8 ?5,6 7 7 9 9 11 11 1 11:13",
        "1 16,15 3,8 ?4,5 2 ?6,7 7:14 ?11,12 ?9,10 12:4 14:6 12:6 ?13,14 14:3 15:6 1 2",
        "1:4 2 3,9 4 ?5,11 6,13 7 1,18 2 17 3:6 17 5:2 14 17 ?16,19 7 ?8,10,12,15 17 14",
        "1 1 2 1:10 7 2:16 7 3,5 8 ?4,10 9 ?6,12 11",
        "1 2,6 ?3,5 4 11 6:3 11 8 9,10 1 6:3 12,7 ?13,15 4 14 ?16,17 8 12:3 17:4",
    ],
    3: [
        # Each Battle Royal start joins at absolute space 0, inside a longer chain.
        "1:6 15,2 ?7,8,9 4,2:3 15:2 ?10,6 7:6 ?5:5 10:2 14:3 11,12:1 2:7 13,14 11:4 ?1,16 3,5 1:8",
        "2,1 0:5 5 2:7 ?0,3 ?4,6 7,8 ?9,10 7:18 6:5 5 0:15 5 5",
        "1:7 ?2,10 3,4 2:2 5,6 7,8 5:10 5:20 ?9,11 5:18 9:6 12,1 ?9:6",
        "1:21 2,3 ?4,9 1:18 5,6 ?3:2 ?7,8 1:14 12:7 10,11 2:4 ?12,13 1:5 1,14 ?12:2",
        "1:2 ?7,3 3 ?4,14 2,1 14:4 4:3 ?16:7 16:4 10,11 15:2 ?13,15 9:4 ?14:5 5,6 16 8,9",
        "1:10 2:8 ?21,2 ?1:7 15,13 ?9,6 ?7,8 ?2:4 ?6:5 ?11:11 ?11:4 11,12 ?1:7 ?10,14 ?1:7 16,17 3:8 ?19,20 16:8 ?18 ?18 ?3,4,5",
        "?1,2 ?0,2 ?0,1",
        "?1,2 ?0,3 ?3,0 ?2,1",
        "0",
        "8 9 10 11 ?12 ?12 ?12 ?12 ?1,4 ?2,5 ?3,6 ?0,7 ?4,5,6,7",
        "?1,2 0:3 6 ?4,5 3:3 6 ?0,3",
        "0",
    ],
}

# These junctions are processed on a pass-by event before the chain ends.
# Key is (chain, offset), values are possible event-driven destinations.
BRANCHES = {
    (1, 4): {(0, 2): [(1, 0)], (6, 4): [(3, 0)]},
    (3, 4): {(15, 4): [(12, 0)]},
    (3, 5): {(3, 3): [(1, 0)], (11, 4): [(10, 0)], (11, 11): [(9, 0)]},
}

# Wario's first island has a cannon mid-chain. Players launched onto the
# far side walk via space 88 back to space 53 before reaching it.
CANNONS = {2: 101, 3: 90, 8: 107, 1: 103}

# The warp handler selects a column from the cartridge's destination matrix.
WARP_DESTINATIONS = {
    66: (2, 2, 2),
    77: (13, 13, 13),
    68: (5, 10, 19),
    69: (19, 5, 6),
    73: (10, 20, 17),
    74: (16, 19, 10),
    98: (20, 16, 20),
    99: (17, 17, 16),
    94: (19, 6, 5),
    95: (6, 19, 19),
    96: (19, 19, 19),
    75: (19, 19, 19),
}


def transfers(game, index, pattern=None):
    if (game, index) == (1, 7):
        return {
            "rule": "Warp exits can change. Confirm your landing after using a gate.",
        }
    if (game, index) == (1, 3):
        ring = list(CANNONS)
        return {
            "cannonCircuit": ring,
            "cannonSpacesByChain": CANNONS,
            "direction": {0: "listedOrder", 1: "oppositeOrder"}.get(pattern),
            "destinationByCannon": {
                CANNONS[c]: ring[(n + (1 if pattern == 0 else -1)) % len(ring)]
                for n, c in enumerate(ring)
            }
            if pattern in (0, 1)
            else None,
            "centerChain": 0,
            "rule": "Destination values are island chains. Direction can change. Confirm the landing space. Fly Guy can reach the center.",
        }
    if (game, index) == (2, 4):
        return {
            "islandLoops": [[1], [2], [8], [9, 10], [11, 12]],
            "rule": "Target a Happening or transport on the current island and recheck your position after a transfer.",
        }
    return {}


STAR_TABLES = {
    1: [0x244BC0, None, None, 0x24C140, 0x24F2F0, None, 0x253B68, 0x256A40],
    2: [0x2A6C54, 0x2BF354, 0x2D8FF8, 0x2EF464, 0x3052B4, 0x31D108],
    3: [0x332E20, 0x34C2D0, 0x364FB0, 0x37D700, 0x397650, 0x3B0930],
}

NOTES = {
    1: [
        "Check which route the Whomp blocks and reserve toll money. Boulder events can displace players.",
        "The Star stays on the cake. The seed lottery can send you to Bowser. Check planted Piranha Plants before chasing a landing.",
        "Check which island has Toad after each happening. Thwomp tolls rise and can price rivals out.",
        "Cannon direction can change. Landing points vary. Use the screen after each launch to replan.",
        "Check red and blue doors each turn. A switch can change the usable routes.",
        "The tower alternates Toad and Bowser. Count opponents likely to reach it first and watch happening spaces.",
        "Shortcut roulettes and the mountain encounter can change the route. Keep coins in reserve for the Star.",
        "Multiple Baby Bowsers sell Stars through dice challenges. Warp links can change. Confirm the teleporter destination.",
    ],
    2: [
        "The train can transport players or send them back to Start. Check its position and direction before entering the tracks.",
        "Bridge happenings can send players back to Start. Check Thwomp tolls, sharks and key gates.",
        "Day and night change Boo access and Whomp movement. Check the clock before paying to switch phases.",
        "Crossing the center advances the countdown. Avoid the beam line near zero. Patrols can redirect speeders.",
        "Several islands loop separately. Happening spaces and paid transport can change islands. Replan after moving.",
        "Banks reverse the usual payment. Check parade direction and countdown, forced purchases and the carousel.",
    ],
    3: [
        "The center ice can break under two players. Slopes can cause slips. Watch snowball events and the ice route.",
        "Torpedoes can redirect you. Watch the baby Blooper and the angler fish before relying on a destination.",
        "One Star is a mirage. Both markers look alike. Sand pits can relocate players.",
        "Follow the current signs. Only landings trigger the switches and fruit trees. A Skeleton Key is needed to cross a locked gate.",
        "Whomp and mine cart events change access between sides. Compare item cost with a longer route.",
        "Check the island countdown, changing space types and the timing of the rotating junction.",
        "Compare gate costs with the benefit of a shorter attack route.",
        "Check the inner shortcut and which side of your formation faces the opponent.",
        "Pipes can warp players across the loop. Replan after using one.",
        "The central fan affects the positions of your partners.",
        "The conveyor changes direction. Check the displayed direction before choosing a branch.",
        "Reverse spaces can flip travel direction. Re-evaluate front and rear defense.",
    ],
}


def kind(game, code, duel=False):
    types = TYPES[4 if duel else game]
    return types[code] if 0 <= code < len(types) else f"unknown_{code}"


def locations(game, index):
    if index >= len(STAR_TABLES[game]):
        return []
    offset = STAR_TABLES[game][index]
    if offset:
        return list(
            struct.unpack_from(">8H" if game == 3 else ">7H", cartridge(game), offset)
        )
    return {1: [80], 2: [74, 76], 5: [60]}[index]


def position(b, chain, offset):
    if 0 <= chain < len(b["chains"]) and 0 <= offset < len(b["chains"][chain]):
        return b["chains"][chain][offset]
    return None


@lru_cache(maxsize=26)
def joins(game, index):
    result = []
    for token in EXITS[game][index].split():
        destinations = []
        if token != "-":
            for pair in token.lstrip("?").split(","):
                c, _, n = pair.partition(":")
                target = (int(c), int(n or 0))
                destinations.append(target)
        result.append((token.startswith("?"), destinations))
    return result


def links(game, index, pattern=None):
    b = board(game, index)
    for i, (conditional, targets) in enumerate(joins(game, index)):
        end = b["chains"][i][-1]
        if (game, index) == (1, 7) and pattern is not None and end in WARP_DESTINATIONS:
            targets = [(WARP_DESTINATIONS[end][pattern], 0)]
        if (game, index) == (3, 3) and isinstance(pattern, Woods):
            for sign, direction in zip(SIGNS, pattern.arrows):
                if end != sign.junction:
                    continue
                if pattern.bypass:
                    conditional = False
                elif direction in ("left", "right"):
                    dest = sign.left if direction == "left" else sign.right
                    targets = [t for t in targets if position(b, *t) == dest]
                    conditional = False
            # A path up to the gate is legal even without a key. Do not
            # project walking through it when the player has none.
            if i in (5, 14) and pattern.has_key is False:
                targets = []
        yield conditional, targets


def topology(game, index, codes=None, pattern=None):
    b = board(game, index)
    joins_info = []
    for i, (conditional, targets) in enumerate(links(game, index, pattern)):
        joins_info.append(
            {
                "fromChain": i,
                "fromSpace": b["chains"][i][-1],
                "conditional": conditional,
                "exits": [
                    {"chain": c, "offset": n, "space": position(b, c, n)}
                    for c, n in targets
                ],
            }
        )
    spaces = [{k: s[k] for k in ("id", "type", "xyz")} for s in b["spaces"]]
    if codes:
        for space in spaces:
            space["liveType"] = kind(game, codes[space["id"]], b["duel"])
    return dict(
        b,
        spaces=spaces,
        links=joins_info,
        **({"woodyWoods": pattern.public()} if isinstance(pattern, Woods) else {}),
        eventBranches=[
            {
                "at": position(b, *src),
                "additionalExits": [position(b, *dest) for dest in targets],
                "conditional": True,
            }
            for src, targets in BRANCHES.get((game, index), {}).items()
        ],
        transfers=transfers(game, index, pattern),
        landmarks=landmarks(game, index),
        strategy=NOTES[game][index],
        guide="Zero-based chain:offset. Coordinates are x, elevation, z. Follow chain order then links. Conditional links are possible event outcomes, not guaranteed choices. Empty exits stop at transport, unresolved or scenery chains. Use the live screen for direction, prices and access.",
    )


def transfer_plan(game, index, start, goal, codes, pattern):
    """Flag where to replan on disconnected boards without pretending a landing is certain."""
    b = board(game, index)
    if (game, index) == (1, 3):
        data = transfers(game, index, pattern)
        ring = data["cannonCircuit"]
        source = {4: 2, 5: 3, 6: 8, 7: 1}.get(start[0], start[0])
        destination = next((c for c in [0, *ring] if goal in b["chains"][c]), None)
        plan = {
            "fromIslandChain": source,
            "targetIslandChain": destination,
            "cannon": CANNONS.get(source),
        }
        if source in ring and destination in ring:
            current = ring.index(source)
            for direction, sign in [("listedOrder", 1), ("oppositeOrder", -1)]:
                sequence = []
                for n in range(1, len(ring) + 1):
                    chain = ring[(current + sign * n) % len(ring)]
                    sequence.append(chain)
                    if chain == destination:
                        break
                plan[direction] = sequence
            if data["direction"]:
                plan["currentOrder"] = plan[data["direction"]]
            plan["advice"] = (
                "Check the cannon direction. Each sequence lists potential destination islands. Recheck the exact landing after every shot."
            )
        elif destination == 0:
            plan["advice"] = (
                "Use Fly Guy to reach the center. Confirm the price and which player is being transported."
            )
        else:
            plan["advice"] = (
                "Recheck the landing and cannon direction after leaving the center."
            )
        return plan
    if (game, index) == (2, 4):
        choices = []
        for tile in b["spaces"]:
            sid = tile["id"]
            if (kind(game, codes[sid]) if codes else tile["type"]) != "happening":
                continue
            path = routes(
                game, index, start, sid, codes, pattern=pattern, plan_transfers=False
            )["paths"]
            if path:
                choices.append(
                    {
                        "space": sid,
                        "estimatedRoll": path[0]["estimatedRoll"],
                        "conditionsAt": path[0]["conditionsAt"],
                    }
                )
        choices.sort(key=lambda choice: choice["estimatedRoll"])
        return {
            "reachableHappenings": choices,
            "advice": "Land exactly on a Happening or use island transport. Check the destination on screen before planning further.",
        }
    return None


def routes(
    game,
    index,
    start,
    goal,
    codes=None,
    allow_conditional=True,
    reverse=False,
    pattern=None,
    *,
    plan_transfers=True,
):
    b = board(game, index)
    edges, skip = movement_graph(game, index, allow_conditional, reverse, pattern)
    if position(b, *start) is None or not 0 <= goal < len(b["spaces"]):
        raise ValueError("Invalid start or destination")
    codes = codes or [s["code"] & 255 for s in b["spaces"]]
    # A short route through a locked gate and a longer open route are different
    # decisions. Search separately for each first branch.
    seen = set()
    results = []
    queue = [(0, 0, (), start, [], [])]
    while queue and len(results) < 6:
        steps, hops, first, node, path, conditions = heapq.heappop(queue)
        sid = position(b, *node)
        if sid == goal and hops:
            if all(r["firstBranch"] != list(first) for r in results):
                results.append(
                    {
                        "estimatedRoll": steps,
                        "firstBranch": list(first),
                        "spaces": path + [sid],
                        "conditionsAt": conditions,
                    }
                )
            continue
        outgoing, returning = gate_exits(
            b,
            pattern,
            reverse,
            sid,
            path[-1] if path else None,
            edges.get(node, []),
            allow_conditional,
        )
        key = (node, first, returning)
        if key in seen:
            continue
        seen.add(key)
        for target, conditional in outgoing:
            dest = position(b, *target)
            cost = int(dest == goal or codes[dest] not in skip)
            branch = first or ((sid, dest) if len(outgoing) > 1 else ())
            heapq.heappush(
                queue,
                (
                    steps + cost,
                    hops + 1,
                    branch,
                    target,
                    path + [sid],
                    conditions + ([sid] if conditional else []),
                ),
            )
    return {
        "destination": goal,
        "transferPlan": transfer_plan(game, index, start, goal, codes, pattern)
        if plan_transfers and not results and allow_conditional and not reverse
        else None,
        "destinationChains": [
            c for c, chain in enumerate(b["chains"]) if goal in chain
        ],
        "transfers": transfers(game, index, pattern),
        "paths": results,
        "reverse": reverse,
        "caveat": "Estimates to reach or pass the target. First branch is [junction, exit]. Verify conditional routes and jumps on screen. Empty paths mean no known walk, not impossibility.",
    }


@lru_cache(maxsize=104)
def movement_graph(game, index, allow_conditional, reverse, pattern):
    b = board(game, index)
    chains = b["chains"]
    if reverse and isinstance(pattern, Woods):
        # Both incoming paths exist even when one is closed to forward travel.
        pattern = pattern._replace(bypass=True)
    transitions = list(links(game, index, pattern))
    edges = {}
    for c, chain in enumerate(chains):
        if reverse and game == 3 and not b["duel"] and c == (11 if index == 1 else 0):
            # The one-space opening podium feeds the loop only once. Walking
            # backwards past space 0 stays on the loop, never on the podium.
            continue
        for n in range(len(chain)):
            if (game, index, chain[n]) == (1, 3, 101):
                continue
            condition, targets = (
                transitions[c] if n == len(chain) - 1 else (False, [(c, n + 1)])
            )
            if condition and not allow_conditional:
                continue
            for dest in targets:
                a, bnode = (dest, (c, n)) if reverse else ((c, n), dest)
                edges.setdefault(a, []).append((bnode, condition))
    if allow_conditional:
        for src, targets in BRANCHES.get((game, index), {}).items():
            for dest in targets:
                a, bnode = (dest, src) if reverse else (src, dest)
                edges.setdefault(a, []).append((bnode, True))
    skip = (
        {0, 1, 4, 7, 9}
        if b["duel"]
        else (
            {0, 5, 7}
            if game == 1
            else {0, 3, 8, 10, 11, 13, 14, 15} - ({15} if game == 3 else set())
        )
    )

    return edges, skip


def forecast(game, index, start, roll, codes=None, reverse=False, pattern=None):
    """Enumerate landings without rolling or advancing time. Preserve distinct junction choices."""
    b = board(game, index)
    if position(b, *start) is None or not 1 <= roll <= 30:
        raise ValueError("Invalid player position or roll")
    edges, skip = movement_graph(game, index, True, reverse, pattern)
    values = codes or [s["code"] & 255 for s in b["spaces"]]
    stops = {
        space: name for name, ids in landmarks(game, index).items() for space in ids
    }
    todo = [(start, roll, [], [], frozenset())]
    paths = []
    while todo and len(paths) < 96:
        node, remaining, path, forks, seen = todo.pop()
        space = position(b, *node)
        if (node, remaining) in seen:
            continue
        seen = seen | {(node, remaining)}
        path = path + [space]
        outgoing, _ = gate_exits(
            b,
            pattern,
            reverse,
            space,
            path[-2] if len(path) > 1 else None,
            edges.get(node, []),
        )
        if not remaining or not outgoing:
            paths.append(
                {
                    "space": space,
                    "tile": kind(game, values[space], b["duel"]),
                    "unspent": remaining,
                    "path": path,
                    "decisions": forks,
                    "passes": [[k, stops[k]] for k in path[1:] if k in stops],
                }
            )
            continue
        for target, conditional in outgoing:
            dest = position(b, *target)
            choice = []
            if len(outgoing) > 1 or conditional:
                choice = [{"at": space, "toward": dest, "conditional": conditional}]
            todo.append(
                (
                    target,
                    remaining - int(values[dest] not in skip),
                    path,
                    forks + choice,
                    seen,
                )
            )
    return {
        "roll": roll,
        "outcomes": paths,
        "truncated": bool(todo),
        "limits": "Walking estimates only. Nonzero unspent indicates an unresolved transfer. Check forced directions, gates and active events on screen.",
    }
