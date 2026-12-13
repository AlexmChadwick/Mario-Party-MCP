"""Frame-boundary controller selection. Never replace a complete player flags word."""

from dataclasses import dataclass

from .activities import ACTIVITIES
from .timing import SNOWBALL, board_action, jump_now


@dataclass(frozen=True)
class Layout:
    scene: int
    system: int
    players: int
    stride: int
    spaces: int
    boards: tuple
    minigames: frozenset
    instructions: tuple
    level: int


LAYOUTS = {
    1: Layout(
        0xF09F4,
        0xED5C0,
        0xF32B0,
        48,
        0xD8100,
        tuple(range(0x36, 0x3E)),
        frozenset(range(0x35)),
        (0x6F,),
        2,
    ),
    2: Layout(
        0xFA63C,
        0xF93A8,
        0xFD2C0,
        52,
        0xE18D0,
        (0x3E, 0x41, 0x43, 0x45, 0x47, 0x49),
        frozenset(range(1, 0x3D)) | {0x3F, 0x42, 0x44, 0x46, 0x48, 0x4A},
        (0x5F, 0x60),
        2,
    ),
    3: Layout(
        0xCE200,
        0xCD058,
        0xD1108,
        56,
        0x105210,
        (*range(0x48, 0x4E), *range(0x5B, 0x61)),
        frozenset(range(1, 0x47)) | {0x6A},
        (0x70,),
        3,
    ),
}


class Switch:
    def __init__(self, engine):
        self.e = engine
        self.game = engine.game
        self.layout = LAYOUTS[self.game]
        self.port = 2 if self.game == 3 else 3
        self.flag = 4 if self.game == 3 else 7
        self.original = None
        self.lease = 0
        self.history = []
        self.last_scene = None
        self.since = 0
        self.action = None
        self.checked = None

    def scene(self):
        return self.e.u32(self.layout.scene)

    def player(self):
        # Turn order is shuffled. Resolve by controller port, never by HUD corner.
        matches = [
            self.layout.players + i * self.layout.stride
            for i in range(4)
            if self.e.u8(self.layout.players + i * self.layout.stride + self.port) == 0
        ]
        return matches[0] if len(matches) == 1 else None

    def event(self, action):
        self.history.append(
            {"frame": self.e.frame, "scene": self.scene(), "event": action}
        )
        self.history = self.history[-20:]

    def is_automatic(self):
        scene = self.scene()
        return (
            self.action is not None
            or scene in self.layout.instructions
            or scene in self.layout.minigames
            or (self.game == 1 and scene in {0x50, 0x5A, 0x5E})
        )

    def sync(self):
        e, l, scene = self.e, self.layout, self.scene()
        if self.last_scene != scene:
            self.since = e.frame
            self.last_scene = scene
            if scene in self.layout.minigames and self.original is not None:
                self.history[-1]["activity"] = ACTIVITIES[self.game].get(
                    scene, "Minigame"
                )
        player = self.player()
        if self.checked != (e.frame, scene, player):
            self.checked = (e.frame, scene, player)
            self.action = None
            if player is not None and scene in l.boards:
                slot = (player - l.players) // l.stride
                self.action = board_action(e, l.boards.index(scene), slot)
        auto = self.is_automatic()
        if player is None:
            return False
        offset = player + self.flag
        flags = e.u8(offset)
        if auto or self.lease > 0:
            if self.original is None:
                if flags & 1:
                    return False
                self.original = [
                    e.u8(player + i) for i in ([1] if self.game == 3 else [1, 2])
                ]
                self.event("master_cpu")
                if self.action:
                    self.history[-1]["activity"] = self.action
                elif scene in ACTIVITIES[self.game]:
                    self.history[-1]["activity"] = ACTIVITIES[self.game][scene]
            e.put(offset, flags | 1)
            for i in range(len(self.original)):
                e.put(
                    player + 1 + i,
                    3 if self.game == 2 and 0 < scene < 0x3D else l.level,
                )
        elif self.original is not None:
            e.put(offset, flags & ~1)
            for i, value in enumerate(self.original):
                e.put(player + 1 + i, value)
            self.original = None
            self.event("ai_resumed")
        return self.original is not None

    def tick(self, buttons=(0, 0, 0)):
        cpu = self.sync()
        if cpu:
            start = (
                self.scene() in self.layout.instructions
                and (self.e.frame - self.since) % 45 < 4
            )
            jump = False
            if self.action == SNOWBALL:
                slot = (self.player() - self.layout.players) // self.layout.stride
                jump = jump_now(self.e, slot)
            buttons = (8 if start else int(jump), 0, 0)
        self.e.advance(*buttons)
        self.lease = max(0, self.lease - 1)
        self.sync()
