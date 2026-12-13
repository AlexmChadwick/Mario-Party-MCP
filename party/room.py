"""A local room owns one emulator. Only the main thread touches the core."""

import http.client
import json
import os
import re
import secrets
import select
import socket
import subprocess
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from uuid import UUID

from .decisions import advance_button, animation, prompt, speakable, unrecognized_wait
from .engine import LOCAL, ROOT
from .multiplayer import PartySwitch
from .players import NAMES, can_retry, decide, decision_failure, profiles, wake_codex
from .selection import board_cache, validate
from .session import Session
from .state import phase
from .tactics import planning_map

ROOMS = LOCAL / "rooms"
READ = {"observe", "brief", "forecast", "route", "map"}
WRITE = {"press", "plan", "delegate", "prompt"}
MAX_RETRIES = 5


def address(code):
    if not re.fullmatch("[a-f0-9]{16}", code):
        raise ValueError("Use the 16-character room code.")
    return str(ROOMS / code)


def rpc(code, command, token=None, **args):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(180 + args.get("seconds", 0))
        sock.connect(address(code))
        sock.sendall(
            json.dumps({"command": command, "token": token, "args": args}).encode()
            + b"\n"
        )
        with sock.makefile("rb") as f:
            line = f.readline()
    if not line:
        raise ValueError("Room closed.")
    result = json.loads(line)
    if "error" in result:
        raise ValueError(result["error"])
    return result


def create(game, index, window, api_players, limit):
    validate(game, "quick", index)
    if index >= 6 and game == 3:
        raise ValueError("Duel has only two players. Choose a four-player board.")
    if not board_cache(game, index).is_file():
        raise ValueError("Prepare this opening with start_game(board_index=...) first.")
    if len(set(api_players)) != len(api_players) or not set(api_players) <= set(NAMES):
        raise ValueError("Select each API player at most once.")
    profiles(api_players)
    ROOMS.mkdir(exist_ok=True, mode=0o700)
    code = secrets.token_hex(8)
    host = secrets.token_urlsafe()
    path = address(code)
    config = {
        "code": code,
        "host": host,
        "game": game,
        "index": index,
        "window": window,
        "api_players": api_players,
        "limit": limit,
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "party.room"],
        cwd=ROOT,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    proc.stdin.write(json.dumps(config).encode() + b"\n")
    proc.stdin.close()
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline and proc.poll() is None:
        if os.path.exists(path):
            try:
                result = rpc(code, "status", host)["data"]
                return dict(result, hostKey=host)
            except ConnectionRefusedError:
                pass
        time.sleep(0.08)
    if proc.poll() is None:
        proc.terminate()
    raise ValueError(
        "Room did not open. Check the cached opening, core, and local socket permissions."
    )


@dataclass
class Seat:
    kind: str
    key: str = field(default_factory=secrets.token_urlsafe, repr=False)
    thread: str | None = None
    model: str | None = None
    ticket: str | None = None
    process: object = None
    history: deque = field(default_factory=lambda: deque(maxlen=8), repr=False)
    objective: str = field(default="", repr=False)
    turn_starts: deque = field(default_factory=lambda: deque(maxlen=4), repr=False)
    commentary: deque = field(default_factory=lambda: deque(maxlen=8), repr=False)
    publication: dict | None = None
    calls: int = 0
    error: str = ""
    retries: int = 0
    retry_at: float = 0
    retry_reason: str = ""

    def reset_retry(self):
        self.retries = 0
        self.retry_at = 0
        self.retry_reason = ""


