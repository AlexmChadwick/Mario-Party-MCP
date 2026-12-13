"""Optional Mac window smoke test. Save local PNGs from the displayed MCP frames."""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import (
    close_game,
    display_options,
    observe,
    press,
    show_move,
    start_game,
    turn_brief,
)


def check(game):
    target = ROOT / ".local" / "previews"
    target.mkdir(exist_ok=True, parents=True)

    def capture(stage, response):
        data, image = response
        info = json.loads(data)
        assert info["window"]
        (target / f"mp{game}-{stage}.png").write_bytes(image.data)
        time.sleep(0.4)
        return info

    try:
        start = capture("board", start_game(game))
        brief = json.loads(turn_brief()[0])
        needed = brief["budget"]["coinsNeeded"]
        assert needed == 10
        capture(
            "move",
            show_move(
                "Save for a Star", f"I need {needed} more coins before I can buy one."
            ),
        )
        opened = capture("shortcut", display_options(open_menu=True))
        assert opened["optionsOpen"] and opened["settingsMenu"]
        resumed = json.loads(display_options(open_menu=False)[0])
        assert resumed["dicePrompt"] and not resumed["optionsOpen"]
        assert capture("pause", press(["Start"], after=155))["pauseMenu"]
        assert capture("settings", press(["A"], after=155))["settingsMenu"]
        assert capture("options", press(["CUp"]))["optionsOpen"]
        assert json.loads(observe()[0])["window"]
        assert capture("reason", press(["Down"]))["optionsOpen"]
        assert not json.loads(press(["B"])[0])["optionsOpen"]
        assert json.loads(press(["B"], after=155)[0])["pauseMenu"]
        z = json.loads(press(["Start"], after=155)[0])
        assert not z["pauseMenu"] and z["display"] == start["display"]
        assert not json.loads(display_options(window=False)[0])["window"]
        print("Passed viewer", game, flush=True)
    finally:
        close_game()


if __name__ == "__main__":
    for game in [int(x) for x in sys.argv[1:]] or [1, 2, 3]:
        check(game)
