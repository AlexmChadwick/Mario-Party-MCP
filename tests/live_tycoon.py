"""Exercise the real Wii controller with scripted replies and no API calls.

Run from the project root with .venv/bin/python tests/live_tycoon.py.
--turns 50 runs a full-length soak. --darts runs isolated inventory fixtures.
"""

import argparse
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from party.dolphin import Dolphin
from party.players import NAMES
from party.prepare8 import BOARD, PLAYER, SCENE, SYSTEM, start
from party.tycoon import CANDY, Awards, BoardControl, SingleSeat, players, word


def opening(d):
    start(d, 20)
    while d.read(SYSTEM + 18, 1) != bytes([0]):
        assert d.frame < 8000
        d.step(2)
    state = Path(d.directory.name) / "preroll.sav"
    d.save_file(state)
    return state


def events(d):
    """Test fixtures only. Place a player one step before each event."""
    state = opening(d)

    def run(slot, space, route=None):
        addr = PLAYER + slot * 280
        d.write(addr + 16, struct.pack(">3H", space, space, space))
        calls = []

        def choose(p):
            calls.append((p["decision"], p["at"]))
            assert p["decision"] == "route" and route in p["choices"]
            return route

        control = BoardControl(d, NAMES, choose)
        for _ in range(4500):
            if d.read(SYSTEM + 18, 1)[0] != slot:
                break
            steps, at = struct.unpack(">BH", d.read(addr + 15, 3))
            if 1 < steps <= 10 and at == space:
                d.write(addr + 15, b"\x01")
            control.tick()
            control.step()
        else:
            raise AssertionError("Event failed to finish")
        reached = int.from_bytes(d.read(addr + 16, 2), "big")
        print(
            "Start", space, "seat", slot, "reached", reached, "calls", calls, flush=True
        )
        if space in (16, 74, 35):
            assert reached == {16: 15, 74: 61, 35: 93}[space]
        assert calls == ([("route", 35)] if route else [])

    # A genuine fork decision before the booth and zero timing inputs inside it.
    run(0, 35, 93)
    # Both signs must flip on each landing, including a reload of the cached map.
    d.load_file(state)
    d.step(4)
    seat = SingleSeat(d, "Astra")
    for slot, expected in enumerate(["DK", "Bowser", "DK"]):
        snap = seat.status()
        assert snap["dkBowser"] == expected
        assert [row[3] for row in snap["board"] if row[0] in (15, 61)] == [expected] * 2
        if slot < 2:
            run(slot, 16 if slot == 0 else 74)
    for space in (18, 52, 71, 91, 95):
        d.load_file(state)
        d.step(4)
        d.write(PLAYER + 38, b"\0\x32")
        d.write(SYSTEM + 0x50, bytes([0, 30, 0, 0] * 5))
        run(0, space)


def shops(d):
    """Drive real checkouts and free pickups from disposable pre-roll saves."""
    state = opening(d)

    def run(space, coins, held, expected, skip=False, late=False, cpu=False, use=False):
        d.load_file(state)
        d.step(4)
        d.write(PLAYER + 16, struct.pack(">3H", space, space, space))
        d.write(PLAYER + 38, struct.pack(">H", coins))
        d.write(PLAYER + 6, bytes(held).ljust(3, b"\xff"))
        if late:
            d.write(SYSTEM + 12, d.read(SYSTEM + 13, 1))
        calls = []
        bag = [CANDY[v] for v in held]
        balance = coins

        def choose(p):
            nonlocal balance
            kind = p["decision"]
            calls.append(kind)
            assert kind not in calls[:-1] and len(p["choices"]) >= 2
            if kind == "candy":
                return int(use)
            assert kind == expected
            choice = p["choices"][-1]
            if kind == "shop":
                assert p["at"] == {27: 40, 85: 92}[space]
                assert len(p["shopStock"]) == 3
                assert all(o["price"] <= coins for o in p["shopOptions"].values())
                if not skip:
                    order = p["shopOptions"][str(choice)]
                    balance -= order["price"]
                    if order["discard"]:
                        bag.remove(order["discard"])
                    bag.append(order["candy"])
            elif not skip:
                bag.remove(p["discardOptions"][str(choice)])
                bag.append(p["newCandy"])
            return 0 if skip else choice

        control = BoardControl(d, () if cpu else NAMES, choose)
        for _ in range(2500):
            if d.read(SYSTEM + 18, 1)[0] != 0:
                break
            steps, at = struct.unpack(">BH", d.read(PLAYER + 15, 3))
            if 1 < steps <= 10 and at == space:
                d.write(PLAYER + 15, b"\x01")
            pending = control.change
            control.tick()
            if pending and not control.change:
                row = players(d)[0]
                assert (row["coins"], row["candy"]) == (balance, bag), row
                break
            if control.change and not pending:
                control.tick()  # studio publication with no guest advance
                if held and not skip:
                    checkpoint = state.with_name("checkout.sav")
                    d.save_file(checkpoint)
                    d.load_file(checkpoint)
                    d.step(1)
            control.step()
        else:
            raise AssertionError("Shop or pickup stalled")
        assert not control.change
        assert calls == (["candy"] if held and not cpu else []) + (
            [expected] if expected else []
        ), calls
        print(space, coins, held, calls, players(d)[0]["candy"], flush=True)

    full = [0, 1, 2]
    run(27, 50, [], "shop")
    run(85, 50, full, "shop")
    run(27, 50, full, "shop", skip=True)
    run(85, 5, [], "shop")
    run(27, 4, [], None)
    run(85, 50, [], None, late=True)
    run(27, 50, [], None, cpu=True)
    run(27, 50, [7], None, use=True)
    run(85, 50, [9], None, use=True)
    run(9, 10, full, "discard")
    run(19, 10, full, "discard", skip=True)
    run(9, 10, [], None)


