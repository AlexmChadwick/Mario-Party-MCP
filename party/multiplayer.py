"""Controller routing for a shared four-player match."""

from .activities import ACTIVITIES
from .control import Switch
from .decisions import board_tasks
from .timing import SNOWBALL, board_action, jump_now


class PartySwitch(Switch):
    def __init__(self, e, names):
        super().__init__(e)
        self.names = names
        self.players = [self.layout.players + i * self.layout.stride for i in range(4)]
        if sorted(self.pad(i) for i in range(4)) != list(range(4)):
            raise ValueError(
                "This opening does not have four distinct controller ports."
            )
        self.prompt_port = None
        self.last_port = 0
        self.timed = {}
        self.cpu_ports = set()
        self.presentation = False
        e.connect_pads(4)
        for p in self.players:
            e.put(p + self.flag, e.u8(p + self.flag) & ~1)
        self.sync()

    def set_cpu(self, port):
        """Reserve a permanent, native computer seat for a spectator match."""
        if self.original is not None:
            raise ValueError("Wait for the board before changing CPU seats.")
        self.cpu_ports.add(port)
        for i, p in enumerate(self.players):
            if self.pad(i) == port:
                self.e.put(p + self.flag, self.e.u8(p + self.flag) | 1)
                self.e.put(p + 1, self.layout.level)
                if self.game != 3:
                    self.e.put(p + 2, self.layout.level)

    def pad(self, slot):
        return self.e.u8(self.players[slot] + self.port)

    def current(self):
        slot = self.e.u8(self.layout.system + {1: 29, 2: 31, 3: 15}[self.game])
        return self.pad(slot) if slot < 4 else None

    def owner(self):
        if self.prompt_port is not None:
            return self.prompt_port
        port = self.current()
        if port in range(4):
            self.last_port = port
        return self.last_port

    def player(self):
        port = self.owner()
        return next(
            (p for i, p in enumerate(self.players) if self.pad(i) == port), None
        )

    def sync(self):
        e, l, scene = self.e, self.layout, self.scene()
        if scene != self.last_scene:
            self.last_scene = scene
            self.since = e.frame
            if scene in l.minigames and self.original is not None:
                self.history[-1]["activity"] = ACTIVITIES[self.game].get(
                    scene, "Minigame"
                )
        if self.checked != (e.frame, scene):
            self.checked = (e.frame, scene)
            self.timed = {}
            if scene in l.boards:
                index = l.boards.index(scene)
                for slot in range(4):
                    action = board_action(e, index, slot)
                    if action:
                        self.timed[slot] = action
            self.action = next(iter(self.timed.values()), None)
        auto = self.is_automatic()
        if auto or self.lease:
            if self.original is None:
                self.original = {
                    i: tuple(e.u8(p + k) for k in ([1] if self.game == 3 else [1, 2]))
                    for i, p in enumerate(self.players)
                }
                self.event("master_cpu")
                self.history[-1].update(
                    activity=self.action or ACTIVITIES[self.game].get(scene, "CPU"),
                    ports=[self.owner() + 1]
                    if not auto
                    else [self.pad(i) + 1 for i in self.timed]
                    if self.timed
                    else list(range(1, 5)),
                )
            for i, p in enumerate(self.players):
                if self.timed and i not in self.timed:
                    continue
                if self.lease and not auto and self.pad(i) != self.owner():
                    continue
                e.put(p + self.flag, e.u8(p + self.flag) | 1)
                for k in range(len(self.original[i])):
                    e.put(
                        p + 1 + k, 3 if self.game == 2 and 0 < scene < 0x3D else l.level
                    )
        elif self.original is not None:
            for i, p in enumerate(self.players):
                flag = int(self.pad(i) in self.cpu_ports)
                e.put(p + self.flag, (e.u8(p + self.flag) & ~1) | flag)
                for k, v in enumerate(self.original[i]):
                    e.put(p + 1 + k, v)
            self.original = None
            self.event("ai_resumed")
        return self.original is not None

    def tick(self, buttons=(0, 0, 0), *, acknowledge_boo=False):
        cpu = self.sync()
        mask = 1 << self.owner()
        if cpu:
            start = (
                self.scene() in self.layout.instructions
                and (self.e.frame - self.since) % 45 < 4
            )
            jumps = sum(
                1 << self.pad(i)
                for i, action in self.timed.items()
                if action == SNOWBALL and jump_now(self.e, i)
            )
            mask = 1 if start else jumps
            buttons = (8 if start else int(bool(jumps)), 0, 0)
        elif acknowledge_boo:
            # Only the addressed controller is polled by the warning.
            # The CPU defense above takes priority as soon as it starts.
            mask = 0b1111
        elif (
            self.presentation
            and self.game == 3
            and self.scene() == 0x4F
            and buttons[0] == 1
            and 0x8010A87C in board_tasks(self.e, 0x4F)[0]
        ):
            # Only the tied players' pads can hit their own results dice.
            # Give all seats the same tap, without reading dice or ranks.
            mask = 0b1111
        elif self.presentation or (
            self.scene() not in self.layout.boards and self.current() is None
        ):
            mask = 1
        self.e.route_pad(mask)
        self.e.advance(*buttons)
        self.lease = max(0, self.lease - 1)
        self.sync()
