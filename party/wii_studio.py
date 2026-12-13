"""Wii desktop adapter. Keep Dolphin stopped through every external request."""

import fcntl
import hashlib
import http.client
import json
import os
import re
import secrets
import select
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

from PIL import Image

from .dolphin import Dolphin
from .players import NAMES, decision_failure
from .prepare8 import BOARD, OPENING, SCENE, SYSTEM, start
from .recording import (
    WII_LAYOUT,
    Encoder,
    RecordingError,
    ensure_space,
    needed,
    sidebar,
)
from .recovery import SAVES, atomic
from .tycoon import (
    ROUND_MEMORY,
    TITLE,
    Awards,
    Bid,
    BoardControl,
    CandyChange,
    SlowgoRoll,
    decide,
    hotels,
    opponent_moves,
    players,
    round_snapshot,
    selected_candy,
    special_space,
    word,
)


class Waiting(Exception):
    pass


def game_picture(frame, *, widescreen=False):
    """Keep the complete native frame. Older Wii states include side panels."""
    if widescreen:
        margin = frame.width // 8
        frame = frame.crop((margin, 0, frame.width - margin, frame.height))
    return frame.resize((960, 720), Image.Resampling.BICUBIC)


class Studio:
    def __init__(self, d, config, output, api):
        self.d = d
        self.config = config
        self.output = output
        self.api = api
        self.limit = config["limit"]
        self.total = config["turns"]
        self.kinds = [row["kind"] for row in config.pop("seats")]
        self.models = [api[n].model if n in api else "" for n in NAMES]
        self.id = secrets.token_hex(8)
        self.origin = self.id
        self.path = SAVES / self.id
        self.preview = Path(d.directory.name) / "frame.jpg"
        self.widescreen = False
        self.control = BoardControl(d, api, self.ask)
        self.history = {n: [] for n in NAMES}
        self.recent_rounds = []
        self.attempts = dict.fromkeys(NAMES, 0)
        self.turn = 1
        self.completed = self.saved = 0
        self.awards = Awards()
        self.thoughts = {}
        self.active = None
        self.scores = []
        self.error = self.folder = self.activity = ""
        self.retry_id = ""
        self.choosing = False
        self.encoder = None
        self.buffer = b""
        self.last_emit = 0
        self.paused = self.done = self.closed = self.finished = self.changed = False

    def budget(self, name=None):
        base = SAVES / ".usage"
        base.mkdir(exist_ok=True)
        path = base / (self.origin + ".json")
        with path.with_suffix(".lock").open("a") as fp:
            fcntl.flock(fp, fcntl.LOCK_EX)
            if path.exists():
                self.attempts = json.loads(path.read_bytes())
            if name:
                if self.attempts[name] >= self.limit:
                    self.error = "Call limit reached. Raise the limit and choose Retry."
                    raise Waiting
                self.attempts[name] += 1
            atomic(path, json.dumps(self.attempts).encode())

    def save(self, boundary=False):
        ctrl = self.control
        stamp = f"wii-{self.d.frame}-{secrets.token_hex(4)}.sav"
        info = {
            "id": self.id,
            "origin": self.origin,
            "game": 8,
            "widescreen": self.widescreen,
            "index": 0,
            "kinds": self.kinds,
            "models": self.models,
            "limit": self.limit,
            "turn": self.turn,
            "turns": self.total,
            "record": self.config["record"],
            "folder": self.config["folder"],
            "frame": self.d.frame,
            "lastRound": self.completed,
            "history": self.history,
            "recentRounds": self.recent_rounds,
            "thoughts": self.thoughts,
            "seen": list(ctrl.seen),
            "bid": asdict(ctrl.bid) if ctrl.bid else None,
            "candyChange": asdict(ctrl.change) if ctrl.change else None,
            "slowgo": asdict(ctrl.slowgo) if ctrl.slowgo else None,
            "since": ctrl.since,
            "current": ctrl.current,
            "testComplete": self.done,
            "finished": self.finished,
            "finale": self.awards.frames,
            "state": stamp,
        }
        ensure_space(self.path, 128 * 1024**2)
        self.d.save_file(self.path / stamp)
        info["digest"] = hashlib.sha256((self.path / stamp).read_bytes()).hexdigest()
        atomic(self.path / "info.json", json.dumps(info).encode())
        if boundary:
            suffix = f"turns/{self.completed}"
            directory = self.path / suffix
            directory.mkdir(parents=True, exist_ok=True)
            os.link(self.path / stamp, directory / stamp)
            info.update(id=f"{self.id}/{suffix}", completedTurn=self.completed)
            atomic(directory / "info.json", json.dumps(info).encode())
        for old in self.path.glob("wii-*.sav"):
            if old.name != stamp:
                old.unlink()
        self.saved = self.d.frame + 1
        self.changed = False

    def restore(self, ref):
        if not re.fullmatch(r"[a-f0-9]{16}(/turns/[0-9]{1,2})?", ref):
            raise ValueError("Invalid Wii checkpoint.")
        source = SAVES / ref
        info = json.loads((source / "info.json").read_bytes())
        if (
            info["id"] != ref
            or info["game"] != 8
            or info["turns"] != self.total
            or info["models"] != self.models
            or not re.fullmatch("[a-f0-9]{16}", info["origin"])
            or not re.fullmatch(r"wii-[0-9]+-[a-f0-9]{8}\.sav", info["state"])
        ):
            raise ValueError("Restore the original Wii models and match length.")
        state = source / info["state"]
        if hashlib.sha256(state.read_bytes()).hexdigest() != info["digest"]:
            raise ValueError("Incomplete Wii save. Choose an earlier turn.")
        self.d.step(300)
        self.d.load_file(state)
        self.d.step(1)
        if self.d.read(SYSTEM + 16, 1) != bytes([4]) or self.d.read(SYSTEM + 13, 1)[
            0
        ] != (20 if self.total == 2 else self.total):
            raise ValueError("Dolphin could not restore this Wii checkpoint.")
        self.d.sound()
        self.d.frame = info["frame"] + 1
        self.widescreen = info.get("widescreen", True)
        self.turn = info["turn"]
        self.completed = info["lastRound"]
        self.origin = info["origin"]
        self.history = info["history"]
        self.recent_rounds = info.get("recentRounds", [])[-ROUND_MEMORY:]
        self.thoughts = info["thoughts"]
        self.control.seen = set(map(tuple, info["seen"]))
        self.control.bid = Bid(**info["bid"]) if info["bid"] else None
        self.control.slowgo = (
            SlowgoRoll(**info["slowgo"]) if info.get("slowgo") else None
        )
        self.control.change = (
            CandyChange(**info["candyChange"]) if info.get("candyChange") else None
        )
        self.control.since = info["since"]
        self.control.current = tuple(info["current"]) if info["current"] else None
        self.done = info["testComplete"]
        self.finished = info.get("finished", False)
        self.awards = Awards(info["finale"])
        self.paused = True

    def emit(self):
        self.last_emit = time.monotonic()
        self.output(
            {
                "selectedGame": 8,
                "selectedBoard": TITLE,
                "recording": self.folder,
                "apiCallLimitPerSeat": self.limit,
                "attempts": self.attempts,
                "completedTurn": self.completed,
                "captured": self.encoder.frames if self.encoder else 0,
                "saved": self.saved,
                "blocked": False,
                "code": "",
                "phase": "board" if not self.activity else "automatic",
                "activity": self.activity,
                "choosing": self.choosing,
                "retryID": self.retry_id,
                "path": str(self.preview),
                "notice": "",
                "turn": self.turn,
                "total": self.total,
                "frame": self.d.frame,
                "active": self.active,
                "waitingFor": [],
                "thoughts": self.thoughts,
                "players": {
                    n: {
                        "mode": "api" if n in self.api else "cpu",
                        "calls": len(self.history[n]),
                        "error": self.error
                        if self.error and n == self.active
                        else None,
                        "retry": 0,
                        "retrySeconds": 0,
                        "retryReason": "",
                    }
                    for n in NAMES
                },
                "paused": self.paused,
                "guide": False,
                "testComplete": self.done,
                "scores": self.scores,
                "hotels": hotels(self.d, self.scores or players(self.d)),
                "dkBowser": special_space(self.d),
            }
        )

    def ask(self, public):
        name = self.active = public["player"]
        if self.encoder:
            self.encoder.check()
        self.save()
        self.budget(name)
        self.choosing = True
        self.emit()
        try:
            context = {
                **public,
                "recentRounds": self.recent_rounds,
                "recentOpponentMoves": opponent_moves(
                    self.turn, name, public["playersInTurnOrder"], self.history
                ),
            }
            action = decide(self.api[name], context, self.history[name])
        except (OSError, ValueError, http.client.HTTPException) as exc:
            self.error = decision_failure(exc)
            raise Waiting from None
        finally:
            self.choosing = False
        self.history[name].append(
            dict(
                turn=self.turn,
                decision=public["decision"],
                at=public["at"],
                **selected_candy(public, action["choice"]),
                **action,
            )
        )
        self.thoughts[name] = {
            "turn": self.turn,
            "move": action["move"],
            "reason": action["reason"],
            "plan": action["plan"],
        }
        self.changed = True
        return action["choice"]

    def commands(self):
        if select.select([0], [], [], 0)[0]:
            chunk = os.read(0, 65536)
            if not chunk:
                self.closed = True
            self.buffer += chunk
            while b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                msg = json.loads(line)
                cmd = msg["action"]
                if cmd == "close":
                    self.closed = True
                elif cmd == "pause":
                    self.paused = True
                elif cmd == "resume":
                    self.paused = False
                elif cmd == "limit" and self.limit < int(msg["value"]) <= 10000:
                    self.limit = int(msg["value"])
                    self.save()
                elif (
                    cmd == "retry"
                    and self.error
                    and self.retry_id
                    and msg.get("value") == self.retry_id
                ):
                    self.retry_id = ""
                    self.error = ""
                    self.paused = False
            self.last_emit = 0

    def render(self, publication=False, preview_only=False):
        frame = self.d.image()
        if frame is None:
            frame = Image.new("RGB", (640, 480))
        screen = game_picture(frame, widescreen=self.widescreen)
        temp = self.preview.with_suffix(".tmp")
        screen.save(temp, format="JPEG", quality=89)
        temp.replace(self.preview)
        enc = self.encoder
        if not enc or preview_only:
            return
        if enc.width == 1280:
            rows = []
            for row in sorted(self.scores, key=lambda s: s["port"]):
                plan = self.thoughts.get(row["name"], {})
                rows.append(
                    (
                        None if self.awards.frames else row["stars"],
                        row["coins"],
                        plan.get("move", ""),
                        plan.get("reason", ""),
                        row["character"],
                        plan.get("turn", 0),
                    )
                )
            layout = Image.new("RGB", (1280, 720))
            layout.paste(screen)
            layout.paste(
                sidebar(self.turn, self.total, self.active, tuple(rows), wii=True),
                (960, 0),
            )
            screen = layout
        if publication:
            name = self.active
            if enc.cues:
                cue = {
                    "frame": enc.frames,
                    "hold": 1,
                    "player": name,
                    "model": self.api[name].model,
                    "character": next(
                        s["character"] for s in self.scores if s["name"] == name
                    ),
                    "turn": self.thoughts[name]["turn"],
                    "move": self.thoughts[name]["move"],
                    "reason": self.thoughts[name]["reason"],
                }
                with enc.cues.open("a") as fp:
                    print(json.dumps(cue), file=fp, flush=True)
                    os.fsync(fp.fileno())
            sound = bytes(6400)
        else:
            sound = self.d.sound()
            if len(sound) != 6400:
                raise RecordingError("Wii audio clock lost sync. Recording stopped.")
        enc.write(screen.tobytes(), sound)

    def observe(self):
        d = self.d
        scene = word(d, SCENE)
        self.active = None
        self.activity = "CPU minigame"
        if scene == BOARD:
            turn, total, _, _, _, _, slot = d.read(SYSTEM + 12, 7)
            self.scores = players(d)
            self.activity = ""
            if slot < 4 and turn <= total:
                self.active = self.scores[slot]["name"]
                self.turn = min(turn, self.total)
                if turn - 1 > self.completed:
                    self.completed = turn - 1
                    self.recent_rounds.append(
                        round_snapshot(
                            self.completed, self.scores, hotels(d, self.scores)
                        )
                    )
                    self.recent_rounds = self.recent_rounds[-ROUND_MEMORY:]
                    self.done = self.total == 2 and turn > 2
                    self.save(boundary=True)
            else:
                self.activity = "On the board"
        elif scene == 1:
            self.activity = "Results ready" if self.finished else "Final results"
            if not self.scores:
                self.scores = players(d)
        return scene

    def run(self):
        d = self.d
        if self.config.get("resume"):
            self.restore(self.config["resume"])
        else:
            start(d, self.total)
        self.path.mkdir(mode=0o700, parents=True)
        self.budget()
        self.observe()
        self.save()
        if self.config["record"] != "off" and not (self.done or self.finished):
            base = Path(self.config["folder"])
            if not base.is_absolute():
                raise RecordingError("Select a recording folder.")
            base.mkdir(exist_ok=True)
            ensure_space(base, needed(self.config))
            self.folder = tempfile.mkdtemp(
                dir=base, prefix=time.strftime("Party Watch %Y-%m-%d %H.%M.%S MP8 ")
            )
            (Path(self.folder) / WII_LAYOUT).write_text(
                json.dumps(
                    {"game": 8, "gameWidth": 960, "height": 720, "borders": False}
                )
            )
            self.encoder = Encoder(
                Path(self.folder), self.config["record"], sample_rate=48000
            )
        self.render(preview_only=True)
        self.emit()
        deadline = time.monotonic()
        while not self.closed:
            self.commands()
            if self.closed:
                break
            if self.paused or self.done or self.finished or self.error:
                if time.monotonic() - self.last_emit > 0.35:
                    self.emit()
                time.sleep(0.04)
                deadline = time.monotonic()
                continue
            scene = self.observe()
            if self.done:
                self.emit()
                continue
            try:
                self.control.tick()
            except Waiting:
                self.retry_id = secrets.token_hex(8)
                self.emit()
                continue
            if self.changed:
                self.save()
                self.render(publication=True)
                self.emit()
                deadline = time.monotonic()
                continue
            if scene == 1:
                if self.awards.advance(d):
                    self.finished = True
                    self.activity = "Results ready"
                    self.active = None
                    self.completed = self.total
                    self.save(boundary=True)
                    self.emit()
                    continue
            else:
                self.control.step()
            self.render()
            if time.monotonic() - self.last_emit > 0.35:
                self.emit()
                if self.encoder:
                    self.encoder.check()
            deadline = max(deadline + 1 / 30, time.monotonic() - 0.05)
            time.sleep(max(0, deadline - time.monotonic()))
        self.save()


def watch(config, output, roster):
    cpu, api, threads = roster
    if threads or len(cpu) + len(api) != 4 or config["index"] != 0:
        raise ValueError("Tycoon Town supports local CPU and API seats only.")
    if not config.get("resume") and not OPENING.is_file():
        raise ValueError("Prepare the Wii opening with python -m party.prepare8 first.")
    for s in config["seats"]:
        s.pop("key", None)
    with Dolphin() as d:
        match = Studio(d, config, output, api)
        try:
            match.run()
        except RuntimeError as exc:
            raise ValueError(str(exc)) from None
        finally:
            if match.encoder:
                match.encoder.finish()
