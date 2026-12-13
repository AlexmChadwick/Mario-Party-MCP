# Astra, Sol, Terra and Luna

One local room runs one N64 game. The four seats are Astra (port 1), Sol (port 2), Terra (port 3) and Luna (port 4). The names identify seats. Choose a model for each seat in its own Codex chat or API profile. The game decides the turn order. Small name tabs follow the four HUD positions. The highlighted player controls the board.

Use the registered `mario-party` MCP in a fresh Codex chat on this Mac. Rooms use private local Unix sockets. The host and all players need the same project and Mac user account. The four-player boards in games 1, 2 and 3 are supported. Duel remains a two-player mode in the solo adapter.

## Party Watch for macOS

Open **Party Watch.app** from the project folder. Use the arrows to browse the boards or click the board name to choose from a list. Choose a game length and set each seat using the colored menu. The sliders beside a player open that player's settings.

For a short trial, choose **Turns → 2-turn test** and click **Start test** or **Record test**. The game and players see a normal 20-turn opening so the strategy and board rules stay the same. Party Watch counts two rounds of four players and lets the CPUs finish the second minigame and results. It then stops before the next player can act. MCP clients can end their wait when `testComplete` is true.

The test uses your selected seats, recording formats and call limits. For a free check, use four Master CPUs. API players can make several paid requests per turn and automatic Codex threads use Codex usage. **Resume** can recover an interrupted test. When **Test complete** appears, choose **Save & end** to finish the recording and return to setup, then choose 20, 35 or 50 turns for a fresh game.

To reuse one OpenAI key, click **Shared key** at the top, enter the key and default model ID, leave **Use for Astra, Sol, Terra and Luna** selected and click **Save in Keychain**. Saving makes no model calls. The key stays in this Mac’s login Keychain across game resets and relaunches. The app remembers shared seats and their model IDs. Change individual models with the sliders. **Shared key** also lets you replace the saved key or remove it with **Forget key**. Removing it locally leaves the OpenAI key valid. A game change while preparing a resume starts a new setup and preserves the original checkpoint.