def lucky(d):
    """Take both taxis twice. Check all 28 amounts by name after competing bids."""
    opening(d)
    for i, space in enumerate([49, 69, 49, 69]):
        d.write(PLAYER + 280 * i + 16, struct.pack(">3H", space, space, space))
    bids = {}

    def choose(p):
        assert (
            p["decision"] == "invest"
            and p["turn"] == 2
            and p["at"] in ("west lucky", "east lucky")
        )
        assert p["player"] not in bids
        amount = len(bids) + 1
        bids[p["player"]] = (p["at"], amount)
        return amount

    control = BoardControl(d, NAMES, choose)
    for _ in range(26000):
        turn = d.read(SYSTEM + 12, 1)[0]
        if turn == 3:
            break
        slot = d.read(SYSTEM + 18, 1)[0]
        if slot < 4 and word(d, SCENE) == BOARD:
            addr = PLAYER + 280 * slot
            steps, at = struct.unpack(">BH", d.read(addr + 15, 3))
            if 1 <= steps <= 10:
                if turn == 1 and at in (49, 69):
                    d.write(addr + 15, bytes([1]))
                elif turn == 2 and at in (274, 275):
                    d.write(addr + 15, bytes([4]))
        control.tick()
        control.step()
    assert turn == 3 and len(bids) == 4
    snap = SingleSeat(d, "Astra").status()
    for h in snap["hotels"]:
        expected = {n: v if loc == h["location"] else 0 for n, (loc, v) in bids.items()}
        assert h["invested"] == expected
        if h["luckySpace"]:
            assert h["owner"] == max(expected, key=expected.get) and h["value"] == 3
            print(h, flush=True)


def slowgo(d):
    """Check every target, duplicate copies, delayed hit and checkpoint reload."""
    state = opening(d)
    for face in range(1, 6):
        d.load_file(state)
        d.step(4)
        inventory = [4, 2, 2] if face % 2 else [2, 1, 0]
        d.write(PLAYER + 6, bytes(inventory))
        calls = []

        def pick(p, face=face, calls=calls):
            calls.append(p["decision"])
            assert p["decision"] == "candy" and 0 in p["choices"]
            assert p["candyOptions"][str(10 + face)] == f"Slowgo: roll {face}"
            return 10 + face

        control = BoardControl(d, NAMES, pick)
        reloaded = False
        for _ in range(1200):
            control.tick()
            if calls and not control.slowgo:
                break
            if control.slowgo and not reloaded and control.slowgo.aimed == (face == 5):
                saved = state.with_name("target.sav")
                d.save_file(saved)
                d.load_file(saved)
                d.step(1)
                reloaded = True
            control.step()
        else:
            raise AssertionError("Slowgo stalled")
        inventory.remove(2)
        assert calls == ["candy"] and reloaded
        assert d.read(PLAYER + 15, 1)[0] == face
        assert d.read(PLAYER + 6, 3) == bytes(inventory + [255])
        print("Slowgo hit", face, "calls", calls, flush=True)


