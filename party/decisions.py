"""Recognize noninteractive board animation in the USA N64 games.

Only the match host sees task sites. Never predict a roll, inspect a future
choice, or select a button to get past an unknown screen.
"""

from .control import LAYOUTS
from .display import dice_prompt
from .timing import SCHEDULER

# Main-engine tasks shared by boards in each game. The roll loop is distinct
# from the intro and impact delays, even while all three show the same HUD.
# Prompt sites take priority over simultaneous token and camera animations.
INPUT = {
    1: {0x80041950, 0x8003BF00, 0x8004DE24, 0x8006FE20},
    2: {0x800487B4, 0x8004168C, 0x8008BC8C, 0x80057A10, 0x800579D4, 0x80048A20},
    3: {0x800DD678, 0x800FB3A0, 0x800D72CC, 0x8005E31C, 0x800EDF28, 0x800EDEEC},
}
# The route cursor and the arrows are separate tasks. The arrows keep
# fading for 60 frames after confirmation, once the cursor has exited.
ARROWS = {1: 0x8003BB98, 2: 0x8004131C, 3: 0x800D6F44}
FORK_SETUP = {
    (1, 0): {0x800F7A48, 0x800F7940, 0x800F7950, 0x800F79B8},
    (2, 0): {0x80107C80, 0x80107EB0, 0x80103BF4, 0x80103C74},
    (3, 0): {0x801164C8, 0x80107074, 0x801070F4},
    (3, 3): {0x80116068, 0x80106BC4, 0x80106C44},
}
# Task entry points before the first yield.
STARTING = {
    1: {0x8003BEB4, 0x80047F04, 0x800417B4},
    2: {0x80041640, 0x80047EC0},
    3: {0x800D7280, 0x800E5BE4, 0x800DCDD4, 0x800E0534, 0x800E0C94},
}
BANNER = {
    1: {0x80047FD8, 0x80041854},
    2: {0x800500A4, 0x80047FB8},
    3: {0x800E5CB8, 0x800DCECC},
}
ROLL = {1: 0x80041940, 2: 0x8004811C, 3: 0x800DD020}
WALK = {1: 0x8004D614, 2: 0x80056D54, 3: 0x800ED330}
LAND = {
    1: {0x80058014, 0x80058214, 0x80053198},
    2: {
        0x800665B8,
        0x80066788,
        0x8005E428,
        0x8005E4F4,
        0x80065598,
        0x800668E4,
        0x80067148,
    },
    3: {0x800FE9B8, 0x800FF01C, 0x800F28E8},
}
ROULETTE = {
    1: {
        0x800442E8,
        0x800444B0,
        0x80044664,
        0x80057E20,
        0x8004434C,
        0x8004435C,
        0x80058164,
    },
    2: {
        0x8004B948,
        0x8004B7D4,
        0x8004B7E4,
        0x80066758,
        0x8004B770,
        0x800663C8,
        0x80066484,
    },
    3: {
        0x800E09DC,
        0x800E0804,
        0x800E086C,
        0x800E0880,
        0x800E0F58,
        0x800F948C,
        0x800FEFEC,
        0x800FE870,
        0x800FE420,
    },
}
WINDOW = {
    1: {0x8004DA5C, 0x8004DB18, 0x8004DB7C},
    2: {0x8008EA3C, 0x8008EB54, 0x8008EF60},
    3: {0x8006147C, 0x800614F0, 0x800618A0, 0x80061AE4, 0x80061B14, 0x800ECA18},
}
# Overlay-specific sites must never be matched on a different board.
CHILLY_SHOP = {
    0x8010B79C,
    0x8010B824,
    0x8010B8AC,
    0x8010B998,
    0x8010BA40,
    0x8010BAB8,
    0x8010BB58,
    0x8010BF6C,
    0x8010C104,
    0x8010C5A0,
    0x8010C5B8,
    0x8010C5D0,
    0x8010C5D8,
    0x8010C5FC,
    0x8010C744,
    0x8010C7F4,
    0x8010C884,
    0x8010C8C4,
    0x8010C8CC,
}
CHILLY_BANK = {
    0x8010A950,
    0x8010A9F0,
    0x8010AAD4,
    0x8010AB7C,
    0x8010AC7C,
    0x8010ACB8,
    0x8010B014,
    0x8010B044,
    0x8010B1E0,
    0x8010B290,
    0x8010B320,
}


