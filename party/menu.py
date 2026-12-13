"""Compose choices into the emulated Settings screen without modifying the ROM."""

from PIL import Image, ImageDraw

from .lettering import button, paste, text, width

WHITE = "#f8f8f8"
YELLOW = "#fff020"
INK = "#100828"
FILL = {1: "#f8f8d0", 2: "#f8e8e0", 3: "#f8f8d8"}


def add_menu_item(frame, game, settings=False):
    line = Image.new("RGBA", (124, 14))
    words = "AI Player Options" if game == 1 else "...AI Player Options"
    x = (124 - width(game, words) - 12) // 2
    button(line, game, x, 0, 3)
    text(line, game, x + 12, 0, words)
    paste(frame, line, 98, 18 if settings else 208)


def help_area(canvas, game, focus, live):
    d = ImageDraw.Draw(canvas)
    fill = FILL[game]
    if not live:
        d.rounded_rectangle(
            (46, 164, 273, 218),
            10,
            fill=fill,
            outline=("#f8cc38", "#ff9856", "#28b84a")[game - 1],
            width=4,
        )
    else:
        # Keep the native dialog border and guide. Only the message changes.
        d.rectangle(
            ((97, 172, 281, 212), (107, 173, 278, 219), (113, 175, 280, 216))[game - 1],
            fill,
        )
    x = (100, 111, 117)[game - 1] if live else 59
    y = (174, 176, 178)[game - 1] if live else 174
    lines = (
        ("Show a thought bubble", "during my turn."),
        ("Show my move alone", "or add a short reason."),
        ("Return to the previous", "menu."),
    )[focus]
    for n, line in enumerate(lines):
        text(
            canvas,
            game,
            x,
            y + n * 13,
            line,
            "#201070" if game == 1 else "#0000f8",
            "#c0c0c0",
        )


def pointer(d, x, y):
    # A two-tone selection arrow for the direct shortcut outside Settings.
    d.polygon([(x, y - 6), (x + 10, y), (x, y + 6)], fill=YELLOW, outline=INK)


def settings_hand(frame, game):
    """Keep a copy of the pointer when the first Settings choice is selected."""
    box = ((278, 164, 339, 207), (277, 164, 339, 207), (77, 44, 177, 139))[game - 1]
    hand = frame.crop(box)
    white = sum(
        min(p) > 185 and max(p) - min(p) < 50 for p in hand.get_flattened_data()
    )
    if white < (1450 if game == 3 else 620):
        return None
    return hand


def options_screen(
    frame, game, mode, focus, preference, live=False, playfield=None, hand=None
):
    base = playfield if playfield is not None and live else frame
    dim = base.point([v // 4 for v in range(256)] * 3)
    if live:
        # Leave the in-game controls, guide, and dialog on-screen.
        y = (441, 461, 444)[game - 1]
        dim.paste(frame.crop((0, y, 960, 720)), (0, y))
    canvas = Image.new("RGBA", (320, 240))
    d = ImageDraw.Draw(canvas)
    if game == 2:
        # Rounded, translucent blue field used by the Western Land settings.
        d.rounded_rectangle((86, 46, 233, 144), 11, fill="#100060dd", outline=WHITE)
        for x in (99, 220):
            for y in (57, 133):
                d.ellipse(
                    (x - 13, y - 13, x + 13, y + 13), fill="#100060dd", outline=WHITE
                )
        d.rounded_rectangle((87, 47, 232, 143), 10, fill="#100060ef")

    values = [
        "On" if mode != "off" else "Off",
        "Move + Reason" if preference == "details" else "Move only",
    ]
    text(canvas, game, 160, 53, "AI Player Options", YELLOW, center=True)
    ys = (77, 95, 119)
    for i, (name, y) in enumerate(zip(("Thought Bubble", "Show", "Back"), ys)):
        text(canvas, game, 105, y, name, WHITE)
        if i < 2:
            value = values[i]
            text(
                canvas,
                game,
                220 - width(game, value),
                y,
                value,
                YELLOW if i == focus else WHITE,
            )
    if live and hand is None:
        hand = settings_hand(frame, game)
    if live and hand is not None:
        alpha = Image.frombytes(
            "L",
            hand.size,
            bytes(
                255 if min(pixel) >= 86 and max(pixel) - min(pixel) < 62 else 0
                for pixel in hand.get_flattened_data()
            ),
        )
        if game == 2:
            ImageDraw.Draw(alpha).rectangle((0, 0, 8, 6), fill=0)
        xy = (
            307 - hand.width,
            ys[focus] * 3 + 18 - hand.height // 2 - (32 if game == 3 else 0),
        )
    else:
        pointer(d, 90, ys[focus] + 5)
    if game != 3 or not live:
        key_y = 141 if game == 1 else 150
        button(canvas, game, 114, key_y, 1)
        text(canvas, game, 126, key_y, "Change")
        button(canvas, game, 177, key_y, 2)
        text(canvas, game, 189, key_y, "Back")
    help_area(canvas, game, focus, live)
    paste(dim, canvas)
    if live and hand is not None:
        dim.paste(hand, xy, alpha)
    return dim
