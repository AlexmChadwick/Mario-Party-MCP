"""Draw the local cartridge's own message glyphs at 320 x 240 resolution."""

import struct
from functools import lru_cache

from PIL import Image

from .rom import cartridge, unpack

# USA MainFS directory 0, small Roman character sets.
FILES = {1: 0x36C59A, 2: 0x43495C, 3: 0x569912}
SYMBOLS = {
    "+": 60,
    "-": 61,
    "'": 92,
    "’": 92,
    "(": 93,
    ")": 94,
    "/": 95,
    ":": 123,
    '"': 128,
    ",": 130,
    ".": 133,
    "!": 194,
    "?": 195,
}
SCALE = Image.Resampling.NEAREST


@lru_cache(maxsize=3)
def typeface(game):
    raw = unpack(cartridge(game), FILES[game])
    colors, icons, letters = struct.unpack_from(">III", raw)
    pal = struct.unpack_from(f">{(icons - colors) // 2}H", raw, colors)
    rgba = [
        tuple(((v >> shift) & 31) * 8 for shift in (11, 6, 1)) + (255 * (v & 1),)
        for v in pal
    ]
    buttons = []
    for i in range(16):
        offset = icons + 120 * i
        buttons.append(
            Image.frombytes(
                "RGBA",
                (10, 12),
                bytes(
                    channel for v in raw[offset : offset + 120] for channel in rgba[v]
                ),
            )
        )
    glyphs = {}
    for code in range(48, 256):
        offset = letters + (code - 48) * 60
        mask = Image.frombytes(
            "L",
            (10, 12),
            bytes(int(x, 16) * 17 for x in raw[offset : offset + 60].hex()),
        )
        bounds = mask.getbbox()
        if bounds:
            glyphs[code] = mask.crop((bounds[0], 0, bounds[2], 12))
    return glyphs, buttons


def glyph(game, ch):
    glyphs, _ = typeface(game)
    if ch == " ":
        return None
    k = ord(ch) if ch.isascii() and ch.isalnum() else SYMBOLS.get(ch, 195)
    return glyphs.get(k, glyphs[195])


def width(game, words):
    return sum(
        4 if (mask := glyph(game, ch)) is None else mask.width + 1 for ch in words
    )


def text(surface, game, x, y, words, color="#f8f8f8", shadow="#080808", center=False):
    if center:
        x -= width(game, words) // 2
    for ch in words:
        mask = glyph(game, ch)
        if mask is None:
            x += 4
            continue
        for delta, tint in [(1, shadow), (0, color)]:
            if tint:
                surface.paste(
                    tint,
                    (x + delta, y + delta, x + mask.width + delta, y + 12 + delta),
                    mask,
                )
        x += mask.width + 1
    return x


def button(surface, game, x, y, index):
    icon = typeface(game)[1][index]
    surface.paste(icon, (x, y), icon)


def paste(frame, canvas, x=0, y=0):
    image = canvas.resize((canvas.width * 3, canvas.height * 3), SCALE)
    frame.paste(image, (x * 3, y * 3), image)
