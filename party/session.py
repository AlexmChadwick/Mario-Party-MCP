"""Session lifecycle. Board time is stopped between requests, CPU time runs freely."""

import json
import os
import select
import sys
import time
import zlib

from .camera import player_anchor
from .control import Switch
from .decisions import (
    LAST_FIVE,
    WOODS_FRUIT,
    WOODS_SCENE,
    advance_button,
    decision_sites,
    prompt,
    woods_roll,
)
from .display import Display, dice_prompt, native_options, native_settings
from .engine import LOCAL, Engine, controls
from .maps import routes, topology
from .multiplayer import PartySwitch
from .opening import opening
from .selection import board_cache, cache_opening, validate
from .selection import select as select_board
from .state import (
    RESULT,
    board,
    live_codes,
    phase,
    summary,
    transfer_pattern,
    verify_map,
)
from .tactics import live_forecast, turn_brief
from .woods import Woods, player_pattern


class Session:
    def __init__(self, game):
        self.e = Engine(game)
        self.game = game
        self.capture_step = None
        self.capture_halted = False
        self.s = Switch(self.e)
        self.display = Display(self.e)
        self.native_menus_enabled = True
        self.index = None
        self.autoplay = False
        self.auto_frames = 0
        self.settling = 0
        self.stop = ""
        self.opening = None
        self.opened = False
        self.cached = LOCAL / f"ready{game}.z"
        self.last_state = {}
        self.last_turn = None
        self.same_prompt = False

        self.requested = None
        self.selected = False

    def start(self, mode, window, board_index=None):
        validate(self.game, mode, board_index)
        self.requested = board_index
        if board_index is not None:
            self.cached = board_cache(self.game, board_index)
        if mode == "quick" and self.cached.exists():
            for _ in range(29):
                self.e.advance()
            self.e.load(zlib.decompress(self.cached.read_bytes()))
            for _ in range(6):
                self.step()
            if self.index != (board_index or 0) or not summary(self.s).get("liveMap"):
                raise ValueError(
                    "Quick-start state is incompatible. Use fresh startup."
                )
        elif mode != "manual":
            self.opening = opening(
                self.game,
                duel=mode == "duel" or (self.game == 3 and (board_index or 0) >= 6),
            )
            next(self.opening)
        if window:
            self.display.show()
        if self.opening is None and mode == "quick":
            if board_index is None:
                self.play(["A"], 5, 160)
            else:
                self.stop = "board_intro"
        elif mode == "manual":
            self.play([], 0, 200)
        else:
            self.stop = "opening"

    def info(self):
        z = summary(self.s, self.index)
        if isinstance(self.s, PartySwitch):
            z["turnPort"] = self.s.owner() + 1
            z["turnPlayer"] = self.s.names[z["turnPort"] - 1]
        z.update(
            running=self.running(),
            window=self.display.visible(),
            display=self.display.mode,
            captionStyle=self.display.preference,
            optionsOpen=self.display.focus is not None,
            stop=self.stop,
        )
        if z["phase"] == "board":
            frame = self.e.image()
            if z.get("liveMap"):
                z["playerAnchor"] = (
                    player_anchor(self.s, z["aiSlot"])
                    if z.get("aiSlot") is not None
                    else None
                )
            z["dicePrompt"] = bool(z.get("liveMap") and dice_prompt(frame, self.game))
            woods = self.game == 3 and self.s.scene() == WOODS_SCENE
            sites = decision_sites(self.e, WOODS_SCENE)[0] if woods else set()
            if woods and z.get("liveMap") and isinstance(self.s, PartySwitch):
                # Transparent HUD frames can fail the pixel test. A suspended
                # die behind an item or dialogue is not a new roll menu.
                z["dicePrompt"] = woods_roll(sites)
            if z["dicePrompt"]:
                # No movement has been awarded yet at the roll prompt.
                z.pop("movementCounter", None)
                z["promptControls"] = {
                    "A": "Roll",
                    "B": "Map" if self.game == 1 else "Item",
                    "R": "Overview" if self.game == 1 else "Map",
                    "Start": "Pause",
                }
                if self.game == 3:
                    z["promptControls"]["Z"] = "Board"
            if sites & WOODS_FRUIT:
                z["promptControls"] = {
                    "Left": "Pick left fruit",
                    "Right": "Pick right fruit",
                }
            elif 0x800FB3A0 in sites:
                z["promptControls"] = {
                    "DUp": "+1 coin",
                    "DDown": "-1 coin",
                    "DRight": "+10 coins",
                    "DLeft": "-10 coins",
                    "A": "Confirm wager",
                }
            z["pauseMenu"] = self.native_menus_enabled and native_options(
                frame, self.game
            )
            z["settingsMenu"] = self.native_menus_enabled and native_settings(
                frame, self.game
            )
        if self.stop == "board_intro":
            z["guidance"] = (
                "Opening board tour. Read the guide and advance dialogue with A. Stop when the dice prompt or a decision appears."
            )
        if self.opening:
            z["guidance"] = "Starting the match. Wait for setup to finish."
        if self.display.focus is not None:
            z["guidance"] = "AI Player Options is open. Use Up, Down, A or B."
        return z

    def render(self, picture=False, clean=False):
        self.last_state = self.info()
        return self.last_state, self.display.render(self.last_state, picture, clean)

    def running(self):
        return self.display.focus is None and (
            self.autoplay or self.opening is not None or self.settling > 0
        )

    def step(self, action=(0, 0, 0), *, acknowledge_boo=False):
        s = self.s
        old = s.scene()
        timed = s.action
        if acknowledge_boo:
            s.tick(action, acknowledge_boo=True)
        else:
            s.tick(action)
        new = s.scene()
        if new in s.layout.boards:
            self.index = s.layout.boards.index(new)
        if s.is_automatic() and s.original is not None and not self.autoplay:
            self.autoplay = True
            self.auto_frames = 0
            self.settling = 0
            self.stop = "automatic_cpu"
            self.display.caption = None
        if self.autoplay:
            self.auto_frames += 1
            if new in s.layout.boards and not s.is_automatic():
                self.autoplay = False
                self.settling = 0 if timed else 120
                self.stop = "timing_complete" if timed else "returning_to_board"
                s.event("board_returned")
            elif self.auto_frames >= 24000 or phase(s) == "menu_or_other":
                self.autoplay = False
                self.stop = "check_screen"
        if self.index is not None:
            turn = (
                self.index,
                self.e.u8(s.layout.system + (3 if self.game == 3 else 9)),
                self.e.u8(s.layout.system + {1: 29, 2: 31, 3: 15}[self.game]),
            )
            if turn != self.last_turn:
                self.display.caption = None
                if isinstance(s, PartySwitch):
                    s.prompt_port = None
                self.last_turn = turn
        if self.capture_step:
            self.capture_halted = not self.capture_step()
        if self.display.visible() and (
            time.monotonic() - self.display.last > 0.047 or old != new
        ):
            self.display.process_input()
            # Don't attach a thought bubble to a moving camera during input.
            self.display.render(dict(self.info(), advancing=True))

    def background(self):
        if self.opening:
            action = next(self.opening, None)
            if action is None:
                self.opening = None
                self.stop = "opening_interrupted"
            else:
                self.step(action)
                if (
                    self.requested is not None
                    and not self.selected
                    and self.e.frame > 4000
                ):
                    self.selected = select_board(self.s, self.requested)
                # Opening board overlays run briefly before the introduction.
                # Wait for the board to reload after turn order is finalized.
                if phase(self.s) == "introduction":
                    self.opened = True
                if (
                    self.opened
                    and phase(self.s) == "board"
                    and self.e.frame - self.s.since
                    >= (224 if self.requested is not None else 150)
                ):
                    self.opening = None
                    self.stop = "board_intro"
                    if self.requested is not None:
                        if self.index != self.requested or not self.selected:
                            self.stop = "board_selection_failed"
                        elif summary(self.s).get("liveMap"):
                            cache_opening(self.s, self.requested, summary(self.s))
                if self.autoplay:
                    self.opening = None
            return
        if self.settling:
            self.settling -= 1
            self.step()
            if not self.settling and not self.autoplay:
                self.stop = "back_on_board"
            return
        scene = self.s.scene()
        if self.game == 3 and scene == LAST_FIVE:
            # The last-five-turns presentation runs between the results and
            # the board. Native CPU ownership has ended, but autoplay still
            # waits for the board. Advance only the actual message windows.
            self.step(
                (
                    int(
                        advance_button(
                            self, "Board notice", self.e.frame - self.s.since
                        )
                    ),
                    0,
                    0,
                )
            )
        elif scene in RESULT[self.game]:
            self.step((1 if (self.e.frame - self.s.since) % 22 < 4 else 0, 0, 0))
        else:
            self.step()

    def play(self, keys, hold, after, x=0, y=0, stop_for_prompt=False):
        self.same_prompt = False
        d = self.display
        if d.focus is not None:
            if keys:
                d.option(keys[0])
            self.finish_menu()
            return
        if self.running():
            raise ValueError(
                "Automatic play in progress. Use observe or wait_for_board."
            )
        if (
            "CUp" in keys
            and phase(self.s) == "board"
            and (
                native_options(self.e.image(), self.game)
                or native_settings(self.e.image(), self.game)
            )
        ):
            if native_options(self.e.image(), self.game):
                self.play(["A"], 5, 155)
                d.return_pause = native_settings(self.e.image(), self.game)
            d.option("Options")
            return
        if (
            "Start" in keys
            and phase(self.s) == "board"
            and not native_options(self.e.image(), self.game)
        ):
            d.playfield = self.e.image()
        action = controls(keys, x, y)
        if (
            hold
            and (x or y or any(k != "Start" for k in keys))
            and not (d.paused or d.in_settings)
        ):
            d.caption = None
        self.stop = "step_complete"
        seat = self.s.owner() if isinstance(self.s, PartySwitch) else None
        input_sites = prompt(self.e) if stop_for_prompt else set()
        self.same_prompt = bool(input_sites)
        absent = 0
        # The tree may keep polling briefly as the chosen fruit falls.
        # Release the stick as requested and wait only on that same tree.
        fruit = bool(
            input_sites & WOODS_FRUIT
            and set(keys) & {"Left", "Right", "DLeft", "DRight"}
        )
        duration = hold + after
        for n in range(max(duration, 60) if fruit else duration):
            self.step(action if n < hold else (0, 0, 0))
            if self.running() or d.focus is not None or self.capture_halted:
                break
            if seat is not None and self.s.owner() != seat:
                self.stop = "next_player"
                break
            if stop_for_prompt and phase(self.s) in ("board", "board_event"):
                current = prompt(self.e)
                if fruit and n + 1 >= duration and not current & WOODS_FRUIT:
                    self.same_prompt = False
                    break
                if current - input_sites:
                    self.same_prompt = False
                    break
                # The roll loop briefly disappears for one frame at impact.
                absent = 0 if current else absent + 1
                if absent >= 2:
                    self.same_prompt = False
                    input_sites = set()
        if self.s.lease:
            self.s.lease = 0
            self.s.sync()

    def open_options(self):
        d = self.display
        if d.focus is not None:
            return
        if not self.running() and phase(self.s) == "board":
            frame = self.e.image()
            if dice_prompt(frame, self.game):
                self.play(["Start"], 5, 155)
                d.return_game = native_options(self.e.image(), self.game)
            if native_options(self.e.image(), self.game):
                self.play(["CUp"], 5, 0)
                return
        d.option("Options")

    def finish_menu(self):
        d = self.display
        if d.focus is None and (d.return_pause or d.return_game):
            back, resume = d.return_pause, d.return_game
            d.return_pause = d.return_game = False
            if back and native_settings(self.e.image(), self.game):
                self.play(["B"], 5, 155)
            if resume and native_options(self.e.image(), self.game):
                self.play(["Start"], 5, 155)
            return True
        return False

    def service_display(self):
        d = self.display
        redraw = d.process_input()
        redraw = self.finish_menu() or redraw
        if d.pending:
            key = d.pending.pop(0)
            if key == "Options":
                self.open_options()
                redraw = True
            elif not self.running():
                self.play(["Start" if key == "B" and d.paused else key], 5, 155)
                redraw = True
        if redraw:
            self.render()

    def checkpoint(self, name, load):
        if (
            self.autoplay
            or self.opening
            or self.settling
            or self.s.original is not None
        ):
            raise ValueError("Wait for the CPU to finish first.")
        if not name.isascii() or not name.isalnum() or len(name) > 32:
            raise ValueError("Use 1-32 letters or digits for a slot.")
        path = LOCAL / f"mp{self.game}-{name}.state"
        if load:
            header, data = path.read_bytes().split(b"\n", 1)
            meta = json.loads(header)
            self.e.load(zlib.decompress(data))
            self.e.frame = meta["frame"]
            self.index = meta["board"]
            self.display.caption = None
            self.display.focus = None
            self.display.return_game = self.display.return_pause = False
            self.display.playfield = None
            self.s = Switch(self.e)
            for _ in range(4):
                self.step()
            self.stop = "loaded"
        else:
            header = json.dumps({"frame": self.e.frame, "board": self.index}).encode()
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(header + b"\n" + zlib.compress(self.e.save(), 2))
            tmp.replace(path)
            self.stop = "saved"

    def request(self, command, **args):
        d = self.display
        picture = args.pop("picture", True)
        if command == "start":
            self.start(**args)
        elif command == "seats":
            if self.running() or self.index is None or self.info().get("duel"):
                raise ValueError("Wait for a four-player board.")
            self.s = PartySwitch(self.e, args["names"])
        elif command == "prompt":
            self.s.prompt_port = args["port"] - 1 if args["port"] else None
            d.caption = None
        elif command == "press":
            self.play(**args)
        elif command == "wait":
            deadline = time.monotonic() + args["seconds"]
            while self.running() and time.monotonic() < deadline:
                self.background()
        elif command == "plan":
            if self.running() or d.focus is not None:
                raise ValueError("Wait for board control first.")
            d.caption = (args["move"], args["reason"]) if args["move"] else None
        elif command == "delegate":
            if (
                phase(self.s) not in ("board", "board_event")
                or d.focus is not None
                or self.running()
            ):
                raise ValueError("Delegate only during a board action.")
            if self.s.player() is None or self.e.u8(self.s.player() + self.s.flag) & 1:
                raise ValueError("No human player on port 1.")
            self.s.lease = args["frames"]
            try:
                self.play([], 0, args["frames"])
            finally:
                self.s.lease = 0
                self.s.sync()
        elif command == "options":
            if args.get("window") is True:
                d.show()
            elif args.get("window") is False:
                d.close()
            if args.get("mode"):
                d.set_mode(args["mode"])
            if args.get("open_menu") is not None:
                if args["open_menu"]:
                    self.open_options()
                else:
                    d.focus = None
                    self.finish_menu()
        elif command == "checkpoint":
            self.checkpoint(**args)
        elif command in ("route", "map", "forecast", "brief"):
            if self.index is None:
                raise ValueError("No board has loaded yet.")
            b = board(self.game, self.index)
            codes = live_codes(self.s, b)
            pattern = transfer_pattern(self.s, b)
            if command == "map":
                if isinstance(pattern, Woods):
                    z = self.info()
                    if z.get("aiSlot") is not None:
                        pattern = pattern.for_player(z["players"][z["aiSlot"]])
                data = topology(self.game, self.index, codes, pattern)
                data["liveComparison"] = verify_map(self.s, b) if codes else None
                return data, None
            z = self.info()
            if "players" not in z:
                raise ValueError("No live player data.")
            slot = args["slot"] if args["slot"] is not None else z["aiSlot"]
            if slot is None or not 0 <= slot < len(z["players"]):
                raise ValueError("Player unavailable")
            p = z["players"][slot]
            if command == "brief":
                return turn_brief(z, slot, codes, pattern), None
            if command == "forecast":
                return live_forecast(z, slot, args["roll"], codes, pattern), None
            target = args["target"]
            if target is None:
                choices = z.get("star", {}).get("targets", [])
                if len(choices) != 1:
                    raise ValueError("Choose a destination space from the board map.")
                target = choices[0]
            return routes(
                self.game,
                self.index,
                (p["chain"], p["offset"]),
                target,
                codes,
                args["conditional"],
                p.get("reverse", False),
                player_pattern(pattern, p),
            ), None
        elif command != "observe":
            raise ValueError("Unknown command")
        return self.render(picture, args.get("clean", False))


def main():
    # C plugins sometimes print directly to stdout. Reserve a separate channel.
    replies = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    session = Session(int(sys.argv[1]))
    try:
        while True:
            session.service_display()
            background = session.running()
            if select.select([sys.stdin], [], [], 0 if background else 0.06)[0]:
                line = sys.stdin.readline()
                if not line:
                    break
                try:
                    data, img = session.request(**json.loads(line))
                    response = {"data": data, "image": img}
                except (
                    ValueError,
                    KeyError,
                    IndexError,
                    OSError,
                    RuntimeError,
                    zlib.error,
                ) as error:
                    response = {"error": str(error)}
                print(json.dumps(response, separators=(",", ":")), file=replies)
            elif background:
                session.background()
    finally:
        session.display.close()
        session.e.directory.cleanup()


if __name__ == "__main__":
    main()
