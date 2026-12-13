"""Private control pipe between the Mac app and its single match process."""

import json
import os
import secrets
import select
import socket
import sys
import time
from uuid import UUID

from .engine import CORE
from .players import NAMES, Profile, profiles
from .recording import RecordingError
from .recovery import Protection
from .room import ROOMS, Room, Seat, address, serve
from .selection import board_cache, validate
from .session import Session
from .state import phase


def roster(config):
    rows = config["seats"]
    shared_key = config.pop("sharedKey", "")
    if len(rows) != 4 or not 1 <= config["limit"] <= 10000:
        raise ValueError("Select four seats and a call limit from 1 to 10,000.")
    cpu, api, threads = [], {}, {}
    for i, (name, row) in enumerate(zip(NAMES, rows)):
        kind = row["kind"]
        if kind == "cpu":
            cpu.append(i)
        elif kind == "saved":
            api.update(profiles([name]))
        elif kind in ("api", "shared"):
            try:
                api[name] = Profile(
                    model=row["model"].strip(),
                    key=(shared_key if kind == "shared" else row["key"]).strip(),
                )
            except (ValueError, KeyError):
                raise ValueError(
                    f"Check the OpenAI model, key and style for {name}."
                ) from None
        elif kind == "codex":
            try:
                thread = str(UUID(row["thread"].strip()))
            except (ValueError, KeyError):
                raise ValueError(
                    f"Enter a dedicated Codex thread UUID for {name}."
                ) from None
            if thread in threads.values():
                raise ValueError("Choose a separate chat for each Codex seat.")
            threads[name] = thread
        elif kind != "open":
            raise ValueError("Unknown seat type.")
    return cpu, api, threads


class Watch:
    def __init__(self, output):
        self.output = output
        self.buffer = b""
        self.next = 0
        self.scores = []
        self.turn = 0
        self.total = 0
        self.notice = ""

    def command(self, r, packet):
        cmd = packet["action"]
        if cmd == "mode":
            if packet["value"] not in ("off", "move", "details"):
                raise ValueError("Unknown caption mode.")
            r.game.display.mode = packet["value"]
            r.game.render()
        elif cmd == "cpu":
            name = packet["name"]
            if name not in NAMES or r.game.s.original is not None:
                raise ValueError("Wait for board control.")
            if name in r.seats:
                if not r.seats[name].error:
                    raise ValueError("That player is already connected.")
                r.release(name)
            r.game.s.set_cpu(NAMES.index(name))
            r.seats[name] = Seat("cpu")
            r.refresh()
            r.game.render()
        elif cmd == "limit":
            r.protection.increase_limit(int(packet["value"]))
        elif cmd == "pause":
            r.protection.pause()
        elif cmd == "resume":
            r.protection.resume()
        elif cmd == "retry":
            r.protection.waiting_for = None
            r.request("manage", r.host, {"action": "retry"})
        elif cmd == "close":
            r.request("manage", r.host, {"action": cmd})
        elif cmd == "tap" and r.finale:
            r.finale_tap = 4
        elif cmd == "tap" and r.ready and r.seats[r.ready].kind == "cpu":
            r.seats[r.ready].error = ""
            r.advance(
                "press", {"keys": ["A"], "hold": 4, "after": 12, "picture": False}
            )
        else:
            raise ValueError("Wait until a CPU seat has control.")

    def __call__(self, r):
        if select.select([0], [], [], 0)[0]:
            chunk = os.read(0, 65536)
            if not chunk:
                return False
            self.buffer += chunk
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                self.notice = ""
                try:
                    self.command(r, json.loads(line))
                except (ValueError, KeyError) as exc:
                    self.notice = str(exc)
                except (OSError, RuntimeError, RecordingError) as exc:
                    r.protection.fail(exc)
                self.next = 0
        if r.closed:
            return False
        now = time.monotonic()
        protection = r.protection
        if now >= protection.last_check + 0.5:
            protection.last_check = now
            protection.check()
        if now >= self.next:
            self.next = now + 0.35
            a = r.game
            z = a.info()
            if z.get("liveMap") and z.get("players") and phase(a.s) == "board":
                self.scores = [
                    {k: p[k] for k in ("port", "stars", "coins", "character")}
                    for p in z["players"]
                ]
                self.total = z["turns"]
                self.turn = min(z["turn"], self.total)
            if r.preview_turns:
                self.total = r.preview_turns
                self.turn = r.preview_round
            status = r.status()
            if r.animation:
                status["active"] = None
            status.update(
                selectedGame=a.game,
                attempts=protection.attempts,
                completedTurn=protection.last_round,
                selectedBoard=z.get("board", ""),
                thoughts={
                    n: s.publication for n, s in r.seats.items() if s.publication
                },
                scores=self.scores,
                turn=self.turn,
                total=self.total,
                activity="Final results"
                if r.finale
                else r.animation or z.get("activity") or "",
                phase=z["phase"],
                notice=protection.problem or self.notice,
                recording=str(protection.folder or ""),
                captured=protection.encoder.frames if protection.encoder else 0,
                saved=protection.saved,
                blocked=bool(protection.problem),
                path=str(a.display.path),
                guide=bool(r.guide),
            )
            self.output(status)
        return True


