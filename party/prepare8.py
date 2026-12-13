"""Prepare the local Party Tent opening in a disposable Wii profile."""

import secrets

from .dolphin import LOCAL, Dolphin

# The Wii aspect setting is part of the game state once it has booted.
OPENING = LOCAL / "tycoon-4x3.sav"
SYSTEM = 0x228758
CONF = 0x2282D0
PLAYER = CONF + 40
SCENE = 0x2CDD1C
BOARD = 116
CAST = (0, 1, 2, 5)
NATIVE_BASE = 0x803C0F60
# RM8E01 Rev 1, frand_seed and rnd_seed. Both advance during the introduction.
RNG_STATES = (0x2CE150, 0x2CD170)


def check(d):
    if (
        int.from_bytes(d.read(SCENE, 4), "big") != BOARD
        or d.read(SYSTEM + 12, 7) != bytes.fromhex("010f00000400ff")
        or tuple(d.read(CONF, 40)[1::10]) != CAST
        or d.tasks()[0] != NATIVE_BASE
    ):
        raise RuntimeError(
            "Wii opening did not reach Tycoon Town. Run python -m party.prepare8 again."
        )


def tap(d, n, key="A", x=0, y=0):
    if x or y:
        d.step(25, (), x, y)
    d.step(6, key.split(), x, y)
    d.step(n, (), x, y)


def hit(d, x, y, delay):
    x, y = (x - 256) / 253, (193 - y) / 190
    d.step(50, (), x, y)
    tap(d, delay, "A", x, y)


def prepare(d):
    d.step(760)
    for n in (150, 83, 110):
        tap(d, n, "A B")
    d.step(5, ["A"])
    d.step(70)
    d.step(45, (), 0, -0.62)
    for x, y, n in [(255, 300, 195), (310, 217, 70), (490, 251, 60)]:
        tap(d, n, "A", (x - 335) / 380, (174 - y) / 240)
    hit(d, 205, 224, 100)
    hit(d, 205, 254, 105)
    tap(d, 150)
    for count, delay in [(7, 53), (9, 31), (17, 25), (1, 188)]:
        for _ in range(count):
            tap(d, delay)
    hit(d, 126, 181, 185)
    for _ in range(19):
        tap(d, 28)
    for point in [
        (308, 157, 141),
        (252, 139, 96),
        (87, 163, 40),
        (143, 165, 40),
        (202, 165, 40),
        (377, 165, 40),
        (402, 359, 91),
        (402, 359, 96),
        (402, 359, 125),
        (255, 263, 90),
        (395, 350, 134),
    ]:
        hit(d, *point)
    d.step(615)
    check(d)
    d.image().save(LOCAL / "tycoon.jpg", quality=95)
    d.save_file(OPENING)


def start(d, turns):
    if turns not in (2, 20, 35, 50):
        raise ValueError("Invalid match length.")
    d.step(300)
    d.load_file(OPENING)
    d.step(5)
    check(d)
    # The prepared opening freezes both random streams. Seed once per new
    # match, before the order dice. Restoring a checkpoint bypasses start().
    for address in RNG_STATES:
        seed = 1 + secrets.randbelow(0xFFFFFFFF)
        d.write(address, seed.to_bytes(4, "big"))
    tap(d, 140, "+")
    for _ in range(6):
        tap(d, 24)
    hit(d, 320, 355, 110)
    # Dismiss the instructions, then start capture before any dice are hit.
    tap(d, 28)
    if d.read(CONF, 40)[1::10] != bytes(CAST) or d.read(SYSTEM + 16, 1) != b"\4":
        raise RuntimeError("Unexpected Wii player setup.")
    d.write(SYSTEM + 13, bytes([20 if turns == 2 else turns]))
    for i in range(4):
        d.write(CONF + i * 10 + 4, b"\0\3")
        d.write(CONF + i * 10 + 8, b"\0\1")
        a = PLAYER + i * 280
        d.write(a, bytes([d.read(a, 1)[0] | 0xE0]))
    d.sound()
    d.frame = 0


if __name__ == "__main__":
    with Dolphin() as instance:
        prepare(instance)
        print("Opening ready", OPENING)
