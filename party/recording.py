"""Game-time MP4 capture. Only pixels, game audio and published captions leave the core."""

import json
import os
import re
import select
import shutil
import subprocess
import time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from .players import NAMES
from .state import CHARACTERS

GIB = 1 << 30
RESERVE = GIB
WII_LAYOUT = "Wii-4x3.json"


def gameplay_filter(folder):
    """Extract the game portion of Clean, Source or Commentary for narration."""
    # Early Wii recordings put the entire anamorphic frame into the first
    # 960 pixels. Correct just that picture, before drawing any captions.
    if (
        re.fullmatch(r"Party Watch [0-9. -]+ MP8 [a-z0-9_]+", folder.name)
        and not (folder / WII_LAYOUT).exists()
    ):
        return "crop=720:720:120:0,scale=960:720:flags=lanczos,setsar=1"
    return "crop=960:720:0:0"


# (live video tracks, automatically narrate after the match). The narrator
# can crop a sidebar capture, so no third live stream is required.
OUTPUTS = {
    "off": ((), False),
    "clean": (("Clean",), False),
    "commentary": (("Commentary",), False),
    "both": (("Clean", "Commentary"), False),
    "share": (("Source",), True),
    "cleanShare": (("Clean",), True),
    "commentaryShare": (("Commentary",), True),
    "all": (("Clean", "Commentary"), True),
}
MODES = tuple(OUTPUTS)
COLORS = ("#b198ff", "#ffcd56", "#69e1b9", "#87baff")


class RecordingError(Exception):
    pass


@lru_cache(maxsize=10)
def font(size, bold=False):
    return ImageFont.truetype(
        "/System/Library/Fonts/HelveticaNeue.ttc", size, index=1 if bold else 0
    )


@lru_cache(maxsize=256)
def wrap(txt, size, bold=False, width=260):
    """Measure in pixels and retain every word, even for unbroken text."""
    rows = []
    txt = " ".join(txt.split())
    face = font(size, bold)
    while txt:
        n = len(txt)
        if face.getlength(txt) > width:
            lo, hi = 1, n
            while lo + 1 < hi:
                mid = (lo + hi) // 2
                if face.getlength(txt[:mid]) <= width:
                    lo = mid
                else:
                    hi = mid
            gap = txt.rfind(" ", 0, lo + 1)
            n = gap if gap > 0 else lo
        rows.append(txt[:n])
        txt = txt[n:].strip()
    return tuple(rows)


@lru_cache(maxsize=8)
def sidebar(turn, total, active, rows, *, wii=False):
    panel = Image.new("RGB", (320, 720), "#10162e")
    d = ImageDraw.Draw(panel)
    d.text((20, 15), "PARTY WATCH", font=font(21, True), fill="#ffd25a")
    d.text(
        (300, 19),
        # The native counter advances once more before the final minigame.
        f"TURN {min(turn, total)}/{total}",
        font=font(15, True),
        anchor="ra",
        fill="#d4deff",
    )
    for i, (name, row) in enumerate(zip(NAMES, rows)):
        stars, coins, move, reason, character, published_turn = row
        y = 58 + 162 * i
        c = COLORS[i]
        d.rounded_rectangle(
            (12, y, 307, y + 151),
            16,
            fill="#222c50" if name == active else "#191f3b",
            outline=c if name == active else "#333c5f",
            width=3 if name == active else 1,
        )
        d.text((29, y + 12), name, font=font(22, True), fill=c)
        d.text(
            (290, y + 16),
            "Final results"
            if stars is None
            else f"{stars} {'star' if stars == 1 else 'stars'}   {coins} {'coin' if coins == 1 else 'coins'}",
            font=font(17, True),
            anchor="ra",
            fill="#ffda73",
        )
        d.text((30, y + 39), character, font=font(14, True), fill="#aab8dc")
        if name == active:
            d.rounded_rectangle((211, y + 38, 290, y + 57), 9, fill=c)
            d.text(
                (250, y + 40),
                "PLAYING",
                anchor="ma",
                font=font(12, True),
                fill="#10162e",
            )
        elif published_turn:
            d.text(
                (290, y + 39),
                f"Turn {published_turn}",
                anchor="ra",
                font=font(14),
                fill="#aab8dc",
            )
        if not move and not reason:
            d.text(
                (30, y + 76),
                "Planning a move…"
                if name == active and not wii
                else "No move shared yet",
                font=font(16),
                fill="#aab8dc",
            )
            continue
        # Fit maximum-length move/reason pairs without writing into the next card.
        for size in range(19, 5, -1):
            title = wrap(move, size, True)
            body = wrap(reason, size - 2)
            if len(title) * (size + 4) + len(body) * (size + 2) <= 80:
                break
        pos = y + 64
        for line in title:
            d.text((30, pos), line, font=font(size, True), fill="white")
            pos += size + 4
        for line in body:
            d.text((30, pos + 2), line, font=font(size - 2), fill="#d3d9f6")
            pos += size + 2

    return panel


