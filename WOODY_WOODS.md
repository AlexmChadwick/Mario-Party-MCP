# Woody Woods review for Party Watch 1.6.3

The review covers the 4 minute, 4 second narrated export ending in `eba871.mp4`, its public move cues, and an offline replay from the round boundary of match `96d3ae`. The original recording and checkpoints were left in place. The replay reproduced the relevant positions and prompts. It did not attempt to reproduce the models' responses or the rest of the match.

## What the recording shows

| Time in narrated video | Finding |
| --- | --- |
| 0:16–0:21 | Mario chooses left at the opening fork. This is a real decision at space 103. |
| 0:34–0:40 | Landing on the Happening Space at 79 flips only the nearby sign. Round number alone cannot determine its direction. |
| 0:44–1:23 | Daisy takes the opening fork and enters the shop. Entering the shop and selecting a Mushroom are separate decisions. Both remain available. |
| 2:13–2:58 | The minigame runs without a player voiceover. The separate two-round test also checked native CPU control. |
| 3:03–3:14 | The first sign points left. Astra's roll view crops the sign and her narration expresses uncertainty. The old graph allowed both exits. The game takes Mario to 78. |
| 3:17–3:23 | The upper path at 108 is a free choice. Mario avoids the Bowser space by going toward 62. |
| 3:31–3:39 | Luna estimates 16 spaces to the Star. From 90 to the current Star at 53, that estimate fits the arrows before the round flip. With the round-two arrows held fixed, the shortest modeled walk is 23. Neither estimate predicts future rounds. |
| 3:46–4:03 | Luna narrates the same roll twice. The first result is already visible at the earlier cue. The export ends during the Mushroom sequence. The video does not establish a crash. |

## Public information and movement

The [Mario Party 3 board description](https://www.mariowiki.com/Mario_Party_3#Boards) describes the three forced junctions. Moving forward follows the visible sign. All three flip at the start of each round after the first, and paying five coins at either Monty hut flips all three. Landing on a switch changes only its own sign. Passing a switch does nothing. The [Woody Woods reference](https://www.mariowiki.com/Woody_Woods) distinguishes the N64 board from the later Superstars revision, which changes shops, banks and gate travel.

The [US board event handler](https://github.com/mariopartyrd/marioparty3/blob/00e1059e2e14403dc5815887250e6deace7fd975/src/overlays/w04/367960.c#L348-L379) identifies all nine Happening Spaces. The exits below were checked against actual walks in the US game. Numbers are zero-based board space IDs.

| Sign junction | Switch | Left exit | Right exit | At Luna's second turn |
| --- | --- | --- | --- | --- |
| 116 | 79 | 78 | 80 | Left |
| 139 | 12 | 13 | 11 | Right |
| 143 | 59 | 27 | 26 | Right |

The API and MCP receive the current public map signs even when the close-up camera crops them. The adapter reads the three current sign selectors and translates them to directions and spaces. Invalid directions remain unknown. It supplies no future die values, unrevealed fruit sides, Star order or hidden block locations. A route is a snapshot. Replan after sign changes, items, purchases, and events. If a target has no current walk, it can become reachable later.

- Monty huts are at 115 and 104. Both payment and refusal were tested.
- Woody uses spaces 63, 73 and 74. The choices give five coins or another roll. Evil Woody uses 31, 33 and 34. The choices cost five coins or cause a backward roll. The API waits for the icons to appear and sends the visible frame. The model chooses a side.
- A locked gate at 112 turns a player back through 92 and 114 toward 15. The gate at 105 returns through 58, 57 and 142 toward 39. A key holder can open or decline. The walking forecast assumes the current inventory until the next decision.
- Sign filtering applies to ordinary forward walking. Reverse travel preserves incoming paths. Reverse Mushroom movement and scripted events can change direction. Check the current screen when they do.
- The host recognizes setup, impact, and compulsory extra dice separately from the first roll. The replay with a local stand-in received one request from the first die to the start of movement. Choosing to use an item is still a separate action. Shop menus, gate choices, tree choices, and route cursors remain interactive.

## Original and resumed recording review

I sampled both narrated tracks and checked the 31 public move cues in `0cc4ca.mp4` and the two in `7d9c62.mp4`. Times below refer to each narrated export, including the pauses for speech. The saved histories retain only the most recent inputs, so the counts from the scripted replays cannot establish how many of the original requests were avoidable.

| Recording | Time | Finding |
| --- | --- | --- |
| Original | 1:07–1:22 | Luna says 70 coins while the HUD shows 10. Replaying the shop sequence gave the model 10 at entry, browsing and purchase. The original HTTP payload was unavailable. No player prompt or strategy changed. |
| Original | 6:39 | The fruit icons and the later fork present separate choices. |
| Original | 10:14–10:31 | Bowser's wheel takes a real Stop input. The host waits during the observed entrance, spin-down, award and exit sequences. |
| Original and resumed | 10:34 and 0:00 | The scoreboard matched the settings detection pattern. Automated matches now ignore that pattern. The resumed game reached the minigame and the next round. |
| Resumed | 1:20–1:35 | The recording ends during Boo target selection. A disposable replay from the saved round boundary continued through the victim warning, CPU defense and next roll. |

The new dispatch test uses scripted inputs on a disposable board. It checks one request for the Bowser stop, eight through Boo Bell target confirmation and two through Warp Block activation. Both items then resolve without requests before the next roll. Moving the cursor and confirming a selection still use separate inputs. Unknown screens still go to the player.

## Battle and late-game checks

In the 693141 recording the battle starts around 14:13. The VS card appears around 14:23 and is still waiting at the end of the clip. Terra went from 21 requests after turn three to 84 by the last save. The 63 requests include earlier board decisions. Replaying the final saved frame with a local stand-in reached native CPU control after 346 emulated frames without another request.

The host now handles empty-bag rolls, compulsory text, battle fees and VS acknowledgements locally. The duel opponent list and wager controls are separate player prompts. Both fruit trees still wait for model input. The extra-roll fruit can lead to a new fork, which gets a separate decision.

The last-five-turns announcement can wait for a button between CPU play and the next turn. The host advances only its message windows. During a tie at the awards, each tied controller must hit its own die. The host sends the same button pulse to all four pads only during the results dice routine.

## Verification

Run these from the project root with the local US cartridges, core and opening caches installed.

```sh
.venv/bin/python -m unittest discover -s tests
.venv/bin/ruff check party tests server.py
.venv/bin/python tests/live_walk.py 3 3
.venv/bin/python tests/live_woods.py
.venv/bin/python tests/live_woods_calls.py
.venv/bin/python tests/live_api.py 3 --woods --preview
.venv/bin/python tests/live_rewind.py 3 --woods
.venv/bin/python tests/live_rewind.py 3 --woods --empty
.venv/bin/python tests/live_finale_api.py 3 --woods
```

The unit tests cover all eight sign combinations, changed directions, missing data, reverse path availability, gate returns, all nine landing triggers, and prompt priority. The disposable emulator test covers all six sign exits, all three local flips, both hut choices at both huts, two gate turnarounds, two key crossings, and both sides of both trees. The two-round test checks the actual API request format through a local stand-in, all four seats, CPU handoff, and return to the board.

No live model or speech requests were sent. This was a focused regression test. It does not cover every possible item combination, a complete 50-turn recording, or the behavior of any particular model. Use a new match for the comparison so old route estimates and commentary stay out of player history.
