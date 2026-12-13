"""Mario Party MCP, macOS stdio entry point."""

import atexit
import base64
import json
import subprocess
import sys
import threading
import time
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP, Image
from pydantic import Field

from party import dolphin, prepare8, room, tycoon
from party.engine import CORE, ROOT
from party.maps import topology
from party.players import MOVE_LIMIT, REASON_LIMIT, caption_text
from party.rom import NAMES, rom_path
from party.selection import board_cache, validate

Game = Literal[1, 2, 3]
Player = Literal["Astra", "Sol", "Terra", "Luna"]
Key = Literal[
    "A",
    "B",
    "Start",
    "Z",
    "L",
    "R",
    "Up",
    "Down",
    "Left",
    "Right",
    "DUp",
    "DDown",
    "DLeft",
    "DRight",
    "CUp",
    "CDown",
    "CLeft",
    "CRight",
]
Axis = Annotated[int, Field(ge=-100, le=100)]
mcp = FastMCP(
    "Mario Party",
    instructions=(
        "For Mario Party 8 use start_tycoon, tycoon_status, tycoon_wait and tycoon_choose. For N64 solo play use start_game, observe and press on port 1. For four independent players use create_room and join_room from separate clients. "
        "In a room never start another game. Keep host keys and reconnect tickets private. For Codex auto wake register your own dedicated thread UUID using join_room, then end this turn. "
        "After a wake, join using its ticket. For ordinary clients use wait_for_turn. Only play while room.yourTurn is true. Read the image before acting. "
        "Use turn_brief to compare rolls, then board_map, route and forecast_roll for longer decisions. Announce a concise public move and tactical "
        "reason with show_move while planning. Use only the visible game situation in the caption. "
        "Minigames, instructions and recognized timing windows including Boo coin defense run automatically. Use wait_for_board when running is true. "
        "For other actions requiring frame timing, use delegate. Never skip a strategic choice blindly."
    ),
)


