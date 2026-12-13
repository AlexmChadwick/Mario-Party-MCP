# Mario Party MCP for macOS

For Wii setup, decisions, recordings and tests, see [Mario Party 8 • Koopa’s Tycoon Town](TYCOON.md).

Use Codex to play the USA Nintendo 64 releases of Mario Party 1, 2 and 3. The MCP client makes board decisions. The server runs a local N64 core, reads each game's board and live state, and temporarily gives controller port 1 to the game's own CPU for minigames. No ROM, game assets, emulator core, save states or model credentials ship with the source.

## Watch from the Mac app

Open **Party Watch.app** in this folder. Pick Mario Party 1, 2, 3 or 8, choose a board with the arrows or board name, and select 20, 35 or 50 turns. Choose **Start watching** to watch the four native CPUs for free. **Shared key** saves one OpenAI key for multiple players in the Mac’s Keychain. Each player keeps a separate context and usage counter. See the [player guide](MULTIPLAYER.md) for mixed seats and display settings.

To try the setup first, choose **Turns → 2-turn test**. Play stops after two full rounds and their minigames. Use **Save & end** to return to setup. The same players and recording options stay selected. Four Master CPUs are free. New games allow 2,000 requests per API player. Use **Raise limit** in the sidebar to increase that cap during play. Failed calls count. N64 games allow up to five automatic retries. Wii games wait for a manual retry.

In **Record**, select **Clean**, **Sidebar**, **Narrated** or any combination. Choose **All three** for the complete set. **Narrated** automatically creates a separate 4:3 MP4 with Mac voices after **Save & end** when players have published moves. Choose voices and speaker labels in **Voiceover**. For an additional paid export, select the finished recording folder and choose **OpenAI**. Use **Resume → Choose turn** for the latest autosave or the end of an earlier round. The recovered game opens paused in a new room with a separate recording. Recording requires FFmpeg with libx264 and AAC. The app uses this project, the local games and the existing emulator installation. Keep this directory in place.

## Four independent N64 players

See [Astra, Sol, Terra and Luna](MULTIPLAYER.md) for shared matches on the same Mac. A room can mix auto-resuming Codex threads, waiting MCP clients and opt-in OpenAI API seats. All four board controllers hand off to the native CPU during minigames. A dedicated client needs its own seat. The rest of this guide describes solo play.

## Play N64 in Codex

The local installation is registered as `mario-party`. If it isn't listed in an open chat, open a new Codex chat so the client loads the registration. Try asking

> Use mario-party to start Mario Party 3. Play the first round as port 1, show each proposed move with a short tactical reason, and stop when turn two starts. Let the CPU handle timing and minigames.

Use `start_game(game=1)`, `start_game(game=2)` or `start_game(game=3)` for DK's Jungle Adventure, Western Land or Chilly Waters. The default quick starts load a locally prepared match at port 1's first dice prompt. They repeat the same opening. `mode="fresh"` replays the default setup and stops near the board introduction. With no quick cache, quick mode also uses this replay. `mode="duel"` runs the automatic Mario Party 3 setup for Gate Guy. `mode="manual"` boots the title for normal setup with other characters, boards and modes. Normal unlock requirements still apply in manual mode.

To pick any of the 26 boards, use `list_boards()` and pass its zero-based index to `start_game`. For example, `start_game(game=2, board_index=2)` selects Horror Land. `start_game(game=3, board_index=10)` selects Mr. Mover. The six Duel boards use indexes 6–11. An explicit selection opens during the first board tour. Advance the guide dialogue with A and check the prompt before each action. This differs from omitting the index, which uses a prepared first dice prompt when available.

Quick mode uses the local board opening when `cachedOpening` is true. On a cache miss or in fresh mode, the server runs the setup menus, sets the requested board number once in volatile game memory during the transition to the match, and caches the resulting opening locally. This can select boards outside the normal menu unlock sequence and leaves the cartridge and permanent unlocks unchanged. Manual mode uses the ordinary game menus and takes no board index.

Each server runs one game at a time. Starting another game replaces the current session. Use `checkpoint(name="Round2")` before switching or closing. To resume, start the same title and call `checkpoint(name="Round2", load=true)`. Loading advances four refresh frames. Reusing a slot replaces that slot. The core uses a private session folder, independent of RetroArch's saves. The frontend is silent.

## AI Player Options

At a dice prompt press **Return** in the game window or send `press(keys=["Start"], after=155)`. Look for **AI Player Options** under the native pause choices or press **A** for the game’s Settings screen and look at the top. Click it, press **C** in the window, or send `press(keys=["CUp"])`. **O** opens the panel directly, including when the thought bubble is hidden. At a recognized dice prompt this shortcut travels through the game’s pause and Settings screens and returns to the dice prompt when closed. Elsewhere it can use a simplified panel without advancing play.