class Room:
    def __init__(self, session, code, host, api, limit, *, preview_turns=0):
        self.game = session
        self.code = code
        self.host = host
        self.api = api
        self.limit = limit
        self.protection = None
        self.finale = 0
        self.finale_tap = 0
        self.score_frames = 0
        self.seats = {n: Seat("api") for n in api}
        self.pending = None
        self.caption = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.closed = False
        self.paused = False
        self.preview_turns = preview_turns
        self.preview_round = 1
        self.test_complete = False
        self.window_open = bool(session.display.visible())
        self.menu_owner = None
        self.thread_owners = {}
        self.ready = None
        self.epoch = 0
        self.woken = None
        self.waiting = []
        self.coast = 0
        self.animation = ""
        self.spoken_by = None
        self.stalled_inputs = 0
        self.animation_frames = 0
        self.guide = 1 if session.stop == "board_intro" else 0
        self.first_banner = False
        self.last_input = time.monotonic()
        self.wake_at = 0
        self.refresh()

    def menu_open(self):
        d = self.game.display
        return d.focus is not None or d.paused or d.in_settings

    def refresh(self):
        a = self.game
        # All three games increment the counter *before* the end-of-round
        # minigame. Coast through the transition without assigning a seat,
        # then let automatic CPU play finish the game and its results.
        if self.preview_turns and not self.test_complete and not a.running():
            turn = a.e.u8(a.s.layout.system + (3 if a.game == 3 else 9))
            if turn > self.preview_turns:
                if phase(a.s) == "transition":
                    self.coast = self.coast or 370
                else:
                    self.test_complete = True
                    a.render()
            elif phase(a.s) == "board":
                self.preview_round = turn
        if self.test_complete:
            self.paused = True
        if (
            not self.finale
            and self.protection
            and a.stop == "check_screen"
            and a.s.scene() == {1: 0x43, 2: 0x52, 3: 0x4F}.get(a.game)
        ):
            self.finale = 1
            a.s.presentation = True
        owner = None
        menu = self.menu_open()
        if not menu:
            self.menu_owner = None
        if len(self.seats) == 4 and not (
            self.paused
            or self.closed
            or a.running()
            or self.coast
            or self.guide
            or self.finale
            or (menu and self.menu_owner != NAMES[a.s.owner()])
        ):
            owner = NAMES[a.s.owner()]
        if self.ready != owner:
            self.stalled_inputs = 0
            if self.ready in self.seats:
                self.seats[self.ready].ticket = None
            self.epoch += 1
            self.ready = owner
            self.woken = None
            self.wake_at = time.monotonic() + 2
            self.caption = None

    def status(self, name=None):
        return {
            "code": self.code,
            "players": {
                n: {
                    "mode": s.kind,
                    "calls": s.calls,
                    "error": s.error or None,
                    "retry": s.retries,
                    "retrySeconds": max(0, int(s.retry_at - time.monotonic() + 0.999)),
                    "retryReason": s.retry_reason,
                }
                if (s := self.seats.get(n))
                else None
                for n in NAMES
            },
            "seat": name,
            "active": self.ready,
            "yourTurn": self.ready is not None and self.ready == name,
            "epoch": self.epoch,
            "paused": self.paused,
            "testComplete": self.test_complete,
            "viewerMenu": self.menu_owner is None and self.menu_open(),
            "window": self.window_open,
            "closed": self.closed,
            "waitingFor": [n for n in NAMES if n not in self.seats],
            "automatic": len(self.seats) == 4
            and not self.paused
            and (
                self.game.running()
                or bool(self.coast or self.guide or self.finale or self.animation)
            ),
            "frame": self.game.e.frame,
            "apiCallLimitPerSeat": self.limit,
        }

    def join(self, name, thread_id=None, ticket=None, model=None):
        if name not in NAMES:
            raise ValueError("Unknown seat.")
        seat = self.seats.get(name)
        if seat:
            if (
                not ticket
                or seat.kind == "api"
                or ticket not in (seat.key, seat.ticket)
            ):
                raise ValueError(
                    "Seat already taken. Use your private reconnect ticket."
                )
            if ticket == seat.ticket:
                if self.ready != name:
                    raise ValueError("That wake expired.")
                seat.ticket = None
        else:
            if ticket:
                raise ValueError("No such reservation.")
            if thread_id:
                thread_id = str(UUID(thread_id))
                if self.thread_owners.get(thread_id, name) != name:
                    raise ValueError(
                        "Use a different dedicated Codex chat for each player."
                    )
                if model and not re.fullmatch(
                    r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}", model
                ):
                    raise ValueError("Invalid model name.")
                self.thread_owners[thread_id] = name
            seat = Seat("codex" if thread_id else "mcp", thread=thread_id, model=model)
            self.seats[name] = seat
        self.refresh()
        return dict(self.status(name), ticket=seat.key)

    def advance(self, cmd, args):
        a = self.game
        before = a.s.owner()
        if (
            cmd == "press"
            and isinstance(a.s, PartySwitch)
            and self.seats[NAMES[before]].kind == "api"
        ):
            args["stop_for_prompt"] = True
        data, image = a.request(cmd, **args)
        if cmd == "plan":
            # Spectator-only, intentionally separate from model memory and
            # public room status. Only an explicitly published move belongs here.
            self.seats[NAMES[before]].publication = (
                {
                    "move": args["move"],
                    "reason": args.get("reason", ""),
                    "turn": data.get("turn", 0),
                }
                if args["move"]
                else None
            )
            if self.protection and args["move"]:
                self.protection.plan()
        if cmd in WRITE:
            if (
                cmd == "press"
                and before == a.s.owner()
                and self.seats[NAMES[before]].kind != "api"
            ):
                self.menu_owner = NAMES[before]
            self.last_input = time.monotonic()
            if not a.running() and cmd not in ("prompt", "plan"):
                if phase(a.s) == "transition":
                    self.coast = 370
                elif before != a.s.owner():
                    self.coast = 270
            self.refresh()
        return data, image

    def request(self, command, token, args):
        name = next(
            (
                n
                for n, s in self.seats.items()
                if s.kind in ("codex", "mcp") and token == s.key
            ),
            None,
        )
        if command == "join":
            return self.join(**args), None
        if command == "status":
            return self.status(name), None
        if command == "manage":
            if token != self.host:
                raise ValueError("Host key required.")
            op = args["action"]
            if op == "close":
                self.closed = True
            elif op == "show":
                self.game.display.show()
                self.window_open = True
                self.game.render()
            elif op in ("pause", "resume"):
                self.paused = op == "pause"
            elif op == "retry":
                if not self.ready:
                    raise ValueError("No active player.")
                s = self.seats[self.ready]
                if not s.error:
                    raise ValueError("This seat has no failed wake or API request.")
                s.error = ""
                self.stalled_inputs = 0
                s.reset_retry()
                self.woken = None
            elif op == "release":
                self.release(args["name"])
            else:
                raise ValueError("Unknown host command.")
            self.refresh()
            return self.status(), None
        if name is None:
            raise ValueError("Join a seat first.")
        if command == "leave":
            self.release(name)
            return self.status(), None
        if command not in READ | WRITE:
            raise ValueError("Unavailable in shared play.")
        if command in WRITE:
            if self.ready != name or args.pop("epoch", None) != self.epoch:
                raise ValueError(
                    "Not your current turn. Call room_status or wait_for_turn."
                )
            if command == "prompt" and args["port"] not in range(5):
                raise ValueError("Invalid port")
        if command in ("forecast", "route", "brief") and args.get("slot") is None:
            args["slot"] = next(
                i for i in range(4) if self.game.s.pad(i) == NAMES.index(name)
            )
        data, img = self.advance(command, args)
        data["room"] = self.status(name)
        return data, img

    def release(self, name):
        if name not in self.seats:
            raise ValueError("Seat not occupied.")
        seat = self.seats.pop(name)
        if name == self.menu_owner:
            self.menu_owner = None
        if seat.process and seat.process.poll() is None:
            seat.process.terminate()
        self.api.pop(name, None)
        self.refresh()

    @staticmethod
    def remember_start(seat, state):
        slot = state.get("aiSlot")
        players = state.get("players", [])
        if slot not in range(len(players)) or not state.get("liveMap"):
            return
        if slot == state.get("activeSlot") and (
            not seat.turn_starts or seat.turn_starts[-1]["turn"] != state["turn"]
        ):
            player = players[slot]
            seat.turn_starts.append(
                {
                    "turn": state["turn"],
                    "space": player["space"],
                    "stars": player["stars"],
                    "coins": player["coins"],
                    "items": list(player["items"]),
                    "starTargets": state.get("star", {}).get("targets", []),
                }
            )

    def advance_animation(self, previous):
        a = self.game
        label = animation(a, previous, self.animation_frames)
        if not label:
            return False
        # Boo waits for the victim's pad, not the current player's. Only
        # acknowledge the non-branching warning in all-API matches.
        if label == "Boo warning" and any(
            seat.kind != "api" for seat in self.seats.values()
        ):
            return False
        if label == "Automatic roll" and previous != label:
            # Preserve the round checkpoint and public starting position even
            # if the player never needs a request during this entire turn.
            name = self.ready
            if self.protection and a.stop == "back_on_board":
                self.protection.boundary(decision=True)
                if (
                    self.paused
                    or self.ready != name
                    or animation(a, "Roll display", 15) != label
                ):
                    return True
            self.remember_start(self.seats[name], a.info())
        if previous != label:
            self.animation_frames = 0
        self.stalled_inputs = 0
        self.animation = label
        self.spoken_by = None
        tap = advance_button(a, label, self.animation_frames)
        self.animation_frames += 1
        before = a.s.owner()
        if tap and label == "Boo warning":
            a.step((1, 0, 0), acknowledge_boo=True)
        else:
            a.step((int(tap), 0, 0))
        self.last_input = time.monotonic()
        if not a.running():
            if phase(a.s) == "transition":
                self.coast = 370
            elif a.s.owner() != before:
                self.coast = 270
        self.refresh()
        return True

    def dispatch(self):
        if self.paused:
            return
        previous, self.animation = self.animation, ""
        name = self.ready
        if not name:
            return
        a = self.game
        seat = self.seats[name]
        if seat.error or seat.kind == "mcp":
            return
        if seat.kind == "cpu":
            if a.stop == "check_screen" or phase(a.s) == "menu_or_other":
                seat.error = "Check the game screen before continuing."
                return
            before = a.s.owner()
            a.step()
            self.last_input = time.monotonic()
            if a.s.owner() != before and not a.running():
                self.coast = 270
            self.refresh()
            return
        if seat.kind == "codex":
            if seat.process and seat.process.poll() is None:
                return
            if self.woken == self.epoch:
                if seat.process:
                    seat.error = "Codex ended before passing the turn. Reconnect or ask the host to retry."
                return
            if time.monotonic() < self.wake_at:
                return
            if self.protection and not self.protection.before(name, False):
                return
            self.woken = self.epoch
            seat.ticket = secrets.token_urlsafe()
            try:
                seat.process = wake_codex(
                    seat.thread, self.code, name, seat.ticket, seat.model
                )
            except OSError:
                seat.error = "Codex could not start. Check the CLI and retry."
            return
        if self.pending or self.caption or time.monotonic() < seat.retry_at:
            return
        # Never move a retry, prepaid reply or manual prompt to another frame.
        can_wait = (
            isinstance(a.s, PartySwitch)
            and self.animation_frames < 900
            and not seat.retries
            and not self.menu_open()
            and not (
                self.protection
                and (self.protection.answer or self.protection.waiting_for)
            )
        )
        if can_wait and self.advance_animation(previous):
            return
        if self.protection and not self.protection.ready_for_request(name):
            return
        if self.protection and self.protection.replay(name):
            return
        if can_wait and self.protection and self.advance_animation(previous):
            return
        self.animation_frames = 0
        if self.protection and a.stop == "back_on_board":
            self.protection.boundary(decision=True)
            if self.paused or self.ready != name:
                return
        if self.at_limit(name):
            seat.error = (
                "API call limit reached. Choose Raise limit to continue."
                if self.protection
                else "API call limit reached. Release the seat to switch to MCP."
            )
            return
        state = a.info()
        if state.get("phase") == "menu_or_other" or state.get("stop") == "check_screen":
            seat.error = "Check game screen before continuing."
            return
        slot = state.get("aiSlot")
        if state.get("liveMap") and state["phase"] == "board":
            players = state["players"]
            if (
                slot not in range(len(players))
                or players[slot]["port"] != NAMES.index(name) + 1
            ):
                seat.error = (
                    "Player assignment is unclear. Check the board before retrying."
                )
                return
            self.remember_start(seat, state)
        public = {
            "state": state,
            "yourObjective": seat.objective,
            "yourTurnStarts": list(seat.turn_starts),
            "yourPreviousCommentary": list(seat.commentary),
        }
        if seat.retry_reason:
            public["previousAttemptError"] = seat.retry_reason
        elif self.stalled_inputs >= 2:
            public["previousAttemptError"] = (
                "The same prompt is still open. Check the cursor and visible options "
                "before repeating an input. A disabled option cannot be confirmed."
            )
        if state.get("liveMap") and state["phase"] == "board":
            try:
                public["brief"] = a.request("brief", slot=None)[0]
                if (
                    state.get("movementCounter")
                    and state["activeSlot"] == state["aiSlot"]
                ):
                    public["remaining"] = a.request("forecast", slot=None, roll=None)[0]
                # Supply the whole board for planning and forks, without
                # charging for the extra map on routine dialogue advances.
                paths = public.get("remaining", {}).get("outcomes", [])
                if state.get("dicePrompt") or any(p["decisions"] for p in paths):
                    public["boardMap"] = planning_map(a.request("map")[0])
            except (ValueError, KeyError, IndexError):
                # Chain offsets can be transient during scripted transfers.
                public["routeUnavailable"] = True
        seat.calls += 1
        if self.protection and not self.protection.before(name, True):
            seat.calls -= 1
            self.protection.waiting_for = None
            return
        self.pending = (
            self.epoch,
            a.e.frame,
            self.pool.submit(
                decide, self.api[name], name, public, a.e.image(), tuple(seat.history)
            ),
        )

    def at_limit(self, name):
        count = self.seats[name].calls
        if self.protection:
            count = max(count, self.protection.attempts.get(name, 0))
        return count >= self.limit

    def failed_decision(self, reason, retryable, delay=0):
        seat = self.seats[self.ready]
        if retryable and not self.at_limit(self.ready) and seat.retries < MAX_RETRIES:
            seat.retry_at = time.monotonic() + max(delay, 2**seat.retries)
            seat.retries += 1
            seat.retry_reason = reason
        else:
            if retryable and self.at_limit(self.ready):
                reason = (
                    "API call limit reached. Choose Raise limit to continue."
                    if self.protection
                    else "API call limit reached. Release the seat to switch to MCP."
                )
            elif retryable:
                reason = f"Stopped after {MAX_RETRIES} retries. {reason}"
            seat.error = reason
            seat.reset_retry()
        if self.protection:
            self.protection.waiting_for = None
            self.protection.after()

    def public_action(self, name, action):
        # Filter before the reading pause, autosave, sidebar, history and
        # voiceover cue. Never change the actual move or private objective.
        if (
            action.move
            and isinstance(self.game.s, PartySwitch)
            and (self.spoken_by == name or not speakable(self.game, action.keys))
        ):
            return action.model_copy(update={"move": "", "reason": ""})
        return action

    def finish_api(self):
        if self.paused:
            return
        if self.pending and self.pending[2].done():
            epoch, frame, future = self.pending
            self.pending = None
            if epoch != self.epoch or frame != self.game.e.frame:
                return
            try:
                action = future.result()
            except (
                ValueError,
                OSError,
                RuntimeError,
                TypeError,
                KeyError,
                IndexError,
                http.client.HTTPException,
            ) as exc:
                self.failed_decision(
                    decision_failure(exc), can_retry(exc), getattr(exc, "delay", 0)
                )
                return
            action = self.public_action(self.ready, action)
            if self.protection and not self.protection.received(self.ready, action):
                return
            if action.move:
                self.advance(
                    "plan",
                    {"move": action.move, "reason": action.reason, "picture": False},
                )
            if self.paused:
                return
            self.caption = (
                epoch,
                frame,
                action,
                time.monotonic()
                + (1.3 if action.move and self.game.display.visible() else 0),
            )
        if self.caption and time.monotonic() >= self.caption[3]:
            epoch, frame, action, _ = self.caption
            self.caption = None
            if epoch != self.epoch or frame != self.game.e.frame:
                return
            seat = self.seats[self.ready]
            if self.protection:
                self.protection.answer = None
            check_progress = (
                isinstance(self.game.s, PartySwitch)
                and action.prompt_port == -1
                and not action.delegate
                and action.keys in ([], ["A"])
            )
            before = unrecognized_wait(self.game) if check_progress else None
            try:
                if action.prompt_port != -1:
                    self.advance(
                        "prompt", {"port": action.prompt_port, "picture": False}
                    )
                elif action.delegate:
                    self.advance(
                        "delegate", {"frames": action.delegate, "picture": False}
                    )
                else:
                    self.advance(
                        "press",
                        {
                            "keys": action.keys,
                            "hold": action.hold,
                            "after": action.after,
                            "picture": False,
                        },
                    )
            except ValueError:
                self.failed_decision(
                    "Move unavailable on this screen. Choose a different input.",
                    self.game.e.frame == frame and seat.kind == "api",
                )
                return
            if isinstance(self.game.s, PartySwitch):
                self.spoken_by = (
                    self.ready
                    if not action.delegate
                    and action.prompt_port == -1
                    and self.game.same_prompt
                    and epoch == self.epoch
                    and (action.move or self.spoken_by == self.ready)
                    else None
                )
                # Animated backgrounds defeat image hashes. Count only waits
                # and single A presses that leave the same input loop open.
                # Navigation, new menus and seat changes reset the count.
                stalled = (
                    check_progress
                    and epoch == self.epoch
                    and (
                        self.game.same_prompt
                        or (
                            before is not None
                            and before == unrecognized_wait(self.game)
                        )
                    )
                )
                self.stalled_inputs = self.stalled_inputs + 1 if stalled else 0
                if self.stalled_inputs >= 4:
                    seat.error = (
                        "Four attempts left the same prompt open. Check the "
                        "selection before retrying."
                    )
                    self.stalled_inputs = 0
            seat.reset_retry()
            # Commit only after a valid action, to the player who submitted it
            # even when the action transfers control to another player.
            if action.objective:
                seat.objective = "" if action.objective == "-" else action.objective
            if action.move and seat.publication:
                seat.commentary.append({"frame": frame, **seat.publication})
            if action.keys or action.delegate or action.prompt_port != -1:
                seat.history.append(
                    {
                        "frame": frame,
                        "move": action.move,
                        "reason": action.reason,
                        "keys": action.keys,
                        "delegate": action.delegate,
                        "prompt_port": action.prompt_port,
                    }
                )
            if self.protection:
                self.protection.after()

    def tick(self):
        a = self.game
        a.service_display()
        if self.window_open and not a.display.visible():
            self.window_open = False
            self.paused = True
        if not self.paused and len(self.seats) == 4 and a.display.focus is None:
            if self.finale:
                # Keep presses inside the awards. Never confirm a new game.
                ceremony = (
                    a.s.scene() in {1: (0x43,), 2: (0x52, 0x4F), 3: (0x4F,)}[a.game]
                )
                tap = self.finale_tap > 0 or (
                    ceremony and self.finale >= 180 and self.finale % 180 < 4
                )
                self.score_frames = 0 if ceremony else self.score_frames + 1
                self.finale_tap = max(0, self.finale_tap - 1)
                a.step((int(tap), 0, 0))
                self.finale += 1
                # Pause after the rank animations settle, before the native
                # results slide away to the coin bank in all-CPU games.
                standings = self.score_frames == {1: 540, 2: 330, 3: 400}[a.game]
                if standings or self.finale % 10800 == 0:
                    self.paused = True
                    a.render()
                    if standings and self.protection:
                        self.protection.hold_standings()
            elif a.running():
                self.guide = 0
                a.background()
                if not a.running():
                    a.render()
            elif self.guide:
                # Each cached board tour ends with a distinct scene transition.
                # Stop sending A at that boundary, before the first player acts.
                if phase(a.s) == "transition":
                    self.guide = 0
                    self.first_banner = True
                    self.coast = 370
                    a.stop = "turn_start"
                elif (
                    self.guide > 1750
                    or phase(a.s) != "board"
                    or (self.guide % 5 == 1 and a.info().get("dicePrompt"))
                ):
                    self.guide = 0
                    a.stop = "check_opening"
                    a.render()
                else:
                    a.step((int(self.guide % 20 < 5), 0, 0))
                    self.guide += 1
            elif self.coast:
                self.coast -= 1
                # The initial START banner waits indefinitely for a tap. Send
                # it once on the calibrated tour, never to an open roll menu.
                tap = False
                if self.first_banner and self.coast == 129:
                    z = a.info()
                    tap = (
                        z["phase"] == "board"
                        and not z["dicePrompt"]
                        and z.get("movementCounter") == 0
                    )
                    self.first_banner = False
                a.step((int(tap), 0, 0))
                if (
                    a.running()
                    or (self.coast % 5 == 0 and a.info().get("dicePrompt"))
                    or (
                        not self.first_banner
                        and isinstance(a.s, PartySwitch)
                        and (
                            a.s.scene() in a.s.layout.boards
                            or phase(a.s) == "board_event"
                        )
                        and self.seats[NAMES[a.s.owner()]].kind == "api"
                        and prompt(a.e)
                    )
                ):
                    self.coast = 0
                if not self.coast:
                    self.first_banner = False
                    a.render()
        self.refresh()
        if self.protection and (a.stop == "back_on_board" or self.finale == 1):
            self.protection.boundary()
        self.finish_api()
        self.dispatch()


