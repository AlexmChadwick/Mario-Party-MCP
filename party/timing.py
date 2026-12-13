"""Native board input windows in the supported USA versions.

The games yield their board process once per frame inside Boo's defense loop.
Use the saved return site and target slot, never the surrounding shop, Boo
menu or the player's location, to decide when control is safe to transfer.
"""

SNOWBALL = "Snowball jump"
CANNON = "Cannon landing"
BIG_BOO = "Big Boo coin defense"

# Top process pointer, saved sleep and vertical sleep return addresses.
SCHEDULER = {
    1: (0xE23CC, 0x8006358C, 0x800635C4),
    2: (0xEB8EC, 0x8007DA1C, 0x8007DA54),
    3: (0xBBA8C, 0x8004F04C, 0x8004F084),
}

# Indexed by the board overlay order in control.LAYOUTS. Each return address
# immediately follows the per-frame wait in the single-victim A-button loop.
BOO = {
    2: (0x8010B49C, 0x80109C04, 0x8010A594, 0x8010A178, 0x80109FC0, 0x8010A614),
    3: (0x8010D8BC, 0x8010D424, 0x8010D994, 0x8010D45C, 0x8010CE68, 0x8010EC4C),
}


def waits(e):
    """Yield only valid game tasks sleeping for a frame, including their caller."""
    top, sleep, vsleep = SCHEDULER[e.game]
    proc = e.u32(top)
    # During overlay changes a list can disappear or be only partly built.
    seen = set()
    while (
        0x80000000 < proc <= 0x803FFF70
        and not proc & 3
        and proc not in seen
        and len(seen) < 128
    ):
        seen.add(proc)
        p = proc - 0x80000000
        if e.u32(p + 0x30) == sleep and e.u16(p + 0x1C) == 0:
            sp = e.u32(p + 0x2C)
            if 0x80000000 < sp <= 0x803FFF60 and not sp & 3:
                stack = sp - 0x80000000
                if e.u32(stack + 0x14) == vsleep:
                    yield e.u32(stack + 0x28), p, stack
        proc = e.u32(p)


def board_action(e, board_index, slot):
    if e.game == 1:
        # Wario's Battle Canyon. The selector is a child task on the board,
        # separate from the first-use tutorial. Only the moving player acts.
        if (
            board_index == 3
            and e.u16(0xED5DC) == slot
            and e.u16(0xF9AD8) == 0xFFFF
            and any(caller == 0x800F8768 for caller, _, _ in waits(e))
        ):
            return CANNON
        return None
    if e.game not in BOO or not 0 <= board_index < len(BOO[e.game]):
        return None
    for caller, p, stack in waits(e):
        # Horror Land iterates over four slots in a shared defense loop.
        # A missing portrait (-1) excludes the buyer and inactive targets.
        if (
            e.game == 2
            and board_index == 2
            and caller == 0x8010B3FC
            and e.u16(0xF93C6) != slot
            and e.u32(p + 0x48) == 0x80000000 + stack + 0x48
            and e.u16(stack + 0x88 + 2 * slot) != 0xFFFF
            and 1 <= e.u32(p + 0x40) <= 150
        ):
            return BIG_BOO
        if e.game == 3 and board_index == 0 and caller == 0x80119288:
            # Chilly Waters runs a separate jump task for each exposed token.
            # Check the saved player pointer and the task's participant index.
            work = e.u32(p + 0x8C)
            if (
                0x80000000 < work <= 0x803FFFFC
                and not work & 3
                and e.u32(work - 0x80000000) == slot
                and e.u32(p + 0x38) == 0x800D1108 + 56 * slot
                and e.u32(0x11FAF8 + slot * 4) in (1, 2)
            ):
                # Restore control at acceptance so the subsequent CPU check
                # cannot replace a successful jump with a random decision.
                return SNOWBALL
        if caller != BOO[e.game][board_index]:
            continue
        # Both versions keep the victim in saved register s4, plus a
        # scaled copy in the caller's frame used for the pad lookup.
        scaled = slot * (13 if e.game == 2 else 7)
        if e.u32(p + 0x44) == slot and e.u32(stack + 0x9C) == scaled:
            return "Boo coin defense"
    return None


def jump_now(e, slot):
    # The jump task reads the actual pad even with CPU enabled. The game
    # moves each player from ready (1) to jump (2), hit (3) or dodged (4).
    return e.u32(0x11FAF8 + slot * 4) == 2