class Worker:
    def __init__(self):
        self.lock = threading.RLock()
        self.wii = None
        self.proc = None
        self.code = None
        self.ticket = None
        self.epoch = None

    def update(self, status):
        self.epoch = status["epoch"] if status["yourTurn"] else None
        return status

    def detach(self):
        self.code = self.ticket = self.epoch = None

    def shared(self, command, args):
        if command == "wait":
            command = "observe"
            args.pop("seconds", None)
        if command not in room.READ | room.WRITE:
            raise ValueError(
                "That operation is unavailable in a shared room. Leave the room first."
            )
        if command in room.WRITE:
            args["epoch"] = self.epoch
        result = room.rpc(self.code, command, self.ticket, **args)
        self.update(result["data"]["room"])
        return result

    def stop(self):
        with self.lock:
            if self.wii is not None:
                self.wii.d.close()
                self.wii = None
            if self.proc is None:
                return
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc.stdout.close()
            self.proc = None

    def call(self, command, **args):
        with self.lock:
            if self.wii:
                raise ValueError(
                    "Use tycoon_status, tycoon_wait, tycoon_choose or close_game for Wii."
                )
            if self.code:
                return response_items(self.shared(command, args))
            if command == "start":
                game = args.pop("game")
                if not CORE.is_file() or not rom_path(game).is_file():
                    raise ValueError(
                        "Core or game missing. See list_boards and README."
                    )
                self.stop()
                self.proc = subprocess.Popen(
                    [sys.executable, "-m", "party.session", str(game)],
                    cwd=ROOT,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    text=True,
                )
            if self.proc is None or self.proc.poll() is not None:
                raise ValueError("Call start_game first.")
            self.proc.stdin.write(json.dumps(dict(command=command, **args)) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(
                    "Game process exited. Check MCP stderr and the loaded core."
                )
            result = json.loads(line)
            if "error" in result:
                raise ValueError(result["error"])
            return response_items(result)


def response_items(result):
    items = [json.dumps(result["data"], separators=(",", ":"))]
    if result["image"]:
        items.append(Image(data=base64.b64decode(result["image"]), format="png"))
    return items


worker = Worker()
atexit.register(worker.stop)


@mcp.tool()
def create_room(
    game: Game = 3,
    board_index: Annotated[int, Field(ge=0, le=7)] = 0,
    window: bool = True,
    api_players: list[Player] | None = None,
    api_call_limit: Annotated[int, Field(ge=1, le=10000)] = 2000,
):
    """Start one local 4-player match. Share only code. Keep hostKey private.
    Starts automatically after four seats fill. Select API seats only with explicit authorization for metered calls.
    API profiles are configured locally via configure_players.py. The limit applies separately to each API seat.
    Other seats join from separate MCP clients or dedicated Codex threads.
    """
    if worker.code:
        raise ValueError("Already in a room.")
    return room.create(game, board_index, window, api_players or [], api_call_limit)


@mcp.tool()
def join_room(
    code: str,
    name: Player,
    thread_id: str | None = None,
    ticket: str | None = None,
    model: str | None = None,
):
    """Claim a seat or reconnect using a private ticket. Never share the ticket.
    For automatic Codex wake, supply this dedicated chat's own CODEX_THREAD_ID UUID on initial join, and optionally a model ID.
    This authorizes a local codex exec resume for your turns, using Codex usage. End the registration turn.
    A wake supplies its own ticket. Without thread_id, call wait_for_turn to sleep between turns.
    """
    with worker.lock:
        if worker.code or worker.proc or worker.wii:
            raise ValueError(
                "Already playing in this MCP client. Use another client for each seat."
            )
        data = room.rpc(
            code, "join", name=name, thread_id=thread_id, ticket=ticket, model=model
        )["data"]
        worker.code = code
        worker.ticket = data["ticket"]
        return worker.update(data)


@mcp.tool()
def room_status(code: str | None = None):
    """See seat occupancy, active player, CPU play, API counts and wake errors. Omit code for your seat."""
    if not code and not worker.code:
        raise ValueError("Provide a room code.")
    if worker.code and code in (None, worker.code):
        return worker.update(room.rpc(worker.code, "status", worker.ticket)["data"])
    return room.rpc(code, "status")["data"]


@mcp.tool()
def wait_for_turn(seconds: Annotated[int, Field(ge=1, le=3600)] = 40):
    """Block until your seat is needed, a test ends, or timeout. Stop on testComplete.
    Repeat on timeout. On yourTurn call observe and play.
    Registered Codex threads should end their turn instead, and let the host resume them.
    """
    if not worker.code:
        raise ValueError("Join a room first.")
    result = room.rpc(worker.code, "sleep", worker.ticket, seconds=seconds)["data"]
    return worker.update(result)


@mcp.tool()
def give_prompt(port: Annotated[int, Field(ge=0, le=4)]):
    """Only for a visible out-of-turn prompt. Wake that port without advancing time. Use 0 to return to the moving player."""
    return worker.call("prompt", port=port, picture=False)


@mcp.tool()
def leave_room():
    """Release this seat. Play stops until someone takes it. Disconnecting without leaving preserves your seat."""
    try:
        if worker.code:
            room.rpc(worker.code, "leave", worker.ticket)
    except (FileNotFoundError, ConnectionRefusedError):
        pass
    finally:
        worker.detach()
    return "Left room"


@mcp.tool()
def manage_room(
    code: str,
    host_key: str,
    action: Literal["pause", "resume", "show", "retry", "release", "close"],
    name: Player | None = None,
):
    """Host only. Retry a failed wake, pause or resume, show the window, release a seat by name, or close the room and discard unsaved play."""
    return room.rpc(code, "manage", host_key, action=action, name=name)["data"]


@mcp.tool()
def list_boards():
    """List the board indexes and local game/core availability without starting emulation."""
    try:
        available = dolphin.disc().is_file() and dolphin.RUNNER.is_file()
    except (OSError, ValueError):
        available = False
    return {
        "core": CORE.is_file(),
        "games": [
            {
                "game": g,
                "available": rom_path(g).is_file(),
                "boards": [
                    {
                        "index": i,
                        "name": n,
                        "duel": g == 3 and i >= 6,
                        "cachedOpening": board_cache(g, i).is_file(),
                    }
                    for i, n in enumerate(names)
                ],
            }
            for g, names in NAMES.items()
        ]
        + [
            {
                "game": 8,
                "available": available,
                "tool": "start_tycoon",
                "boards": [
                    {
                        "index": 0,
                        "name": tycoon.TITLE,
                        "duel": False,
                        "cachedOpening": prepare8.OPENING.is_file(),
                    }
                ],
            }
        ],
    }


@mcp.tool()
def start_tycoon(player: Player = "Astra", turns: Literal[20, 35, 50] = 20):
    """Start Koopa's Tycoon Town vs three Very Hard CPUs. Use tycoon_status, tycoon_wait and tycoon_choose. No paid API calls."""
    with worker.lock:
        if worker.code or worker.proc or worker.wii:
            raise ValueError("Close the current game or leave the room first.")
        d = dolphin.Dolphin()
        try:
            prepare8.start(d, turns)
            worker.wii = tycoon.SingleSeat(d, player)
            worker.wii.control.board_view()
        except Exception:
            worker.wii = None
            d.close()
            raise
        return {"game": 8, "player": player, "turns": turns, "rules": tycoon.RULES}


@mcp.tool()
def tycoon_status():
    """Read all seven hotel ledgers, turn order and live DK or Bowser spaces without advancing the Wii or calling a model."""
    with worker.lock:
        if not worker.wii:
            raise ValueError("Use start_tycoon first.")
        return worker.wii.status()


@mcp.tool()
def tycoon_wait(seconds: Annotated[int, Field(ge=1, le=3600)] = 40):
    """Wait for the next genuine board choice. Repeat if running. A pending decision is stable until submitted."""
    with worker.lock:
        if not worker.wii:
            raise ValueError("Use start_tycoon first.")
        session = worker.wii
    # Release the emulator lock between slices so a status read or a close
    # needn't wait for a long minigame to end.
    deadline = time.monotonic() + seconds
    while True:
        with worker.lock:
            if worker.wii is not session:
                raise ValueError("The Wii session has closed.")
            result = session.wait(min(0.25, deadline - time.monotonic()))
            if result.get("finished"):
                import io

                image = io.BytesIO()
                session.d.image().save(image, format="PNG")
                return [json.dumps(result), Image(data=image.getvalue(), format="png")]
            if not result["running"] or time.monotonic() >= deadline:
                return result
        time.sleep(0)


@mcp.tool()
def tycoon_choose(decision_id: str, choice: Annotated[int, Field(strict=True)]):
    """Submit one listed integer. The game handles dice, dart timing and minigames automatically."""
    with worker.lock:
        if not worker.wii:
            raise ValueError("Use start_tycoon first.")
        return worker.wii.choose(decision_id, choice)


@mcp.tool()
def start_game(
    game: Game,
    mode: Literal["quick", "fresh", "manual", "duel"] = "quick",
    window: bool = True,
    board_index: Annotated[int, Field(ge=0, le=11)] | None = None,
):
    """Replace this session. Choose board_index from list_boards for a specific board, including Duel indexes 6–11 in game 3. Quick uses cached openings. Omit board_index to start at the default first turn.
    Fresh runs menus automatically. Duel chooses a two-player board in game 3. Manual boots normally for other boards, characters or modes.
    When running is true, use wait_for_board. Set window false for headless testing.
    """
    validate(game, mode, board_index)
    return worker.call(
        "start", game=game, mode=mode, window=window, board_index=board_index
    )


@mcp.tool()
def observe(picture: bool = True, clean: bool = False):
    """Get a frozen frame, turn order, all players, items, public Star routes, standings and control history. Set clean=true to see under a bubble."""
    return worker.call("observe", picture=picture, clean=clean)


@mcp.tool()
def press(
    keys: list[Key],
    hold: Annotated[int, Field(ge=0, le=180)] = 5,
    after: Annotated[int, Field(ge=0, le=900)] = 35,
    x: Axis = 0,
    y: Axis = 0,
    picture: bool = True,
):
    """Press buttons together for hold frames then release for after frames. [] waits.
    Up/Down/Left/Right are analog. Positive x is right, positive y is down.
    Start opens the game's pause screen. CUp there opens AI Player Options. Use arrows, A and B.
    """
    return worker.call(
        "press", keys=keys, hold=hold, after=after, x=x, y=y, picture=picture
    )


@mcp.tool()
def show_move(
    move: Annotated[str, Field(max_length=MOVE_LIMIT)],
    reason: Annotated[str, Field(max_length=REASON_LIMIT)] = "",
):
    """Publish a short proposed move and optional public tactical benefit in the active player's thought bubble.
    Example move 'Take the upper path' and reason 'It reaches Boo before the leader.' Empty move clears it.
    """
    return worker.call(
        "plan",
        move=caption_text(move, MOVE_LIMIT),
        reason=caption_text(reason, REASON_LIMIT),
    )


@mcp.tool()
def display_options(
    mode: Literal["off", "move", "details"] | None = None,
    window: bool | None = None,
    open_menu: bool | None = None,
):
    """Show or hide the window. Open or close the in-game AI options panel. Display mode persists per title.
    'details' shows a move and a brief public reason. 'move' omits the reason. 'off' hides both.
    """
    return worker.call("options", mode=mode, window=window, open_menu=open_menu)


@mcp.tool()
def board_map(
    game: Game | None = None, index: Annotated[int, Field(ge=0, le=11)] | None = None
):
    """Read all spaces, coordinates, chains, conditional exits and visible tiles.
    Omit both fields for the live map. Supply both to study a board offline.
    """
    if game is None and index is None:
        return worker.call("map")
    if game is None or index is None:
        raise ValueError("Supply both game and index, or neither.")
    return topology(game, index)


@mcp.tool()
def route(
    target: Annotated[int, Field(ge=0, le=255)] | None = None,
    slot: Annotated[int, Field(ge=0, le=3)] | None = None,
    conditional: bool = True,
):
    """Compare paths by first branch. Defaults to your turn-order slot and the active Star.
    Set conditional false to exclude conditional links. Estimates exclude forced events and teleports.
    """
    return worker.call("route", target=target, slot=slot, conditional=conditional)


@mcp.tool()
def turn_brief(slot: Annotated[int, Field(ge=0, le=3)] | None = None):
    """Compare the ten normal rolls, nearest landmarks, opponents and junction directions.
    Includes Star reach by roll, estimated affordability or Duel salary. Defaults to port 1. Time stays frozen.
    """
    return worker.call("brief", slot=slot)


@mcp.tool()
def forecast_roll(
    roll: Annotated[int, Field(ge=1, le=30)] | None = None,
    slot: Annotated[int, Field(ge=0, le=3)] | None = None,
):
    """Simulate the given number of spaces remaining, from a live player position.
    Omit roll during movement in any title, including Duel to use the remaining count. Supply the active slot for an opponent. Compare landings, branch directions, encounters, estimated bank costs and Star budgets. No time passes.
    """
    return worker.call("forecast", roll=roll, slot=slot)


@mcp.tool()
def delegate(frames: Annotated[int, Field(ge=1, le=900)] = 120):
    """Give the native CPU a bounded board action for mashing, timing, or another difficult input.
    Call before the prompt initializes when possible. It may make decisions during these frames.
    Minigames already take over automatically.
    """
    return worker.call("delegate", frames=frames)


@mcp.tool()
def wait_for_board(
    seconds: Annotated[int, Field(ge=1, le=35)] = 15, picture: bool = True
):
    """Wait for automatic setup or CPU play to finish. Repeat if running remains true.
    Ordinary board time stays frozen between actions.
    """
    return worker.call("wait", seconds=seconds, picture=picture)


@mcp.tool()
def checkpoint(
    name: Annotated[str, Field(pattern="^[A-Za-z0-9]{1,32}$")], load: bool = False
):
    """Save or replace a named local slot for this game. Use load=true to restore with four refresh frames."""
    return worker.call("checkpoint", name=name, load=load)


@mcp.tool()
def close_game():
    """Close this game and its window. Unsaved play is discarded."""
    if worker.code:
        raise ValueError(
            "Use leave_room to release your seat, or manage_room to close the match."
        )
    worker.stop()
    return "Closed"


if __name__ == "__main__":
    try:
        mcp.run(transport="stdio")
    finally:
        worker.stop()
