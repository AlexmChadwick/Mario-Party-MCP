"""Game-aware observations at an exact emulated frame."""

import struct

from .activities import ACTIVITIES
from .events import landmarks
from .maps import (
    BRANCHES,
    NOTES,
    board,
    kind,
    links,
    locations,
    movement_graph,
    position,
    routes,
    transfers,
)
from .woods import Woods, gate_exits, player_pattern, read_signs

CHARACTERS = [
    "Mario",
    "Luigi",
    "Peach",
    "Yoshi",
    "Wario",
    "Donkey Kong",
    "Waluigi",
    "Daisy",
]
ITEMS = {
    1: [],
    2: [
        "Mushroom",
        "Skeleton Key",
        "Plunder Chest",
        "Bowser Bomb",
        "Dueling Glove",
        "Warp Block",
        "Golden Mushroom",
        "Boo Bell",
        "Bowser Suit",
        "Magic Lamp",
    ],
    3: [
        "Mushroom",
        "Skeleton Key",
        "Poison Mushroom",
        "Reverse Mushroom",
        "Cellular Shopper",
        "Warp Block",
        "Plunder Chest",
        "Bowser Phone",
        "Dueling Glove",
        "Lucky Lamp",
        "Golden Mushroom",
        "Boo Bell",
        "Boo Repellent",
        "Bowser Suit",
        "Magic Lamp",
        "Koopa Kard",
        "Barter Box",
        "Lucky Charm",
        "Wacky Watch",
    ],
}
PARTNERS = [
    "Koopa Troopa",
    "Goomba",
    "Toad",
    "Bob-omb",
    "Boo",
    "Whomp",
    "Snifit",
    "Piranha Plant",
    "Chain Chomp",
    "Thwomp",
    "Mr. Blizzard",
    "Baby Bowser",
]
# Current movement in the main board loop. These counters decrease on
# counted spaces and stay constant across junctions and pass-by events.
WALK_COUNT = {1: 0xF3FF0, 2: 0x100028, 3: 0xD41C0}
INTRO = {1: 0x62, 2: 0x55, 3: 0x53}
RESULT = {1: {0x7B, 0x7C}, 2: {0x6F, 0x70}, 3: set(range(0x71, 0x75))}


def label(names, n):
    return names[n] if 0 <= n < len(names) else f"unknown_{n}"


def phase(s):
    scene = s.scene()
    if scene in s.layout.boards:
        return "board"
    if scene in s.layout.instructions:
        return "instructions"
    if scene in s.layout.minigames and (s.game != 1 or scene or s.player() is not None):
        return "minigame"
    if scene in RESULT[s.game]:
        return "results"
    if scene in (INTRO[s.game], 0x64 if s.game == 3 else -1):
        return "introduction"
    if scene in ({1: {0x35}, 2: {0x3D}, 3: {0x47, 0x5A}}[s.game]):
        return "transition"
    if (s.game == 1 and (0x44 <= scene <= 0x5F or scene == 0x65)) or (
        s.game == 3 and scene in (0x50, 0x51, 0x52)
    ):
        return "board_event"
    return "menu_or_other"


def player(s, b, i):
    e, g = s.e, s.game
    p = s.layout.players + i * s.layout.stride
    u = lambda n: e.u8(p + n)
    h = lambda n: e.s16(p + n)
    chain, offset = (
        (u(15), u(16)) if g == 3 else (h(14), h(16)) if g == 1 else (h(16), h(18))
    )
    items = [] if g == 1 else [u(25)] if g == 2 else [u(24), u(25), u(26)]
    result = {
        "slot": i,
        "character": label(CHARACTERS, u(s.port + 1)),
        "port": u(s.port) + 1,
        "cpu": bool(u(s.flag) & 1),
        "difficulty": u(1),
        "team": u(0),
        "coins": h(10 if g == 3 else 8),
        "chain": chain,
        "offset": offset,
        "space": position(b, chain, offset),
    }
    if g == 3:
        result["reverse"] = bool(u(23) & 1)
        result["previousSpace"] = position(b, u(21), u(22))
    if b["duel"]:
        result["hearts"] = u(14)
        for side, name in enumerate(("front", "back")):
            if u(52 + side) != 255:
                result[name] = {
                    "partner": label(PARTNERS, u(52 + side)),
                    "hp": u(46 + side),
                    "salary": u(48 + side),
                    "attack": u(50 + side),
                    "boost": u(44 + side),
                }
        return result
    result.update(
        stars=u(14) if g == 3 else h(12 if g == 1 else 14),
        items=[label(ITEMS[g], v) for v in items if v != 255],
    )
    if g == 1:
        result["poisoned"] = bool(u(22))
    if g == 3:
        result["reverseMushroom"] = bool(u(23) & 128)
    return result


