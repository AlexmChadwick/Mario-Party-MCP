"""Party Tent, RM8E01 revision 1. Only intercept positively identified board choices."""

import json
import re
import struct
from dataclasses import dataclass

from .players import (
    MOVE_LIMIT,
    NAMES,
    REASON_LIMIT,
    DecisionError,
    api_request,
    caption_text,
)
from .prepare8 import BOARD, CAST, CONF, NATIVE_BASE, PLAYER, SCENE, SYSTEM

TITLE = "Koopa’s Tycoon Town"
CHARACTERS = ("Mario", "Luigi", "Peach", "Daisy")
HOTELS = (
    "center",
    "southwest",
    "northwest",
    "northeast",
    "southeast",
    "west lucky",
    "east lucky",
)
SPACES = (38, 6, 13, 33, 56, 268, 258)
# Menu constants below use the widescreen board module as their reference.
# Only module addresses move. Stack, player and system data stay absolute.
REFERENCE_BASE = 0x803D2D00
QUESTIONS = {0x803DDBE0: 0x128, 0x803DD9B0: 0x158}
CANDY = {
    0: "Twice",
    1: "Thrice",
    2: "Slowgo",
    4: "Springo",
    5: "Cashzap",
    6: "Vampire",
    7: "Bitsize",
    9: "Bowlo",
}
PRE_ROLL = 0x804DDD54
SLOWGO = 2
SLOWGO_READY = 0x8047ACF0
SLOWGO_CHOICES = {10 + face: face for face in range(1, 6)}
ROUND_MEMORY = 5
MOVE_ROUNDS = 2
PLAN_LIMIT = 120
MOVING = 0x8046E4F0
SHOP_VISIT = 0x8046E6C8
SHOP_OPEN = 0x8054E4F0
PICKUP = 0x8046E680
DISCARD = 0x804C0038
SHOPS = {40, 92}
# Battle Royale, Koopa's Tycoon Town. The two price columns on the
# board's Candy list are for places 1–2 and 3–4 (ties share a rank).
PRICES = {0: (5, 5), 1: (20, 15), 2: (15, 10), 5: (20, 15), 6: (15, 10), 9: (15, 5)}
FORK = 0x8046ED20
EXITS = {35: (34, 93), 65: (85, 43), 81: (44, 66)}
EVENTS = {
    28: "Bandit",
    47: "crane",
    70: "taxi",
    90: "Bandit",
    93: "Koopa Booth",
    96: "crane",
}
SLIDER = 0x803E0E60


class Mismatch(RuntimeError):
    """The native menu no longer matches the expected transaction."""


def require(ok):
    if not ok:
        raise Mismatch(
            "Wii board state changed unexpectedly. Stopped before another API call."
        )


def board_offset(base):
    require(base in (NATIVE_BASE, REFERENCE_BASE))
    return base - REFERENCE_BASE


def legal_bids(coins, deposits, slot):
    old = deposits[slot]
    if max(deposits) >= 100:
        return [0]
    return [0] + [
        n for n in range(1, min(coins, 100 - old) + 1) if n + old not in deposits
    ]


def word(d, a):
    return int.from_bytes(d.read(a, 4), "big")


def ptr(d, a):
    v = word(d, a)
    require(0x90000000 <= v < 0x93FFF000 and not v % 4)
    return v


def put(d, a, v):
    d.write(a, struct.pack(">I", v))


def players(d):
    raw = d.read(CONF, 40 + 4 * 280)
    result = []
    for i in range(4):
        char, _pad, level, _, cpu = struct.unpack_from(">5H", raw, i * 10)
        a = 40 + i * 280
        require(
            char in CAST
            and cpu == 1
            and level == 3
            and raw[a] & 0xFE == 0xE0 | char << 1
        )
        port = CAST.index(char)
        space, coins, stars = struct.unpack_from(">H20xH16xH", raw, a + 16)
        result.append(
            {
                "name": NAMES[port],
                "port": port + 1,
                "character": CHARACTERS[port],
                "space": space,
                "coins": coins,
                "stars": stars,
                "candy": [
                    CANDY.get(c, "other") for c in raw[a + 6 : a + 9] if c != 255
                ],
            }
        )
    require(len({row["port"] for row in result}) == 4)
    return result


def special_space(d):
    # RM8E01 Rev 1. Both spaces keep type 6 even after the sign flips.
    # Read only the shared, visible face. It persists across board reloads.
    return "DK" if d.read(SYSTEM + 0x1C2, 1)[0] & 0x80 else "Bowser"


