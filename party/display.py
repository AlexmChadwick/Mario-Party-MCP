"""In-frame options and thought bubbles for public move captions."""

import base64
import io
import json
import os
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from .engine import LOCAL, ROOT
from .lettering import text, width
from .menu import add_menu_item, options_screen, settings_hand

INK = "#19174a"


@lru_cache(maxsize=32)
def seat_tag(game, name, active):
    """Small name tabs in the unused top and bottom borders, clear of the HUD."""
    w = width(game, name)
    tag = Image.new("RGBA", (w + 16, 14))
    d = ImageDraw.Draw(tag)
    trim = ("#fabe31", "#ff9955", "#4ad276")[game - 1] if active else "#969abd"
    d.rounded_rectangle((0, 0, w + 15, 13), radius=5, outline=trim, fill=INK)
    if active:
        d.polygon([(3, 4), (6, 7), (3, 10)], fill="#ffe346")
    text(tag, game, 8, 0, name, "#ffed48" if active else "#ffffff")
    return tag.resize((tag.width * 2, 28), Image.Resampling.NEAREST)


def label_seats(frame, state):
    for player in state.get("players", []):
        if "name" not in player:
            continue
        slot = player["slot"]
        tag = seat_tag(
            state["game"], player["name"], player["port"] == state["turnPort"]
        )
        frame.paste(
            tag,
            ((215 if slot % 2 == 0 else 745) - tag.width // 2, 2 if slot < 2 else 690),
            tag,
        )


def fit_lines(game, words, limit):
    """Wrap a caption at spaces or break a single oversized name."""
    lines = []
    while words:
        end = 0
        while end < len(words) and width(game, words[: end + 1]) <= limit:
            end += 1
        gap = words.rfind(" ", 0, end + 1)
        if end < len(words) and gap > 0:
            end = gap
        lines.append(words[:end].strip())
        words = words[end:].strip()
    return lines


@lru_cache(maxsize=48)
def thought_cloud(game, move, reason):
    # Draw in a half-size local canvas. The tiny steps along the edge match
    # the low-resolution game raster without reducing the source video.
    fill = ("#fffbdc", "#fff1e2", "#fffde8")[game - 1]
    edge = ("#f5c536", "#ff9856", "#45c979")[game - 1]
    paint = ("#11623d", "#9b3418", "#263c96")[game - 1]
    # Keep the original three-pixel scale on short messages.
    for limit in (104, 128, 154, 186):
        first = fit_lines(game, move, limit)
        second = fit_lines(game, reason, limit)
        rows = len(first) + len(second)
        if rows <= 3 or (rows <= 4 and limit >= 128):
            break
    scale = min(3, 312 / limit, 110 / (rows * 13))
    h = round(rows * 13 * scale)
    height = max(52, (h + 40) // 2)
    canvas = Image.new("RGBA", (190, height + 6))
    d = ImageDraw.Draw(canvas)
    for margin, dy, color in [
        (0, 3, "#160f3598"),
        (0, 0, INK),
        (1, 0, edge),
        (3, 0, fill),
    ]:

        def oval(x, y, rx, ry, margin=margin, dy=dy, color=color):
            d.ellipse(
                (
                    x - rx + margin,
                    y - ry + margin + dy,
                    x + rx - margin,
                    y + ry - margin + dy,
                ),
                fill=color,
            )

        d.rounded_rectangle(
            (8 + margin, 7 + margin + dy, 181 - margin, height - 7 - margin + dy),
            18,
            fill=color,
        )
        for x, r in ((32, 26), (69, 29), (110, 31), (151, 27)):
            oval(x, 19, r, 17 if x in (32, 110) else 14)
            oval(x, height - 19, r, 14 if x in (32, 110) else 17)
        oval(18, height // 2, 17, height // 3)
        oval(171, height // 2, 17, height // 3)
    canvas = canvas.resize((380, canvas.height * 2), Image.Resampling.NEAREST)
    words = Image.new("RGBA", (limit + 2, rows * 13))
    row = 0
    for lines, ink in [(first, paint), (second, "#201070")]:
        for line in lines:
            text(
                words,
                game,
                words.width // 2,
                row * 13,
                line,
                ink,
                "#c0c0c0",
                center=True,
            )
            row += 1
    words = words.resize(
        (round(words.width * scale), h),
        Image.Resampling.NEAREST if scale == 3 else Image.Resampling.LANCZOS,
    )
    canvas.alpha_composite(words, ((380 - words.width) // 2, height - h // 2 + 1))
    return canvas, fill, edge


def thought(frame, game, move, reason, slot, duel, anchor=None):
    # Prefer the side facing into the frame. Keep both HUD rows clear.
    center, head_y = anchor or (480, (325 if game == 1 else 351) + (16 if duel else 0))
    right = center < 465 or (center <= 495 and slot in (1, 3))
    bubble, fill, edge = thought_cloud(game, move, reason)
    y = max(164, min(472 - bubble.height, head_y - 43 - bubble.height))
    x = max(54, min(526, center + (42 if right else -422)))
    frame.paste(bubble, (x, y), bubble)
    d = ImageDraw.Draw(frame)
    origin = max(y + 28, min(y + bubble.height - 28, head_y - 70))
    for j, (dx, r) in enumerate(((71, 13), (47, 9), (26, 6))):
        cx = center + (dx if right else -dx)
        cy = round(origin + (j + 1) * (head_y - origin) / 3)
        for inset, offset, color in [
            (0, 2, INK),
            (0, 0, INK),
            (2, 0, edge),
            (3, 0, fill),
        ]:
            a = r - inset
            d.ellipse((cx - a, cy - a + offset, cx + a, cy + a + offset), color)
    return frame


def dice_prompt(frame, game):
    """Recognize the pair of native A and B icons at the standard roll menu."""
    if frame is None:
        return False
    ax, bx = {1: (420, 420), 2: (354, 402), 3: (345, 411)}[game]
    a = frame.crop((ax, 492, ax + 27, 532))
    blue = sum(
        b >= 160 and r * 2 < b and g * 1.25 < b for r, g, b in a.get_flattened_data()
    )
    if abs(blue - 414) > 25:
        return False
    button = frame.crop((bx, 535, bx + 27, 575))
    green = sum(
        g >= 150 and r * 2 < g and b * 1.4 < g
        for r, g, b in button.get_flattened_data()
    )
    return abs(green - 243) <= 20


def native_options(frame, game):
    """Detect the two N64 button glyphs and the white menu caption at 960x720."""
    if frame is None:
        return False

    def pixels(box):
        return frame.crop(box).get_flattened_data()

    blue = sum(b > 150 and b > r * 2 for r, g, b in pixels((315, 530, 423, 576)))
    if not 330 <= blue <= 470:
        return False
    red = sum(r > 150 and r > b * 2 for r, g, b in pixels((340, 573, 415, 620)))
    white = sum(min(p) > 175 for p in pixels((422, 542, 545, 571)))
    return 330 <= red <= 470 and 660 <= white <= 1030


def native_settings(frame, game):
    if frame is None:
        return False

    def white(x, y, w, h):
        return sum(
            min(p) > 175 for p in frame.crop((x, y, x + w, y + h)).get_flattened_data()
        )

    if game == 3:
        return (
            650 <= white(450, 460, 98, 30) <= 740
            and 470 <= white(762, 460, 66, 30) <= 555
        )
    first, second = (1971, 1959) if game == 1 else (1494, 1818)
    return (
        abs(white(345, 160, 275, 45) - first) < 70
        and abs(white(345, 205, 275, 40) - second) < 70
    )


class Display:
    def __init__(self, e):
        self.e = e
        self.proc = None
        self.embedded = False
        self.path = Path(e.directory.name) / "frame.jpg"
        self.settings = LOCAL / f"options-{e.game}.json"
        self.focus = None
        self.caption = None
        self.last = 0
        self.pending = []
        self.paused = False
        self.in_settings = False
        self.hand = None
        self.playfield = None
        self.return_pause = False
        self.return_game = False
        self.mode = self.preference = "details"
        if self.settings.exists():
            settings = json.loads(self.settings.read_text())
            self.mode = settings["mode"]
            self.preference = settings.get(
                "preference", "move" if self.mode == "move" else "details"
            )

    def set_mode(self, mode):
        if mode not in ("off", "move", "details"):
            raise ValueError("Invalid display mode")
        temp = self.settings.with_suffix(f".{os.getpid()}.tmp")
        if mode != "off":
            self.preference = mode
        temp.write_text(json.dumps({"mode": mode, "preference": self.preference}))
        temp.replace(self.settings)
        self.mode = mode

    def option(self, action):
        if action in ("close", "B") or (self.focus is not None and action == "Options"):
            self.focus = None
        elif action == "Options":
            self.focus = 0
        elif self.focus is not None:
            if action in ("Up", "Down"):
                self.focus = (self.focus + (-1 if action == "Up" else 1)) % 3
            if action in ("OnOff", "Detail", "Back"):
                self.focus = ["OnOff", "Detail", "Back"].index(action)
            if action in ("Left", "Right", "A", "OnOff", "Detail", "Back"):
                if self.focus == 0:
                    self.set_mode(self.preference if self.mode == "off" else "off")
                elif self.focus == 1:
                    self.preference = (
                        "move" if self.preference == "details" else "details"
                    )
                    self.set_mode(self.preference if self.mode != "off" else "off")
                else:
                    self.focus = None

    def visible(self):
        return self.embedded or (self.proc is not None and self.proc.poll() is None)

    def show(self):
        if self.visible():
            return
        binary = LOCAL / "party-window"
        source = ROOT / "party/Window.swift"
        if not binary.exists() or source.stat().st_mtime_ns > binary.stat().st_mtime_ns:
            tmp = binary.with_suffix(f".{os.getpid()}")
            subprocess.run(
                [
                    "swiftc",
                    "-module-cache-path",
                    LOCAL / "SwiftCache",
                    source,
                    "-o",
                    tmp,
                ],
                check=True,
            )
            tmp.replace(binary)
        self.proc = subprocess.Popen(
            [binary, self.path, str(self.e.game)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            bufsize=0,
        )
        os.set_blocking(self.proc.stdout.fileno(), False)

    def close(self):
        self.embedded = False
        if self.visible():
            self.proc.terminate()
            self.proc.wait()
        self.proc = None
        self.focus = None

    def process_input(self):
        if self.embedded:
            return False
        if not self.visible():
            if self.proc is not None:
                self.close()
            return False
        raw = self.proc.stdout.read()
        if raw:
            for key in raw.decode().splitlines():
                if self.focus is None and key == "Options":
                    self.pending.append("Options")
                elif self.focus is not None or key == "Options":
                    self.option(key)
                elif key == "Start" or self.paused or self.in_settings:
                    self.pending.append(key)
        return bool(raw)

    def compose(self, state):
        g = self.e.game
        frame = self.e.image() or Image.new("RGB", (960, 720), INK)
        is_board = state.get("phase") == "board"
        self.paused = is_board and state.get("pauseMenu", False)
        self.in_settings = is_board and state.get("settingsMenu", False)
        if self.in_settings and not state.get("advancing"):
            self.hand = settings_hand(frame, g) or self.hand
        if self.focus is not None:
            return options_screen(
                frame,
                g,
                self.mode,
                self.focus,
                self.preference,
                self.in_settings,
                self.playfield,
                self.hand,
            )
        if self.paused or self.in_settings:
            add_menu_item(frame, g, self.in_settings)
            return frame
        if is_board and "turnPort" in state and state.get("liveMap"):
            label_seats(frame, state)
        slot = state.get("aiSlot")
        if (
            self.mode == "off"
            or not is_board
            or not state.get("liveMap")
            or slot is None
            or (slot != state["activeSlot"] and "turnPort" not in state)
            or state["players"][slot]["cpu"]
            or state.get("running")
            or state.get("advancing")
            or state.get("stop") == "board_intro"
            or state.get("playerAnchor") is None
            or (not self.caption and not state.get("dicePrompt"))
        ):
            return frame
        me = state["players"][slot]
        if self.caption:
            move, reason = self.caption
        elif state["duel"]:
            move, reason = "Check my partners", "Can I cover their pay?"
        elif state.get("star", {}).get("tower") == "Bowser":
            move, reason = "Avoid the tower", "Bowser is there right now."
        elif me["coins"] < 20:
            need = 20 - me["coins"]
            move = "Save for a Star"
            reason = f"I need {need} more coin{'s' if need != 1 else ''} to buy one."
        else:
            steps = me.get("estimatedToStar")
            move = "Go for the Star"
            reason = (
                f"About {steps} spaces away." if steps else "Which path gets me there?"
            )
        return thought(
            frame,
            g,
            move,
            reason if self.mode == "details" else "",
            slot,
            state["duel"],
            state["playerAnchor"],
        )

    def render(self, state, screenshot=False, clean=False):
        if not (self.visible() or screenshot):
            self.paused = state.get("pauseMenu", False)
            self.in_settings = state.get("settingsMenu", False)
            return None
        frame = self.compose(state)
        if self.visible():
            tmp = self.path.with_suffix(".tmp")
            frame.save(tmp, "JPEG", quality=91)
            for name, active in (
                ("menu", self.focus is not None),
                ("pause", self.paused),
                ("settings", self.in_settings),
            ):
                marker = self.path.with_suffix(".jpg." + name)
                if active and not marker.exists():
                    marker.touch()
                elif not active and marker.exists():
                    marker.unlink()
            tmp.replace(self.path)
            self.last = time.monotonic()
        if screenshot:
            out = io.BytesIO()
            if clean:
                frame = self.e.image() or frame
            frame.save(out, "PNG", compress_level=2)
            return base64.b64encode(out.getvalue()).decode()
