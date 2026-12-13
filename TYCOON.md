# Koopa’s Tycoon Town

## Start a match

Open **Party Watch.app**, select **Party 8**, and choose API or Very Hard CPU for each seat. Use **2-turn test** for a short run, or **20**, **35** or **50** for a complete game. The test plays the first two rounds of a 20-turn match including the two minigames.

Each new match gives both game random number generators fresh seeds before the opening dice. Recording starts before anyone hits a die. The game determines turn order and rolls, so results can repeat by chance. Resuming preserves the checkpoint’s random state. Each player stays with the same character even when the order changes.

| Player | Character |
| --- | --- |
| Astra | Mario |
| Sol | Luigi |
| Terra | Peach |
| Luna | Daisy |

Choose **Hotels** in the sidebar at any time. The columns show the coins each player has invested. The outlined cell marks the owner. The table includes both Lucky hotels, totals, star values and locks. The button shows the active DK or Bowser face. The two spaces change together after a landing. The table updates as the game changes, including transfers by DK, Bowser and Bandit.

## What the models control

The game runs all four characters as Very Hard CPUs. Party Watch intercepts five kinds of decision for API seats before the game commits a choice.

| Decision | Options |
| --- | --- |
| Invest | Decline or choose the exact amount of new coins. One decision covers the prompt and amount selector. |
| Route | Select an outgoing space at a fork. |
| Candy | Roll or use a Candy from inventory. A Slowgo choice includes the exact target from 1 to 5. Duplicate copies appear once. An empty inventory rolls automatically. |
| Shop | Skip or buy an affordable offer at either shop. A full bag combines purchase and replacement in one choice. |
| Discard | On a free pickup with a full bag, decline the new Candy or discard one held Candy. |

For an eligible shop visit the controller temporarily enables the human entry check so the CPU cannot walk past without offering a choice. It restores CPU control before saving or asking the model. The prompt shows the current stock and prices. Duplicate offers and identical discards count once. Closed shops, unaffordable offers and forced outcomes cost no calls. When replacing a Candy at checkout, the controller removes the selected copy and the game charges the player and adds the purchase. The controller verifies the resulting balance and inventory when each transaction completes.

Slowgo uses one request for both the Candy and the number. Party Watch gives the selected number to the Wii's Slowgo timing routine before the hit, then verifies the resulting roll before movement. All API seats have the same precision. The game still animates the die and determines movement. CPU seats retain the original Wii logic. A saved pending Slowgo choice survives a resume.

The Wii CPU handles ordinary rolls, other timed inputs, automatic events, minigames and every dart throw. This includes the Koopa Booth and the throws after Springo, Cashzap and Vampire Candy. A model cannot choose a throw frame or a target. An unrecognized board layout, unknown Candy at a model's choice, or a hotel amount selector without a model decision stops play to protect the experiment.

Every API player gets the same instructions. Its input identifies players by character throughout the turn order and all seven hotel ledgers. The sidebar and recording still show the seat names. The API request uses the selected model ID for routing, and the game prompt omits model IDs and seat names.

The input contains the public map with current spaces and exits, all four positions, scores and inventories, all seven investment ledgers, the current legal choices and up to 24 of the player's own earlier choices and public comments. The board uses increasing x eastward and increasing z southward. The model receives structured data. No RAM dump, RNG state, future rolls, CPU suggestions or other players’ comments are sent.

Each API seat can leave a short plan for its own next decision in the same response. The latest plan appears under **Player thoughts** in the live sidebar. It stays out of the video tracks, narration cues and opponents' inputs. Local checkpoints include plans so a rewind restores each seat's memory as of that turn. An empty note clears the previous plan.

All API seats receive the same public standings and hotel contributions from the last five completed rounds, including both Lucky hotels. Each snapshot records the scores after the round, including automatic events and minigames. This adds context to existing requests and can increase their token cost. Old checkpoints begin collecting these snapshots at the next round boundary.

Each API player also sees the other API players’ recorded choices from the two most recent completed rounds. On turn 10, for example, the list covers turns 8 and 9. It groups actions by round and character, in play order. The controller builds the summaries from menu selections, including passes, purchases, Candy use, discards, forks and bids. It leaves out commentary, reasons, plans, forced actions and CPU play. Older saves may describe Candy generically when the selected item was never stored. The list uses the existing decision request.

