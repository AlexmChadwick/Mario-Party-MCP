"""Exercise US Woody Woods events in a disposable game without any API keys."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from party.decisions import WOODS_FRUIT, animation, prompt, speakable
from party.players import NAMES
from party.session import Session
from party.state import WALK_COUNT
from party.woods import SIGNS


def exercise():
    a = Session(3)
    a.start("quick", False, 3)
    a.request("seats", names=NAMES, picture=False)
    e = a.e
    for n in range(1200):
        if 0 < e.u32(WALK_COUNT[3]) <= 10:
            break
        a.step((int(n > 6 and n % 20 < 5), 0, 0))
    assert a.info()["activeSlot"] == 0 and 0 < e.u32(WALK_COUNT[3]) <= 10
    snapshot, frame = e.save(), e.frame
    player = a.s.layout.players
    chains = a.request("map")[0]["chains"]

    def seed(chain, offset, steps=1):
        # Reuse the same disposable roll for both sides of each comparison.
        e.load(snapshot)
        e.frame = frame
        a.s.checked = None
        a.s.sync()
        for j, v in enumerate(
            (chain, offset, chain, offset + 1, chain, max(0, offset - 1))
        ):
            e.put(player + 15 + j, v)
        e.put(WALK_COUNT[3] + 3, steps)

    def directions():
        return [s["direction"] for s in a.info()["woodyWoods"]["signs"]]

    def walk():
        actual = []
        for n in range(480):
            space = chains[e.u8(player + 15)][e.u8(player + 16)]
            if not actual or actual[-1] != space:
                actual.append(space)
            if e.u32(WALK_COUNT[3]) == 0:
                return actual
            a.step((int(n % 20 < 5), 0, 0))
        raise AssertionError(actual)

    for i, sign in enumerate(SIGNS):
        offset = len(chains[sign.chain]) - 2
        for value, dest in enumerate((sign.right, sign.left)):
            seed(sign.chain, offset)
            e.put(a.s.layout.system + 0x3F + 2 * i, value)
            (outcome,) = a.request("forecast", slot=0, roll=1)[0]["outcomes"]
            assert not outcome["decisions"]
            assert walk() == outcome["path"] == [sign.switch, sign.junction, dest]
        seed(sign.chain, offset - 1)
        before = directions()
        for n in range(360):
            a.step((int(n % 20 < 5), 0, 0))
            if n % 10 == 0 and directions() != before:
                break
        assert [j for j, (x, y) in enumerate(zip(before, directions())) if x != y] == [
            i
        ]
    print("Passed all six sign exits and all three local flips", flush=True)

    for c, k in ((10, 7), (12, 7)):
        seed(c, k)
        before = directions()
        coins = e.u8(player + 11)
        for n in range(550):
            if 0x8005E31C in prompt(e):
                break
            a.step()
        assert 0x8005E31C in prompt(e) and not animation(a)
        decline, f = e.save(), e.frame
        a.play(["Down"], 5, 10)
        a.play(["A"], 5, 40)
        for n in range(540):
            if animation(a) == "Moving":
                break
            a.step((int(n % 20 < 5), 0, 0))
        assert (
            e.u8(player + 11) == coins
            and directions() == before
            and animation(a) == "Moving"
        ), (e.u8(player + 11), directions(), animation(a))
        e.load(decline)
        e.frame = f
        a.s.checked = None
        a.s.sync()
        for n in range(500):
            a.step((int(n % 20 < 5), 0, 0))
            if n % 10 == 0 and directions() != before:
                break
        assert (
            all(x != y for x, y in zip(before, directions()))
            and e.u8(player + 11) == coins - 5
        )
    print("Passed pay and decline at both Monty huts", flush=True)

    for c, k, steps in ((5, 0, 5), (14, 1, 4)):
        seed(c, k, steps)
        (forecast,) = a.request("forecast", slot=0, roll=steps)[0]["outcomes"]
        assert walk() == forecast["path"]
        seed(c, k, 2)
        e.put(player + 24, 1)
        paths = a.request("forecast", slot=0, roll=2)[0]["outcomes"]
        assert len(paths) == 2 and walk() in [
            path["path"] for path in paths if path["space"] in (87, 23)
        ]
    print("Passed locked turnarounds and both key crossings", flush=True)

    for c, k in ((9, 2), (13, 3)):
        seed(c, k)
        for n in range(500):
            if prompt(e) & WOODS_FRUIT:
                break
            a.step((int(n % 20 < 5), 0, 0))
        assert prompt(e) & WOODS_FRUIT
        for elapsed in range(81):
            label = animation(a, "Fruit reveal" if elapsed else "", elapsed)
            if not label:
                break
            a.step()
        assert elapsed == 80 and not label and prompt(e) & WOODS_FRUIT
        assert set(a.info()["promptControls"]) == {"Left", "Right"}
        if "--images" in sys.argv:
            e.image().save(f".local/tree-{c}.png")
        shown, f = e.save(), e.frame
        results = set()
        for direction in ["Left", "Right"]:
            e.load(shown)
            e.frame = f
            a.s.checked = None
            a.s.sync()
            assert speakable(a, [direction])
            before = e.u8(player + 11)
            a.play([direction], 5, 25, stop_for_prompt=True)
            assert not prompt(e) & WOODS_FRUIT
            for n in range(550):
                if 0x800DD678 in prompt(e):
                    results.add("roll")
                    break
                if e.u8(player + 11) != before:
                    results.add("gain" if e.u8(player + 11) > before else "lose")
                    break
                a.step((int(n % 20 < 5), 0, 0))
        assert results == {"roll", "gain" if c == 9 else "lose"}, results
    print("Passed both sides of both trees", flush=True)


if __name__ == "__main__":
    exercise()