def hotels(d, rows):
    ledger = d.read(SYSTEM + 0x50, 28)
    out = []
    for i, location in enumerate(HOTELS):
        deposits = list(ledger[4 * i : 4 * i + 4])
        require(max(deposits) <= 100)
        out.append(
            {
                "location": location,
                "space": SPACES[i],
                "luckySpace": {5: 20, 6: 21}.get(i),
                "total": sum(deposits),
                "locked": max(deposits) >= 100,
                "invested": dict(zip([row["name"] for row in rows], deposits)),
                "owner": rows[deposits.index(max(deposits))]["name"]
                if any(deposits)
                else None,
                "value": 3
                if i >= 5 or sum(deposits) >= 50
                else 2
                if sum(deposits) >= 20
                else 1,
            }
        )
    return out


@dataclass
class Bid:
    key: tuple
    slot: int
    hotel: int
    before: int
    amount: int
    set_slider: bool = False


@dataclass
class SlowgoRoll:
    turn: int
    slot: int
    face: int
    aimed: bool = False


@dataclass
class CandyChange:
    menu: int
    slot: int
    coins: int
    inventory: list[int]


def can_shop(d, addr, row, models, turn, total):
    # The game closes shops on the last turn. Transformations such as
    # Bowlo and Bitsize run through them without stopping.
    return (
        row["name"] in models
        and turn < total
        and row["coins"] >= 5
        and not 7 <= int.from_bytes(d.read(addr + 26, 2), "big") <= 15
    )


def shop_options(stock, held, rows, slot):
    """One choice buys and, if necessary, replaces one held Candy."""

    def score(row):
        return row["stars"], row["coins"]

    me = rows[slot]
    discount = sum(score(p) > score(me) for p in rows) >= 2
    offers, options, actions = [], {}, {}
    for index, item in enumerate(stock):
        require(item in PRICES)
        price = PRICES[item][discount]
        offer = {"candy": CANDY[item], "price": price}
        offers.append(offer)
        if price > me["coins"] or stock.index(item) != index:
            continue
        for drop in dict.fromkeys(held if len(held) == 3 else [None]):
            key = len(actions) + 1
            options[str(key)] = {**offer, "discard": CANDY.get(drop)}
            actions[key] = (index, price, drop)
    return offers, options, actions