| Setting | Effect |
| --- | --- |
| Thought bubble | Turn the caption on or off without changing the saved style. |
| Show • Move only | Show the proposed action without its explanation. |
| Show • Move + reason | Include a single public explanation, such as “I need ten more coins to buy a Star.” |

Use the arrows and **A** or click a row. **B** or **Escape** closes the panel. If you opened Settings, use **B** to go back to pause. Press **Return** again to continue from the game's pause screen. Settings persist separately for each game. The viewer draws a submenu over the game’s own Settings screen. The lettering and controller symbols are read at runtime from each local cartridge. These additions appear in the MCP window and screenshots only. The cartridge and the standalone RetroArch menus stay unchanged.

The thought bubble appears inside the 4:3 frame on port 1’s board turn. Its trail follows the player model using the live camera, viewport and zoom. The height is estimated from model scale. The caption hides when the player projects offscreen or behind the camera. Cutscenes or objects can still cover the player. Use `observe(clean=true)` to see behind the bubble without changing the window. A short board-based suggestion appears at a recognized dice prompt until the client publishes a move. Confirming a board action clears the caption. Bubbles stay hidden during minigames and other players’ turns. Only public captions are supported. There is no access to private model reasoning. Turning off captions leaves the MCP state available to the player agent.

## Playing through MCP

| Tool | Typical use |
| --- | --- |
| `list_boards` | Check file availability and see board names and indexes. |
| `start_game` | Open a title. Use `window=false` for headless operation. |
| `observe` | Read the image, scene, turn, active player, port assignments, inventories, standings, public Star markers and recent CPU changes. |
| `board_map` | Omit arguments for the live board. Supply `game` and `index` for an offline map with coordinates, chains, landmarks and event links. |
| `turn_brief` | See a ten-roll landing table, nearest landmarks, opponent positions, junction directions and a budget for Stars or partner salaries. |
| `route` | Compare estimated paths to the active Star or a given space. Specify `slot` to evaluate another player and `conditional=false` to exclude known conditional links. |
| `forecast_roll` | Compare landings, forks, encounters and bank costs for 1–30 spaces. Omit the roll to use the active player's remaining count. |
| `show_move` | Supply a short public `move` (up to 96 characters) and optional `reason` (up to 128). Pass an empty move to clear. |
| `press` | Send simultaneous N64 buttons or analog input. Defaults to 5 held and 35 released frames. An empty list advances without input. |
| `delegate` | Give the CPU 1–900 board frames for a difficult action. Use before the prompt initializes. Any choice in that interval can be taken by the CPU. |
| `wait_for_board` | Wait up to 35 seconds per call while the opening or automated play runs. Repeat while `running` is true. |
| `display_options` | Set mode to `off`, `move` or `details`, toggle `window` or set `open_menu`. |
| `checkpoint` | Save or restore a named local slot. Use 1–32 ASCII letters or digits. |
| `close_game` | Close the worker and discard unsaved play. Closing just the window leaves the session running. |

Board time stops between calls. Read the frame before committing inputs. Use `press(keys=[], hold=0, after=90)` for animations and other players' turns. Use short inputs around offers and junctions. Up, Down, Left and Right move the analog stick. DUp, DDown, DLeft and DRight are the D-pad. Stick values range from −100 to 100 with positive Y down. The viewer keyboard is for pause and options. Use MCP for normal game controls.

To compare a choice mid-roll, read `movementCounter` and `activeSlot` with `observe`. If port 1 has 1–30 spaces left, call `forecast_roll()` without arguments. For an opponent use `forecast_roll(slot=activeSlot)` with their slot number. This also works in Duel. The counter decreases on counted spaces and can stay unchanged while passing a marker. During Battle Royal movement the active player's `dice` fields count down too. These values can be transient during animations. `ahead` follows up to 12 spaces along the known path, stopping before a choice, uncertain exit or transport.

At a standard roll menu, `dicePrompt` and `promptControls` report the recognized button hints. Unrecognized prompts require reading the picture. `playerAnchor` is the estimated screen position of the port 1 token near its head. During a recognized minigame, `activity` names the event. The CPU history keeps the label after play resumes.

The server watches scene changes every frame. The Master CPU label means the strongest configured native setting for that situation. Mario Party 1 uses level 2. Mario Party 2 uses level 2 on the board and level 3 in regular minigames. Mario Party 3 uses level 3. Automatic play handles recognized instructions, minigames, selected timing events and the return through results. It restores the original CPU bit and difficulty fields, preserving unrelated player flags. `events` shows the handoff. If `stop` is `check_screen`, inspect the image. A scene can need additional input. Some events run inside a board without changing scene. The adapter checks the game's active tasks each frame to recognize the Wario's Battle Canyon landing selector, single-target Boo coin defense in Mario Party 2 and 3, Big Boo coin defense in Horror Land, and the Chilly Waters snowball jump. For the jump the adapter also supplies the required A press when the game enables it. These windows end at `timing_complete`. Recheck the remaining steps, position and prompt after a handoff. Use `delegate` for other timing events you recognize on screen.

