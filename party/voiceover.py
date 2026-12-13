"""Post-game 4:3 export with local speech or separately requested OpenAI voices."""

import argparse
import json
import math
import os
import re
import secrets
import subprocess
import sys
import tempfile
from array import array
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageDraw

from .players import MOVE_LIMIT, REASON_LIMIT
from .recording import (
    COLORS,
    NAMES,
    RESERVE,
    Encoder,
    RecordingError,
    ensure_space,
    font,
    gameplay_filter,
    wrap,
)
from .speech import OPENAI_VOICES, cached_line

# Stable seat order, independent of turn order or the characters chosen.
VOICES = ("Samantha", "Daniel", "Karen", "Moira")
SAMPLES = 44100 // 30
BLOCK = SAMPLES * 4
PICTURE = 960 * 720 * 3
PREROLL = 48


def cues(folder):
    path = folder / "Moves.jsonl"
    if not path.is_file():
        raise RecordingError("Choose a recording folder that contains Moves.jsonl.")
    rows = []
    end = PREROLL
    with path.open(encoding="utf8") as f:
        for line in f:
            row = json.loads(line)
            if (
                row["player"] not in NAMES
                or row["frame"] < end
                or row["hold"] not in (1, 45)
                or not isinstance(row["frame"], int)
                or not isinstance(row["move"], str)
                or not isinstance(row["reason"], str)
                or not 0 < len(row["move"]) <= MOVE_LIMIT
                or len(row["reason"]) > REASON_LIMIT
            ):
                raise RecordingError("Invalid or out-of-order move in Moves.jsonl.")
            end = row["frame"] + row["hold"]
            rows.append(row)
    if not rows:
        raise RecordingError(
            "No published moves. Native CPUs do not publish commentary."
        )
    return rows


def spoken(row):
    move = row["move"].strip()
    text = move + ("" if move.endswith((".", "!", "?")) else ".") + " " + row["reason"]
    # Speak plain text via stdin. Exclude embedded speech commands.
    return " ".join(re.sub(r"[\[\]\x00-\x1f]", " ", text).split())


def speech(voice, text, work):
    path = work / "voice.aiff"
    path.unlink(missing_ok=True)
    try:
        subprocess.run(
            ["/usr/bin/say", "-v", voice, "-r", "176", "-o", str(path), "-f", "-"],
            input=text.encode(),
            check=True,
            stderr=subprocess.DEVNULL,
            timeout=35,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        raise RecordingError(
            f"Could not synthesize {voice}. Check Mac voices."
        ) from exc
    return normalize_speech(path)


def normalize_speech(path):
    options = (
        ["-f", "s16le", "-ar", "24000", "-ac", "1"] if path.suffix == ".pcm" else []
    )
    try:
        pcm = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                *options,
                "-i",
                str(path),
                "-af",
                "highpass=f=80,loudnorm=I=-17:TP=-2:LRA=7",
                "-ar",
                "44100",
                "-ac",
                "2",
                "-t",
                "30",
                "-f",
                "s16le",
                "-",
            ],
            timeout=40,
        )
        if len(pcm) < BLOCK * 3 or not any(pcm) or len(pcm) >= BLOCK * 30 * 30:
            raise ValueError
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise RecordingError(
            "Could not process the voice line. Check FFmpeg. The source recording is untouched."
        ) from exc
    return bytes(6 * BLOCK) + pcm + bytes((-len(pcm)) % BLOCK + 9 * BLOCK)


def card(row, models, cloud=False):
    name = row["player"]
    model = row.get("model", "")
    if (
        models
        and re.fullmatch(r"[a-zA-Z0-9._:-]{1,120}", model)
        and not model.lower().startswith("sk-")
    ):
        name = model
    color = COLORS[NAMES.index(row["player"])]
    # Keep the regular panel for short lines. Grow upward for longer ones
    # instead of shrinking them below a comfortable reading size.
    for size in range(29, 20, -1):
        title = wrap(row["move"], size, True, 781)
        body = wrap(row["reason"], size - 2, False, 781)
        height = (len(title) + len(body)) * (size + 6)
        if height <= 91:
            break
    extra = max(0, height - 91)
    canvas = Image.new("RGBA", (840, 188 + extra))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((2, 5, 837, 187 + extra), 24, fill="#080b1db0")
    draw.rounded_rectangle(
        (1, 1, 838, 180 + extra), 24, fill="#10152af8", outline=color, width=3
    )
    draw.rounded_rectangle((23, 18, 77, 64), 14, fill=color)
    while len(name) > 1 and font(28, True).getlength(name) > (300 if cloud else 405):
        name = name[:-2] + "…"
    draw.text((94, 23), name, fill=color, font=font(28, True))
    character = str(row.get("character", ""))[:12]
    draw.text(
        (810, 29),
        ("AI VOICE    •    " if cloud else "")
        + f"{character}    •    TURN {int(row['turn'])}",
        anchor="ra",
        font=font(19, True),
        fill="#ccd6ef",
    )
    draw.line((27, 76, 811, 76), fill="#303957", width=2)
    y = 84 + (91 + extra - height) // 2
    for group, face, ink in (
        (title, font(size, True), "#ffffff"),
        (body, font(size - 2), "#dce4fa"),
    ):
        for line in group:
            draw.text((29, y), line, font=face, fill=ink)
            y += size + 6
    return canvas


