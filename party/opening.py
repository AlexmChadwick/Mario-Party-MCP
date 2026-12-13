"""Controller-only shortcuts through the three games' initial setup screens.
One pulse is five frames held and fifteen released, always starting on frame zero.
"""

from .engine import controls


# Each entry is (buttons, frames, pulse). Neutral intervals let menus finish opening.
def taps(count, wait):
    return [("A", 5, False), ("", wait, False)] * count


def sequence(game):
    if game == 1:
        return [
            ("Start", 1500, True),
            ("", 1510, False),
            *taps(3, 80),
            ("", 93, False),
            ("Up", 7, False),
            ("", 24, False),
            ("A", 6, False),
            ("", 150, False),
        ]
    if game == 2:
        return [
            ("Start", 1500, True),
            ("", 1510, False),
            *taps(1, 60),
            *taps(1, 150),
            ("", 206, False),
            ("Up", 8, False),
            ("", 30, False),
            ("Left", 8, False),
            ("", 40, False),
        ]
    return [
        ("Start", 960, True),
        ("", 1920, False),
        *taps(6, 100),
        ("Start", 5, False),
        ("", 120, False),
        *taps(1, 180),
        ("A", 6, False),
        ("", 200, False),
        *taps(2, 200),
        *taps(3, 60),
        *taps(3, 120),
        ("", 12, False),
        ("A", 360, True),
        *taps(1, 60),
        ("Up", 8, False),
        ("", 40, False),
        *taps(1, 180),
        ("A", 480, True),
        ("A", 240, True),
        ("", 60, False),
        ("Left", 8, False),
        ("", 120, False),
        ("Up", 15, False),
        ("", 70, False),
        ("A", 4, False),
        ("", 100, False),
        ("Left", 10, False),
        ("", 50, False),
    ]


def opening(game, duel=False):
    actions = sequence(game)
    if duel:
        if game != 3:
            raise ValueError("Duel boards are available in Mario Party 3.")
        actions[-2] = ("Right", 10, False)
    for key, n, pulse in actions + [("A", 8500, True)]:
        action = controls([key]) if key else (0, 0, 0)
        for i in range(n):
            yield action if not pulse or i % 20 < 5 else (0, 0, 0)
