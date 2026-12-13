"""Select a board at the game's one-time transition from setup into a match."""

import os
import zlib

from .engine import LOCAL
from .rom import NAMES


def validate(game, mode, index):
    if mode == "duel" and game != 3:
        raise ValueError("Duel boards require Mario Party 3.")
    if index is None:
        return
    if mode == "manual":
        raise ValueError("Manual startup uses the game's own board menu.")
    if not 0 <= index < len(NAMES[game]):
        raise ValueError("No such board for this game. Use list_boards.")
    if mode == "duel" and index < 6:
        raise ValueError("Duel boards use indexes 6 through 11.")


def select(s, index):
    duel = s.game == 3 and index >= 6
    dispatcher = {1: 0x35, 2: 0x3D, 3: 0x5A if duel else 0x47}[s.game]
    if s.scene() != dispatcher:
        return False
    s.e.put(s.layout.system + (1 if s.game == 3 else 3), index - 6 if duel else index)
    return True


def board_cache(game, index):
    return LOCAL / f"board-{game}-{index}.z"


def cache_opening(s, index, state):
    if (
        state.get("index") != index
        or not state.get("liveMap")
        or state.get("turn") != 1
        or state.get("aiSlot") is None
        or s.original is not None
    ):
        raise ValueError("Opening did not reach the selected board.")
    path = board_cache(s.game, index)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(zlib.compress(s.e.save(), 2))
    tmp.replace(path)