# These two routines have identical wait sites in W04 at a fixed offset
# from Chilly Waters. Keep shop entry and inventory selection interactive.
WOODS_SHOP = {site - 0x460 for site in CHILLY_SHOP}
WOODS_BANK = {site - 0x460 for site in CHILLY_BANK}
WOODS_SIGNS = {
    0x8011A194,
    0x8011A1B0,
    0x8011A310,
    0x8011A374,
    0x8011A3C8,
    0x8011A3F4,
    0x8011A66C,
    0x8011A718,
    0x8011A748,
    0x8011A76C,
    0x8011A790,
    0x8011A7C4,
    0x8011A7DC,
    0x8011A800,
    0x8011A834,
    0x8011A83C,
    0x8011A89C,
    0x8011AA00,
}
FRUIT_INTRO = {0x80118994, 0x80119780}
FRUIT_FALL = {0x80118B9C, 0x80119988}
WOODS_FRUIT = FRUIT_INTRO | FRUIT_FALL
# Only after selection, while the fruit lands and the tree exits.
FRUIT_RESULT = {0x80118D24, 0x80118F5C, 0x80119180, 0x80119B10, 0x80119D48, 0x80119F94}
# W04 item entrance, phone fade/ring, chest, barter and watch motion.
# Storefront, opponent and wager prompts have their own foreground loops.
WOODS_ITEM = {
    0x8010EF50,
    0x8010F080,
    0x8010F210,
    0x8010F2C4,
    0x800E2B0C,
    0x8010FC08,
    0x8010FCEC,
    0x801103C8,
    0x80110488,
    0x80110624,
    0x80117ACC,
    0x80117DB0,
    0x80117DD4,
    0x801100C4,
    0x801101A0,
    0x801101FC,
    0x80110B64,
    0x80110CD0,
    0x80110D14,
    0x80110D34,
    0x80110D6C,
    0x80110D8C,
    0x80110ED4,
    0x80110F14,
    0x80110F34,
    0x80110F6C,
    0x80110F8C,
    0x801178F8,
    0x801179B8,
    0x801135C8,
    0x801150F8,
    0x8010F814,
    0x8010F608,
    0x8010F8F0,
    0x8010F970,
    0x8010F9B8,
    0x8010F9C8,
}
# The roll process sleeps behind these W04 animations. Never match the
# inventory cursor, service menu or opponent selector here.
WOODS_WARP = {
    0x8010FA48,
    0x8010FB04,
    0x8010FB54,
    0x8010FB94,
    0x8010F340,
    0x8010F348,
    0x8010F388,
    0x8010F3B4,
    0x800E2488,
    0x800E24A8,
    0x800E2548,
    0x800E2668,
    0x800E26A0,
    0x800E9B74,
    0x800E26F4,
    0x800E278C,
    0x800E2834,
}
WOODS_BOO = {
    0x8010FD90,
    0x8010FE6C,
    0x8010FEC8,
    0x8010FFA0,
    0x80110024,
    0x8010C508,
    0x8010E490,
    0x8010C5A4,
    0x8010CE0C,
    0x8010D6B0,
    0x8010D710,
    0x8010E714,
    0x8010D940,
    0x8010E72C,
    0x8010E764,
    0x8010E778,
    0x8010E7F0,
}
WOODS_SCENE = LAYOUTS[3].boards[3]
EXTRA_DIE = -2
DIE_TRANSITION = -3
DIE_WAIT = 0x800DD678
BOO_WARNING = -4
BOWSER_SCENE = 0x50
LAST_FIVE = 0x51
MAGIC_LAMP = 0x52
MP3_EVENTS = {BOWSER_SCENE, LAST_FIVE, MAGIC_LAMP}
# MBKettouExec calls a list for opponents and a separate stake editor.
# Both remain interactive. The surrounding Goomba motion is compulsory.
DUEL_MOTION = {
    0x800FA3E0,
    0x800FA788,
    0x800FABF4,
    0x800FAC1C,
    0x800FB3F8,
    0x800FAD38,
    0x800FAEE4,
    0x800FAF38,
    0x800FB3D0,
    0x800FB41C,
}