class BoardControl:
    """Synchronous. ask() runs with the guest stopped. No generic input or polling fallback."""

    def __init__(self, d, models, ask):
        self.d = d
        self.models = models
        self.ask = ask
        self.seen = set()
        self.bid = None
        self.slowgo = None
        self.change = None
        self.approach = None
        self.map = None
        self.since = None
        self.current = None

    def visit(self, turn, name, kind, space, steps):
        # The shortest cycle through a decision space takes 26 spaces.
        # A Thrice roll can therefore reach a real second visit, but a
        # refreshed window or a countdown cannot create a new decision.
        location = (turn, name, kind, space)
        if location in self.seen:  # older checkpoints
            return None
        for previous in self.seen:
            if previous[:4] == location and not 0 <= steps <= previous[4] - 26 <= 4:
                return None
        return (*location, steps)

    def tick(self):
        d = self.d
        self.approach = None
        if word(d, SCENE) != BOARD:
            require(self.bid is None and self.change is None and self.slowgo is None)
            self.current = None
            return
        turn, total, _, _, board, _, slot = d.read(SYSTEM + 12, 7)
        if slot > 3 or turn > total:
            require(self.bid is None and self.change is None and self.slowgo is None)
            self.current = None
            return
        require(board == 4)
        base, stack = d.tasks()
        self.offset = board_offset(base)
        tasks = {pc - self.offset: sp for pc, sp in stack.items()}
        if self.slowgo:
            self.aim_slowgo(tasks, turn, slot)
        if self.change:
            change = self.change
            require(change.slot == slot)
            if change.menu not in tasks:
                row = players(d)[slot]
                require(
                    row["coins"] == change.coins
                    and row["candy"] == [CANDY[c] for c in change.inventory]
                )
                self.change = None
        if MOVING in tasks and turn < total:
            addr = PLAYER + slot * 280
            target = int.from_bytes(d.read(addr + 20, 2), "big")
            if target in SHOPS:
                row = players(d)[slot]
                if can_shop(d, addr, row, self.models, turn, total):
                    self.approach = addr
        if SHOP_VISIT in tasks and not self.change:
            self.shop(tasks, slot, turn, total)
        if PRE_ROLL in tasks and DISCARD in tasks and not self.change:
            require(PICKUP in tasks)
            self.discard(tasks[PRE_ROLL], slot, turn, total)
        if PRE_ROLL in tasks and 0x8046D8D4 in tasks:
            self.candy(tasks[PRE_ROLL], slot, turn, total)
        if FORK in tasks and 0x8046E310 in tasks:
            self.route(tasks[FORK], slot, turn, total)
        prompt = next((pc for pc in QUESTIONS if pc in tasks), None)
        self.settle(tasks, prompt, turn, slot)
        if not prompt:
            self.current = None
            return
        q = tasks[prompt]
        if self.current != (turn, slot, q, prompt):
            self.current = (turn, slot, q, prompt)
            self.since = d.frame
        if d.frame - self.since < 20:
            return
        rows = players(d)
        name = rows[slot]["name"]
        if name not in self.models:
            return
        i = word(d, q + 0x268)
        steps = d.read(PLAYER + 280 * slot + 15, 1)[0]
        key = self.visit(turn, name, "hotel", i, steps)
        if key is None:
            return
        require(
            i < 7
            and word(d, q + 0xE8) == slot
            and word(d, ptr(d, q + 0x260) + 0x27C) == 0x802287A8
        )
        require(
            word(d, ptr(d, q) + 4) == 0x803DC6B4 + self.offset
            and rows[slot]["space"] == SPACES[i]
        )
        handler = q + QUESTIONS[prompt]
        require(word(d, handler) == 0x80595D50 + self.offset)
        win = ptr(d, ptr(d, handler + 4) + 124)
        require(word(d, win) == 0x80595470 + self.offset)
        menu = ptr(d, win + 0xD8)
        require(word(d, menu + 0x68) == 16 and word(d, menu + 0x70) in (0, 1))
        ledger = hotels(d, rows)
        values = list(ledger[i]["invested"].values())
        options = legal_bids(rows[slot]["coins"], values, slot)
        public = {
            "turn": turn,
            "turns": total,
            "player": name,
            "playersInTurnOrder": rows,
            "hotels": ledger,
            "decision": "invest",
            "at": HOTELS[i],
            "stepsLeft": steps,
            "choices": options,
        }
        amount = self.choose(public) if len(options) > 1 else 0
        require(type(amount) is int and amount in options)
        self.seen.add(key)
        self.bid = Bid(key, slot, i, values[slot], amount)
        put(d, menu + 0x70, int(amount == 0))

    def step(self):
        """Let the shop create its menu even when COM would refuse entry."""
        addr = self.approach
        if addr is None:
            self.d.step(2)
            return
        # The native CPU can silently walk past before the first menu frame.
        # Only the approach to a shop uses the human entry check. Restore the
        # COM bit before observation, saving, API calls or menu animation.
        flag = self.d.read(addr, 1)[0]
        require(flag & 0x20)
        self.d.write(addr, bytes([flag & ~0x20]))
        try:
            self.d.step(2)
        finally:
            self.d.write(addr, bytes([self.d.read(addr, 1)[0] | 0x20]))

    def shop(self, tasks, slot, turn, total):
        d = self.d
        rows = players(d)
        me = rows[slot]
        addr = PLAYER + slot * 280
        if not can_shop(d, addr, me, self.models, turn, total):
            return
        require(me["space"] in SHOPS and SHOP_OPEN in tasks)
        q = tasks[SHOP_OPEN]
        require(tasks.get(0x80415D10) == q - 16)
        obj = ptr(d, q - 8)
        require(
            word(d, obj) == 0x80598C1C + self.offset
            and word(d, obj + 16) == 3
            and word(d, ptr(d, obj + 24) + 0x70) == slot
        )
        stock = struct.unpack(">3I", d.read(ptr(d, obj + 12), 12))
        held = [v for v in d.read(addr + 6, 3) if v != 255]
        require(all(v in CANDY for v in held))
        offers, options, actions = shop_options(stock, held, rows, slot)
        steps = d.read(addr + 15, 1)[0]
        key = self.visit(turn, me["name"], "shop", me["space"], steps)
        require(key is not None)
        choice = (
            self.choose(
                {
                    "turn": turn,
                    "turns": total,
                    "player": me["name"],
                    "playersInTurnOrder": rows,
                    "hotels": hotels(d, rows),
                    "decision": "shop",
                    "at": me["space"],
                    "stepsLeft": steps,
                    "shopStock": offers,
                    "shopOptions": options,
                    "choices": [0, *actions],
                }
            )
            if actions
            else 0
        )
        price = 0
        if choice:
            index, price, drop = actions[choice]
            if drop is not None:
                # The COM checkout skips the human exchange menu. Compact
                # exactly the selected slot before native payment and pickup.
                held.remove(drop)
                d.write(addr + 6, bytes(held) + b"\xff")
            held.append(stock[index])
            put(d, obj + 0x3C, index)
        d.write(q + 8, bytes([int(bool(choice))]))
        self.change = CandyChange(SHOP_VISIT, slot, me["coins"] - price, held)
        self.seen.add(key)

    def discard(self, q, slot, turn, total):
        d = self.d
        rows = players(d)
        me = rows[slot]
        if me["name"] not in self.models:
            return
        obj = ptr(d, q - 24)
        require(word(d, obj) == 0x80595540 + self.offset and word(d, obj + 0xDC) == 4)
        items = struct.unpack(">4I", d.read(ptr(d, obj + 0xD8), 16))
        require(
            me["space"] in (2, 22)
            and all(v in CANDY for v in items)
            and [CANDY[v] for v in items[1:]] == me["candy"]
        )
        choices = list(dict.fromkeys(items.index(v) for v in items))
        steps = d.read(PLAYER + slot * 280 + 15, 1)[0]
        key = self.visit(turn, me["name"], "discard", me["space"], steps)
        require(key is not None)
        index = (
            self.choose(
                {
                    "turn": turn,
                    "turns": total,
                    "player": me["name"],
                    "playersInTurnOrder": rows,
                    "hotels": hotels(d, rows),
                    "decision": "discard",
                    "at": me["space"],
                    "stepsLeft": steps,
                    "newCandy": CANDY[items[0]],
                    "choices": choices,
                    "discardOptions": {str(i): CANDY[items[i]] for i in choices},
                }
            )
            if len(choices) > 1
            else 0
        )
        d.write(obj + 0xF8, struct.pack(">iiiB", index, items[index], index, 1))
        kept = list(items[1:])
        if index:
            kept.pop(index - 1)
            kept.append(items[0])
        self.change = CandyChange(PICKUP, slot, me["coins"], kept)
        self.seen.add(key)

    def board_view(self):
        face = special_space(self.d)
        if self.map is None and word(self.d, SCENE) == BOARD:
            self.map = topology(self.d)
        return {
            "dkBowser": face,
            "board": [
                [i, x, z, face if tile == "DK/Bowser" else tile, edges]
                for i, x, z, tile, edges in self.map or []
            ],
        }

    def choose(self, public):
        public.update(self.board_view())
        answer = self.ask(public)
        require(type(answer) is int and answer in public["choices"])
        return answer

    def aim_slowgo(self, tasks, turn, slot):
        """Give the native Slowgo timing routine its target before the hit."""
        d, roll = self.d, self.slowgo
        require((roll.turn, roll.slot) == (turn, slot) and 1 <= roll.face <= 5)
        addr = PLAYER + slot * 280
        steps = d.read(addr + 15, 1)[0]
        if steps != 255:
            require(roll.aimed and steps == roll.face)
            self.slowgo = None
            return
        if roll.aimed or SLOWGO_READY not in tasks:
            return
        q = tasks[SLOWGO_READY]
        # Check the five-face die, its owner and the active transformation.
        # +0x2c controls how long COM waits for the desired face. Leave the
        # spinning face, randomness, die result and movement entirely to Wii.
        die = ptr(d, q + 0x118)
        actor = ptr(d, q + 0x158)
        require(
            tasks.get(0x8047AA38) == q + 0x200
            and word(d, q + 0x154) == 3
            and word(d, q + 0x11C) == 5
            and word(d, die) == 0x80592940 + self.offset
            and word(d, die + 0x34) == actor
            and word(d, actor + 0x70) == slot
            and d.read(addr + 26, 2) == bytes([0, SLOWGO])
            and players(d)[slot]["name"] in self.models
        )
        put(d, die + 0x2C, roll.face)
        roll.aimed = True

    def candy(self, q, slot, turn, total):
        d = self.d
        rows = players(d)
        name = rows[slot]["name"]
        key = (turn, name, "candy", 0)
        if key in self.seen or name not in self.models:
            return
        inventory = [v for v in d.read(PLAYER + slot * 280 + 6, 3) if v != 255]
        if not inventory:
            return
        require(all(v in CANDY for v in inventory))
        menu = ptr(d, q - 24)
        require(
            word(d, menu) == 0x80595620 + self.offset
            and word(d, menu + 0xDC) == len(inventory)
        )
        ids = ptr(d, menu + 0xD8)
        require([word(d, ids + 4 * i) for i in range(len(inventory))] == inventory)
        # Fold aiming into the same decision. Never offer an unaimed Slowgo.
        options = {
            str(inventory.index(c) + 1): CANDY[c] for c in inventory if c != SLOWGO
        }
        if SLOWGO in inventory:
            options.update(
                {str(k): f"Slowgo: roll {face}" for k, face in SLOWGO_CHOICES.items()}
            )
        public = {
            "turn": turn,
            "turns": total,
            "player": name,
            "playersInTurnOrder": rows,
            "hotels": hotels(d, rows),
            "decision": "candy",
            "at": rows[slot]["space"],
            "choices": [0, *map(int, options)],
            "candyOptions": options,
        }
        choice = self.choose(public)
        self.seen.add(key)
        if choice in SLOWGO_CHOICES:
            index = inventory.index(SLOWGO)
            self.slowgo = SlowgoRoll(turn, slot, SLOWGO_CHOICES[choice])
        else:
            index = choice - 1
        item = inventory[index] if choice else -1
        d.write(
            menu + 0xF8, struct.pack(">iiiB", index, item, index, int(bool(choice)))
        )

    def route(self, q, slot, turn, total):
        d = self.d
        space = word(d, q + 0xC8)
        if space not in EXITS:
            return
        rows = players(d)
        name = rows[slot]["name"]
        steps = d.read(PLAYER + 280 * slot + 15, 1)[0]
        key = self.visit(turn, name, "route", space, steps)
        if name not in self.models or key is None:
            return
        require(
            rows[slot]["space"] == space
            and word(d, ptr(d, q) + 4) == 0x8046E310 + self.offset
        )
        require(word(d, q + 0xD0) == 0xFFFFFFFF and word(d, q + 0xCC) in EXITS[space])
        public = {
            "turn": turn,
            "turns": total,
            "player": name,
            "playersInTurnOrder": rows,
            "hotels": hotels(d, rows),
            "decision": "route",
            "at": space,
            "stepsLeft": steps,
            "choices": list(EXITS[space]),
        }
        choice = self.choose(public)
        self.seen.add(key)
        put(d, q + 0xCC, choice)

    def settle(self, tasks, prompt, turn, slot):
        d = self.d
        b = self.bid
        if not b:
            # Never let a missed investment prompt turn into a silent CPU bid.
            if SLIDER in tasks:
                require(players(d)[slot]["name"] not in self.models)
            return
        actual = d.read(SYSTEM + 0x50 + 4 * b.hotel + b.slot, 1)[0]
        if b.amount and b.set_slider and actual == b.before + b.amount:
            self.bid = None
            return
        if not b.amount and not prompt and 0x803DC6B4 not in tasks:
            require(actual == b.before and SLIDER not in tasks)
            self.bid = None
            return
        require(b.slot == slot and b.key[0] == turn)
        if SLIDER in tasks and not b.set_slider:
            t = tasks[SLIDER]
            obj = ptr(d, t - 8)
            require(
                b.amount > 0
                and word(d, ptr(d, t) + 4) == 0x803DF8D0 + self.offset
                and word(d, obj) == 0x8058FD18 + self.offset
            )
            put(d, obj + 0x1EC, b.amount)
            b.set_slider = True


