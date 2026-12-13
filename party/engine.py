"""One software libretro core per worker. RDRAM uses native little-endian words."""

import base64
import ctypes as c
import io
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .rom import cartridge, rom_path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / ".local"
CORE = Path(
    os.getenv(
        "MP_CORE",
        Path.home()
        / "Library/Application Support/RetroArch/cores/mupen64plus_next_libretro.dylib",
    )
).expanduser()
BUTTONS = {
    "A": 0,
    "B": 1,
    "Start": 3,
    "DUp": 4,
    "DDown": 5,
    "DLeft": 6,
    "DRight": 7,
    "L": 10,
    "R": 11,
    "Z": 12,
    "CUp": 18,
    "CDown": 19,
    "CLeft": 16,
    "CRight": 17,
}
DIRECTIONS = {"Up": (0, -1), "Down": (0, 1), "Left": (-1, 0), "Right": (1, 0)}


def build():
    LOCAL.mkdir(exist_ok=True)
    src = ROOT / "party/bridge.c"
    out = LOCAL / "bridge.dylib"
    if not out.exists() or out.stat().st_mtime_ns < src.stat().st_mtime_ns:
        target = out.with_suffix(f".{os.getpid()}.dylib")
        subprocess.run(
            ["clang", "-Wall", "-O2", "-dynamiclib", src, "-o", target], check=True
        )
        target.replace(out)
    return out


def controls(keys, x=0, y=0):
    mask = 0
    for key in keys:
        if key in DIRECTIONS:
            dx, dy = DIRECTIONS[key]
            x += dx * 100
            y += dy * 100
        else:
            mask |= 1 << BUTTONS[key]
    return mask, max(-100, min(100, x)) * 325, max(-100, min(100, y)) * 325


class Engine:
    def __init__(self, game):
        self.game = game
        self.frame = 0
        self.lib = lib = c.CDLL(str(build()))
        lib.boot.restype = c.c_char_p
        lib.boot.argtypes = [c.c_char_p] * 4 + [c.c_size_t]
        lib.ram.restype = lib.pixels.restype = c.c_void_p
        lib.capacity.restype = c.c_size_t
        lib.sound.restype = c.c_void_p
        lib.frequency.restype = c.c_double
        self.directory = tempfile.TemporaryDirectory(dir=LOCAL)
        self.path = os.fsencode(self.directory.name)
        self.rom = cartridge(game)
        error = lib.boot(
            os.fsencode(CORE),
            self.path,
            os.fsencode(rom_path(game)),
            self.rom,
            len(self.rom),
        )
        if error:
            raise RuntimeError(error.decode())
        self.advance()
        address = lib.ram()
        if not address:
            raise RuntimeError("Core did not supply N64 system RAM")
        self.mem = (c.c_uint8 * 4194304).from_address(address)

    def advance(self, mask=0, x=0, y=0):
        if not self.lib.step(mask, x, y):
            raise RuntimeError("Emulator shut down")
        self.frame += 1

    def connect_pads(self, count):
        self.lib.pads(count, 1)

    def route_pad(self, mask):
        self.lib.route_pad(mask)

    def u8(self, addr):
        return self.mem[addr ^ 3]

    def u16(self, addr):
        return (self.u8(addr) << 8) | self.u8(addr + 1)

    def s16(self, addr):
        return (self.u16(addr) ^ 32768) - 32768

    def u32(self, addr):
        return (self.u16(addr) << 16) | self.u16(addr + 2)

    def put(self, addr, value):
        self.mem[addr ^ 3] = value

    def image(self):
        w, h = c.c_int(), c.c_int()
        ptr = self.lib.pixels(c.byref(w), c.byref(h))
        if not w.value or not h.value:
            return None
        data = c.string_at(ptr, w.value * h.value * 4)
        image = Image.frombytes("RGB", (w.value, h.value), data, "raw", "BGRX")
        return image.resize((960, 720), Image.Resampling.NEAREST)

    def capture(self):
        image = self.image()
        if image is None:
            return None
        buf = io.BytesIO()
        image.save(buf, format="PNG", compress_level=2)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def restore_pixels(self, data):
        if len(data) != 960 * 720 * 3:
            raise ValueError("Invalid game frame in autosave.")
        self.lib.restore_pixels(data)

    def sound(self):
        size = c.c_uint()
        ptr = self.lib.sound(c.byref(size))
        return c.string_at(ptr, size.value)

    def save(self):
        size = self.lib.capacity()
        buf = c.create_string_buffer(size)
        if not self.lib.checkpoint(buf, size, False):
            raise RuntimeError("Save failed")
        return buf.raw

    def load(self, data):
        if len(data) != self.lib.capacity() or not self.lib.checkpoint(
            data, len(data), True
        ):
            raise RuntimeError("Incompatible checkpoint")