BOWSER_SPIN = 0x80109128
# Only observed entrance, award and exit sequences in the MP3 Bowser event.
BOWSER_ANIMATION = {
    0x801081A0,
    0x801081B4,
    0x801082B0,
    0x80108ECC,
    0x80108EF8,
    0x80108F1C,
    0x80109158,
    0x801084AC,
    0x80108568,
    0x800EE9A8,
    0x80108E48,
    0x80108E68,
    0x80108F40,
    0x80109108,
    0x801094C0,
    0x80107750,
    0x8010786C,
    0x8010789C,
    0x801079A0,
    0x801079D8,
    0x80107A64,
    0x80109194,
    0x801091A8,
    0x80107F6C,
    0x80107F80,
    0x8010807C,
}


# Shared idle tasks observed on the US Woody Woods board.
IDLE_TASKS = {
    0,
    0x8000E750,
    0x8000E758,
    0x8000E79C,
    0x8000E7A4,
    0x8000E7C8,
    0x8004651C,
    0x8005DE10,
    0x800E96F0,
    0x800EDB6C,
    0x800F24B4,
    0x800F3988,
    0x800F89B4,
    0x800F927C,
    0x800F93D8,
    0x800FF180,
    0x800D0380,
}
# MP3 message-display loops wait for text or a page acknowledgement.
# The selectable list uses a separate task (0x8005E31C). Identify the
# dedicated victim warning before normalizing the other message loops.
MP3_TEXT = {0x800EDEEC, 0x800EDF28, 0x800EE588, 0x800EE5C4}
MP3_VS = {0x800E0C18, 0x800E11A4}  # Battle and duel confirmation, after wagers
MP3_BATTLE_INTRO = {0x800E0AC8, 0x800E0AE8, 0x800E0AFC}
MP3_GAME_GUY = {0x800FE9C8, 0x800FE9D4, 0x800FEA20, 0x800FEAF8, 0x800FEB48, 0x800FEB90}
WOODS_STAR = {
    0x8010A274,
    0x8010670C,
    0x8010676C,
    0x801067A0,
    0x801068B8,
    0x80106A00,
    0x8010A2D4,
    0x800E5DC0,
    0x801064A0,
    0x800F93BC,
    0x800FD660,
}
ROLL_PROMPT = {1: 0x80041950, 2: 0x800487B4, 3: 0x800DD678}