def live_codes(s, b):
    if s.scene() != s.layout.boards[b["index"]]:
        return None
    start = 0x1050A0 if b["duel"] else s.layout.spaces
    stride = 32 if s.game == 1 else 36
    count = len(b["spaces"])
    ptr = s.e.u32(start + (8 if s.game == 1 else 4)) - 0x80000000
    if s.e.u16(start) != count or not 0 < ptr < 4194304 - stride * count:
        return None
    codes = [s.e.u8(ptr + stride * i + 1) for i in range(count)]
    if (
        max(codes) > 20
        or sum(a == (sp["code"] & 255) for a, sp in zip(codes, b["spaces"]))
        < count * 0.6
    ):
        return None
    return codes


def verify_map(s, b):
    """Compare all coordinates and chain entries to the live board, independent of tile changes."""
    e, g = s.e, s.game
    header = 0x1050A0 if b["duel"] else s.layout.spaces
    first = g == 1
    spaces = e.u32(header + (8 if first else 4)) - 0x80000000
    chains = e.u32(header + (16 if first else 8)) - 0x80000000
    count = e.u16(header + (4 if first else 2))
    stride = 32 if first else 36
    if (
        count != len(b["chains"])
        or e.u16(header) != len(b["spaces"])
        or not 0 < chains <= 4194304 - count * 8
        or not 0 < spaces <= 4194304 - len(b["spaces"]) * stride
    ):
        return {"verified": False}
    scale = {1: 5, 2: 5 / 12, 3: 0.5}[g]
    mismatches = []
    for i, space in enumerate(b["spaces"]):
        ptr = spaces + stride * i + (4 if first else 8)
        raw = struct.unpack(
            ">fff", struct.pack(">III", *(e.u32(ptr + 4 * j) for j in range(3)))
        )
        if not all(
            abs(expected * scale - found) < 0.04
            for expected, found in zip(space["xyz"], raw)
        ):
            mismatches.append(i)
    changed = []
    for i, chain in enumerate(b["chains"]):
        addr = chains + 8 * i
        ptr = e.u32(addr + 4) - 0x80000000
        if (
            e.u16(addr) != len(chain)
            or not 0 < ptr <= 4194304 - 2 * len(chain)
            or any(e.u16(ptr + 2 * j) != sid for j, sid in enumerate(chain))
        ):
            changed.append(i)
    return {
        "verified": not (mismatches or changed),
        "coordinatesChecked": len(b["spaces"]),
        "chainsChecked": count,
        "coordinateDifferences": mismatches,
        "chainDifferences": changed,
    }


def star_info(s, b, codes):
    g, index = s.game, b["index"]
    live = [i for i, c in enumerate(codes or []) if c == (5 if g == 1 else 14)]
    data = {"live": live, "targets": []}
    if g == 1 and index in (1, 2, 5, 7):
        if index == 1:
            data["targets"] = locations(g, index)
        elif index == 5:
            # The tower is a pass-by event. Swapping sellers toggles this halfword
            # without changing the space type.
            seller = s.e.u16(0xED154)
            data["tower"] = {0: "Toad", 1: "Bowser"}.get(seller, "unknown")
            data["targets"] = locations(g, index) if seller == 0 else []
            data["checkScreen"] = "A tower visit or Happening can swap the seller."
        elif index == 7:
            data["targets"] = live
        else:
            data["checkScreen"] = "Confirm Toad versus Bowser before committing."
            data["targets"] = live
        return data
    # Only the markers on the map are public. In Spiny Desert both look
    # alike. Never resolve the seller from the shuffled order or route to it.
    if (g, index) == (3, 2):
        data["checkScreen"] = "One of the two markers is a mirage. Both are unverified."
    else:
        data["targets"] = live
    return data


def transfer_pattern(s, b):
    if s.game == 3 and b["index"] == 3 and s.scene() == s.layout.boards[3]:
        return read_signs(s)
    # Cannon direction can be seen on the board. A warp destination
    # cannot be known before taking the gate.
    if s.game == 1 and b["index"] == 3 and s.scene() == s.layout.boards[3]:
        direction = s.e.u16(0xED172)
        if direction in (0, 1):
            return direction
    return None


def horror_clock(e):
    # The board advances a four-state counter. Events can also force a change.
    tick = e.u16(0xF8CE4)
    if tick >= 4:
        return None
    return {
        "phase": "day" if tick < 2 else "night",
        "turnsUntilNormalChange": 2 - tick % 2,
        "bigBooAwake": tick >= 2,
    }


def movement(e, game, active, duel=False):
    if not 0 <= active < (2 if duel else 4):
        return {}
    count = e.u32(WALK_COUNT[game])
    if count > 30:
        return {}
    return {"movementCounter": count}