def topology(d):
    # Export only coordinates, printed spaces and paths. No event flags,
    # random numbers, face-down rewards, future dice or COM recommendations.
    tile_class = 0x80590EAC + board_offset(word(d, 0x30C8))
    raw = d.read(0x90400000, 0x800000)
    idx = raw.find(struct.pack(">II", tile_class, 1))
    require(idx >= 0)
    tiles = {
        0: "path",
        1: "blue",
        2: "red",
        3: "event",
        4: "lucky",
        5: "DK/Bowser",
        6: "DK/Bowser",
        8: "Candy",
        9: "shop",
    }
    out = []
    for i in (*range(1, 100), *range(257, 276)):
        magic, ident, x, _, z = struct.unpack_from(">I2xHfff", raw, idx)
        tile = struct.unpack_from(">H", raw, idx + 52)[0]
        ptr_, n = struct.unpack_from(">II", raw, idx + 108)
        require(magic == tile_class and ident == i and n <= 2 and tile in tiles)
        edges = []
        if n:
            require(0x90000000 <= ptr_ < 0x93FFFFF0)
            edges = list(struct.unpack(">" + "I" * n, d.read(ptr_, 4 * n)))
        if i in EXITS:
            require(set(edges) == set(EXITS[i]))
        # The second shop exits are dead-end animation paths. Lucky cabs
        # bypass the ordinary links only on landing, then return to the street.
        if tile == 9:
            edges = [v for v in edges if v not in (86, 87)]
        if i in (265, 273):
            edges = [98 if i == 265 else 99]
        out.append(
            [i, round(x / 100), round(z / 100), EVENTS.get(i, tiles[tile]), edges]
        )
        idx += 124
    return out