def needed(config):
    # Cap video at 3 Mbps + 128 kbps stereo. Allow longer Wii rounds and
    # room for each retained Dolphin checkpoint on the local volume.
    tracks, narrate = OUTPUTS[config.get("record", "off")]
    # Export needs a staging MP4 and a fast-start copy before publication.
    copies = len(tracks) + (2 if narrate else 0)
    wii = config.get("game") == 8
    seconds = 300 if wii else 180
    saves = 64 * 1024**2 if wii else 0
    return RESERVE + config.get("turns", 20) * (copies * seconds * 400_000 + saves)


def ensure_space(path, amount):
    if not path.is_dir() or shutil.disk_usage(path).free < amount:
        raise RecordingError(
            f"Recording paused. Select a folder with at least {amount / GIB:.1f} GiB free or free up space."
        )


class Encoder:
    def __init__(self, directory, mode, *, sample_rate=44100):
        if mode not in MODES[1:]:
            raise RecordingError("Choose a recording mode.")
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RecordingError("FFmpeg is missing. No match started.")
        self.mode = mode
        self.directory = directory
        tracks, _ = OUTPUTS[mode]
        self.width = 1280 if "Commentary" in tracks else 960
        self.cues = directory / "Moves.jsonl" if mode != "clean" else None
        if self.cues:
            self.cues.touch(mode=0o600, exist_ok=False)
        self.files = []
        self.frames = 0
        self.audio = bytearray()
        self.count = 0
        self.log = directory / "Encoder.log"
        read, write = os.pipe()
        self.sound = write
        try:
            common = [
                "-thread_queue_size",
                "8",
                "-probesize",
                "32",
                "-analyzeduration",
                "0",
            ]
            cmd = [
                exe,
                "-hide_banner",
                "-nostdin",
                "-nostats",
                "-loglevel",
                "error",
                "-n",
                *common,
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{self.width}x720",
                "-r",
                "30",
                "-i",
                "pipe:0",
                *common,
                "-f",
                "s16le",
                "-ar",
                str(sample_rate),
                "-ac",
                "2",
                "-i",
                f"pipe:{read}",
            ]
            for kind in tracks:
                path = directory / (kind + ".mp4")
                self.files.append(path)
                cmd += [
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-vf",
                    "crop=960:720:0:0,format=yuv420p"
                    if kind != "Commentary"
                    else "format=yuv420p",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-threads",
                    "3",
                    "-tune",
                    "zerolatency",
                    "-crf",
                    "19",
                    "-maxrate",
                    "3000k",
                    "-bufsize",
                    "6000k",
                    "-g",
                    "30",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-movflags",
                    "+frag_keyframe+empty_moov+default_base_moof",
                    "-flush_packets",
                    "1",
                    str(path),
                ]
            with self.log.open("xb") as log:
                self.p = subprocess.Popen(
                    cmd,
                    pass_fds=(read,),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                    bufsize=0,
                )
        except BaseException:
            os.close(write)
            raise
        finally:
            os.close(read)
        self.video = self.p.stdin.fileno()
        for fd in (self.sound, self.video):
            os.set_blocking(fd, False)

    def check(self):
        ensure_space(self.directory, RESERVE)
        if self.p.poll() is not None:
            raise RecordingError(
                "Video encoder stopped. Check Encoder.log in the recording folder."
            )
        if self.frames > 75 and any(
            not p.exists() or p.stat().st_size < 1024 for p in self.files
        ):
            raise RecordingError("A video output is missing or empty.")

    def write(self, raw, audio):
        streams = {self.video: memoryview(raw), self.sound: memoryview(audio)}
        deadline = time.monotonic() + 8
        while streams:
            if time.monotonic() > deadline:
                raise RecordingError("Recording stalled. Check your drive and encoder.")
            _, fds, _ = select.select([], list(streams), [], 0.25)
            for fd in fds:
                try:
                    n = os.write(fd, streams[fd])
                except BlockingIOError:
                    continue
                streams[fd] = streams[fd][n:]
                if not streams[fd]:
                    del streams[fd]
        self.frames += 1

    def image(self, r):
        frame = r.game.e.image()
        if self.width == 960:
            return frame.tobytes()
        s = r.game.s
        e = s.e
        a = s.layout.system
        turn = (
            r.preview_round if r.preview_turns else e.u8(a + (3 if s.game == 3 else 9))
        )
        total = r.preview_turns or e.u8(a + (2 if s.game == 3 else 7))
        rows = [(0, 0, "", "", "", 0)] * 4
        for i, p in enumerate(s.players):
            port = s.pad(i)
            if port not in range(4):
                continue
            character = e.u8(p + s.port + 1)
            seat = r.seats.get(NAMES[port])
            plan = seat.publication if seat and seat.publication else {}
            stars = (
                e.u8(p + 14) if s.game == 3 else e.s16(p + (12 if s.game == 1 else 14))
            )
            coins = e.s16(p + (10 if s.game == 3 else 8))
            fallback = "Master CPU" if seat and seat.kind == "cpu" else ""
            rows[port] = (
                stars,
                coins,
                plan.get("move", fallback),
                plan.get("reason", ""),
                CHARACTERS[character] if character < len(CHARACTERS) else "",
                plan.get("turn", 0),
            )
        output = Image.new("RGB", (1280, 720))
        output.paste(frame)
        output.paste(sidebar(turn, total, r.ready, tuple(rows)), (960, 0))
        return output.tobytes()

    def hold(self, r, n=45):
        raw = self.image(r)
        for _ in range(n):
            self.write(raw, bytes(5880))

    def publish(self, r):
        # No speech or model requests here. The sharing source needs just
        # one exact pre-input frame. Sidebar files retain their reading hold.
        count = 1 if self.width == 960 and self.cues else 45
        name = r.ready
        seat = r.seats.get(name)
        if self.cues and seat and seat.publication and name in NAMES:
            plan = seat.publication
            model = r.api[name].model if name in r.api else seat.model or ""
            if model.lower().startswith("sk-") or not re.fullmatch(
                r"[A-Za-z0-9._:-]{1,120}", model
            ):
                model = ""
            s = r.game.s
            character = next(
                (
                    s.e.u8(p + s.port + 1)
                    for i, p in enumerate(s.players)
                    if s.pad(i) == NAMES.index(name)
                ),
                None,
            )
            cue = {
                "frame": self.frames,
                "hold": count,
                "player": name,
                "model": model,
                "character": CHARACTERS[character]
                if character in range(len(CHARACTERS))
                else "",
                "turn": plan.get("turn", 0),
                "move": plan["move"],
                "reason": plan.get("reason", ""),
            }
            with self.cues.open("a", encoding="utf8") as out:
                out.write(json.dumps(cue) + "\n")
                out.flush()
                os.fsync(out.fileno())
        self.hold(r, count)

    def start(self, r):
        if int(r.game.e.lib.frequency()) != 44100:
            raise RecordingError("Unexpected game audio rate.")
        # Force a complete first fragment to disk before allowing any model use.
        self.hold(r, 48)
        deadline = time.monotonic() + 8
        while any(not p.exists() or p.stat().st_size < 2048 for p in self.files):
            self.check()
            if time.monotonic() > deadline:
                raise RecordingError(
                    "The encoder could not verify its first video fragment."
                )
            time.sleep(0.05)

    def capture(self, r):
        self.audio.extend(r.game.e.sound())
        self.count += 1
        if self.count % 2:
            return
        # Mupen supplies ~44114 samples per 60 frames. Bound drift and handle
        # rare reset frames without sound while preserving continuous stereo.
        block = bytes(self.audio[:5880]).ljust(5880, b"\0")
        del self.audio[:5880]
        if len(self.audio) > 5880:
            del self.audio[: len(self.audio) - 5880]
        self.write(self.image(r), block)

    def finish(self):
        if self.p.stdin.closed:
            return
        os.close(self.sound)
        self.p.stdin.close()
        try:
            rc = self.p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
            raise RecordingError(
                "Encoder did not finish. Keep the video fragments."
            ) from None
        if rc or any(not p.exists() or p.stat().st_size < 2048 for p in self.files):
            raise RecordingError(
                "Recording incomplete. Keep the fragments and check Encoder.log."
            )