def run(config, output):
    game, index = config["game"], config["index"]
    if game == 8:
        from .wii_studio import watch

        return watch(config, output, roster(config))
    validate(game, "quick", index)
    if game == 3 and index >= 6:
        raise ValueError("Select a four-player board.")
    if not CORE.exists():
        raise ValueError("The Mupen64Plus-Next core is missing.")
    if not board_cache(game, index).exists():
        raise ValueError("Open this board once with the MCP to prepare the opening.")
    cpu, api, threads = roster(config)
    kinds = [s["kind"] for s in config["seats"]]
    config.pop("seats")
    ROOMS.mkdir(mode=0o700, parents=True, exist_ok=True)
    a = Session(game)
    # The embedded viewer pauses through the host controls. API players cannot
    # press Start or C-Up, and native CPUs never open these menus. A scoreboard
    # can match their pixel patterns and leave the room waiting for a viewer.
    a.native_menus_enabled = any(kind in ("open", "codex") for kind in kinds)
    a.start("quick", False, index)
    a.request("seats", names=NAMES, picture=False)
    turns = config.setdefault("turns", 20)
    if turns not in (2, 20, 35, 50):
        raise ValueError("Select the two-turn test or 20, 35 or 50 turns.")
    preview_turns = 2 if turns == 2 else 0
    # Avoid endgame events and last-five-turn rules during a short test.
    a.e.put(a.s.layout.system + (2 if game == 3 else 7), 20 if preview_turns else turns)
    a.display.embedded = True
    a.display.mode = config["mode"]
    room = Room(
        a,
        secrets.token_hex(8),
        secrets.token_urlsafe(),
        api,
        config["limit"],
        preview_turns=preview_turns,
    )
    for port in cpu:
        a.s.set_cpu(port)
        room.seats[NAMES[port]] = Seat("cpu")
    for name, thread in threads.items():
        room.join(name, thread_id=thread)
    room.refresh()
    guard = Protection(room, config, kinds)
    a.render()
    path = address(room.code)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.bind(path)
        try:
            sock.listen(16)
            serve(room, sock, Watch(output))
        finally:
            os.unlink(path)
            try:
                guard.save()
            except (OSError, RuntimeError, RecordingError):
                output(
                    {
                        "failure": "Could not save the latest turn. Use Resume for the previous board autosave."
                    }
                )
            finally:
                try:
                    guard.stop_encoder()
                except (OSError, RecordingError) as exc:
                    output({"failure": str(exc)})
            a.display.close()
            for seat in room.seats.values():
                if seat.process and seat.process.poll() is None:
                    seat.process.terminate()
            room.pool.shutdown(wait=False, cancel_futures=True)
            a.e.directory.cleanup()


if __name__ == "__main__":
    os.umask(0o077)
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)

    def emit(state):
        print(json.dumps(state, separators=(",", ":")), file=out)

    try:
        run(json.loads(sys.stdin.buffer.readline()), emit)
    except BrokenPipeError:
        pass
    except (OSError, ValueError, RuntimeError, KeyError, RecordingError) as exc:
        emit(
            {
                "failure": str(exc)
                if isinstance(exc, (ValueError, RecordingError))
                else "Could not open the match. Check the game files and macOS file permissions."
            }
        )