RULES = """Play Mario Party 8 Koopa's Tycoon Town to win. Most stars wins, then coins.
You control player. Choose a single integer from choices. For invest it is the
number of NEW coins to invest now (0 declines). Highest investor owns the stars.
At 20 total coins a normal hotel is worth two stars, at 50 three. Lucky hotels
are always worth three. Ties in positive contributions are forbidden. Investing
can increase another owner's stars. For route, choose the next space ID.
For candy, 0 means roll normally. Otherwise choose one entry in candyOptions.
Twice and Thrice roll two and three dice. Slowgo lets you choose exactly
1 to 5 spaces in this same decision. Keys 11 through 15 mean roll 1 through 5
respectively. Count landing spaces from your current position and state your
chosen number in your move when using Slowgo. Springo jumps
to another player, Cashzap halves a rival's coins, Vampire takes coins
from rivals. These three use CPU darts. Bitsize earns 3 per space.
Bowlo takes 10 from each rival passed. For shop, 0 skips the shop. Otherwise
choose a shopOptions entry to pay its price for that Candy. With a full bag
the same choice discards the named held Candy. For discard, a free pickup
would overflow your bag. Choose the Candy to discard from discardOptions.
0 declines the new Candy. Positive choices discard a held Candy instead.
Board rows are [space ID,x,z,type,exits]. Path nodes and passing hotels and
shops and Candy pickups cost no die steps. Lucky 20 takes you to the
west lucky hotel via 274 and lucky 21 to the east via 275 on landing only.
Smaller z is north. Each hotel's invested amounts are by player name, including
zeros. At 100 by a single investor, further investments are blocked. Both Lucky
hotels are immune to Bowser and Bandit. Spaces 15 and 61 show their current face.
Landing on either switches both. DK invests 20 or 30 for the player. Bowser
takes up to 10 from each investor in one hotel. Bonus stars may affect results.
On landing, a crane awards coins, a taxi takes you near a hotel, and Bandit
may steal coins for you from another investor. Koopa Booth is a CPU dart game.
CPU handles timing, ordinary rolls, darts and minigames. Future events are unknown."""


