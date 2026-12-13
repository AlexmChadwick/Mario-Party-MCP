"""Capture local board tour frames for the match picker."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from party.engine import LOCAL
from party.selection import board_cache
from party.session import Session


def capture(pair):
    g, i = pair
    path = LOCAL / "studio" / f"{g}-{i}.jpg"
    if board_cache(g, i).exists() and not path.exists():
        subprocess.run([sys.executable, __file__, str(g), str(i)], cwd=root, check=True)


if __name__ == "__main__":
    (LOCAL / "studio").mkdir(exist_ok=True, parents=True)
    if len(sys.argv) > 1:
        g, i = map(int, sys.argv[1:])
        session = Session(g)
        session.start("quick", False, i)
        session.e.image().save(LOCAL / "studio" / f"{g}-{i}.jpg", quality=94)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(
                pool.map(
                    capture,
                    [(g, i) for g in (3, 2, 1) for i in range(8 if g == 1 else 6)],
                )
            )