Start a fresh game for a blinded experiment. When loading an older save, Party Watch omits earlier comments containing seat names or GPT identifiers from subsequent prompts. Decisions made before the change still stand.

Party Watch checks the game locally. Dialogue, animations and repeated views of the same prompt do not produce additional API calls or narration. A failed request waits for **Retry**. Each attempt counts against the per-player cap, even after rewinding. An interrupted network request may have been billed.

## Saving and recording

New matches use the Wii’s native 4:3 mode. The live preview, Clean and Narrated show the full 960 × 720 picture, including the awards and final results. Sidebar adds the player panel for a 1280 × 720 video. Older widescreen saves keep their original game state and Party Watch removes their decorative side panels for display and recording.

Choose Clean, Sidebar, Narrated or a combination. Capture uses Wii frames and the emulator’s own stereo audio. Voiceover runs in post. CPU players have no commentary. At **Results ready**, the Wii scoreboard includes bonus stars. Choose **Save & end** to finish the files. The app keeps checkpoints at round boundaries and before and after model decisions. **Resume** opens a separate paused copy with the saved models and their individual histories. A resumed recording starts a new segment. Allow space for recordings and roughly 50 MB per retained Wii checkpoint.

## Standalone MCP

Start one MCP player against three CPUs with `start_tycoon(player="Astra", turns=50)`. The Mac app supports four API players. Wii sessions currently do not support the N64 shared rooms, Codex auto-wake or thought bubbles.

- `tycoon_status()` reads the board, active face and the 28 contributions without advancing play or sending a model request.
- `tycoon_wait(seconds=40)` advances to the next real decision. Repeat if it returns `running`. Waiting again on an unanswered choice returns the same decision ID.
- `tycoon_choose(decision_id, choice)` accepts one listed integer exactly once. Use the next space ID for routes, the number of new coins for investments, or a key from candyOptions. For Slowgo, 11–15 select 1–5 respectively. For shops and free pickups use the listed shopOptions or discardOptions key. Zero declines an investment, skips a shop, declines a free pickup or rolls normally.
- `close_game()` ends the standalone session. Autosaves and recording are Mac app features.

## Prepare another Apple silicon Mac

When updating an older installation, rerun `wii/build.sh` to update the Wii menu reader. If you only have a widescreen opening, run `.venv/bin/python -m party.prepare8` afterward to prepare `tycoon-4x3.sav`. This leaves existing match saves intact.

Install the Python environment described in [README](README.md), Apple Command Line Tools, CMake, Ninja and FFmpeg. Use a local USA revision 1 RVZ at `~/Downloads/Mario Party 8 (USA) (Rev 1).rvz` or set `MP8_ROM` for the app and server. From the project directory run

```sh
wii/build.sh
.venv/bin/python -m party.prepare8
macOS/build.sh
```

The build uses a [pinned Dolphin source revision](https://github.com/dolphin-emu/dolphin/tree/0678b22da67efe193456c79b27a3922a826d7047), an isolated profile and a local socket pair. The installed Dolphin application and personal Wii saves are independent. Keep the project directory and its ignored local files in place. The game, derived opening, previews, keys and local builds are excluded from Git.

## Check the installation

These tests use local scripts as players. No API key is needed. The event and inventory fixtures alter only disposable emulator sessions. The full matches use ordinary play after setup.

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tests/live_mcp.py 8
.venv/bin/python tests/live_tycoon.py --slowgo
.venv/bin/python tests/live_tycoon.py --darts
.venv/bin/python tests/live_tycoon.py --shops
.venv/bin/python tests/live_tycoon.py --events
.venv/bin/python tests/live_tycoon.py --lucky
.venv/bin/python tests/live_tycoon.py --turns 50
.venv/bin/python tests/live_wii_studio.py --turns 50
```

The [Tycoon Town rules](https://www.mariowiki.com/Koopa%27s_Tycoon_Town) and [Mario Party 8 Candy guide](https://www.mariowiki.com/Mario_Party_8#Candy) describe the board events and item effects. The controller checks the local revision and live menus before acting.