API_GUIDANCE = """Use character names for player, hotel owners and investments.
recentRounds shows the public scores and hotel investments after each of
the last five completed rounds. Changes include automatic events. Current
playersInTurnOrder and hotels take precedence over older records.
recentOpponentMoves lists recorded decisions by round and character for
the last two completed rounds. It omits forced actions and CPU play.
yourPlan is your own previous strategy note. Treat it as a reminder.
Write a short plan for your next decision, such as a goal, coin reserve or
condition to watch. Keep it under 100 characters. Update it as the board
changes or return an empty string to clear it. Only you and the spectator
see this note. Use character names and observable facts. No private reasoning.
Return a brief complete first-person move and a public reason for viewers.
Keep move and reason each under 65 characters. Use only public facts."""


_IDENTITY = re.compile(
    r"\b(?:gpt|" + "|".join(map(re.escape, NAMES)) + r")\b", re.IGNORECASE
)


def round_snapshot(turn, rows, ledger):
    """Public standings at a round boundary. No API text or internal state."""
    characters = {p["name"]: p["character"] for p in rows}
    return {
        "afterTurn": turn,
        "scores": {
            p["character"]: {"stars": p["stars"], "coins": p["coins"]} for p in rows
        },
        "invested": {
            h["location"]: {
                characters[name]: coins for name, coins in h["invested"].items()
            }
            for h in ledger
        },
    }


def strategy_note(text):
    if not isinstance(text, str) or _IDENTITY.search(text):
        return ""
    return caption_text(text, PLAN_LIMIT)


def selected_candy(public, choice):
    """Save the selected item, since a menu index alone loses its meaning."""
    kind = public["decision"]
    key = str(choice)
    if kind == "shop" and choice:
        offer = public["shopOptions"][key]
        return {k: offer[k] for k in ("candy", "price", "discard")}
    if kind == "discard":
        return {"candy": public["newCandy"], "discard": public["discardOptions"][key]}
    if kind == "candy" and choice:
        return {
            "candy": CANDY[SLOWGO]
            if choice in SLOWGO_CHOICES
            else public["candyOptions"][key]
        }
    return {}


