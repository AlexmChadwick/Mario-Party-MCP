"""Autosave boundaries for the desktop spectator. No keys, transcripts or tickets."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import zlib
from functools import cache
from pathlib import Path

from .engine import LOCAL
from .multiplayer import PartySwitch
from .players import API_INSTRUCTIONS, NAMES, Action
from .recording import MODES, Encoder, RecordingError, ensure_space, needed
from .state import phase

SAVES = LOCAL / ("test-matches" if os.getenv("PARTY_WATCH_TEST") == "1" else "matches")


@cache
def protocol_id(*, legacy_captions=False):
    schema = Action.model_json_schema()
    if legacy_captions:
        # 1.6.1 included these local limits in the fingerprint even though
        # decide() removes maxLength before sending the schema to players.
        schema["properties"]["move"]["maxLength"] = 40
        schema["properties"]["reason"]["maxLength"] = 62
    policy = [API_INSTRUCTIONS, schema]
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def model_id(room, name):
    profile = room.api.get(name)
    return hashlib.sha256(profile.model.encode()).hexdigest() if profile else None


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("wb") as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    tmp.replace(path)


class Protection:
    def __init__(self, room, config, kinds):
        self.r = room
        self.cfg = config
        self.kinds = kinds
        self.path = SAVES / room.code
        self.origin = room.code
        self.attempts = {}
        self.last_round = 0
        self.branch = None
        self.mode = config.get("record", "off")
        self.folder = None
        self.encoder = None
        self.problem = ""
        self.saved = -1
        self.core_key = None
        self.compressed = None
        self.core_size = 0
        self.last_check = 0
        self.waiting_for = None
        self.answer = None
        self.pending_pause = None
        self.last_view = None
        self.repeats = 0
        if self.mode not in MODES:
            raise ValueError("Unknown recording format.")
        if config.get("resume"):
            self.restore(config["resume"])
        if self.mode != "off":
            self.destination(config.get("folder", ""))
        self.path.mkdir(mode=0o700, parents=True)
        self.usage()
        self.save()
        if self.mode != "off":
            self.start(config.get("folder", ""))
        room.protection = self
        room.game.capture_step = self.frame

    def usage(self, reserve=None):
        """The experiment budget spans branches. Never put this ledger in a prompt."""
        directory = SAVES / ".usage"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / (self.origin + ".json")
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                try:
                    totals = json.loads(path.read_bytes())
                    if set(totals) != set(NAMES) or not all(
                        type(v) is int and v >= 0 for v in totals.values()
                    ):
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise RecordingError(
                        "Cannot verify the saved API counts."
                    ) from None
            else:
                totals = {
                    n: self.r.seats[n].calls if n in self.r.seats else 0 for n in NAMES
                }
            self.attempts = totals
            if reserve:
                if totals[reserve] >= self.r.limit:
                    self.r.seats[
                        reserve
                    ].error = "API call limit reached. Choose Raise limit to continue."
                    return False
                self.save()
                totals[reserve] += 1
            if reserve or not path.exists():
                atomic(path, json.dumps(totals).encode())
            return True

    def increase_limit(self, value):
        if not self.r.limit < value <= 10000:
            raise ValueError("Choose a higher limit up to 10,000 per player.")
        # Also persist during an automatic minigame when core saves are suspended.
        atomic(self.path / "limit.json", json.dumps(value).encode())
        self.r.limit = value
        for name, seat in self.r.seats.items():
            if (
                seat.error.startswith("API call limit")
                and self.attempts.get(name, 0) < value
            ):
                seat.error = ""
        self.save()

    def boundary(self, *, decision=False):
        """Capture after automatic results, before the next dispatch or Codex wake."""
        r, a = self.r, self.r.game
        if self.problem or r.pending or r.caption or self.waiting_for or self.answer:
            return
        if a.running() or a.s.original is not None:
            return
        if r.finale == 1:
            completed = self.cfg["turns"]
        elif a.stop == "back_on_board" and phase(a.s) == "board":
            completed = a.e.u8(a.s.layout.system + (3 if a.game == 3 else 9)) - 1
        else:
            return
        if not self.last_round < completed <= self.cfg["turns"]:
            return
        # Loading a core snapshot and re-rendering the turn banner can
        # produce a different first picture. Freeze the exact API frame
        # before constructing turn memory, reserving usage or requesting.
        if (
            not decision
            and not r.test_complete
            and not r.finale
            and isinstance(a.s, PartySwitch)
            and (seat := r.seats.get(NAMES[a.s.owner()]))
            and seat.kind == "api"
        ):
            return
        old = self.last_round
        self.last_round = completed
        try:
            self.save()
            if self.saved != a.e.frame:
                self.last_round = old
                return
            turns = self.path / "turns"
            turns.mkdir(mode=0o700, exist_ok=True)
            point = turns / f"{completed:02d}"
            # Atomic autosave replacements cannot mutate this hard-linked snapshot.
            with tempfile.TemporaryDirectory(dir=turns) as stage:
                stage = Path(stage)
                state = stage / "match.state"
                os.link(self.path / "match.state", state)
                meta = json.loads((self.path / "info.json").read_bytes())
                meta.update(
                    id=str(point.relative_to(SAVES)),
                    completedTurn=completed,
                    digest=hashlib.sha256(state.read_bytes()).hexdigest(),
                )
                atomic(stage / "info.json", json.dumps(meta).encode())
                stage.rename(point)
        except (OSError, RuntimeError, RecordingError) as exc:
            self.last_round = old
            self.fail(exc)

    def destination(self, folder):
        base = Path(folder)
        if not base.is_absolute():
            raise RecordingError("Choose a recording folder.")
        if base == Path.home() / "Movies" / "Party Watch":
            base.mkdir(exist_ok=True)
        ensure_space(base, needed(self.cfg))
        return base

    def start(self, folder):
        base = self.destination(folder)
        tag = time.strftime("%Y-%m-%d %H.%M.%S")
        title = f"Party Watch {tag} MP{self.r.game.game} {self.r.code[:6]}"
        # A fast encoder restart can land in the same second as the first clip.
        try:
            self.folder = base / title
            self.folder.mkdir(mode=0o700)
        except FileExistsError:
            self.folder = Path(tempfile.mkdtemp(dir=base, prefix=title + " part-"))
        self.encoder = Encoder(self.folder, self.mode)
        try:
            self.encoder.start(self.r)
        except Exception:
            self.stop_encoder()
            raise
        self.problem = ""

    def stop_encoder(self):
        if self.encoder:
            encoder, self.encoder = self.encoder, None
            encoder.finish()

    def core_snapshot(self):
        """One core serialization per frame. Mupen can finish a hardware tick
        while serializing, so take this before constructing a model request.
        Rewriting metadata for reservations and replies must not tick again.
        """
        a = self.r.game
        key = (a.e.frame, frozenset(a.s.cpu_ports))
        if key == self.core_key:
            return True
        owner = a.s.owner()
        raw = a.e.save()
        a.s.checked = None
        a.s.sync()
        if a.s.original is not None:
            a.autoplay = True
            a.auto_frames = a.settling = 0
            a.stop = "automatic_cpu"
            self.r.refresh()
            return False
        if owner != a.s.owner():
            self.r.coast = 270
            a.s.prompt_port = None
            a.display.caption = None
            self.r.refresh()
        self.compressed = zlib.compress(raw + a.e.image().tobytes(), 1)
        self.core_size = len(raw)
        self.core_key = key
        return True

    def ready_for_request(self, name):
        try:
            return self.core_snapshot() and self.r.ready == name
        except (OSError, RuntimeError, RecordingError) as exc:
            self.fail(exc)
            return False

    def save(self):
        r = self.r
        a = r.game
        if a.running() or a.s.original is not None:
            return
        if shutil.disk_usage(LOCAL).free < 128 * 1024**2:
            raise RecordingError("Not enough space to save this match on your Mac.")
        if not self.core_snapshot():
            return
        kinds = [
            (
                "cpu"
                if name in r.seats and r.seats[name].kind == "cpu"
                else self.kinds[i]
            )
            for i, name in enumerate(NAMES)
        ]
        header = {
            "id": r.code,
            "origin": self.origin,
            "branch": self.branch,
            "lastRound": self.last_round,
            "models": [r.api[n].model if n in r.api else "" for n in NAMES],
            "game": a.game,
            "index": a.index,
            "turns": self.cfg["turns"],
            "testComplete": r.test_complete,
            "turn": r.preview_round
            if r.preview_turns
            else a.e.u8(a.s.layout.system + (3 if a.game == 3 else 9)),
            "frame": a.e.frame,
            "limit": r.limit,
            "kinds": kinds,
            "record": self.mode,
            "folder": self.cfg.get("folder", ""),
        }
        private = {
            "publicBoardOnly": True,
            "protocol": protocol_id(),
            "controller": {
                "events": a.s.history,
                "since": a.s.since,
                "port": a.s.last_port,
                "lastTurn": a.last_turn,
            }
            if isinstance(a.s.history, list)
            else None,
            "lastView": self.last_view,
            "repeats": self.repeats,
            "finaleTap": r.finale_tap,
            "players": {
                name: {
                    "calls": seat.calls,
                    "modelId": model_id(r, name),
                    "history": list(seat.history),
                    "commentary": list(seat.commentary),
                    "objective": seat.objective,
                    "turnStarts": list(seat.turn_starts),
                    "published": seat.publication,
                    "error": seat.error,
                    "retries": seat.retries,
                    "retryReason": seat.retry_reason,
                    "retryDelay": max(0, seat.retry_at - time.monotonic()),
                }
                for name, seat in r.seats.items()
            },
            "guide": r.guide,
            "finale": r.finale,
            "score_frames": r.score_frames,
            "coast": r.coast,
            "animation": r.animation,
            "spokenBy": r.spoken_by,
            "animationFrames": r.animation_frames,
            "first": r.first_banner,
            "prompt": a.s.prompt_port,
            "stop": a.stop,
            "pending": self.waiting_for,
            "answer": self.answer,
        }
        header["size"] = self.core_size
        atomic(
            self.path / "match.state",
            json.dumps([header, private]).encode() + b"\n" + self.compressed,
        )
        atomic(self.path / "info.json", json.dumps(header).encode())
        self.saved = a.e.frame

    def restore(self, code):
        match = re.fullmatch(r"([0-9a-f]{16})(?:/turns/([0-9]{2}))?", code)
        if not match:
            raise ValueError("Invalid autosave.")
        folder = SAVES / code
        snapshot = (folder / "match.state").read_bytes()
        point = match[2]
        if point:
            info = json.loads((folder / "info.json").read_bytes())
            if (
                info.get("id") != code
                or info.get("digest") != hashlib.sha256(snapshot).hexdigest()
            ):
                raise ValueError(
                    "This turn checkpoint is damaged. Select another turn."
                )
        head, raw = snapshot.split(b"\n", 1)
        meta, data = json.loads(head)
        if meta.get("testComplete") and not point:
            raise ValueError("This test has finished. Start a new match from setup.")
        r = self.r
        a = r.game
        if (
            any(meta[k] != self.cfg[k] for k in ("game", "index", "turns"))
            or r.limit < meta["limit"]
        ):
            raise ValueError(
                "Keep the saved game, board and turn count. The API limit can only be increased."
            )
        if [k == "cpu" for k in meta["kinds"]] != [k == "cpu" for k in self.kinds]:
            raise ValueError("Restore with the same CPU seats.")
        self.origin = meta.get("origin", match[1])
        if not re.fullmatch("[0-9a-f]{16}", self.origin):
            raise ValueError("Invalid match origin.")
        self.branch = {"from": code, "frame": meta["frame"]}
        self.last_round = meta.get("lastRound", 0)
        if point:
            if (
                meta["id"] != match[1]
                or int(point) != self.last_round
                or not data.get("publicBoardOnly")
                or data.get("protocol")
                not in (protocol_id(), protocol_id(legacy_captions=True))
                or data["pending"]
                or data["answer"]
            ):
                raise ValueError(
                    "Incompatible turn or decision instructions. Select another checkpoint."
                )
            for n in NAMES:
                saved = data["players"].get(n, {})
                if saved.get("modelId") != model_id(r, n):
                    raise ValueError(
                        f"Restore the original model for {n} to keep the experiment consistent."
                    )
            r.test_complete = bool(meta.get("testComplete"))
        if (folder / "limit.json").exists():
            raised = json.loads((folder / "limit.json").read_bytes())
            if type(raised) is int and raised <= 10000:
                r.limit = max(raised, r.limit)
        payload = zlib.decompress(raw)
        a.e.load(payload[: meta["size"]])
        a.e.restore_pixels(payload[meta["size"] :])
        a.e.frame = meta["frame"]
        self.core_key = (a.e.frame, frozenset(a.s.cpu_ports))
        self.compressed = raw
        self.core_size = meta["size"]
        a.s.checked = None
        a.s.prompt_port = data["prompt"]
        a.s.sync()
        if controller := data.get("controller"):
            a.s.history = controller["events"]
            a.s.since = controller["since"]
            a.s.last_port = controller["port"]
            a.last_turn = (
                tuple(controller["lastTurn"]) if controller["lastTurn"] else None
            )
        self.last_view = tuple(data["lastView"]) if data.get("lastView") else None
        self.repeats = data.get("repeats", 0)
        r.finale_tap = data.get("finaleTap", 0)
        a.stop = data["stop"]
        r.guide = data["guide"]
        r.finale = data.get("finale", 0)
        r.score_frames = data.get("score_frames", 0)
        a.s.presentation = bool(r.finale)
        r.coast = data["coast"]
        r.animation = data.get("animation", "")
        r.spoken_by = data.get("spokenBy")
        r.animation_frames = data.get("animationFrames", 0)
        r.first_banner = data["first"]
        # Earlier prompts and queued moves could reference hidden rewards.
        # Preserve the actual board and usage but discard that model context.
        public_only = data.get("publicBoardOnly") is True
        for name, seat in r.seats.items():
            old = data["players"].get(name, {})
            seat.calls = old.get("calls", 0)
            seat.publication = old.get("published") if public_only else None
            if seat.kind == "api":
                if public_only and old.get("modelId") == model_id(r, name):
                    seat.retries = old.get("retries", 0)
                    seat.retry_reason = old.get("retryReason", "")
                    seat.retry_at = time.monotonic() + old.get("retryDelay", 0)
                    seat.history.extend(old.get("history", []))
                    seat.commentary.extend(old.get("commentary", []))
                    seat.objective = old.get("objective", "")
                    seat.turn_starts.extend(old.get("turnStarts", []))
                else:
                    seat.publication = None
                seat.error = old.get("error", "")
                if seat.calls < r.limit and seat.error.startswith("API call limit"):
                    seat.error = ""
                if data["pending"] == name:
                    seat.error = "An API request may already have been billed. Retry explicitly to request another move."
        if data["answer"] and data["answer"]["name"] in r.api:
            name = data["answer"]["name"]
            if public_only and data["players"][name].get("modelId") == model_id(
                r, name
            ):
                self.answer = data["answer"]
            elif not public_only:
                r.seats[
                    name
                ].error = "The old decision used a previous board view. Retry to request a fresh move."
            else:
                r.seats[
                    name
                ].error = "Saved decision belongs to a different or unknown model. Retry to request a new decision."
        r.paused = True
        if r.preview_turns:
            r.preview_round = meta["turn"]
        r.refresh()

    def fail(self, exc):
        self.problem = (
            str(exc)
            if isinstance(exc, RecordingError)
            else "Capture or autosave failed. Check the destination and free space."
        )
        if not self.r.paused:
            self.pause()
        try:
            self.stop_encoder()
        except (RecordingError, OSError):
            pass

    def pause(self):
        r = self.r
        if r.ready and (r.pending or r.caption):
            self.pending_pause = (r.ready, r.game.e.frame, r.caption)
        r.paused = True
        r.refresh()

    def resume(self):
        if self.r.test_complete:
            return
        if self.problem:
            if self.mode != "off" and self.encoder is None:
                self.start(self.cfg["folder"])
            self.save()
            self.problem = ""
        self.boundary()
        if self.problem:
            return
        r = self.r
        r.paused = False
        r.refresh()
        if self.pending_pause:
            name, frame, caption = self.pending_pause
            if name == r.ready and frame == r.game.e.frame:
                if r.pending:
                    r.pending = (r.epoch, frame, r.pending[2])
                if caption:
                    r.caption = (r.epoch, frame, caption[2], time.monotonic() + 1)
            self.pending_pause = None

    def check(self):
        if self.problem:
            return False
        try:
            if self.encoder:
                self.encoder.check()
            if self.r.game.e.frame - self.saved >= 600:
                self.save()
            return True
        except (OSError, RuntimeError, RecordingError) as exc:
            self.fail(exc)
            return False

    def frame(self):
        if self.encoder:
            try:
                self.encoder.capture(self.r)
            except (OSError, RuntimeError, RecordingError) as exc:
                self.fail(exc)
        return not self.problem

    def hold_standings(self):
        """Keep the scoreboard readable in each movie without advancing play."""
        if self.encoder:
            try:
                self.encoder.hold(self.r, 4 * 30)
            except (OSError, RuntimeError, RecordingError) as exc:
                self.fail(exc)

    def plan(self):
        if self.encoder:
            try:
                self.encoder.publish(self.r)
            except (OSError, RuntimeError, RecordingError) as exc:
                self.fail(exc)

    def before(self, name, api):
        if not self.check():
            return False
        if self.r.game.running() or self.r.game.s.original is not None:
            self.r.seats[name].error = "Wait for board control before retrying."
            return False
        if api and not self.r.seats[name].retries:
            view = (name, zlib.crc32(self.r.game.e.image().tobytes()))
            self.repeats = self.repeats + 1 if self.last_view == view else 1
            self.last_view = view
            if self.repeats > 4:
                self.r.seats[
                    name
                ].error = "Four requests saw an unchanged screen. Check the game before retrying."
                self.repeats = 0
                return False
        self.waiting_for = name if api else None
        try:
            if api:
                return self.usage(name)
            self.save()
            return True
        except (OSError, RuntimeError, RecordingError) as exc:
            self.fail(exc)
            return False

    def received(self, name, action):
        self.waiting_for = None
        self.answer = {"name": name, "action": action.model_dump()}
        try:
            self.save()
            return True
        except (OSError, RuntimeError, RecordingError) as exc:
            self.fail(exc)
            return False

    def after(self):
        try:
            self.save()
        except (OSError, RuntimeError, RecordingError) as exc:
            self.fail(exc)

    def replay(self, name):
        if self.answer and self.answer["name"] == name:
            action = self.r.public_action(
                name, Action.model_validate(self.answer["action"])
            )
            self.r.caption = (
                self.r.epoch,
                self.r.game.e.frame,
                action,
                time.monotonic() + (1 if action.move else 0),
            )
            if action.move:
                self.r.advance(
                    "plan",
                    {"move": action.move, "reason": action.reason, "picture": False},
                )
            return True
        return False