# Caller-specific acknowledgements for shared loops. MP3 also has dedicated
# message-only waits, recognized separately from the menu cursor below.
# Keyed by game, overlay scene and text loop. Values are saved stack offsets
# and return sites for the Thwomp receipt and Koopa Bank notices.
NOTICES = {
    (3, BOWSER_SCENE, 0x800EDEEC): (
        (0xC8, 0x801090C8),
        (0xC8, 0x80107824),
        (0xC8, 0x801078B0),
        (0xC8, 0x80107988),
        (0xC8, 0x80107A78),
    ),
    (2, 0x3E, 0x80057A10): ((0xC0, 0x8010AF9C),),  # Western Land Boo warning
    (1, 0x47, 0x8004DE24): ((0x7C, 0x800F6B10),),
    (3, 0x48, 0x800EDF28): ((0x118, 0x8010AFD8), (0xC8, 0x8010B024)),
    (3, 0x48, 0x800EDEEC): ((0xF0, 0x8010B138),),
    (3, WOODS_SCENE, 0x800EDF28): (
        (0x118, 0x8010AB78),
        (0xC8, 0x8010ABC4),
        (0x118, 0x8010E638),
        (0x118, 0x800E28AC),  # Warp Block result
    ),
    (3, WOODS_SCENE, 0x800EDEEC): ((0xF0, 0x8010ACD8), (0xF0, 0x8010E54C)),
    (3, WOODS_SCENE, 0x800EE588): ((0x114, 0x8011A9CC),),  # round sign flip
}
NOTICE = -1  # Internal marker, never a native return address.
START_TAP = {1: 0x80047FD8, 2: 0x800500A4, 3: 0x800E5CB8}
SPIN = {1: {0x800444B0, 0x80044664}, 2: {0x8004B948}, 3: {0x800E09DC, 0x800E0F58}}
# Host arrival, item award, inventory flip and departure. The intervening
# question and the inventory selection run separate input tasks.
ITEM_ANIMATION = {
    0x800F70D0,  # final yield of MBStatusGrow, before the inventory opens
    0x800F81FC,
    0x800F8538,
    0x800F6DA0,
    0x800F6F4C,
    0x800F78CC,
    0x800F7A00,
    0x800F7BCC,
    0x800F7C5C,
    0x800F6E1C,
}
# Travel and cutscenes on Western Land. The train ticket, direction
# block, Boo service and target all have separate input loops.
WESTERN_TRAVEL = {
    0x80107484,
    0x80110898,
    0x801109CC,
    0x80110AA8,
    0x80110B20,
    0x80107B20,
    0x80110BC4,
    0x80110C00,
    0x80110C24,
    0x80110D44,
    0x80110D68,
    0x80110D80,
    0x80110DA4,
    0x8010A190,
    0x8010BBC0,
    0x8010BF98,
    0x8010A22C,
    0x8010AEFC,
}
BLOCK_REWARD = {
    0x800FDFF4,
    0x800FE0E4,
    0x800FE100,
    0x800FE110,
    0x800FE140,
    0x800DE67C,
    0x800DE700,
    0x800DE530,
    0x800DE790,
    0x800EE6E8,
    0x800E8EA0,
}
THWOMP = {0x800F6954, 0x800F6968, 0x800F6BA0, 0x800F6C24}


def woods_die_wait(e, task):
    """Distinguish a new roll from setup, impact and committed extra hits."""
    data = e.u32(task + 0x8C) - 0x80000000
    if not 0 < data <= 0x3FFFF8 or data & 3:
        return DIE_WAIT
    slot, stage = e.u32(data), e.u32(data + 4)
    if slot > 3 or slot != e.u8(LAYOUTS[3].system + 15):
        return DIE_WAIT
    if stage in (0, 2, 3):
        return DIE_TRANSITION
    # This is the count of dice already hit. Never read any die value.
    if stage == 1 and e.u8(0xCDBD8 + 76 * slot) in (1, 2):
        return EXTRA_DIE
    return DIE_WAIT


def board_tasks(e, scene=None):
    """Collect active one-frame waits, timed sleeps and retiring tasks."""
    sites = set()
    retiring = False
    top, sleep, vertical = SCHEDULER[e.game]
    ptr = e.u32(top)
    seen = set()
    while ptr:
        if (
            not 0x80000000 < ptr <= 0x803FFF70
            or ptr & 3
            or ptr in seen
            or len(seen) >= 128
        ):
            return set(), False
        seen.add(ptr)
        p = ptr - 0x80000000
        ip = e.u32(p + 0x30)
        if ip in STARTING[e.game]:
            sites.add(ip)
        if ip == sleep:
            status = e.u16(p + 0x1C)
            sp = e.u32(p + 0x2C) - 0x80000000
            if 0 < sp <= 0x3FFF60 and not sp & 3:
                caller = e.u32(sp + 0x14)
                if status == 0 and caller == vertical:
                    site = e.u32(sp + 0x28)
                    if e.game == 3 and scene == WOODS_SCENE and site == DIE_WAIT:
                        site = woods_die_wait(e, p)
                    if (
                        e.game == 3
                        and scene == WOODS_SCENE
                        and site == 0x800EDEEC
                        and sp + 0xC8 < 0x400000
                        and e.u32(sp + 0xC8) == 0x8010CEBC
                    ):
                        site = BOO_WARNING
                    for offset, pc in NOTICES.get((e.game, scene, site), ()):
                        if sp + offset < 0x400000 and e.u32(sp + offset) == pc:
                            site = NOTICE
                            break
                    sites.add(site)
                elif status in (0, 1):
                    sites.add(caller)
                elif status == 3:
                    retiring = True
        ptr = e.u32(p)
    return sites, retiring