def narrate(encoder, picture, row, pcm, models, cloud=False):
    board = Image.frombytes("RGB", (960, 720), picture)
    panel = card(row, models, cloud)
    total = len(pcm) // BLOCK
    levels = [0] * 5
    for i in range(total):
        audio = pcm[i * BLOCK : (i + 1) * BLOCK]
        peak = max(map(abs, array("h", audio)))
        levels = levels[1:] + [min(1, math.sqrt(peak / 15000))]
        frame = board.copy()
        k = min(1, (i + 1) / 6, (total - i) / 6)
        y = 650 - panel.height + round((panel.height + 82) * (1 - k) ** 3)
        frame.paste(panel, (60, y), panel)
        d = ImageDraw.Draw(frame)
        for j, level in enumerate(levels):
            x = 94 + j * 7
            h = 2 + round(12 * level)
            d.rounded_rectangle((x, y + 41 - h, x + 4, y + 41 + h), 2, fill="#10152a")
        encoder.write(frame.tobytes(), audio)


@contextmanager
def decode(source, args):
    p = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(source), *args, "-"],
        stdout=subprocess.PIPE,
    )
    try:
        yield p.stdout
    finally:
        p.stdout.close()
        if p.poll() is None:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
    if p.returncode:
        raise RecordingError("Could not decode the original recording.")


def render(folder, models=False, voices=VOICES, *, openai_key=None):
    cloud = openai_key is not None
    if cloud and not openai_key:
        raise RecordingError("Save an OpenAI key in Shared key first.")
    if len(voices) != 4 or set(voices) != set(OPENAI_VOICES if cloud else VOICES):
        raise RecordingError("Choose one distinct voice per player.")
    rows = cues(folder)
    source = folder / "Clean.mp4"
    if not source.is_file():
        source = folder / "Source.mp4"
    if not source.is_file():
        source = folder / "Commentary.mp4"
    if not source.is_file():
        raise RecordingError("Keep the original MP4 in the recording folder.")
    ensure_space(folder, RESERVE + source.stat().st_size + len(rows) * 1_000_000)
    label = "OpenAI Narrated" if cloud else "Narrated"
    output = folder / f"Party Watch - {label} {secrets.token_hex(3)}.mp4"
    with tempfile.TemporaryDirectory(dir=folder, prefix=".voice-") as directory:
        work = Path(directory)
        enc = Encoder(work, "clean")
        cursor = skip = index = 0
        try:
            with (
                decode(
                    source,
                    [
                        "-an",
                        "-map",
                        "0:v:0",
                        "-vf",
                        gameplay_filter(folder),
                        "-fps_mode",
                        "passthrough",
                        "-pix_fmt",
                        "rgb24",
                        "-f",
                        "rawvideo",
                    ],
                ) as video,
                decode(
                    source,
                    ["-vn", "-map", "0:a:0", "-ar", "44100", "-ac", "2", "-f", "s16le"],
                ) as audio,
            ):
                while picture := video.read(PICTURE):
                    block = audio.read(BLOCK)
                    if len(picture) != PICTURE or not block:
                        raise RecordingError(
                            "Incomplete recording. Check the source files."
                        )
                    if index < len(rows) and cursor == rows[index]["frame"]:
                        row = rows[index]
                        name = row["player"]
                        print(
                            f"Voicing {name}  •  {index + 1} of {len(rows)}", flush=True
                        )
                        voice = voices[NAMES.index(name)]
                        if cloud:
                            pcm = normalize_speech(
                                cached_line(folder, openai_key, voice, spoken(row))
                            )
                        else:
                            pcm = speech(voice, spoken(row), work)
                        narrate(enc, picture, row, pcm, models, cloud)
                        skip = cursor + row["hold"]
                        index += 1
                    if cursor >= max(PREROLL, skip):
                        enc.write(picture, block.ljust(BLOCK, b"\0"))
                    if cursor % 450 == 0:
                        enc.check()
                    cursor += 1
                if (
                    len(audio.read(3 * BLOCK)) == 3 * BLOCK
                    or index != len(rows)
                    or cursor < skip
                ):
                    raise RecordingError(
                        "Timing mismatch. Check the recording and move file."
                    )
        finally:
            enc.finish()
        print("Finalizing the 4:3 movie…", flush=True)
        ensure_space(folder, RESERVE + (work / "Clean.mp4").stat().st_size)
        finished = work / "export.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-i",
                str(work / "Clean.mp4"),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(finished),
            ],
            check=True,
        )
        finished.rename(output)
    return output


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--models", action="store_true")
    parser.add_argument(
        "--openai",
        action="store_true",
        help="Read the OpenAI key from stdin for paid narration.",
    )
    parser.add_argument("--voices", nargs=4, choices=VOICES + OPENAI_VOICES)
    args = parser.parse_args()
    try:
        voices = args.voices or (OPENAI_VOICES if args.openai else VOICES)
        key = sys.stdin.readline().strip() if args.openai else None
        print(render(args.folder, args.models, voices, openai_key=key), flush=True)
    except RecordingError as exc:
        print(str(exc), flush=True)
        sys.exit(1)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print(
            "Export failed. Check the recording folder, free storage and FFmpeg. Your original files are preserved.",
            flush=True,
        )
        sys.exit(1)