def reply(client, data=None, image=None, error=None):
    try:
        client.sendall(
            json.dumps(
                {"error": error} if error else {"data": data, "image": image},
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )
    except OSError:
        pass
    finally:
        client.close()


def serve(room, listener, viewer=None):
    while not room.closed:
        if viewer is not None and not viewer(room):
            break
        if time.monotonic() - room.last_input > 4 * 3600:
            break
        room.tick()
        for item in room.waiting[:]:
            client, key, deadline = item
            state = room.request("status", key, {})[0]
            if (
                state["yourTurn"]
                or state["testComplete"]
                or not state["seat"]
                or time.monotonic() >= deadline
            ):
                reply(client, state)
                room.waiting.remove(item)
        moving = (
            (
                room.game.running()
                or room.finale
                or room.animation
                or room.coast
                or room.guide
                or (
                    room.ready
                    and room.seats[room.ready].kind == "cpu"
                    and not room.seats[room.ready].error
                )
            )
            and not room.paused
            and room.game.display.focus is None
            and len(room.seats) == 4
        )
        if not select.select([listener], [], [], 0 if moving else 0.06)[0]:
            continue
        client, _ = listener.accept()
        client.settimeout(5)
        try:
            with client.makefile("rb") as f:
                packet = json.loads(f.readline(16384))
            cmd, key, args = packet["command"], packet["token"], packet["args"]
            if cmd == "sleep":
                state = room.request("status", key, {})[0]
                if not state["seat"]:
                    raise ValueError("Join a player first.")
                if not state["yourTurn"] and not state["testComplete"]:
                    room.waiting.append(
                        (
                            client,
                            key,
                            time.monotonic() + min(3600, max(1, args["seconds"])),
                        )
                    )
                    continue
                reply(client, state)
            else:
                data, img = room.request(cmd, key, args)
                reply(client, data, img)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            RuntimeError,
        ) as exc:
            reply(client, error=str(exc))
    for client, _, _ in room.waiting:
        reply(client, room.status())


def main():
    os.umask(0o077)
    config = json.loads(sys.stdin.readline())
    path = address(config["code"])
    a = Session(config["game"])
    a.start("quick", config["window"], config["index"])
    a.request("seats", names=NAMES, picture=False)
    room = Room(
        a,
        config["code"],
        config["host"],
        profiles(config["api_players"]),
        config["limit"],
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.bind(path)
        try:
            sock.listen(16)
            serve(room, sock)
        finally:
            os.unlink(path)
            a.display.close()
            for seat in room.seats.values():
                if seat.process and seat.process.poll() is None:
                    seat.process.terminate()
            room.pool.shutdown(wait=False, cancel_futures=True)
            a.e.directory.cleanup()


if __name__ == "__main__":
    main()