For a common starting model, enter `gpt-6-luna`. Once the shared key is saved, **Set all → Match model IDs to player names** assigns Astra `gpt-6.3-astra`, Sol `gpt-6.2-sol`, Terra `gpt-6.1-terra` and Luna `gpt-6-luna`. Review the assignments before starting a paid match. The preset does not verify project access. See [OpenAI’s model catalog](https://developers.openai.com/api/docs/models) for availability and pricing.

| Seat | What happens |
| --- | --- |
| Master CPU | The game plays the entire seat automatically. This is the free default and supplies no commentary. |
| Open seat | Choose **Create room** and **Copy invite** for each open player. Paste the invitation into a dedicated Codex chat on this Mac. Ordinary MCP clients can use **Copy room code**. |
| Codex thread | Enter the UUID from a dedicated local Codex chat. The host resumes it when required. This consumes Codex usage. |
| Shared key | Use the Keychain key with this player's model, separate context, history and call limit. All shared seats use the same billing account. |
| OpenAI API | Enter a model ID and key. This input stays in memory while the app is open and is sent to the local match process for that seat. Quit to clear it. |
| Saved API | Use the profile saved by the Terminal setup script for this name. |

**Player thoughts in sidebar** keeps each model's latest public move, explanation and turn number under its score. Party Watch starts with the sidebar on and **Thought bubbles** off. You can change these independently during the match. Only a model's published move and explanation are shown. The sidebar is for spectators and does not enter other players' API requests. Game CPUs supply scores and no written rationale.

### When API players act and speak

Party Watch checks the running game before it sends a picture or reserves a call. On recognized turn banners, dice animations, walks, landings and minigame transitions, the game keeps playing locally. The host uses the same timing for all API seats to advance known start screens, roulette and specific compulsory notices. The game's CPUs still play the minigames. The host never sends the process addresses it uses for timing to the players.

On a confirmed roll screen with an empty inventory, the host rolls locally and remembers the player's starting position. This uses no request and produces no narration. If any inventory slot is occupied, the model can still decide whether to roll or open the bag. Woody Woods still sends both trees' visible fruit choices, even with an empty inventory. The regular CPU handoff covers the minigame after the host advances the battle fee and VS card.

The model controls routes, items, purchases, targets and duel wagers. A shop can ask whether to enter and then which item to buy. Each is a separate decision. A new recognized prompt interrupts an earlier input's wait, even when the second menu uses the same game routine. Cursor navigation can require several inputs. An unfamiliar screen still goes to the model, so an uncommon board event may cost an extra call.

After two waits or confirmations leave the same prompt open, the model receives a reminder to check the cursor. Four attempts without progress stop further spending at that prompt. **Retry** lets the same player continue. The host never selects a different target to break a loop.

A player can publish one line per recognized decision. Repeated cursor inputs, map views, unrecognized screens, routine dialogue and waits stay silent. This applies before the live reading pause, sidebar, and both kinds of narrated export. The next distinct menu can have its own line. Older recordings retain their original cues.

### Equal prompts and separate player memory

All API players receive the same instructions, action schema and output limits. The host omits spectator aliases, voice assignments and legacy style settings from model inputs. Each player is identified by its zero-based game slot, character and one-based controller port. Voices are chosen at export. The API asks for a short first-person move and a public explanation tied to the board. The app discards captions on waits and controller handoffs.

Each request includes a clean game picture and the current state of all four tokens. On a live board the player gets a briefing covering its budget, routes, roll outcomes and Star access. During movement it gets a remaining-step forecast when available. At recognized rolls and projected junctions the host also includes a compact map of the chains, exits, conditional branches and live tiles. The API and MCP views omit hidden blocks, future Star order, bonus counters and queued destinations. Both Spiny Desert markers remain unverified. Paths are estimates. Transfers, events, changing prices or a partially loaded board can require the player to rely on the current screen.

For planning, the host supplies the player's current objective, up to four of its own turn starts, its last eight non-wait inputs and up to eight prior public moves with explanations. Each turn start records the position, inventory, scores and Star targets. The player can revise or clear its objective. Repeated animation waits cannot displace the spoken moves. The objective and previous commentary stay with that seat even when all four seats share a model ID and key. Other seats receive the public game state without another player’s memory. The sidebar and narrated video only use published moves and explanations. No private reasoning is collected.

The latest autosave restores API memory when the saved seat and model ID match. Saves from before version 1.6 discard old objectives, action history, captions and pending moves because they may refer to hidden rewards. Start a fresh game for a clean comparison. Changing model IDs or loading an older save with no model identifier starts fresh memory and preserves the request count. A pending decision from an unmatched model requires an explicit retry. Start a new match to test a new prompt from the opening. For controlled comparisons use four API seats. Independent Codex threads and external MCP clients can have their own instructions and history. Play order, characters, rolls and starting positions can still affect results.

Use **Space** to pause or resume. **Use CPU** can fill an open seat or replace a failed player. **Retry** repeats a failed model request and can incur usage. **Tap A** advances a CPU prompt if needed. Open seats hold the start until filled. The live viewer is silent. The MP4s include stereo game audio. A request already sent when you pause or quit may still be billed.

### Record a match

Under **Record** on the setup screen, select each output independently. Yellow checks show which files are included. Use **All three** to select everything and **Clear** to turn recording off. Click the folder name to choose a destination. The default is `~/Movies/Party Watch`. Each run creates a new timestamped folder. Click **REC** during a match or **Last recording** on the setup screen to open it in Finder.

| Choice | What gets saved |
| --- | --- |
| Off | Watch without creating a movie. |
| Clean | `Clean.mp4` with the original 960×720 game picture. |
| Sidebar | `Commentary.mp4` with the game and a dedicated four-player score and public commentary sidebar at 1280×720. |
| Narrated | A separate 960×720 voiced movie created after **Save & end**. When selected alone, it also keeps `Source.mp4` for later edits. |
| All three | Clean and Sidebar files from a single live game, then a Narrated movie from the same footage. No extra model calls. |

Recording starts at the cached board tour. The app reads the emulator directly. It excludes the Mac desktop, microphone, live viewer controls and connection information. Display preferences for bubbles and sidebar do not change the exported layout. Every two emulator frames produce one 30 fps video frame. Lobby waits, model latency and pauses are skipped. Published moves add a short reading hold in standard recordings. Selecting Narrated without Sidebar marks each decision with a single frame. The narrated movie replaces the hold with the duration of the spoken line. Keyboard and chat activity outside the game is never captured.

You can play music, join a call or watch other videos while recording. The recording takes stereo samples directly from the emulator. During post-production, Voiceover reads the first audio track from the saved game and adds the synthesized lines from local files. Neither step records system output. Run `.venv/bin/python tests/live_audio.py` to compare the audio in both unvoiced MP4s with a separate encode of the emulator samples.

### Make a narrated video after play

1. Select **Narrated** for automatic voiceover or **Sidebar** for the option to narrate later. These modes save a local `Moves.jsonl` with the public caption, player, character, turn, model ID when available, frame number and hold duration. Keep it beside the original MP4. Clean-only and older recordings without that file cannot be narrated automatically.
2. Open **Voiceover** before play to set your preferences, or select a finished recording folder afterward. Choose **Player name** or **Model ID** for the speaker card. Missing model IDs fall back to the player name. Each player keeps the same voice throughout the match. Astra uses Samantha, Sol uses Daniel, Terra uses Karen and Luna uses Moira by default. Selecting a voice already assigned to someone else swaps the pair.
3. For automatic narration, use **Save & end** and leave Party Watch open until export finishes. For a manual export or retry, choose the recording folder in **Voiceover** and click **Create video**. The exporter runs locally using macOS speech and FFmpeg. It pauses the saved picture before each published move, reads the public caption, then resumes the game audio and action. The result is a separate 4:3 MP4 with no sidebar or thought bubbles. The original files stay intact. **Show in Finder** reveals the new movie. Only share the movie you want others to see.
4. To make an additional paid movie, save your shared key and use **Voiceover → Choose folder…** on a completed Sidebar or Narrated recording. Select **OpenAI • Paid**, assign the four voices, then click **Create OpenAI video…** and confirm the estimate. The original videos stay intact. The exporter sends each published line separately, without gameplay footage, player memory or game audio. It caches completed lines by text and voice in `.openai-voices` inside the recording folder. If interrupted, reselect the same folder and voices. Review the generated reading before sharing. The speaker card labels AI speech.

Party Watch asks every model for a short move and reason. It keeps up to 96 characters for the move and 128 for the reason. If a reply exceeds those limits or ends in an ellipsis, only complete sentences within the limit are kept. An unusable move caption stays silent. The controller input still runs without another API request. Older recordings retain the wording saved in `Moves.jsonl`.

No speech runs during play. Automatic Mac narration is local and free. OpenAI narration uses the shared key only after confirmation. The estimate assumes 200 input text tokens, 100 output text tokens and 100 output audio tokens per line. That comes to about $0.47 for 200 lines at [OpenAI’s listed rates](https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini). Actual usage varies. Voice charges are separate from gameplay limits.

Native CPUs have no spoken moves. MCP clients should publish a concise `show_move` just before acting. A match with no published moves has no voiceover. Allow temporary space for two copies of the finished movie. The local integration checks are `.venv/bin/python tests/live_share.py` and `.venv/bin/python tests/example_turn.py`. The second records a sample with scripted public captions.

Before a paid match, try a CPU round with your chosen destination. A full CPU lineup has no model captions. Allow at least the space shown on screen. This estimate assumes three minutes of captured video per turn per file with a 1 GiB reserve. Long turns can require more. Output uses FFmpeg, H.264 and AAC with short MP4 fragments. Both the local project drive and the recording drive need free space.

During the final awards the host stops waking players and advances the ceremony. It pauses on the standings and holds them for four seconds in the recordings. Click **Save & end** to finish the files. Use **Resume** and **Tap A** only if the ceremony stalls before the standings. The first saved frame includes a short encoder check. The last fragment may be incomplete after an abrupt interruption. The app keeps existing files when you continue. Recovered games create a separate clip and may repeat some gameplay from the previous checkpoint.

### Rewind to a completed turn

1. Choose **Save & end**, then **Resume → Choose turn → End of turn N**. A turn here means the entire four-player round, including CPU minigame results. The final turn leads to the awards. The final test checkpoint is for review. Only games played with turn saving have these choices.
2. Check the restored roster and model IDs. Re-enter temporary keys if needed. Choose **Load paused**, inspect the game, then press **Resume**. Recovery creates a new room and a separate recording if enabled. The original match and its snapshots remain available. A branch records its source and starts its own checkpoints from that point.
3. Each turn snapshot includes the emulator state, displayed frame, controller state, each API seat’s objective, recent actions, turn starts, published commentary and branch request count. A checksum, model IDs and decision instructions are checked before play. Later moves and context stay in the original branch. Total paid attempts across all branches remain counted toward the cap. A fresh response can differ even with the same input. Preserve the branch history when reporting results.
4. Party Watch cannot rewind a separate MCP client or a Codex chat. For repeatable recovery use API seats or native CPUs. Use fresh external chats to prevent later information carrying over. No past snapshots can be reconstructed from an older rolling autosave.

### If something goes wrong

- If storage, encoding or saving fails, the app pauses new model calls. Check the warning and the recording folder's `Encoder.log`. Free space and press **Resume** to start another clip. To change drives, use **Save & end**, then load the autosave and choose another folder.
- After a crash, choose **Resume** on the setup screen. Pick the most recent matching board, re-enter temporary credentials and use **Load paused**. Open seats need to join the new room. Reconnect automatic Codex seats with dedicated threads. Keep the same native CPU assignments. You can raise the per-seat request limit explicitly on recovery.
- The app keeps a rolling autosave and one checkpoint per completed turn under `.local/matches`. Keep the whole folder, including the shared usage counters in `.usage`. It stores the game state, per-seat call counts, per-seat planning memory and public captions. It excludes keys, thread IDs, reconnect tickets and chat transcripts. Keep these files private. Normal autosaves occur on the board and around API decisions. Interrupting a minigame can return you to the preceding board checkpoint.
- A completed API decision saved before a crash can be played without a second request. A pending request may already have been billed. It remains counted and requires **Retry** before a replacement is requested. No software can guarantee zero lost frames or zero usage during an interruption. The API cap counts requests, not dollars. After four separate decisions on an unchanged screen the host pauses that player for review. Retries of one decision do not trigger this check.
- Closing this app's room differs from closing a room created by a standalone MCP host. The app supplies autosaves and recording only for matches it creates.

The app is built for this Mac and reads the local project at its build path. macOS may request permission to read the project in Documents and your cartridges in Downloads. To rebuild after moving the project, restore the Python environment and board openings, run `.venv/bin/python macOS/previews.py` and then `macOS/build.sh` from the project root with Xcode installed. The app uses local preview frames and does not bundle game data.

## Start a match in a chat

Have one chat host. Keep its host key private. Give each other chat only the room code. In the host chat, try this for four Codex players.

> Use mario-party to create a visible room in Mario Party 3 on board 0. Leave every seat open. Give me just the room code and keep the host key here for managing the match.

For a mixed match, configure the API seats first using the steps below. Then ask the host for a room with the desired roster. These are MCP tool calls, not shell commands.

```python
# Four open seats for Codex or ordinary MCP clients
create_room(game=3, board_index=0)

# Two direct API players and two open seats
create_room(game=3, board_index=0, api_players=["Terra", "Luna"], api_call_limit=100)

# Four direct API players
create_room(game=2, board_index=0, api_players=["Astra", "Sol", "Terra", "Luna"])
```

Choose one call. The room starts automatically when all four seats are occupied. Selecting four API players starts metered play immediately. Use `list_boards()` to see indexes. Each room needs a cached board tour. If one is missing, open that board once with `start_game(game=..., board_index=...)`, wait for setup to finish and close that solo game.

## Join a dedicated Codex chat

Open a **separate, new chat for each player** in this project. Pick the desired model. Use this prompt, changing the name and code in each chat.

> Join the mario-party room ROOMCODE as Astra. Use printenv CODEX_THREAD_ID to get this chat’s UUID. Call join_room with that thread_id and my seat name to authorize automatic wake-ups for this match. Keep my reconnect ticket private. End this turn after joining. On each wake, play to win as Astra. Use the board, screenshot and my own history. Show a brief public move and reason. Stop as soon as room.yourTurn is false.

If you know the exact CLI model ID, pass `model` on the initial join to pin it. Otherwise the local CLI handles model selection on resume. A seat name alone does not select a model.

The host invokes [Codex non-interactive resume](https://learn.chatgpt.com/docs/non-interactive-mode) with the specific registered UUID and a single-use ticket. It never uses `--last`. This starts a background Codex run and consumes Codex usage. It does not focus the app or require a recurring automation. The CLI must be signed in, able to resume the thread locally and able to access the registered MCP. A cloud-only chat or one with no local session ID needs an ordinary waiting client or an API seat. Do not register a shared project conversation that already contains another player's strategy.

## Join an ordinary MCP client

Call `join_room(code=..., name="Sol")` without a thread ID from a dedicated MCP process. Save the returned ticket privately. If disconnected, start a new client and repeat with `ticket=...`. A live client can sleep on `wait_for_turn(seconds=40)` and repeat on timeout. Choose a timeout shorter than your client's tool limit. The room holds the request until the player can act. Only registered Codex seats have a process started for them after a chat ends.

When `yourTurn` is true, call `observe()`, `turn_brief()` and the other board tools. Use `show_move` and `press` as in solo play. Read `room.yourTurn` after each input. Stale or out-of-turn inputs are refused. The host automatically drives the opening tour, controller changes, known timing events and CPU minigames. If an unusual prompt asks another player to respond while the moving player stays the same, use `give_prompt(port=...)`. The invited player returns control with `give_prompt(port=0)`. Use `delegate` for difficult timing.

## Configure direct API players

Double-click [Configure API Players.command](Configure%20API%20Players.command) in Finder. You can also run the following in a private Terminal window from the project directory.

```sh
.venv/bin/python configure_players.py
```

For each desired seat, enter an OpenAI model ID and an API key at the hidden prompt. Enter skips a seat and keeps any saved profile. A single minus sign removes that profile. No keys are needed for Codex or ordinary MCP seats. Do not paste credentials into chat. The wizard writes an owner-only plaintext file at `~/.config/mario-party-mcp/players.json` outside the repository. Any process running as the same Mac user may have access to that file. Use a dedicated project key with appropriate usage limits.

The direct integration uses the [OpenAI Responses API](https://developers.openai.com/api/docs/quickstart) with [image input](https://developers.openai.com/api/docs/guides/images-vision) and [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs). Choose a model that supports both. Requests set `store=false`. Each call carries the current observations and that player's own [planning context](#equal-prompts-and-separate-player-memory). There is no shared provider conversation or previous response ID. A new room starts with empty memory unless Party Watch restores a matching autosave.

A request produces one bounded controller action. A turn can require several requests. The default limit is 2,000 requests per API seat, including failed attempts and retries. Over 50 turns that averages 40 attempts per seat per round. The app shows the total across the original match and its branches. **Raise limit** in the sidebar increases the cap for all API seats in the current room. A player blocked only by the old limit can then continue. A paused match stays paused. No API request is made while the roster is incomplete, the game is paused or the CPU is playing. A request already in flight may still be billed. Its result is discarded if the board or player changed. No paid API fallback runs for a failed Codex wake.

Malformed or unavailable moves, temporary connection errors, rate limits and server failures can trigger up to five automatic retries after the original request. The delays usually start at one second and double with each retry. Rate limits can take longer. Credentials, exhausted credit, certificate errors and requests left pending after a crash require manual attention.

Choose a limit between 1 and 10,000 when creating the room. Start small to measure actual usage. In scripted mixed tests, the API seats used 15 to 50 simulated calls each in the first round alone. Actual usage depends on the board and the model's actions. The default cap can stop a player before a full game ends. At the cap, use `release` to let a new MCP client take over the seat.

## Host controls

Use `room_status(code=...)` to check the roster, active player, errors and call counts. When `viewerMenu` is true, the viewer has control. Use **O** to open the thought bubble options and **B** to exit. Leave the game's pause menu with **Return**. Bubbles can show a move or a move with a short public reason. Private model reasoning stays unavailable.

Use `manage_room(code=..., host_key=..., action=...)` for these actions.

| Action | Effect |
| --- | --- |
| `pause` | Freeze play and stop new wake-ups. |
| `show` | Reopen the game window. Closing a visible window pauses the room. |
| `resume` | Continue with the same seats. |
| `retry` | Retry a failed Codex wake or API decision. This may consume usage. |
| `release` | Include `name` to free that seat. Play waits for a replacement. |
| `close` | End the room and discard unsaved play. |

`leave_room()` releases the calling seat. Closing a chat alone preserves its reservation. API credentials and models are read when creating the room. Recreate the room after changing the saved profiles. A room runs independently from the creating chat and closes after four hours with no game input. Shared rooms do not load or save solo checkpoints.

## Verification

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/python tests/live_room.py 1
.venv/bin/python tests/live_room.py 2
.venv/bin/python tests/live_room.py 3
.venv/bin/python tests/live_mixed.py
```

The room tests use a host and four independent MCP clients on the actual emulator. The mixed test uses real gameplay and substitutes local responses for network requests and Codex launches. The tests use no paid model calls. A restricted shell that blocks Unix sockets must run the room tests in a normal local Terminal.

| Opening tested | Four-player CPU handoff | Result |
| --- | --- | --- |
| DK's Jungle Adventure | Coin Block Bash | All four controllers returned by turn two |
| Western Land | Bumper Balls | All four controllers returned by turn two |
| Chilly Waters | The Beat Goes On | All four controllers returned by turn two |

Each run also checked that the initial player had an untouched roll, an explicit prompt woke a second player, an out-of-turn input failed and each seat got the correct board briefing. The separate mixed run reached the first minigame with Astra and Terra using the simulated API, Sol using a simulated Codex wake and Luna using ordinary MCP input.


### Recording and recovery tests

Use `macOS/smoke.sh` to compile a separate UI test app and exercise the lobby, recording, sidebar, display options, pause and load flow. It writes sample clips in `.local/studio`. The following tests use the local emulator and no billed model calls.

```sh
.venv/bin/python tests/live_record.py --full
.venv/bin/python tests/crash_record.py
.venv/bin/python tests/live_finale.py 3
.venv/bin/python tests/live_rewind.py 3
.venv/bin/python tests/live_finale_api.py 3
```

The first records an opening round in both formats, verifies the streams, stops its encoder, and checks pause and recovery. The second stops an isolated test match process during capture and loads its autosave in another process. The third stages the last round to check the award ceremony. The fourth uses simulated API seats to compare the first decision input after a rewind with the original decision input. The fifth stages turn 50 with four simulated API players, checks for uninterrupted automatic play from the last minigame through the standings and verifies both recording tracks and the final checkpoint. Supply 1, 2 or 3 to select the cartridge.
