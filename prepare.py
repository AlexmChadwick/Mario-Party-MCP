"""Recreate quick starts from controller inputs. Each stage gets an isolated N64 core."""

import argparse
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

from party.control import Switch
from party.engine import LOCAL, Engine
from party.opening import opening
from party.state import summary


def stage(game, step, path):
    e = Engine(game)
    if step == "menus":
        s = Switch(e)
        for i, action in enumerate(opening(game)):
            if i:
                e.advance(*action)
            if i > 4500 and s.scene() == s.layout.boards[0]:
                break
        else:
            raise RuntimeError("Did not reach the default board.")
    else:
        for _ in range(29):
            e.advance()
        e.load(path.read_bytes())
        s = Switch(e)
        if step == "intro":
            for i in range({1: 4500, 2: 4000, 3: 2500}[game]):
                s.tick((int(i % 20 < 5), 0, 0))
        else:
            for i in range(1800):
                if i % 10 == 0 and (game != 3 or i >= 125):
                    z = summary(s)
                    if z.get("aiSlot") is not None and z["aiSlot"] == z["activeSlot"]:
                        for _ in range(200):
                            s.tick()
                        break
                s.tick((int(i % 20 < 5), 0, 0))
            else:
                raise RuntimeError("No port 1 turn detected.")
            z = summary(s)
            if (
                not z.get("liveMap")
                or z["turn"] != 1
                or z["players"][z["aiSlot"]]["cpu"]
            ):
                raise RuntimeError("Unexpected opening state.")
    state = e.save()
    path.write_bytes(zlib.compress(state, 2) if step == "turn" else state)
    print(game, step, e.frame, flush=True)


def prepare(game, output):
    LOCAL.mkdir(exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"ready{game}.z"
    if target.exists():
        print("Already prepared", target)
        return
    with tempfile.TemporaryDirectory(dir=output) as folder:
        path = Path(folder) / "opening"
        for step in ("menus", "intro", "turn"):
            subprocess.run(
                [
                    sys.executable,
                    __file__,
                    str(game),
                    "--stage",
                    step,
                    "--output",
                    path,
                ],
                check=True,
            )
        path.replace(target)
    print("Prepared", target, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("games", type=int, nargs="*", default=[1, 2, 3])
    parser.add_argument("--output", type=Path, default=LOCAL)
    parser.add_argument(
        "--stage", choices=["menus", "intro", "turn"], help=argparse.SUPPRESS
    )
    args = parser.parse_args()
    for game in args.games:
        if game not in (1, 2, 3):
            parser.error("Use game numbers 1, 2 or 3.")
        if args.stage:
            stage(game, args.stage, args.output)
        else:
            prepare(game, args.output)