def classify(game, board, sites):
    """An unknown wait or interactive prompt must go to the player."""
    if sites & INPUT[game]:
        return ""
    if (game, board) == (3, 3):
        if sites & WOODS_FRUIT:
            return ""
        if EXTRA_DIE in sites:
            return "Extra die"
        if sites & {
            DIE_TRANSITION,
            0x800DD03C,
            0x800DD09C,
            0x800DD0E0,
            0x800DD23C,
            0x800DD2BC,
            0x800DD4D0,
            0x800DD558,
            0x800DD5F8,
            0x800DD668,
        }:
            return "Rolling"
        if sites & WOODS_SIGNS:
            return "Sign animation"
        if sites & WOODS_SHOP:
            return "Shop animation"
        if sites & WOODS_BANK:
            return "Bank animation"
    if NOTICE in sites:
        return "Boo warning" if game == 2 else "Board notice"
    if game == 1 and sites & {0x800570A4, 0x8005701C}:
        return "Board transition"
    if sites & ROULETTE[game] or (game == 3 and sites & {0x800E0534, 0x800E0C94}):
        return "Minigame selection"
    if (
        ARROWS[game] in sites
        or sites & FORK_SETUP.get((game, board), set())
        or {1: 0x8003BEB4, 2: 0x80041640, 3: 0x800D7280}[game] in sites
    ):
        return "Route animation"
    if sites & (BANNER[game] | STARTING[game]):
        return "Turn intro"
    if ROLL[game] in sites:
        return "Rolling"
    if sites & WINDOW[game]:
        return "Dialogue animation"
    if game == 1 and board == 0 and sites & {0x800F9020, 0x800F9030}:
        return "Board event"
    if game == 1 and 0x8004D1BC in sites:
        return "Landing"
    if game == 2 and board == 0 and sites & WESTERN_TRAVEL:
        return "Board event"
    if game == 2 and sites & {0x80048900, 0x80048A08, 0x80048A10}:
        return "Block animation"
    if game == 3 and sites & BLOCK_REWARD:
        return "Block animation"
    if game == 3 and sites & ITEM_ANIMATION:
        return "Item animation"
    if game == 3 and board == 0:
        if sites & CHILLY_SHOP:
            return "Shop animation"
        if sites & CHILLY_BANK:
            return "Bank animation"
    if sites & LAND[game]:
        return "Landing"
    if WALK[game] in sites:
        return "Moving"
    return ""


def item_effect(sites):
    # Exchange sequence after choosing a Barter Box target. Only its
    # animation tasks are in W04. Selection uses the main window cursor.
    return bool(sites & (WOODS_ITEM | ITEM_ANIMATION | WOODS_BOO | WOODS_WARP)) or any(
        0x8011322C <= pc <= 0x801146C8 for pc in sites
    )


def woods_foreground(sites):
    """Ignore only a background die. A foreground choice always wins."""
    if DIE_WAIT in sites and (
        sites & (INPUT[3] - {DIE_WAIT}) or sites & WOODS_BUSY or item_effect(sites)
    ):
        return sites - {DIE_WAIT}
    return sites


