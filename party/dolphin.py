"""Private frame-stepped Dolphin client. Never expose the host protocol to players."""

import os
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image

from .engine import LOCAL

RUNNER = LOCAL / "dolphin-build/Binaries/dolphin-emu-nogui"
KEYS = ("A", "B", "1", "2", "-", "+", "Up", "Down", "Left", "Right")


def disc():
    path = Path(
        os.environ.get("MP8_ROM", "~/Downloads/Mario Party 8 (USA) (Rev 1).rvz")
    ).expanduser()
    with path.open("rb") as f:
        header = f.read(128)
    if (
        header[:4] != b"RVZ\x01"
        or header[88:96] != b"RM8E01\0\1"
        or header[112:116] != b"]\x1c\x9e\xa3"
        or int.from_bytes(header[44:52], "big") != path.stat().st_size
    ):
        raise ValueError("Expected an intact Mario Party 8 USA revision 1 RVZ.")
    return path


class Dolphin:
    game = 8

    def __init__(self):
        path = disc()
        if not RUNNER.is_file():
            raise RuntimeError("Build the Wii backend with wii/build.sh first.")
        self.frame = 0
        self.directory = tempfile.TemporaryDirectory(dir=LOCAL)
        user = Path(self.directory.name)
        # The game draws its own side panels when Wii IPL.AR is widescreen.
        # Set the console aspect before boot, only in this temporary profile.
        settings = user / "GameSettings"
        settings.mkdir()
        (settings / "RM8E01.ini").write_text("[Wii]\nWidescreen = False\n")
        config = user / "Config"
        config.mkdir()
        (config / "Dolphin.ini").write_text(
            "[Core]\nCPUThread = False\nGFXBackend = Metal\nEmulationSpeed = 0.0\n"
            "WiimoteContinuousScanning = False\nSIDevice0 = 0\n"
            "[DSP]\nBackend = No Audio Output\n"
            "[Analytics]\nEnabled = False\nPermissionAsked = True\n"
            "[Interface]\nUsePanicHandlers = False\n"
        )
        (config / "WiimoteNew.ini").write_text(
            "[Wiimote1]\nSource = 1\nExtension = None\n"
        )
        (config / "GFX.ini").write_text(
            "[Settings]\nShowFPS = False\nInternalResolution = 1\n"
        )
        self.sock, child = socket.socketpair()
        self.sock.settimeout(40)
        with child, (user / "runner.log").open("wb") as log:
            self.process = subprocess.Popen(
                [str(RUNNER), "-p", "headless", "-u", str(user), "-e", str(path)],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                pass_fds=(child.fileno(),),
                env={
                    "HOME": str(user),
                    "PATH": "/usr/bin:/bin",
                    "PARTY_WATCH_FD": str(child.fileno()),
                },
            )
        try:
            self._reply()
        except Exception:
            (LOCAL / "wii-boot.log").write_bytes(
                (user / "runner.log").read_bytes()[-4096:]
            )
            self.close()
            raise

    def close(self):
        self.sock.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.directory.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def _read(self, size):
        buf = bytearray(size)
        view = memoryview(buf)
        while view:
            n = self.sock.recv_into(view)
            if not n:
                raise RuntimeError(
                    "Wii backend stopped. Check the local Dolphin build."
                )
            view = view[n:]
        return bytes(buf)

    def _reply(self):
        (size,) = struct.unpack("<I", self._read(4))
        if size > 64 * 1024 * 1024:
            raise RuntimeError("Invalid Wii frame length.")
        return self._read(size)

    def _request(self, cmd, a=0, b=0, data=b""):
        self.sock.sendall(struct.pack("<III", cmd, a, b) + data)
        return self._reply()

    def step(self, frames=1, keys=(), x=0, y=0):
        if not 1 <= frames <= 36000:
            raise ValueError("Invalid frame count")
        mask = sum(1 << KEYS.index(k) for k in set(keys))
        self._request(1, frames, mask, struct.pack("<ff", x, y))
        self.frame += frames

    def tasks(self):
        tasks = dict(struct.iter_unpack("<II", self._request(8)))
        if 0 not in tasks:
            raise RuntimeError(
                "Wii menu support is outdated. Rebuild with wii/build.sh."
            )
        return tasks.pop(0), tasks

    def read(self, address, size):
        if size == 0:
            return b""
        return self._request(2, address & 0x3FFFFFFF, size)

    def write(self, address, data):
        self._request(3, address & 0x3FFFFFFF, len(data), data)

    def image(self):
        raw = self._request(4)
        if not raw:
            return None
        w, h = struct.unpack_from("<II", raw)
        return Image.frombytes("RGB", (w, h), raw[8:], "raw", "RGBX")

    def sound(self):
        return self._request(5)

    def save_file(self, path):
        path = Path(path).resolve()
        tmp = Path(self.directory.name) / "checkpoint.sav"
        tmp.unlink(missing_ok=True)
        raw = os.fsencode(tmp)
        self._request(6, len(raw), 0, raw)
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if tmp.exists() and tmp.stat().st_size > 0:
                tmp.replace(path)
                return
            time.sleep(0.02)
        raise RuntimeError("Wii checkpoint was not written.")

    def load_file(self, path):
        raw = os.fsencode(Path(path).resolve(strict=True))
        self._request(7, len(raw), 0, raw)