## Reading a board

On Woody Woods, `woodyWoods.signs` lists all three current map arrows and the switches that change them. Forward routes use the current arrows. See the [Woody Woods review and tests](WOODY_WOODS.md) for gate returns, tree choices and forecast limits.

The server reads 8 Party boards from the first cartridge, 6 from the second, and 6 Battle Royal plus 6 Duel boards from the third. Slots, chains, offsets and spaces are zero-based. Controller ports are one-based. Always follow `aiSlot` after turn order is determined. Check the displayed prompt even on another player's turn.

The cartridge supplies space coordinates, base tile types and ordered chains. The adapter adds known links between chains, event branches and pass-by landmarks. A validated live tile array overrides base types. On the live map, `liveComparison` checks every space coordinate and ordered chain against the loaded game, independently of changing tile types. This comparison does not validate conditional event outcomes. `liveMap=false` means only the base map is available. Current turn data can be transient during scene changes. The adapter omits hidden block locations, future Star order, private bonus counters and queued destinations. The models receive the game picture plus structured HUD, board and routing information. Confirm unusual Star sellers and swaps on the screen.

The `starRolls` section of `turn_brief` distinguishes possible rolls from rolls that reach the seller on every modeled path. It marks incomplete searches and gives a standard-price affordability estimate. `forecast_roll` lists encounters in path order, accounting for ordinary bank deposits before the first seller. It flags opponents and Eternal Star’s dice challenge. Both Spiny Desert markers remain unverified. Check prompts for tolls, purchases and special prices. On Wario's Battle Canyon, `transfers` reads the current cannon direction. A forecast stops at the cannon and reports the destination island chain if known. Eternal Star lists possible warp exits without revealing the active pattern. Horror Land reports the live day/night phase, turns to the normal change and whether Big Boo is awake. Duel forecasts skip the movement cost of both bases and use each player's actual direction. Backtrack flags reversals that swap partners for both players.

Routes and roll outcomes are walking estimates. A branch entry records the junction and the destination space. Some links represent event outcomes. The planner cannot guarantee the outcome of a cannon, a warp, a changed sign, a key gate, a forced move or an item. An empty route means no known walk to the target. An outcome with unspent steps stops at a transfer or unresolved link. Check `transfers`, the board note and the image, then replan after the event. On Wario’s Battle Canyon and Mystery Land, `transferPlan` gives possible cannon stops or reachable Happening spaces when there is no known walk. The turn briefing also identifies targets without a walking route and possible transfers toward the Star. `truncated` marks the 96-outcome limit. No claim of optimal play or exhaustive live event coverage is made.

## Installing on another Mac

Use a matching architecture for Python and the RetroArch Mupen64Plus-Next core. This installation was tested on Apple silicon with Python 3.14, Apple Command Line Tools, and an existing RetroArch core. The referenced DS emulator package targets a different console. This adapter uses the N64 core directly.

| Variable | Default path |
| --- | --- |
| `MP_CORE` | `~/Library/Application Support/RetroArch/cores/mupen64plus_next_libretro.dylib` |
| `MP1_ROM` | `~/Downloads/Mario Party (USA).n64` |
| `MP2_ROM` | `~/Downloads/Mario Party 2 (USA).n64` |
| `MP3_ROM` | `~/Downloads/Mario Party 3 (USA).n64` |

Set overrides in the server environment as needed. The adapter normalizes N64 byte order in memory and validates each USA revision before applying its memory layout. Run these commands from the project root for a new installation.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python prepare.py
codex mcp add mario-party -- "$PWD/.venv/bin/python" "$PWD/server.py"
codex mcp get mario-party
```

Preparation can take several minutes. It uses controller input and three isolated emulator stages per game, skipping existing openings. Use `prepare.py 3` to prepare only one game. The C bridge and Swift viewer compile locally on demand. Settings, quick starts and checkpoints stay in the ignored `.local/` directory. A core change may invalidate saved states. Move incompatible quick starts aside before rebuilding.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python tests/live_boards.py
.venv/bin/python tests/live_walk.py
.venv/bin/python tests/live_mcp.py
.venv/bin/python tests/live_cannon.py
.venv/bin/python tests/live_defense.py
.venv/bin/python tests/live_snowball.py
.venv/bin/python tests/live_backtrack.py
for scene in shop fork roulette boo; do .venv/bin/python tests/live_decisions.py "$scene"; done
for game in 1 2 3; do .venv/bin/python tests/live_rewind.py "$game"; done
```