WOODS_BUSY = (
    WOODS_SHOP
    | DUEL_MOTION
    | MP3_VS
    | WINDOW[3]
    | {NOTICE, BOO_WARNING, 0x800FFA34, 0x800EE9A8, 0x800ED0F8}
)


def decision_sites(e, scene):
    sites, retiring = board_tasks(e, scene)
    if e.game == 3 and (scene in LAYOUTS[3].boards[:6] or scene in MP3_EVENTS):
        if sites & MP3_TEXT:
            sites = (sites - MP3_TEXT) | {NOTICE}
        if scene == WOODS_SCENE:
            sites = woods_foreground(sites)
    return sites, retiring


def unrecognized_wait(session):
    """Internal comparison only. Never include scheduler sites in a request."""
    scene = session.s.scene()
    if session.game != 3 or scene != WOODS_SCENE or session.running():
        return None
    sites = decision_sites(session.e, scene)[0] - IDLE_TASKS
    if sites & (INPUT[3] | WOODS_FRUIT):
        return None
    return frozenset(sites)


def woods_roll(sites):
    """The active die alone, without an inventory cursor or another task."""
    return DIE_WAIT in sites and not any(
        0x80000000 <= pc < 0x80120000 or pc < 0
        for pc in sites - IDLE_TASKS - {DIE_WAIT}
    )


def empty_roll(session, sites):
    """Require the active pad, a real roll loop and an empty inventory."""
    s, e, g = session.s, session.e, session.game
    if sites & INPUT[g] != {ROLL_PROMPT[g]} or NOTICE in sites or BOO_WARNING in sites:
        return False
    if g == 3 and s.scene() not in LAYOUTS[3].boards[:6]:
        return False
    slot = e.u8(s.layout.system + {1: 29, 2: 31, 3: 15}[g])
    if type(slot) is not int or not 0 <= slot < 4:
        return False
    p = s.layout.players + s.layout.stride * slot
    if e.u8(p + (2 if g == 3 else 3)) != s.owner():
        return False
    inventory = {1: (), 2: (25,), 3: (24, 25, 26)}[g]
    if any(e.u8(p + index) != 255 for index in inventory):
        return False
    if g == 3 and s.scene() == WOODS_SCENE:
        # A suspended die can coexist with item effects. Never send A past
        # an unfamiliar foreground task or the inventory cursor.
        return woods_roll(sites)
    return dice_prompt(e.image(), g)


def prompt(e):
    scene = e.u32(LAYOUTS[3].scene) if e.game == 3 else None
    sites = decision_sites(e, scene)[0]
    # Interrupt queued neutral frames as soon as the wheel accepts Stop.
    if scene == BOWSER_SCENE and BOWSER_SPIN in sites and bowser_stop_visible(e):
        return {BOWSER_SPIN} | (sites & INPUT[3])
    if e.game == 3 and scene == WOODS_SCENE and sites & WOODS_FRUIT:
        return sites & WOODS_FRUIT
    return sites & INPUT[e.game]


def speakable(session, keys):
    """Publication is stricter than dispatch. Unknown prompts still get input."""
    sites = prompt(session.e)
    game = session.game
    if game == 3 and sites & WOODS_FRUIT:
        return bool(set(keys) & {"Left", "Right", "DLeft", "DRight"})
    if {1: 0x80041950, 2: 0x800487B4, 3: 0x800DD678}[game] in sites:
        # Looking at a map or opening the bag is not a roll.
        return "A" in keys
    choices = {
        1: {0x8003BF00, 0x8006FE20},
        2: {0x8004168C, 0x8008BC8C, 0x80048A20},
        3: {0x800D72CC, 0x8005E31C, 0x800FB3A0},
    }
    return bool(
        sites & choices[game] and set(keys) & {"A", "B", "Left", "Right", "Up", "Down"}
    )


