"""Read only the supported USA cartridge revisions. All maps come from local data."""

import hashlib
import os
import struct
from functools import lru_cache
from pathlib import Path

DIGESTS = {
    1: "1159bd56730094bfc71be30113e1cfc8bacf34f3",
    2: "166eda1c05670d337e2c3f15a5db528ae1e5d6e3",
    3: "6beb80ff822b96bcf85dcdb512e8b2b7969d8259",
}
NAMES = {
    1: [
        "DK's Jungle Adventure",
        "Peach's Birthday Cake",
        "Yoshi's Tropical Island",
        "Wario's Battle Canyon",
        "Luigi's Engine Room",
        "Mario's Rainbow Castle",
        "Bowser's Magma Mountain",
        "Eternal Star",
    ],
    2: [
        "Western Land",
        "Pirate Land",
        "Horror Land",
        "Space Land",
        "Mystery Land",
        "Bowser Land",
    ],
    3: [
        "Chilly Waters",
        "Deep Bloober Sea",
        "Spiny Desert",
        "Woody Woods",
        "Creepy Cavern",
        "Waluigi's Island",
        "Gate Guy",
        "Arrowhead",
        "Pipesqueak",
        "Blowhard",
        "Mr. Mover",
        "Backtrack",
    ],
}
TYPES = {
    1: [
        "event",
        "blue",
        "red",
        "solo",
        "happening",
        "star",
        "chance",
        "start",
        "mushroom",
        "bowser",
    ],
    2: [
        "event",
        "blue",
        "red",
        "event",
        "happening",
        "chance",
        "item",
        "bank",
        "event",
        "battle",
        "star_marker",
        "boo_marker",
        "bowser",
        "arrow",
        "star",
        "black_star",
        "toad",
        "baby_bowser",
    ],
    3: [
        "event",
        "blue",
        "red",
        "event",
        "happening",
        "chance",
        "item",
        "bank",
        "event",
        "battle",
        "star_marker",
        "boo_marker",
        "bowser",
        "arrow",
        "star",
        "game_guy",
        "toad",
        "baby_bowser",
    ],
    4: [
        "event",
        "event",
        "happening",
        "game_guy",
        "event",
        "reverse",
        "basic",
        "red_start",
        "minigame",
        "blue_start",
        "power_up",
    ],
}


def rom_path(game):
    name = "Mario Party" + (f" {game}" if game != 1 else "") + " (USA).n64"
    return (
        Path(os.environ.get(f"MP{game}_ROM", Path.home() / "Downloads" / name))
        .expanduser()
        .resolve()
    )


def normalize(data):
    if data[:4] == b"\x37\x80\x40\x12":
        data[::2], data[1::2] = data[1::2], data[::2]
    elif data[:4] == b"\x40\x12\x37\x80":
        data[::4], data[3::4] = data[3::4], data[::4]
        data[1::4], data[2::4] = data[2::4], data[1::4]
    return bytes(data)


@lru_cache(maxsize=3)
def cartridge(game):
    data = normalize(bytearray(rom_path(game).read_bytes()))
    if hashlib.sha1(data).hexdigest() != DIGESTS[game]:
        raise ValueError(
            f"Unsupported Mario Party {game} cartridge. Expected the USA revision."
        )
    return data


def unpack(data, start):
    size, codec = struct.unpack_from(">II", data, start)
    if codec != 1 or size > 65536:
        raise ValueError("Unexpected board compression")
    stream = iter(memoryview(data)[start + 8 :])
    ring = bytearray(1024)
    result = bytearray()
    while len(result) < size:
        mask = next(stream)
        for bit in range(8):
            literal = mask & (1 << bit)
            low = next(stream)
            control = 0 if literal else next(stream)
            source = low | (control >> 6) << 8
            for delta in range(1 if literal else (control & 63) + 3):
                b = low if literal else ring[(source + delta) % 1024]
                ring[(958 + len(result)) % 1024] = b
                result.append(b)
                if len(result) == size:
                    return result


@lru_cache(maxsize=26)
def board(game, index):
    if not 0 <= index < len(NAMES[game]):
        raise ValueError("Board index outside game")
    data = cartridge(game)
    folder, first = {1: (0x87786E, 69), 2: (0x8FD376, 64), 3: (0xA13744, 570)}[game]
    duel = game == 3 and index >= 6
    file_id = first + index + int(duel)
    offset = folder + struct.unpack_from(">I", data, folder + 4 * (file_id + 1))[0]
    raw = unpack(data, offset)
    if game == 1:
        count, n, base, links = struct.unpack_from(">H2xHH2xH", raw)
    else:
        count, n, base, links = struct.unpack_from(">4H", raw)
    spaces = []
    types = TYPES[4 if duel else game]
    for i in range(count):
        code, x, elevation, y = struct.unpack_from(">Ifff", raw, base + 16 * i)
        kind = code & 255
        spaces.append(
            {
                "id": i,
                "code": code,
                "type": types[kind] if kind < len(types) else f"unknown_{kind}",
                "xyz": [round(v, 2) for v in (x, elevation, y)],
            }
        )
    chains = []
    for pos in struct.unpack_from(f">{n}H", raw, links):
        (length,) = struct.unpack_from(">H", raw, links + pos)
        chains.append(list(struct.unpack_from(f">{length}H", raw, links + pos + 2)))
    return {
        "game": game,
        "index": index,
        "name": NAMES[game][index],
        "duel": duel,
        "spaces": spaces,
        "chains": chains,
    }