The decision checks use disposable local games and scripted replies that try to publish a line on every request. They test two different shop menus, the bank and fork, the minigame roulette and the Western Land Boo warning. The rewind tests compare the next API picture and context after restoring a turn. Neither suite makes network requests. See [API decisions and narration](MULTIPLAYER.md#when-api-players-act-and-speak).

The first suite uses simulated memory for controller transitions and local cartridges for map and typography checks. Cartridge checks skip if the three files are unavailable. The board suite uses the official client to open all 26 boards, verify live geometry and chains, check Star and player data, run forecasts and ensure an invalid board request preserves the match. It creates missing board openings. Pass `--fresh` to rebuild all of them, which can take a long time. The walk test uses cached board openings and checks the first moving token against the predicted path until the roll ends or an automatic handoff starts. Supply a game number and optionally one or more board indexes to limit the run. The minigame suite uses prepared starts, the official MCP client and the actual N64 core. It tests the first board of each title through a minigame and back to turn two. It also checks pause navigation, captions, route, forecast, checkpoints and timed delegation. Run `.venv/bin/python tests/window.py` for a visible Mac window test and local PNG previews. Run `tests/live_mcp.py 2` to select one title. Avoid concurrent changes to display preferences during this test.

The cannon, Boo defense, Backtrack and snowball tests stage short scenarios by changing temporary player assignments, balances, positions or roll counts in isolated processes. The real board code handles the events. These fixtures never write to regular saves. The tests check both CPU activation and restoration of control.

## Implementation references

The board format and symbols were cross-checked against [PartyPlanner64](https://github.com/PartyPlanner64/PartyPlanner64). The [Mario Party](https://github.com/mariopartyrd/marioparty), [Mario Party 2](https://github.com/mariopartyrd/marioparty2) and [Mario Party 3](https://github.com/mariopartyrd/marioparty3) decompilations informed the overlay and player layouts. The frontend uses [Mupen64Plus-Next](https://github.com/libretro/mupen64plus-libretro-nx). The [Mario Party 2 unlockables guide](https://mariopartylegacy.com/mario-party-2/unlockables-secrets-n64-guide) documents the minigame difficulty distinction. [Wario's Battle Canyon](https://www.mariowiki.com/Wario%27s_Battle_Canyon) describes the cannon circuit.

## Local verification record

The three cartridges supplied 2,748 space records across 327 movement chains. These totals include event and scenery markers. The map tests validate references and layout consistency. A separate check exercised the ten-roll briefing from the first node of every chain.

| Live board | Observed handoff | Return |
| --- | --- | --- |
| DK's Jungle Adventure | Instructions 0x6F → Mushroom Mix-Up 0x1A | Turn 2, controller restored |
| Western Land | Instructions 0x60 → Platform Peril 0x28 | Turn 2, controller restored |
| Chilly Waters | Instructions 0x70 → Curtain Call 0x22 | Turn 2, controller restored |
| Gate Guy | Two-player setup → instructions 0x70 → Duel results 0x73 | Duel board, controller restored |

The Gate Guy check used a cold start and confirmed two player records, hearts, partner fields, native CPU activation and return. The optional `.venv/bin/python tests/live_duel.py` repeats this path. Random outcomes can change timing and which event comes first.

The visible viewer checks went through each default board’s own Settings screen, moved the cursor between the bubble controls and returned to gameplay. Generated examples stay local under `.local/previews/`.

All 26 live openings passed the MCP checks, including 2,748 coordinates and 327 complete ordered chains. On 25 boards the first moving token reached a predicted landing. On Wario’s Battle Canyon the route matched up to the first cannon. A separate test ran through the landing selector. A staged Backtrack landing verified both direction changes and both partner swaps.

| Staged board action | Observed result |
| --- | --- |
| Wario’s Battle Canyon landing selector | CPU released after 140 frames with one step left |
| Western Land coin defense | CPU defended for 300 frames |
| Horror Land Big Boo coin defense | Three targets, CPU released after 300 frames |
| Chilly Waters coin defense | CPU defended for 240 frames |
| Chilly Waters snowball jump | Game accepted the jump and kept the result after control returned |

These checks do not cover every minigame, conditional event or complete match.

## License

Copyright (C) 2026 Alex Chadwick.

You may redistribute and modify this project under the [GNU General Public License](LICENSE) as published by the Free Software Foundation, either version 2 or, at your option, any later version (`GPL-2.0-or-later`). This project comes without any warranty.

Third-party software retains its own licenses. This license does not cover Nintendo games or assets.
