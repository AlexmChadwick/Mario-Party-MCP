"""Offline checks of the per-frame API gate and the input handoff."""

import unittest
from concurrent.futures import Future
from unittest.mock import MagicMock, patch

from PIL import Image

from party.control import LAYOUTS
from party.decisions import (
    ARROWS,
    BANNER,
    BOO_WARNING,
    BOWSER_SCENE,
    BOWSER_SPIN,
    DIE_WAIT,
    INPUT,
    LAND,
    LAST_FIVE,
    MP3_TEXT,
    MP3_VS,
    NOTICE,
    ROLL,
    ROLL_PROMPT,
    ROULETTE,
    SPIN,
    WALK,
    WOODS_BOO,
    WOODS_FRUIT,
    WOODS_SCENE,
    WOODS_WARP,
    advance_button,
    animation,
    board_tasks,
    classify,
    prompt,
    speakable,
)
from party.multiplayer import PartySwitch
from party.players import NAMES, Action, Profile
from party.room import Room
from party.session import Session
from party.timing import SCHEDULER


class DecisionTests(unittest.TestCase):
    def setUp(self):
        a = self.a = MagicMock()
        a.s = MagicMock(spec=PartySwitch)
        a.game = a.s.game = a.e.game = 3
        a.s.layout = LAYOUTS[3]
        a.s.owner.return_value = 0
        a.s.scene.return_value = 0x48
        a.s.prompt_port = a.s.original = None
        a.s.lease = 0
        a.running.return_value = False
        a.capture_halted = False
        a.display.focus = None
        a.display.paused = a.display.in_settings = False
        a.info.return_value = {"phase": "board"}
        a.e.frame = 42
        a.stop = "step_complete"
        r = self.r = Room(
            a,
            "a" * 16,
            "test",
            {n: Profile(key="mock", model="test") for n in NAMES},
            20,
        )
        self.addCleanup(r.pool.shutdown)
        self.send = MagicMock()
        r.pool.submit = self.send
        self.sites = patch("party.decisions.board_tasks")
        self.tasks = self.sites.start()
        self.addCleanup(self.sites.stop)
        self.tasks.return_value = ({WALK[3]}, False)

    def test_autoroll_requires_all_slots_empty_and_active_pad(self):
        a = self.a
        a.s.scene.return_value = a.e.u32.return_value = WOODS_SCENE
        a.e.image.return_value = None
        p = a.s.layout.players + 2 * a.s.layout.stride
        mem = {a.s.layout.system + 15: 2, p + 2: 0}
        a.e.u8.side_effect = lambda addr: mem.get(addr, 255)
        self.tasks.return_value = ({DIE_WAIT}, False)
        self.assertEqual(animation(a), "Automatic roll")
        self.assertTrue(advance_button(a, "Automatic roll", 0))
        for offset in (24, 25, 26):
            mem[p + offset] = 0
            self.assertFalse(advance_button(a, "Automatic roll", 0))
            del mem[p + offset]
        for site in (0x8005E31C, 0x800D72CC, 0x800E36DC, 0x80112344, *WOODS_FRUIT):
            self.tasks.return_value = ({DIE_WAIT, site}, False)
            self.assertFalse(advance_button(a, "Automatic roll", 0))
        self.tasks.return_value = ({DIE_WAIT}, False)
        mem[p + 2] = 1
        self.assertFalse(animation(a))
        mem[a.s.layout.system + 15] = 255
        self.assertFalse(animation(a))

    def test_free_roll_preserves_checkpoint_without_history_or_billing(self):
        a, r = self.a, self.r
        a.s.scene.return_value = a.e.u32.return_value = WOODS_SCENE
        a.stop = "back_on_board"
        a.e.image.return_value = None
        mem = {a.s.layout.system + 15: 0, a.s.layout.players + 2: 0}
        a.e.u8.side_effect = lambda addr: mem.get(addr, 255)
        self.tasks.return_value = ({DIE_WAIT}, False)
        a.info.return_value = {
            "liveMap": True,
            "phase": "board",
            "aiSlot": 0,
            "activeSlot": 0,
            "turn": 2,
            "players": [{"space": 20, "stars": 1, "coins": 13, "items": []}],
        }
        guard = r.protection = MagicMock(answer=None, waiting_for=None)
        r.dispatch()
        r.dispatch()
        guard.boundary.assert_called_once_with(decision=True)
        guard.before.assert_not_called()
        self.send.assert_not_called()
        seat = r.seats[NAMES[0]]
        self.assertEqual([x["turn"] for x in seat.turn_starts], [2])
        self.assertFalse(seat.history or seat.commentary or seat.calls)

    def test_other_games_need_roll_icons_and_empty_inventory(self):
        a = self.a
        for game, index in [(1, 29), (2, 31)]:
            a.game = a.s.game = a.e.game = game
            layout = a.s.layout = LAYOUTS[game]
            a.s.scene.return_value = layout.boards[0]
            self.tasks.return_value = ({ROLL_PROMPT[game]}, False)
            mem = {layout.system + index: 0, layout.players + 3: 0}
            if game == 2:
                mem[layout.players + 25] = 255
            a.e.u8.side_effect = mem.__getitem__
            with patch("party.decisions.dice_prompt", return_value=False) as icons:
                self.assertFalse(animation(a))
                icons.return_value = True
                self.assertEqual(animation(a), "Automatic roll")
                if game == 2:
                    mem[layout.players + 25] = 0
                    self.assertFalse(animation(a))

    def test_tiebreak_only_pulses_all_pads_at_results_dice(self):
        switch = self.a.s
        switch.sync.return_value = False
        switch.presentation = True
        switch.scene.return_value = 0x4F
        switch.e = self.a.e
        with patch(
            "party.multiplayer.board_tasks", return_value=({0x8010A87C}, False)
        ) as tasks:
            PartySwitch.tick(switch, (1, 0, 0))
            switch.e.route_pad.assert_called_with(15)
            switch.scene.return_value = 0x55
            PartySwitch.tick(switch, (1, 0, 0))
            switch.e.route_pad.assert_called_with(1)
            switch.scene.return_value = 0x4F
            tasks.return_value = (set(), False)
            PartySwitch.tick(switch, (1, 0, 0))
            switch.e.route_pad.assert_called_with(1)

    def test_notices_and_vs_cards_yield_to_real_choices(self):
        a = self.a
        a.s.scene.return_value = a.e.u32.return_value = WOODS_SCENE
        for site in MP3_TEXT | MP3_VS:
            label, frame = (
                ("Board notice", 15) if site in MP3_TEXT else ("Battle confirmation", 3)
            )
            self.tasks.return_value = ({site}, False)
            self.assertEqual(animation(a), label)
            self.assertTrue(advance_button(a, label, frame))
            self.assertFalse(prompt(a.e))
            for choice in (0x8005E31C, 0x800D72CC, 0x800FB3A0):
                self.tasks.return_value = ({site, choice}, False)
                self.assertFalse(animation(a))
                self.assertFalse(advance_button(a, label, frame))
                self.assertEqual(prompt(a.e), {choice})

    def test_last_five_advances_only_message(self):
        a = self.a
        a.opening = None
        a.settling = 0
        a.s.scene.return_value = LAST_FIVE
        a.s.since = a.e.frame - 15
        self.tasks.return_value = ({0x800EDEEC}, False)
        Session.background(a)
        a.step.assert_called_with((1, 0, 0))
        self.tasks.return_value = ({0x800EDEEC, 0x8005E31C}, False)
        Session.background(a)
        a.step.assert_called_with((0, 0, 0))

    def test_four_no_progress_attempts_stop_even_on_animated_screens(self):
        a, r = self.a, self.r
        a.s.scene.return_value = a.e.u32.return_value = WOODS_SCENE
        a.display.visible.return_value = False
        a.request.return_value = ({"turn": 1}, None)
        for pc, known in [(0x8005E31C, True), (0x80111234, False)]:
            self.tasks.return_value = ({pc}, False)
            a.same_prompt = known
            for keys in [["Down"]] * 5 + [["A"], [], ["A"], []]:
                self.assertFalse(r.seats[NAMES[0]].error)
                f = Future()
                f.set_result(
                    Action(
                        keys=keys,
                        hold=5 if keys else 0,
                        after=25,
                        delegate=0,
                        prompt_port=-1,
                        move="",
                        reason="",
                    )
                )
                r.pending = (r.epoch, a.e.frame, f)
                r.finish_api()
            self.assertIn("Four attempts", r.seats[NAMES[0]].error)
            r.dispatch()
            self.send.assert_not_called()
            r.request("manage", "test", {"action": "retry"})

    def test_active_input_wins_over_every_animation(self):
        for g in (1, 2, 3):
            for site in (
                BANNER[g] | LAND[g] | ROULETTE[g] | {ARROWS[g], ROLL[g], WALK[g]}
            ):
                self.assertTrue(classify(g, 0, {site}))
                for choice in INPUT[g]:
                    self.assertEqual(classify(g, 0, {choice, site}), "")
            self.assertEqual(classify(g, 0, {0x81234567}), "")
            self.assertEqual(classify(g, 0, set()), "")

    def test_shop_and_fork_are_board_specific(self):
        for site in (0x8010B79C, 0x8010AAD4, 0x80107074):
            self.assertTrue(classify(3, 0, {site}))
            self.assertFalse(classify(3, 1, {site}))
            self.assertFalse(classify(3, 0, {site, 0x8005E31C}))
        self.assertFalse(classify(2, 1, {0x80107C80}))
        self.assertFalse(classify(1, 1, {0x800F7940}))

    def test_boo_bell_never_masks_a_choice_or_the_victim_warning(self):
        a = self.a
        a.s.scene.return_value = a.e.u32.return_value = WOODS_SCENE
        for site in WOODS_BOO | WOODS_WARP | {0x80061AE4}:
            sites = {site, DIE_WAIT}
            self.tasks.return_value = (sites, False)
            self.assertFalse(prompt(a.e))
            self.assertTrue(animation(a))
            for control in (0x8005E31C, 0x800D72CC):
                self.tasks.return_value = (sites | {control}, False)
                self.assertEqual(prompt(a.e), {control})
                self.assertFalse(animation(a))
                self.assertTrue(speakable(a, ["Down"]))
        self.tasks.return_value = ({DIE_WAIT, BOO_WARNING}, False)
        self.assertEqual(animation(a), "Boo warning")
        self.assertTrue(advance_button(a, "Boo warning", 15))
        self.tasks.return_value = ({DIE_WAIT, BOO_WARNING, 0x8005E31C}, False)
        self.assertFalse(advance_button(a, "Boo warning", 15))
        self.assertFalse(animation(a))
        self.tasks.return_value = ({DIE_WAIT, NOTICE}, False)
        self.assertTrue(advance_button(a, "Board notice", 15))
        self.tasks.return_value = ({DIE_WAIT}, False)
        self.assertEqual(animation(a, "Item animation"), "Item transition")
        self.assertFalse(animation(a, "Item transition", 3))
        self.assertFalse(animation(a))

    def test_bowser_stop_is_always_a_player_input(self):
        a = self.a
        a.s.scene.return_value = a.e.u32.return_value = BOWSER_SCENE
        self.tasks.return_value = ({BOWSER_SPIN}, False)
        a.e.image.return_value = None
        self.assertFalse(animation(a))
        frame = a.e.image.return_value = Image.new("RGB", (960, 720))
        self.assertEqual(animation(a), "Bowser roulette")
        self.assertFalse(prompt(a.e))
        self.assertFalse(advance_button(a, "Bowser roulette", 15))
        for color, pos in [("blue", (422, 625)), ("white", (464, 630))]:
            frame.putpixel(pos, (0, 0, 255) if color == "blue" else (255, 255, 255))
            self.assertFalse(animation(a))
            self.assertEqual(prompt(a.e), {BOWSER_SPIN})
            frame.putpixel(pos, (0, 0, 0))
        self.tasks.return_value = ({0x80108E48, 0x8005E31C}, False)
        self.assertFalse(animation(a))
        self.tasks.return_value = ({0x80108E48}, False)
        self.assertEqual(animation(a), "Bowser animation")
        a.s.scene.return_value = WOODS_SCENE
        self.assertFalse(animation(a))

    def test_task_table_wakeup_and_dialogue_callers(self):
        e = self.a.e
        top, sleep, vertical = SCHEDULER[3]
        mem = {top: 0x80001000, 0x1030: sleep, 0x102C: 0x80002000, 0x2014: ROLL[3]}
        e.u32.side_effect = lambda addr: mem.get(addr, 0)
        for status in (0, 1):
            e.u16.return_value = status
            self.assertEqual(board_tasks(e), ({ROLL[3]}, False))
        e.u16.return_value = 0
        mem.update({0x2014: vertical, 0x2028: 0x800EDF28})
        self.assertFalse(classify(3, 0, board_tasks(e, 0x48)[0]))
        mem[0x2118] = 0x8010AFD8
        self.assertEqual(classify(3, 0, board_tasks(e, 0x48)[0]), "Board notice")
        self.assertFalse(classify(3, 1, board_tasks(e, 0x49)[0]))
        mem[0x1000] = mem[top]
        self.assertEqual(board_tasks(e), (set(), False))
        mem[top] = 0xFFFFFFFF
        self.assertEqual(board_tasks(e), (set(), False))

    def test_neutral_frames_never_touch_billing_or_memory(self):
        r = self.r
        guard = r.protection = MagicMock(answer=None, waiting_for=None)
        for _ in range(20):
            r.dispatch()
        self.assertEqual(self.a.step.call_count, 20)
        for step in self.a.step.call_args_list:
            self.assertEqual(step.args, ((0, 0, 0),))
        self.send.assert_not_called()
        guard.before.assert_not_called()
        guard.ready_for_request.assert_not_called()
        self.assertFalse(r.seats["Astra"].history)
        self.assertFalse(r.seats["Astra"].calls)
        r.paused = True
        r.dispatch()
        self.assertEqual(self.a.step.call_count, 20)
        self.assertEqual(r.animation_frames, 20)

    def test_block_dialogue_during_reveal_never_overrides_an_item_choice(self):
        for pc in (0x800DDF1C, 0x800DE3C4, 0x800DE224, 0x800DE67C):
            sites = {pc, 0x800EDEEC}
            self.tasks.return_value = (sites, False)
            self.assertEqual(animation(self.a), "Block notice")
            self.assertTrue(advance_button(self.a, "Block notice", 15))
            self.tasks.return_value = (sites | {0x8005E31C}, False)
            self.assertFalse(animation(self.a))
            self.assertFalse(advance_button(self.a, "Block notice", 15))

    def test_roulette_button_cannot_cross_into_decision(self):
        self.tasks.return_value = (SPIN[3], False)
        for _ in range(16):
            self.r.dispatch()
        self.a.step.assert_called_with((1, 0, 0))
        self.tasks.return_value = (SPIN[3] | {0x8005E31C}, False)
        self.assertFalse(advance_button(self.a, "Minigame selection", 16))
        self.r.dispatch()
        self.assertEqual(self.a.step.call_count, 16)
        self.send.assert_called_once()
        self.assertEqual(self.r.seats["Astra"].calls, 1)
        self.assertFalse(self.r.animation)

    def test_one_narration_per_decision_even_if_every_response_has_a_move(self):
        r, a = self.r, self.a
        a.display.visible.return_value = False
        a.request.return_value = ({"turn": 1}, None)
        a.same_prompt = True
        r.protection = MagicMock()
        r.protection.received.return_value = True

        def reply(pc, keys):
            self.tasks.return_value = ({pc}, False)
            f = Future()
            f.set_result(
                Action(
                    keys=keys,
                    hold=5 if keys else 0,
                    after=25,
                    delegate=0,
                    prompt_port=-1,
                    move="I'll roll.",
                    reason="I need coins.",
                    objective="Save coins.",
                )
            )
            r.pending = (r.epoch, a.e.frame, f)
            r.finish_api()

        # An uncertain frame, a map view, and a routine acknowledgement.
        for pc, keys in [(0x80000000, ["A"]), (0x800DD678, ["R"]), (0x800EDEEC, ["A"])]:
            reply(pc, keys)
        r.protection.plan.assert_not_called()
        reply(0x800DD678, ["A"])
        reply(0x800DD678, [])
        reply(0x800DD678, ["A"])
        r.protection.plan.assert_called_once()
        seat = r.seats["Astra"]
        self.assertEqual(len(seat.commentary), 1)
        self.assertEqual(seat.objective, "Save coins.")
        self.assertEqual(len(seat.history), 5)
        self.assertEqual(seat.history[-1]["keys"], ["A"])
        self.assertFalse(seat.history[-1]["move"])

    def test_retry_and_manual_transfer_keep_original_frame(self):
        self.r.seats["Astra"].retries = 1
        self.r.dispatch()
        self.a.step.assert_not_called()
        self.send.assert_called_once()
        self.a.s.prompt_port = 1
        self.assertFalse(animation(self.a))

    def test_unknown_screen_and_watchdog_return_control(self):
        self.tasks.return_value = ({0x80000000}, False)
        self.r.dispatch()
        self.send.assert_called_once()
        self.a.step.assert_not_called()
        self.r.pending = None
        self.tasks.return_value = ({WALK[3]}, False)
        self.r.animation_frames = 900
        self.r.dispatch()
        self.assertEqual(self.send.call_count, 2)
        self.a.step.assert_not_called()

    def test_stop_even_when_new_menu_reuses_same_input_loop(self):
        self.tasks.side_effect = [
            ({0x8005E31C}, False),
            (set(), False),
            (set(), False),
            ({0x8005E31C}, False),
        ]
        Session.play(self.a, ["A"], 5, 100, stop_for_prompt=True)
        self.assertEqual(self.a.step.call_count, 3)

    def test_roll_impact_is_not_a_second_prompt(self):
        self.tasks.side_effect = [
            ({0x800DD678}, False),
            (set(), False),
            ({0x800DD678}, False),
            ({ROLL[3]}, False),
            ({ROLL[3]}, False),
        ]
        Session.play(self.a, ["A"], 2, 2, stop_for_prompt=True)
        self.assertEqual(self.a.step.call_count, 4)


if __name__ == "__main__":
    unittest.main()