def bowser_stop_visible(e):
    # The same task runs before, during and after the player's stop
    # prompt. Coast only while both the blue A and white label are absent.
    frame = e.image()
    if frame is None or frame.size != (960, 720) or frame.mode != "RGB":
        return True
    blue = frame.crop((402, 610, 445, 658)).get_flattened_data()
    white = frame.crop((448, 615, 555, 662)).get_flattened_data()
    return any(b > 140 and b > r * 1.6 and b > g * 1.4 for r, g, b in blue) or any(
        min(p) > 155 for p in white
    )


def bowser_animation(session, sites):
    if sites & INPUT[3]:
        return ""
    if BOWSER_SPIN in sites:
        return "" if bowser_stop_visible(session.e) else "Bowser roulette"
    if NOTICE in sites:
        return "Board notice"
    if sites & (BOWSER_ANIMATION | WINDOW[3]):
        return "Bowser animation"
    return ""


def animation(session, previous="", elapsed=0):
    """Return a spectator label only while the board is advancing unaided."""
    s = session.s
    scene = s.scene()
    thwomp = s.game == 1 and scene == 0x47
    bowser = s.game == 3 and scene == BOWSER_SCENE
    if (
        session.running()
        or s.original is not None
        or s.prompt_port is not None
        or session.stop == "check_screen"
        or (
            scene not in s.layout.boards
            and not thwomp
            and not (s.game == 3 and scene in MP3_EVENTS)
        )
    ):
        return ""
    sites, retiring = decision_sites(session.e, scene)
    # Some one-frame yields hold a non-code value or a data address.
    # Wait briefly with neutral input, never across a foreground prompt.
    if (
        s.game == 3
        and scene in (WOODS_SCENE, BOWSER_SCENE)
        and (previous != "Event transition" or elapsed < 6)
        and not any(
            0x80000000 <= pc < 0x80120000 or pc < 0 for pc in sites - IDLE_TASKS
        )
    ):
        return "Event transition"
    if s.game == 3 and scene in (LAST_FIVE, MAGIC_LAMP):
        if sites & INPUT[3]:
            return ""
        if NOTICE in sites:
            return "Board notice"
        return "Last five turns" if scene == LAST_FIVE else "Magic Lamp"
    if bowser:
        return bowser_animation(session, sites)
    # The Hidden Block message appears only after the public reveal. Its
    # confirmation cannot select an item. Do not match any choice loop.
    if (
        s.game == 3
        and NOTICE in sites
        and not sites & INPUT[3]
        and sites & {0x800DDF1C, 0x800DE3C4, 0x800DE224, 0x800DE67C}
    ):
        return "Block notice"
    if s.game == 3 and scene == WOODS_SCENE:
        if sites & WOODS_FRUIT:
            # The stick is already polled while the fruit is hidden. In both
            # trees the intro lasts 42 frames, then the icons descend for 62.
            # Wait only from a confirmed intro. A late join goes straight to
            # the player. Never read the randomized sides.
            if not sites & INPUT[3] and (
                sites & FRUIT_INTRO or (previous == "Fruit reveal" and elapsed < 80)
            ):
                return "Fruit reveal"
            return ""
        # Between item effects the background die can surface for 1–3
        # frames. Never press a button here or run through a real choice.
        if sites & INPUT[3] == {DIE_WAIT} and (
            previous in ("Item animation", "Dialogue animation")
            or (previous == "Item transition" and elapsed < 3)
        ):
            return "Item transition"
        if (
            sites & INPUT[3] == {DIE_WAIT}
            and not sites & {0x800E36DC, 0x800E3EC4}
            and previous != "Automatic roll"
            and (previous != "Roll display" or elapsed < 15)
            and (frame := session.e.image()) is not None
            and frame.size == (960, 720)
            and not dice_prompt(frame, 3)
        ):
            # The suspended die can resurface between two parts of an item
            # effect. Give the next task time to start without sending input.
            return "Roll display"
        if sites & INPUT[3]:
            return "Automatic roll" if empty_roll(session, sites) else ""
        if BOO_WARNING in sites:
            return "Boo warning"
        if NOTICE in sites:
            return "Board notice"
        if sites & FRUIT_RESULT:
            return "Fruit result"
        if item_effect(sites):
            return "Item animation"
        if sites & {0x800FFA34, 0x800EE9A8, 0x800ED0F8, 0x800CDBD0}:
            return "Board event"
        if sites & {0x800F29A8, 0x800FD098, 0x800FF8CC, 0x800FC584, 0x801171F8}:
            return "Turn intro"
    if not sites & INPUT[s.game] and s.game == 3 and scene in LAYOUTS[3].boards[:6]:
        if NOTICE in sites:
            return "Board notice"
        if sites & MP3_VS:
            return "Battle confirmation"
        # The entire entry-fee routine from the Goomba arrival through the
        # no-battle exit has no input except the separate text windows.
        if sites & MP3_BATTLE_INTRO or any(
            0x800FB624 <= pc < 0x800FC3D0 for pc in sites
        ):
            return "Battle animation"
        if sites & DUEL_MOTION:
            return "Duel animation"
        if sites & MP3_GAME_GUY:
            return "Game Guy animation"
        if scene == WOODS_SCENE and sites & WOODS_STAR:
            return "Star presentation"
        if sites & {0x800ECA80, 0x80060D40, 0x80060DC8, 0x80060FB8}:
            return "Dialogue animation"
    if empty_roll(session, sites):
        return "Automatic roll"
    if not sites or sites & INPUT[s.game]:
        return ""
    if thwomp and sites & THWOMP:
        return "Board transition"
    board = -1 if thwomp else s.layout.boards.index(scene)
    label = classify(s.game, board, sites)
    # One-frame yield between the two dice, or after the total clears.
    # Only coast with neutral input from a known roll, never across a prompt.
    if (
        (s.game, board) == (3, 3)
        and previous == "Rolling"
        and sites & {0x800CDC1C, 0x800DD660, 0x800CDBD0}
    ):
        return label or "Rolling"
    # The bank's closing window can yield once with a temporary stack.
    if (
        s.game == 3
        and board == 0
        and previous == "Dialogue animation"
        and 0x80135EF0 in sites
    ):
        return label or "Bank animation"
    # The one-player roulette briefly has no wait site while its task
    # starts. Bridge only the initial handoff, with neutral input.
    if not label and previous == "Minigame selection" and 0 < elapsed < 32:
        return previous
    if not label and retiring and previous:
        # The final two frames of a task may only have its cleanup callback.
        return previous
    return label