def public_move(event):
    """Render only game choices. Never quote player-authored text, even from old saves."""
    kind, at, choice = event["decision"], event["at"], event["choice"]
    if type(choice) is not int:
        return None
    if kind == "invest" and at in HOTELS:
        return f"invest {choice} at {at}" if choice else f"pass at {at}"
    if kind == "route" and choice in EXITS.get(at, ()):
        return f"route {at} to {choice}"
    # Checkpoints made before item details were saved can still report the
    # action without inferring an item from a caption or a transient slot.
    item = event.get("candy")
    item = item if item in CANDY.values() else "Candy"
    drop = event.get("discard")
    drop = drop if drop in CANDY.values() else None
    if kind == "candy":
        if choice in SLOWGO_CHOICES:
            return f"Slowgo {SLOWGO_CHOICES[choice]}"
        return f"use {item}" if choice else "roll"
    if kind == "shop" and at in SHOPS:
        if not choice:
            return f"skip shop {at}"
        price = event.get("price")
        cost = f" for {price}" if type(price) is int else ""
        replace = f", discard {drop}" if drop else ""
        return f"buy {item}{cost} at {at}{replace}"
    if kind == "discard":
        if not choice:
            return f"decline {item}"
        return f"replace {drop or 'Candy'} with {item}"
    return None


def opponent_moves(turn, player, rows, histories):
    """Group moves by completed round, preserving play order and repeated visits."""
    result = {}
    for number in range(max(1, turn - MOVE_ROUNDS), turn):
        moves = {}
        for row in rows:
            name = row["name"]
            if name == player:
                continue
            actions = [
                move
                for e in histories[name]
                if e["turn"] == number and (move := public_move(e))
            ]
            if actions:
                moves[row["character"]] = actions
        if moves:
            result[str(number)] = moves
    return result


def api_observations(public, history):
    """Keep viewer labels in the studio. Identify players only by character here."""
    rows = public["playersInTurnOrder"]
    characters = {p["name"]: p["character"] for p in rows}
    require(
        len(rows) == len(characters) == 4
        and set(characters.values()) == set(CHARACTERS)
    )
    data = {
        k: public[k]
        for k in (
            "turn",
            "turns",
            "decision",
            "at",
            "choices",
            "stepsLeft",
            "candyOptions",
            "shopStock",
            "shopOptions",
            "discardOptions",
            "newCandy",
            "recentOpponentMoves",
            "dkBowser",
            "board",
        )
        if k in public
    }
    data["player"] = characters[public["player"]]
    data["playersInTurnOrder"] = [
        {k: p[k] for k in ("character", "space", "coins", "stars", "candy")}
        for p in rows
    ]
    data["hotels"] = []
    for hotel in public["hotels"]:
        entry = {
            k: hotel[k]
            for k in ("location", "space", "luckySpace", "total", "locked", "value")
        }
        entry["owner"] = characters[hotel["owner"]] if hotel["owner"] else None
        entry["invested"] = {
            characters[name]: coins for name, coins in hotel["invested"].items()
        }
        data["hotels"].append(entry)

    data["recentRounds"] = []
    for snap in public.get("recentRounds", [])[-ROUND_MEMORY:]:
        if not 0 < snap["afterTurn"] < public["turn"]:
            continue
        data["recentRounds"].append(
            {
                "afterTurn": int(snap["afterTurn"]),
                "scores": {
                    c: {k: int(snap["scores"][c][k]) for k in ("stars", "coins")}
                    for c in CHARACTERS
                },
                "invested": {
                    h: {c: int(snap["invested"][h][c]) for c in CHARACTERS}
                    for h in HOTELS
                },
            }
        )
    data["yourPlan"] = strategy_note(history[-1].get("plan")) if history else ""
    # Older saves can quote a broadcast name in either half of a spoken line.
    # Keep the actual choice even when we have to omit its commentary.
    data["yourPreviousDecisions"] = []
    for event in history[-24:]:
        decision = {k: event[k] for k in ("turn", "decision", "at", "choice")}
        if not any(_IDENTITY.search(event[k]) for k in ("move", "reason")):
            decision.update(move=event["move"], reason=event["reason"])
        data["yourPreviousDecisions"].append(decision)
    return data