def summary(s, board_index=None):
    g, e, l = s.game, s.e, s.layout
    scene = s.scene()
    mode = phase(s)
    info = {
        "game": g,
        "frame": e.frame,
        "scene": hex(scene),
        "phase": mode,
        "controller": "master_cpu" if s.original is not None else "ai",
        "delegationRemaining": s.lease,
        "events": s.history[-6:],
    }
    if s.action:
        info["activity"] = s.action
    if mode in ("minigame", "board_event"):
        info["activity"] = ACTIVITIES[g].get(
            scene, "Minigame" if mode == "minigame" else "Board event"
        )
    if scene in l.boards:
        board_index = l.boards.index(scene)
    if board_index is None or mode == "menu_or_other":
        info["guidance"] = (
            "Use the frame to navigate with A, B, Start and the analog stick."
        )
        return info
    b = board(g, board_index)
    a = l.system
    total, turn, current = {1: (7, 9, 29), 2: (7, 9, 31), 3: (2, 3, 15)}[g]
    codes = live_codes(s, b)
    pattern = transfer_pattern(s, b)
    players = [player(s, b, i) for i in range(2 if b["duel"] else 4)]
    active = e.u8(a + current)
    port = s.owner() + 1 if hasattr(s, "names") else 1
    if hasattr(s, "names"):
        for p in players:
            if 1 <= p["port"] <= 4:
                p["name"] = s.names[p["port"] - 1]
    own = next((p for p in players if p["port"] == port), None)
    info.update(
        board=b["name"],
        index=board_index,
        duel=b["duel"],
        turn=e.u8(a + turn),
        turns=e.u8(a + total),
        activeSlot=active if active < len(players) else None,
        aiSlot=own["slot"] if own else None,
        players=players,
        strategy=NOTES[g][board_index],
        landmarks=landmarks(g, board_index),
        transfers=transfers(g, board_index, pattern),
        turnsRemainingIncludingCurrent=max(0, e.u8(a + total) - e.u8(a + turn) + 1),
        liveMap=codes is not None,
    )
    if codes and isinstance(pattern, Woods):
        info["woodyWoods"] = pattern.public()
    if codes:
        info.update(movement(e, g, active, b["duel"]))
        info["changedSpaces"] = {
            i: kind(g, c, b["duel"])
            for i, c in enumerate(codes)
            if c != (b["spaces"][i]["code"] & 255)
        }
    if not b["duel"]:
        star = star_info(s, b, codes)
        info["star"] = star
        info["standings"] = [
            p["slot"] for p in sorted(players, key=lambda p: (-p["stars"], -p["coins"]))
        ]
        if g >= 2:
            info["bankCoins"] = e.u16(0xF8D1E if g == 2 else 0xCD0B4)
        if (g, board_index) == (2, 2) and codes:
            info["horrorClock"] = horror_clock(e)
        if g == 3 and codes and board_index == 5:
            bridge = e.s16(a + 62)
            info["island"] = {
                "countdown": e.s16(a + 64),
                "bridgeEntrance": {0: 116, 1: 151}.get(bridge),
                "changingTiles": {
                    tile: kind(g, codes[tile])
                    for tile in (
                        32,
                        35,
                        36,
                        37,
                        38,
                        39,
                        40,
                        41,
                        42,
                        43,
                        45,
                        46,
                        47,
                        48,
                        49,
                        50,
                        51,
                    )
                },
            }
        if len(star["targets"]) == 1 and mode == "board":
            for p in players:
                if p["space"] is None:
                    continue
                path = routes(
                    g,
                    board_index,
                    (p["chain"], p["offset"]),
                    star["targets"][0],
                    codes,
                    reverse=p.get("reverse", False),
                    pattern=player_pattern(pattern, p),
                )["paths"]
                p["estimatedToStar"] = path[0]["estimatedRoll"] if path else None
                if p is own:
                    info["starRoutes"] = path[:3]
    if own and own["space"] is not None:
        pattern = player_pattern(pattern, own)
        chain = b["chains"][own["chain"]]
        edges, _ = movement_graph(
            g, board_index, True, own.get("reverse", False), pattern
        )
        node = own["chain"], own["offset"]
        upcoming = []
        prev = None
        for _ in range(12):
            outgoing, _ = gate_exits(
                b,
                pattern,
                own.get("reverse", False),
                position(b, *node),
                prev,
                edges.get(node, []),
            )
            prev = position(b, *node)
            if len(outgoing) != 1 or outgoing[0][1]:
                break
            node = outgoing[0][0]
            upcoming.append(position(b, *node))
        info["ahead"] = [
            [k, kind(g, codes[k], b["duel"]) if codes else b["spaces"][k]["type"]]
            for k in upcoming
        ]
        conditional, targets = list(links(g, board_index, pattern))[own["chain"]]
        info["eventBranches"] = [
            {
                "at": position(b, *src),
                "additionalExits": [position(b, *dest) for dest in dests],
            }
            for src, dests in BRANCHES.get((g, board_index), {}).items()
            if src[0] == own["chain"] and src[1] >= own["offset"]
        ]
        info["chainEnd"] = {
            "space": chain[-1],
            "conditional": conditional,
            "exits": [position(b, *v) for v in targets],
        }
    info["guidance"] = (
        "Use the image for the current prompt. Slots, spaces and chains are zero-based. Route estimates assume forward movement unless reversed and can include conditional exits. Check gates, jumps, tolls, target changes and bonus settings on screen."
    )
    return info