def advance_button(session, label, elapsed):
    """A fixed cadence only on confirmed no-choice loops. Recheck on every frame."""
    if label == "Automatic roll":
        return (
            elapsed % 15 in (0, 1, 2)
            and animation(session, "Roll display", 15) == label
        )
    if label == "Battle confirmation":
        return elapsed % 20 in (2, 3, 4) and animation(session) == label
    if label == "Extra die":
        # Only the compulsory second/third A press after a committed roll.
        return elapsed % 15 in (2, 3, 4) and animation(session) == label
    if label not in (
        "Turn intro",
        "Minigame selection",
        "Board notice",
        "Block notice",
        "Boo warning",
    ):
        return False
    # Some polls are on alternating video frames. Cover both parities.
    if elapsed % 30 not in (14, 15, 16):
        return False
    game = session.game
    sites, _ = decision_sites(session.e, session.s.scene())
    if game == 3 and session.s.scene() == WOODS_SCENE:
        if sites & WOODS_FRUIT:
            return False
        if label == "Boo warning":
            return BOO_WARNING in sites and not sites & INPUT[3]
    if label == "Block notice":
        return animation(session) == label
    if sites & INPUT[game]:
        return False
    if label in ("Board notice", "Boo warning"):
        return NOTICE in sites
    if label == "Turn intro":
        return START_TAP.get(game) in sites
    return bool(sites & SPIN[game])