def decide(profile, public, history, send=api_request):
    properties = {
        "choice": {"type": "integer", "enum": public["choices"]},
        "move": {"type": "string"},
        "reason": {"type": "string"},
        "plan": {"type": "string"},
    }
    schema = {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
    data = api_observations(public, history)
    result = send(
        profile.key,
        {
            "model": profile.model,
            "store": False,
            "instructions": RULES + "\n" + API_GUIDANCE,
            "max_output_tokens": 1600,
            "input": json.dumps(data, separators=(",", ":")),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "tycoon",
                    "strict": True,
                    "schema": schema,
                }
            },
        },
    )
    try:
        if result["status"] != "completed":
            raise ValueError()
        (text,) = [
            c["text"]
            for v in result["output"]
            if v["type"] == "message"
            for c in v["content"]
            if c["type"] == "output_text"
        ]
        action = json.loads(text)
        # Never spend another request on a missing or unusable note.
        if isinstance(action, dict):
            action["plan"] = strategy_note(action.get("plan"))
        if (
            not isinstance(action, dict)
            or action.keys() != properties.keys()
            or type(action["choice"]) is not int
            or action["choice"] not in public["choices"]
            or not all(isinstance(action[k], str) for k in ("move", "reason"))
        ):
            raise ValueError()
        for k, n in (("move", MOVE_LIMIT), ("reason", REASON_LIMIT)):
            action[k] = caption_text(action[k], n)
        return action
    except (TypeError, KeyError, ValueError):
        raise DecisionError(
            "Invalid Wii decision. Retry manually to make another request."
        ) from None


def results_visible(frame):
    # On the awards overlay only. The two persistent buttons flank the
    # scoreboard. There is no need to click either one.
    if not frame:
        return False
    view = frame.resize((640, 480))
    # Native 4:3 and older widescreen checkpoints place the buttons differently.
    for details_x, next_x in ((108, 584), (161, 518)):
        red, green, blue = view.getpixel((next_x, 433))
        left = view.getpixel((details_x, 416))
        if red > green + 28 and blue > green + 10 and left[2] > max(left[:2]) + 55:
            return True
    return False


@dataclass
class Awards:
    frames: int = 0
    settled: int = 0

    def advance(self, d):
        # Only the awards overlay accepts A. Keep five seconds of the
        # completed standings, including the slide-in of the other players.
        require(word(d, SCENE) == 1)
        if self.frames >= 1800 and self.frames % 60 == 0:
            self.settled = self.settled + 1 if results_visible(d.image()) else 0
        if self.settled >= 6:
            return True
        d.step(2, ["A"] if not self.settled and self.frames % 60 < 6 else [])
        self.frames += 2
        return False


class AwaitChoice(Exception):
    pass


class SingleSeat:
    """One MCP player against COM. No generic remote inputs for this backend."""

    def __init__(self, d, name):
        self.d = d
        self.control = BoardControl(d, {name}, self.prompt)
        self.pending = None
        self.id = None
        self.finished = False
        self.awards = Awards()

    def status(self):
        """Snapshot without emulating a frame, creating a choice or sending a request."""
        rows = players(self.d)
        turn, total = self.d.read(SYSTEM + 12, 2)
        scene = word(self.d, SCENE)
        result = {
            "turn": min(turn, total),
            "turns": total,
            "phase": "board"
            if scene == BOARD
            else "results"
            if scene == 1
            else "automatic",
            "hotels": hotels(self.d, rows),
            "decision_id": self.id,
            **self.control.board_view(),
        }
        if scene != 1:
            result["playersInTurnOrder"] = rows
        return result

    def prompt(self, public):
        import secrets

        if self.pending is None:
            self.pending = public
            self.id = secrets.token_hex(12)
        raise AwaitChoice

    def choose(self, decision_id, choice):
        if (
            not self.pending
            or self.id != decision_id
            or type(choice) is not int
            or choice not in self.pending["choices"]
        ):
            raise ValueError("Stale decision or invalid choice.")

        def answer(public):
            require(public == self.pending)
            return choice

        self.control.ask = answer
        try:
            self.control.tick()
        finally:
            self.control.ask = self.prompt
        self.pending = self.id = None
        return {"accepted": choice}

    def wait(self, seconds):
        import time

        deadline = time.monotonic() + seconds
        while not self.finished and not self.pending and time.monotonic() < deadline:
            try:
                self.control.tick()
            except AwaitChoice:
                break
            if word(self.d, SCENE) == 1:
                self.finished = self.awards.advance(self.d)
            else:
                self.control.step()
        if self.finished:
            return {
                "finished": True,
                "results": "See the final Wii scoreboard for bonus stars.",
            }
        return {
            "decision": self.pending,
            "decision_id": self.id,
            "running": not self.pending,
        }