def darts(d):
    state = opening(d)
    # Check the selected slot at the start of movement, before the board
    # could legitimately award another copy of the same Candy.
    for inventory, slot in [
        ([0, 1, 2], 0),
        ([0, 1, 2], 2),
        ([0, 1, 4], 3),
        ([4, 4, 5], 3),
        ([1, 0, 7], 1),
        ([7], 1),
        ([9], 1),
        ([4], 0),
        ([6], 0),
    ]:
        picks = []

        def select_slot(p, picks=picks, slot=slot):
            assert p["decision"] == "candy"
            picks.append(p["choices"])
            return slot

        d.load_file(state)
        d.step(4)
        d.write(PLAYER + 6, bytes(inventory).ljust(3, b"\xff"))
        control = BoardControl(d, NAMES, select_slot)
        for _ in range(2600):
            control.tick()
            if d.read(PLAYER + 15, 1)[0] in range(1, 31):
                break
            control.step()
        else:
            raise AssertionError("Candy did not finish")
        expected = inventory.copy()
        if slot:
            expected.pop(slot - 1)
        assert len(picks) == 1
        assert sorted(v for v in d.read(PLAYER + 6, 3) if v != 255) == sorted(expected)
        print("Inventory", inventory, "choice", slot, "remaining", expected, flush=True)

    for item in (4, 5, 6, 255):
        calls = []

        def choose(p, calls=calls):
            calls.append(p["decision"])
            return p["choices"][-1] if p["decision"] == "candy" else p["choices"][0]

        d.load_file(state)
        d.step(4)
        d.write(PLAYER + 6, bytes([item, 255, 255]))
        control = BoardControl(d, NAMES, choose)
        for n in range(0, 9000, 2):
            if d.read(SYSTEM + 18, 1) == bytes([1]):
                break
            control.tick()
            if d.read(PLAYER + 15, 1)[0] in range(1, 31) and d.read(
                PLAYER + 16, 2
            ) == bytes([0, 26]):
                assert item == 255 or item not in d.read(PLAYER + 6, 3)
            control.step()
        else:
            raise AssertionError("CPU failed to finish its turn")
        print(item, n, calls, flush=True)
        assert calls.count("candy") == int(item != 255)


def match(d, turns):
    start(d, turns)
    calls = Counter()

    def choose(p):
        assert word(d, SCENE) == BOARD
        key = (p["turn"], p["player"], p["decision"], p["at"], p.get("stepsLeft"))
        calls[key] += 1
        assert calls[key] == 1 and len(p["choices"]) >= 2
        assert len(p["hotels"]) == 7 and len(p["board"]) == 118
        assert all(set(h["invested"]) == set(NAMES) for h in p["hotels"])
        assert [h["luckySpace"] for h in p["hotels"][-2:]] == [20, 21]
        assert [tile[3] for tile in p["board"] if tile[0] in (15, 61)] == [
            p["dkBowser"]
        ] * 2
        print(d.frame, key, p["dkBowser"], flush=True)
        return p["choices"][
            0 if p["decision"] == "invest" and len(calls) % 2 == 0 else -1
        ]

    control = BoardControl(d, NAMES, choose)
    awards = Awards()
    last_turn = began = 0
    while d.frame < 60000 * turns:
        if d.frame % 600 == 0:
            turn = d.read(SYSTEM + 12, 1)[0]
            if turn > last_turn:
                print("Round", turn, d.frame, flush=True)
                last_turn = turn
                began = d.frame
            assert d.frame - began < 60000, "Round stalled"
        scene = word(d, SCENE)
        if (
            scene == BOARD
            and turns == 2
            and d.read(SYSTEM + 12, 1) == bytes([3])
            and d.read(SYSTEM + 18, 1) == bytes([0])
        ):
            break
        control.tick()
        if scene == 1:
            if awards.advance(d):
                assert turns != 2
                break
            assert awards.frames < 20000
        else:
            control.step()
    else:
        raise AssertionError("Wii test exceeded frame budget")
    assert control.bid is None and control.change is None
    print(turns, "rounds", len(calls), "decisions", d.frame, "frames")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--turns", type=int, choices=[2, 20, 35, 50], default=2)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--darts", action="store_true")
    group.add_argument("--events", action="store_true")
    group.add_argument("--shops", action="store_true")
    group.add_argument("--slowgo", action="store_true")
    group.add_argument("--lucky", action="store_true")
    args = parser.parse_args()
    with Dolphin() as game:
        if args.events:
            events(game)
        elif args.shops:
            shops(game)
        elif args.slowgo:
            slowgo(game)
        elif args.lucky:
            lucky(game)
        elif args.darts:
            darts(game)
        else:
            match(game, args.turns)
