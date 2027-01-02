# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A camera that was off when a plate was stopped takes the plate off by itself
when it is back - and nothing old, moved or forbidden goes out on the way."""

import json
from datetime import timedelta
from itertools import pairwise
from unittest.mock import Mock, patch

from freezegun import freeze_time

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import new_test_user, tagged

from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera
from odoo.addons.polimex_ip_cam.models import cctv_camera_command

from .fake_camera import Answer, WaitingCase


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestWhatDidNotReachTheCameraGoesAgain(WaitingCase):
    # Silence ---------------------------------------------------------------

    def test_a_plate_stopped_while_the_camera_was_off_is_taken_off_later(self):
        rel = self._let_in()
        self.device.silent = True
        with self._saved():
            rel.unlink()
        self.assertIn("CB1001AA", self.device.plates)

        self.device.silent = False
        self._round_after(10)

        self.assertFalse(self.device.plates)
        self.assertEqual(self._commands()[-1].state, "done")
        self.assertFalse(self.camera.plates_waiting_count)

    def test_a_silent_camera_is_asked_once_a_round_and_ever_more_seldom(self):
        self.device.silent = True
        with self._saved():
            for number in range(5):
                self._on_list(self._card("CB100%dAA" % number))
        once = self._counts(self.device)[0]
        self.assertLessEqual(once, 2, "asked for every plate")
        self.assertEqual(
            self._commands().mapped("state"), ["error", "new", "new", "new", "new"]
        )
        # One more change a moment later, and the button of the manager.
        with self._saved():
            self._on_list(self._card("CB1009AA"))
        self.assertEqual(self._counts(self.device), [0])
        with self._saved():
            self.camera.action_send_waiting_plates()
        self.assertEqual(self._counts(self.device), [once])

        asked_at = []
        for minute in range(1, 31):
            self._round_after(minute)
            calls = self._counts(self.device)[0]
            self.assertIn(calls, (0, once))
            if calls:
                asked_at.append(minute)

        pauses = [after - before for before, after in pairwise(asked_at)]
        self.assertEqual(pauses, sorted(pauses), "the pauses do not grow")
        self.assertGreater(pauses[-1], pauses[0])
        self.assertLessEqual(max(pauses), 5, "it would wait long after it is back")

    def test_a_silent_camera_costs_no_history(self):
        """Tried for a weekend, the command must not fill with messages."""
        self.device.silent = True
        self._let_in()
        command = self._commands()
        told = len(command.message_ids)
        self.assertIn(
            "Response Data",
            " ".join(
                str(message.body)
                for message in command.message_ids
                if message.message_type == "tracking"
            ),
            "the first try is history",
        )

        for minute in range(10, 60, 10):
            self._round_after(minute)

        self.assertEqual(len(command.message_ids), told)

    def test_a_silent_camera_does_not_hold_the_others(self):
        other = self._new_camera("192.0.2.12")
        self.device.silent = self.devices["192.0.2.12"].silent = True
        self._let_in()
        self._let_in("CB2002BB", other)

        self.devices["192.0.2.12"].silent = False
        self._round_after(10)

        self.assertEqual(set(self.devices["192.0.2.12"].plates), {"CB2002BB"})
        self.assertFalse(self.device.plates)

    def test_a_round_whose_time_is_up_leaves_the_rest_for_the_next(self):
        others = [self._new_camera("192.0.2.%d" % number) for number in (12, 13)]
        for device in self.devices.values():
            device.silent = True
        for number, camera in enumerate(others):
            self._let_in("CB200%dBB" % number, camera)
        for device in self.devices.values():
            device.silent = False

        with patch.object(
            type(self.env["ir.cron"]), "_commit_progress", lambda *_args, **_kw: 0
        ):
            self._round_after(10)
        self.assertEqual(sum(camera.plates_waiting_count for camera in others), 1)

        self._round_after(11)
        self.assertEqual(sum(camera.plates_waiting_count for camera in others), 0)

    def test_a_turn_whose_time_is_up_leaves_the_rest_for_the_next(self):
        """The process of the job is stopped when it takes too long."""
        for number in (1, 2, 3):
            self._on_list(self._card("CB100%dAA" % number))
        self.env.cr.postcommit.clear()

        with patch.object(
            type(self.env["ir.cron"]), "_commit_progress", lambda *_args, **_kw: 0
        ):
            self._round_after(1)
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

        self._round_after(2)
        self.assertEqual(len(self.device.plates), 3)

    def test_who_found_the_plates_taken_does_not_say_that_they_go(self):
        self._on_list(self._card("CB1001AA"))
        self.env.cr.postcommit.clear()
        self.camera.plates_failing_since = self.start

        with patch.object(
            type(self.Command), "try_lock_for_update", lambda records: records[:0]
        ):
            self._round_after(1)

        self.assertTrue(self.camera.plates_failing_since)

    def test_a_long_list_goes_in_portions_to_its_end(self):
        """More plates than one turn takes all arrive after a single save."""
        with (
            patch.object(cctv_camera_command, "PLATE_COMMANDS_PER_TURN", 2),
            self._saved(),
        ):
            for number in range(5):
                self._on_list(self._card("CB100%dAA" % number))

        self.assertEqual(len(self.device.plates), 5)

    def test_a_long_list_of_one_camera_does_not_hold_another(self):
        """Each camera gets a portion in its turn; what is left goes on in the
        same or the next round."""
        other = self._new_camera("192.0.2.12")
        self.device.silent = self.devices["192.0.2.12"].silent = True
        for name, camera in (("CB1", self.camera), ("CB2", other)):
            with self._saved():
                for number in range(5):
                    self._on_list(self._card("%s00%dAA" % (name, number)), camera)
        self.device.silent = self.devices["192.0.2.12"].silent = False
        # Both write in one book, so the order between them is seen.
        book = self.device.asked = self.devices["192.0.2.12"].asked = []

        with patch.object(cctv_camera_command, "PLATE_COMMANDS_PER_TURN", 2):
            for minute in (10, 11, 12):
                self._round_after(minute)

        turns = ["".join(sorted(plate[:3] for _what, plate in book[:4]))]
        self.assertEqual(turns, ["CB1CB1CB2CB2"], "one camera had it all")
        self.assertEqual(len(self.device.plates), 5)
        self.assertEqual(len(self.devices["192.0.2.12"].plates), 5)

    def test_a_long_list_that_takes_all_the_time_leaves_the_next_round_to_another(self):
        """The time of a round is up after one plate, every time."""
        other = self._new_camera("192.0.2.12")
        for number in range(4):
            self._on_list(self._card("CB100%dAA" % number))
        self._on_list(self._card("CB2001BB"), other)
        self.env.cr.postcommit.clear()

        with patch.object(
            type(self.env["ir.cron"]), "_commit_progress", lambda *_args, **_kw: 0
        ):
            self._round_after(1)
            self._round_after(2)

        self.assertEqual(len(self.device.plates), 1)
        self.assertEqual(set(self.devices["192.0.2.12"].plates), {"CB2001BB"})

    def test_an_error_at_one_camera_does_not_stop_the_round(self):
        other = self._new_camera("192.0.2.12")
        self.device.silent = self.devices["192.0.2.12"].silent = True
        self._let_in()
        self._let_in("CB2002BB", other)
        self.device.silent = self.devices["192.0.2.12"].silent = False
        real = type(self.camera)._plates_to_hold

        def broken(camera, *args, **kwargs):
            if camera.ip_address == "192.0.2.11":
                raise ValueError("a mistake in the program")
            return real(camera, *args, **kwargs)

        with patch.object(type(self.camera), "_plates_to_hold", broken):
            self._round_after(10)

        self.assertEqual(set(self.devices["192.0.2.12"].plates), {"CB2002BB"})
        self.assertEqual(self.camera.plates_waiting_count, 1)

    def test_plates_go_in_the_order_they_were_made(self):
        self.device.silent = True
        numbers = ["CB300%dAA" % number for number in (3, 1, 2, 5, 4)]
        with self._saved():
            for number in numbers:
                self._on_list(self._card(number))
        self.device.silent = False

        self._round_after(10)

        self.assertEqual([plate for _what, plate in self.device.asked], numbers)

    def test_what_a_killed_process_left_behind_is_sent(self):
        """Saved, and the process died before it could send; another died in
        the middle of sending."""
        self._on_list(self._card("CB1001AA"))
        self._on_list(self._card("CB2002BB"))
        self._commands()[0].state = "in_progress"
        self.env.cr.postcommit.clear()

        self._round_after(1)

        self.assertEqual(set(self.device.plates), {"CB1001AA", "CB2002BB"})

    def test_a_new_change_is_sent_at_once_beside_an_old_one_in_progress(self):
        self._on_list(self._card("CB1001AA"))
        self.env.cr.postcommit.clear()
        self._commands().state = "in_progress"

        self._let_in("CB2002BB")

        self.assertIn("CB2002BB", self.device.plates)

    def test_two_at_the_same_moment_do_not_send_twice(self):
        self._on_list(self._card("CB1001AA"))
        self.env.cr.postcommit.clear()
        Command = type(self.Command)

        with patch.object(Command, "try_lock_for_update", lambda records: records[:0]):
            self._round_after(1)
        self.assertFalse(self.device.calls, "somebody else is sending these")

        self._round_after(2)
        self.assertIn("CB1001AA", self.device.plates)

    # The newest word -------------------------------------------------------

    def test_stopped_then_allowed_again_stays_allowed(self):
        rel = self._let_in()
        self.device.silent = True
        with self._saved():
            card = rel.card_id
            rel.unlink()
        with self._saved():
            self._on_list(card)
        self.device.silent = False
        self.device.asked.clear()

        self._round_after(10)

        self.assertEqual(set(self.device.plates), {"CB1001AA"})
        self.assertEqual(self.device.asked[-1], ("add", "CB1001AA"))
        self.assertEqual(self._commands().mapped("state"), ["done", "replaced", "done"])

    def test_the_older_camera_takes_what_was_changed_while_it_was_off(self):
        """It refuses a plate it holds, and the word that would have taken the
        old one off was overtaken."""
        camera = self._new_camera("192.0.2.13", legacy=True)
        device = self.devices["192.0.2.13"]
        rel = self._let_in(camera=camera)
        device.silent = True
        with self._saved():
            card = rel.card_id
            rel.unlink()
        self._on_list(card, camera, "blacklist")
        self.env.cr.postcommit.clear()
        device.silent = False

        self._round_after(6)

        self.assertEqual(device.plates["CB1001AA"]["listType"], "1")

    def test_the_older_camera_is_not_told_half_of_a_change(self):
        camera = self._new_camera("192.0.2.13", legacy=True)
        rel = self._let_in(camera=camera)
        device = self.devices["192.0.2.13"]
        device.asked.clear()
        lost = {"status": "failed", "error": "lost", "unreachable": True}

        with (
            patch.object(HikvisionCamera, "_vcl_delete", return_value=lost),
            self._saved(),
        ):
            rel.list_category = "blacklist"
        self.assertFalse(device.asked)

        self._round_after(6)
        self.assertEqual(device.plates["CB1001AA"]["listType"], "1")

    def test_allowed_then_stopped_never_opens(self):
        self.device.silent = True
        rel = self._let_in()
        with self._saved():
            rel.unlink()
        self.device.silent = False

        self._round_after(10)

        self.assertEqual(self.device.asked, [("remove", "CB1001AA")])

    def test_of_a_full_batch_only_the_overtaken_plate_is_left_out(self):
        self.device.silent = True
        first, second = self._card("CB1001AA"), self._card("CB2002BB")
        quiet = self.env["cctv.camera.rfid.rel"].with_context(no_hardware_commands=True)
        rels = quiet.create(
            [
                {"camera_id": self.camera.id, "card_id": card.id}
                for card in first + second
            ]
        )
        with self._saved():
            self.Command.create(
                {
                    "camera_id": self.camera.id,
                    "command_type": "add_plate",
                    "request_data": json.dumps(
                        [
                            {"plateNum": card.number, "listType": "0"}
                            for card in first + second
                        ]
                    ),
                }
            )
        with self._saved():
            rels[0].with_context(no_hardware_commands=False).unlink()
        self.device.silent = False

        self._round_after(10)

        self.assertEqual(set(self.device.plates), {"CB2002BB"})
        self.assertNotIn(("add", "CB1001AA"), self.device.asked)

    def test_what_is_sent_again_is_what_holds_now(self):
        """The card stopped in a way that told nobody: a retry must not let the
        plate in - and the reverse."""
        self.device.silent = True
        rel = self._let_in()
        rel.card_id.with_context(no_hardware_commands=True).active = False
        self.device.plates["CB1001AA"] = {}
        self.device.silent = False

        self._round_after(10)
        self.assertFalse(self.device.plates)

        self.device.silent = True
        card = rel.card_id
        with self._saved():
            rel.unlink()
        self.env["cctv.camera.rfid.rel"].with_context(no_hardware_commands=True).create(
            {"camera_id": self.camera.id, "card_id": card.id}
        )
        card.with_context(no_hardware_commands=True).active = True
        self.device.silent = False

        self._round_after(30)
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    # A refusal -------------------------------------------------------------

    def test_a_refusal_is_not_repeated_every_minute_and_not_for_ever(self):
        self.device.refuses = ("CB1001AA",)
        # A plate it never held is not taken off, so nobody lost his access.
        self.device.refuses_unknown = True
        self._let_in()
        self._let_in("CB2002BB")
        self.assertEqual(set(self.device.plates), {"CB2002BB"})
        command = self._commands()[0]
        self.assertEqual((command.state, command.retry_count), ("error", 1))
        self._counts(self.device)

        self._round_after(30)
        self.assertEqual(self._counts(self.device), [0])

        tries = 0
        for hour in range(1, 100):
            self._round_after(hour * 60 + 1)
            tries += bool(self._counts(self.device)[0])
        self.assertEqual(tries, 4)
        self.assertEqual((command.state, command.retry_count), ("error", 5))
        self.assertEqual(self.camera.plates_waiting_count, 1)

    def test_the_number_of_refusals_is_written_in_one_place(self):
        """One more pause for the refused must not break the sending."""
        self.device.refuses, self.device.refuses_unknown = True, True
        self._let_in()
        with self.assertRaises(UserError) as caught:
            self._commands().retry_count = 6
        self.assertIn("5", str(caught.exception))

        with (
            patch.object(
                cctv_camera_command, "REFUSAL_PAUSES", (timedelta(minutes=1),) * 6
            ),
            patch.object(cctv_camera_command, "MAX_REFUSALS", 7),
        ):
            # The pause after the first refusal was an hour.
            for minute in range(61, 70):
                self._round_after(minute)

        self.assertEqual(self._commands().retry_count, 7)

    def test_a_camera_that_refuses_everything_is_not_flooded(self):
        self.device.silent = True
        with self._saved():
            for number in range(10):
                self._on_list(self._card("CB100%dAA" % number))
        self.device.silent, self.device.refuses = False, True

        self._round_after(10)
        asked = {plate for _what, plate in self.device.asked}
        self.assertEqual(len(asked), self.Command.PLATE_FAILURE_STREAK_LIMIT)

        self._counts(self.device)
        self._round_after(11)
        self.assertEqual(self._counts(self.device), [0])

        self.device.refuses = ()
        for hour in range(2, 8):
            self._round_after(hour * 60)
        self.assertEqual(len(self.device.plates), 10)

        # Taking off is refused with the plate in the answer: the same answer.
        self.device.refuses = True
        self.device.asked.clear()
        with self._saved():
            self.camera.rfid_rel_ids.unlink()
        asked = {plate for _what, plate in self.device.asked}
        self.assertEqual(len(asked), self.Command.PLATE_FAILURE_STREAK_LIMIT)

    def test_what_the_camera_takes_is_no_row_of_refusals(self):
        """All that waited goes at once when the camera is back."""
        self.device.silent = True
        with self._saved():
            for number in range(10):
                self._on_list(self._card("CB100%dAA" % number))
        self.device.silent = False

        self._round_after(10)

        self.assertEqual(len(self.device.plates), 10)
        self.assertFalse(self.camera.plates_waiting_count)

    def test_refusals_for_different_reasons_do_not_stop_the_others(self):
        """Only the same answer in a row says that the camera refuses everything."""
        self.device.silent = True
        with self._saved():
            for number in range(10):
                self._on_list(self._card("CB100%dAA" % number))
        self.device.silent = False
        reasons = iter(range(100))
        self.device.instead = lambda what, plates: (
            Answer(400, "reason %d" % (next(reasons) // 2)) if what == "add" else None
        )

        self._round_after(10)

        asked = {plate for what, plate in self.device.asked if what == "add"}
        self.assertEqual(len(asked), 10)

    def test_a_change_that_changes_nothing_orders_nothing(self):
        rel = self._let_in()
        before = self._commands()

        with self._saved():
            rel.card_id.number = rel.card_id.number
            rel.card_id.deactivate_on = False

        self.assertEqual(self._commands(), before)

    def _stop_ten_plates_while_the_password_is_wrong(self):
        numbers = ["CB100%dAA" % number for number in range(10)]
        with self._saved():
            for number in numbers:
                self._on_list(self._card(number))
        self.device.refuses = True
        with self._saved():
            self.camera.rfid_rel_ids.unlink()
        self.assertEqual(set(self.device.plates), set(numbers))
        self.device.refuses = ()
        return self._commands().filtered("waiting_since")

    def test_send_now_sends_the_plates_that_were_put_off_too(self):
        """After three equal refusals the rest wait an hour; the manager who has
        put the password right does not."""
        self._stop_ten_plates_while_the_password_is_wrong()

        with freeze_time(self.start + timedelta(minutes=5)), self._saved():
            self.camera.with_user(self._manager()).action_send_waiting_plates()

        self.assertFalse(self.device.plates, "a stopped plate opens still")

    def test_restart_sending_sends_the_plates_that_were_put_off_too(self):
        commands = self._stop_ten_plates_while_the_password_is_wrong()
        self.assertEqual(len(commands), 10)

        with freeze_time(self.start + timedelta(minutes=5)), self._saved():
            commands.with_user(self._manager()).action_send_again()

        self.assertFalse(self.device.plates, "a stopped plate opens still")

    def test_a_plate_that_was_put_off_says_why(self):
        """Who opens the list of the waiting plates reads what the camera said,
        on those it was not asked about as well."""
        commands = self._stop_ten_plates_while_the_password_is_wrong()

        put_off = commands.filtered(lambda command: command.state == "new")
        self.assertEqual(len(put_off), 7)
        for command in put_off:
            self.assertIn("Not sent", command.response_data)
            self.assertIn("0x38410029", command.response_data)
            self.assertGreater(command.retry_on, self.start + timedelta(minutes=50))

    def test_a_plate_with_access_taken_off_and_refused_is_soon_back(self):
        """To change a plate the camera first loses it. When it then refuses the
        new record, the person is not let in: that cannot wait an hour."""
        for legacy, address in ((True, "192.0.2.13"), (False, "192.0.2.14")):
            with self.subTest(legacy=legacy):
                camera = self._new_camera(address, legacy)
                device = self.devices[address]
                rel = self._let_in("CB700%dAA" % legacy, camera)
                device.refuses = (rel.card_id.number,)
                with self._saved():
                    rel.card_id.deactivate_on = self.start + timedelta(days=9)
                self.assertFalse(device.plates)

                # Still refused a minute later: from then on as any refusal.
                self._round_after(2)
                self._counts(device)
                for minute in range(3, 60, 8):
                    self._round_after(minute)
                self.assertEqual(self._counts(device), [0])

                device.refuses = ()
                with self._saved():
                    rel.card_id.deactivate_on = self.start + timedelta(days=8)
                self.assertTrue(device.plates)
                device.refuses = (rel.card_id.number,)
                with self._saved():
                    rel.card_id.deactivate_on = self.start + timedelta(days=7)
                self.assertFalse(device.plates)
                device.refuses = ()
                self._round_after(2)
                self.assertTrue(device.plates, "the person waits for hours")

    def test_a_batch_taken_off_and_refused_does_not_wait_an_hour(self):
        """The same for a whole list: the plates the camera lost come back soon,
        those it was not asked about are left in it."""
        numbers = ["CB10%02dAA" % number for number in range(8)]
        others = ["CB2001BB", "CB2002BB", "CB2003BB"]
        self.device.plates = {number: {} for number in numbers + others}
        # Every record is refused, taking off is not.
        self.device.refuses = tuple(self.device.plates)
        with self._saved():
            for plates in (numbers, *([other] for other in others)):
                self._send_list(plates)
        self.assertEqual(set(self.device.plates), {"CB2003BB"})
        self.device.refuses = ()

        self._round_after(2)

        self.assertEqual(set(self.device.plates), {*numbers, *others})

    def test_a_batch_taken_off_in_part_does_not_wait_an_hour_either(self):
        """The camera held only some of the plates and refuses to take off the
        others; those it held are gone from it all the same."""
        numbers = ["CB10%02dAA" % number for number in range(8)]
        others = ["CB2001BB", "CB2002BB", "CB2003BB"]
        self.device.plates = {number: {} for number in numbers[1:] + others}
        self.device.refuses = (*numbers, *others)
        self.device.refuses_unknown = True
        with self._saved():
            for plates in (numbers, *([other] for other in others)):
                self._send_list(plates)
        self.assertFalse(self.device.plates.keys() & set(numbers))
        self.device.refuses = ()

        self._round_after(2)

        self.assertLessEqual({*numbers}, set(self.device.plates))

    def test_a_stopped_plate_that_is_off_keeps_nobody_out(self):
        """A removal carried out in part is no plate with access that was lost."""
        self.device.plates = {"CB1001AA": {}}
        self.device.refuses_unknown = True
        with self._saved():
            self.Command.create(
                {
                    "camera_id": self.camera.id,
                    "command_type": "remove_plate",
                    "request_data": '[{"plateNum": "CB1001AA"}, {"plateNum": "CB9009AA"}]',
                }
            )

        self.assertFalse(self.device.plates)
        self.assertEqual(len(self._commands()), 3)
        self.assertNotIn(True, self._commands().mapped("taken_off"))

    def test_a_refused_batch_keeps_the_refusals_it_had(self):
        """Split in two, a change is as old and as often refused as before;
        otherwise a camera that refuses lists would never come to an end."""
        first = self._send_list(["CB1001AA", "CB1002AA"])
        first.write({"retry_count": 1, "retry_on": self.start + timedelta(minutes=60)})
        self._save()
        since = first.waiting_since
        self.device.refuses, self.device.refuses_unknown = True, True

        self._round_after(62)

        halves = self._commands() - first
        self.assertEqual(halves.mapped("retry_count"), [2, 2])
        self.assertEqual(halves.mapped("waiting_since"), [since, since])

    def test_a_refused_batch_goes_on_without_its_bad_plate(self):
        self.device.refuses = ("CB1003AA",)
        with self._saved():
            self._send_list(["CB100%dAA" % number for number in range(1, 7)])
        self.assertEqual(len(self.device.plates), 5)
        self.assertEqual(self.camera.plates_waiting_count, 1)

    def test_taking_off_a_plate_the_camera_does_not_hold_is_done(self):
        """Else a plate cleared at the camera itself would wait here for ever."""
        rel, other = self._let_in(), self._let_in("CB2002BB")
        self.device.refuses_unknown = True
        del self.device.plates["CB1001AA"]
        with self._saved():
            rel.unlink()
        self.assertFalse(self.camera.plates_waiting_count)
        self._counts(self.device)

        # An empty list may be one that could not be read: no proof.
        self.device.plates.clear()
        with self._saved():
            other.unlink()
        self.assertEqual(self.camera.plates_waiting_count, 1)

        # Nor is a refusal to take off a plate that is there.
        self.device.refuses_unknown = False
        self.device.plates["CB1001AA"] = {}
        self.device.refuses = True
        with self._saved():
            self.Command.create(
                {
                    "camera_id": self.camera.id,
                    "command_type": "remove_plate",
                    "request_data": "plateNum=CB1001AA",
                }
            )
        self.assertEqual(self.camera.plates_waiting_count, 2)

    def _stop_a_plate_among_many(self, refusing=True):
        """The camera holds 251 plates and the stopped one is on the last of
        three pages; taking it off is refused."""
        others = {"CB5%03dBB" % number: {} for number in range(250)}
        rel = self._let_in()
        self.device.plates = {**others, "CB1001AA": {}}
        self.device.refuses = refusing
        return rel

    def test_a_list_read_in_part_is_no_proof_that_the_plate_is_off(self):
        """The stopped plate is further down: done would mean that it opens for
        ever and nobody is told."""
        page = self.device.page
        first = ["CB5%03dBB" % number for number in range(100)]
        for name, odd in {
            "unreadable": {2: "not a list"},
            "empty page": {2: page([], 251)},
            "no total": {1: page(first)},
            "another total": {2: page(["CB9009AA"], 101)},
            "a record without a plate": {
                3: page([*(["CB9009AA"] * 50), ""], 251),
            },
        }.items():
            with self.subTest(name):
                rel = self._stop_a_plate_among_many()
                self.device.odd_pages = odd

                with self._saved():
                    rel.unlink()

                self.assertEqual(self.camera.plates_waiting_count, 1)
                self._commands().unlink()
                self.holder.hr_rfid_card_ids.unlink()
                self.device.refuses, self.device.odd_pages = (), {}

    def test_a_list_read_to_its_end_proves_that_the_plate_is_off(self):
        rel = self._stop_a_plate_among_many(refusing=())
        self.device.refuses_unknown = True
        del self.device.plates["CB1001AA"]

        with self._saved():
            rel.unlink()

        self.assertFalse(self.camera.plates_waiting_count)

    def test_a_refusal_of_an_older_camera_is_never_taken_for_done(self):
        """Its list is another one than the list that can be read."""
        camera = self._new_camera("192.0.2.13", legacy=True)
        device = self.devices["192.0.2.13"]
        rel = self._let_in(camera=camera)
        device.plates = {"CB2002BB": {}}
        device.refuses_unknown = True

        with self._saved():
            rel.unlink()
        self.assertEqual(camera.plates_waiting_count, 1)

        self._round_after(31)
        self.assertTrue(camera.activity_ids)

    def test_a_plate_taken_off_does_not_cost_reading_the_list(self):
        self._let_in("CB2002BB")
        rel = self._let_in()
        self._counts(self.device)
        with (
            patch.object(HikvisionCamera, "search_lp_audit") as read,
            self._saved(),
        ):
            rel.unlink()
        self.assertFalse(read.called)

    def test_a_command_without_a_plate_is_refused_and_says_so(self):
        for command_type in ("add_plate", "remove_plate"):
            with self.subTest(command_type), self._saved():
                command = self.Command.create(
                    {"camera_id": self.camera.id, "command_type": command_type}
                )
            self.assertEqual(command.state, "error")
            self.assertIn("plateNum", command.response_data)
        self.assertFalse(self.device.asked)

    def test_every_type_of_command_asks_its_own_thing(self):
        for command_type, method in (
            ("get_snapshot", "get_snapshot"),
            ("set_time", "set_time_config"),
            ("set_http_host", "set_http_host"),
            ("other", None),
        ):
            names = ("get_snapshot", "set_time_config", "set_http_host")
            fakes = {name: Mock(return_value={"status": "success"}) for name in names}
            with (
                self.subTest(command_type),
                patch.multiple(HikvisionCamera, **fakes),
            ):
                with self._saved():
                    command = self.Command.create(
                        {"camera_id": self.camera.id, "command_type": command_type}
                    )
                asked = [name for name in names if fakes[name].called]
                self.assertEqual(asked, [method] if method else [])
                self.assertEqual(command.state, "done")

    # What happens only once ------------------------------------------------

    def test_the_barrier_is_never_moved_by_itself(self):
        self.device.silent = True
        with self._saved():
            self.Command.create(
                {
                    "camera_id": self.camera.id,
                    "command_type": "barrier_control",
                    "request_data": "operation=on",
                }
            )
        self.assertEqual(self._commands().state, "error")
        left = self.Command.create(
            {"camera_id": self.camera.id, "command_type": "barrier_control"}
        )
        self.env.cr.postcommit.clear()
        self.device.silent = False

        for minute in (10, 120, 2000):
            self._round_after(minute)

        self.assertFalse(self.device.asked)
        self.assertEqual(left.state, "new")

    def test_a_transfer_and_an_archived_camera_are_left_alone(self):
        self.Command.with_context(no_hardware_commands=True).create(
            {
                "camera_id": self.camera.id,
                "command_type": "add_plate",
                "request_data": "plateNum=CB1001AA",
            }
        )
        with self._saved():
            self._commands().with_context(no_hardware_commands=True).queue_send()
        other = self._new_camera("192.0.2.12")
        self.devices["192.0.2.12"].silent = True
        self._let_in("CB2002BB", other)
        other.active = False
        self.devices["192.0.2.12"].silent = False
        self._counts(self.devices["192.0.2.12"])

        self._round_after(10)

        self.assertEqual(self._counts(self.device, self.devices["192.0.2.12"]), [0, 0])

    def test_a_clock_request_left_behind_does_not_stop_the_clock_for_ever(self):
        left = self.Command.with_context(no_hardware_commands=True).create(
            {"camera_id": self.camera.id, "command_type": "set_time"}
        )
        self.assertFalse(
            self.Command._queue_time_sync(self.camera, {"timeMode": "manual"})
        )

        with freeze_time(self.start + timedelta(minutes=61)):
            again = self.Command._queue_time_sync(self.camera, {"timeMode": "manual"})

        self.assertTrue(again)
        self.assertEqual(left.state, "replaced")

    # The person ------------------------------------------------------------

    def test_the_person_of_the_camera_is_told_once(self):
        person = new_test_user(
            self.env,
            login="looks_after_gates",
            groups="polimex_ip_cam.group_cctv_user",
            company_id=self.env.company.id,
        )
        self.camera.message_unsubscribe(self.camera.message_partner_ids.ids)
        self.camera.message_subscribe(person.partner_id.ids)
        self.device.silent = True
        self._let_in()

        for minute in range(5, 29, 5):
            self._round_after(minute)
        self.assertFalse(self._to_dos(), "a short break is nobody's work")

        for minute in range(31, 90, 6):
            self._round_after(minute)
        self.assertEqual(self._to_dos().user_id, person)
        self.assertEqual(len(self._to_dos()), 1)

        # It answers; months later it is silent again.
        self.device.silent = False
        self._round_after(100)
        self.assertFalse(self.camera.plates_silent_since)
        self._to_dos().unlink()
        self.device.silent = True
        with freeze_time(self.start + timedelta(minutes=200)):
            self._let_in("CB2002BB")
        self._round_after(240)
        self.assertEqual(len(self._to_dos()), 1)

    def test_without_a_follower_the_managers_of_the_cameras_are_told(self):
        elsewhere = self.env["res.company"].create({"name": "Elsewhere"})
        manager, stranger = (
            new_test_user(
                self.env,
                login=login,
                groups="polimex_ip_cam.group_cctv_manager",
                company_id=company.id,
                company_ids=[(6, 0, company.ids)],
            )
            for login, company in (
                ("cameras_here", self.env.company),
                ("cameras_elsewhere", elsewhere),
            )
        )
        self.camera.message_unsubscribe(self.camera.message_partner_ids.ids)
        self.device.silent = True
        self._let_in()

        self._round_after(31)

        self.assertIn(manager, self._to_dos().user_id)
        self.assertNotIn(stranger, self._to_dos().user_id)

    def _manager(self):
        return new_test_user(
            self.env,
            login="restarts",
            groups="polimex_ip_cam.group_cctv_manager",
            company_id=self.env.company.id,
        )

    def test_a_person_sends_again_what_the_camera_refused(self):
        manager = self._manager()
        self.device.refuses = True
        self._let_in()
        command = self._commands()
        self.assertEqual(command.state, "error")
        self.device.refuses = ()

        with self._saved():
            self.env.ref("polimex_ip_cam.action_server_restart_commands").with_user(
                manager
            ).with_context(
                active_model="cctv.camera.command",
                active_id=command.id,
                active_ids=command.ids,
            ).run()

        self.assertEqual((command.state, command.retry_count), ("done", 0))
        self.assertIn("CB1001AA", self.device.plates)

    def test_restarting_an_old_command_sends_what_holds_now(self):
        """A plate allowed long ago and stopped since is not let in by a click
        on its old command, and a finished command is not sent again."""
        old = self.Command.with_context(no_hardware_commands=True).create(
            [
                {
                    "camera_id": self.camera.id,
                    "command_type": "add_plate",
                    "request_data": "plateNum=%s" % plate,
                    "state": state,
                }
                for plate, state in (("CB1001AA", "error"), ("CB2002BB", "done"))
            ]
        )
        with self._saved():
            old.with_context(no_hardware_commands=False).action_send_again()

        self.assertEqual(self.device.asked, [("remove", "CB1001AA")])

    def test_the_button_does_not_wait_for_the_next_round(self):
        self.device.silent = True
        self._let_in()
        self.device.silent = False

        with self._saved():
            self.camera.action_send_waiting_plates()

        self.assertIn("CB1001AA", self.device.plates)
        self.assertFalse(self.camera.plates_silent_since)

    def test_a_user_of_the_cameras_sees_what_is_waiting(self):
        user = new_test_user(
            self.env,
            login="only_looks",
            groups="polimex_ip_cam.group_cctv_user",
            company_id=self.env.company.id,
        )
        self.device.silent = True
        self._let_in()
        self._let_in("CB2002BB")

        camera = self.camera.with_user(user)
        self.assertEqual(camera.plates_waiting_count, 2)
        self.assertTrue(camera.plates_silent_since)
        action = camera.action_show_waiting_plates()
        self.assertEqual(
            self.Command.with_user(user).search(action["domain"]),
            self._commands()[::-1],
        )

    def test_the_camera_says_how_many_plates_wait_for_a_person(self):
        """After the last refusal nothing goes by itself; a newer change of the
        same plate does."""
        self.device.refuses, self.device.refuses_unknown = ("CB1001AA",), True
        rel = self._let_in()
        self.assertEqual(self.camera.plates_stopped_count, 0)
        self._commands().write({"retry_count": 5, "retry_on": False})
        self.device.silent = True
        self._let_in("CB2002BB")

        self.camera.invalidate_recordset()
        self.assertEqual(self.camera.plates_waiting_count, 2)
        self.assertEqual(self.camera.plates_stopped_count, 1)

        rel.unlink()
        self.env.cr.postcommit.clear()
        self.camera.invalidate_recordset()
        self.assertEqual(self.camera.plates_waiting_count, 2)
        self.assertEqual(self.camera.plates_stopped_count, 0)

    def test_who_only_looks_cannot_send(self):
        """Not by the button, which he does not see, nor around it."""
        user = new_test_user(
            self.env,
            login="only_looks",
            groups="polimex_ip_cam.group_cctv_user",
            company_id=self.env.company.id,
        )
        self.device.silent = True
        self._let_in()
        self.device.silent = False
        self._counts(self.device)

        with self.assertRaises(AccessError) as caught:
            self.camera.with_user(user).action_send_waiting_plates()
        self.assertIn("not allowed to modify", str(caught.exception))

        self._save()
        self.assertEqual(self._counts(self.device), [0])

    def test_a_command_says_its_plates_and_the_words_of_the_camera(self):
        """Who looks reads which plates and why, not the text of a program."""
        user = new_test_user(
            self.env,
            login="only_looks",
            groups="polimex_ip_cam.group_cctv_user",
            company_id=self.env.company.id,
        )
        self.device.refuses, self.device.refuses_unknown = True, True
        with self._saved():
            two = self._order("remove_plate", "CB1001AA", "CB1002AA")
        with self._saved():
            clock = self.Command.create(
                {"camera_id": self.camera.id, "command_type": "other"}
            )

        two, clock = (two + clock).with_user(user)
        self.assertEqual(two.plate_numbers, "CB1001AA, CB1002AA")
        self.assertFalse(clock.plate_numbers)
        self.assertTrue(clock.response_data)
        self.assertFalse(clock.plates_answer, "a picture would fill the list")
        self.assertIn("0x38410029", two.plates_answer)
        self.assertNotIn("'status'", two.plates_answer)
        self.assertNotIn("did not answer", two.plates_answer)

        self.device.refuses, self.device.silent = (), True
        with self._saved():
            off = self._order("remove_plate", "CB1003AA")
        self.assertIn("did not answer", off.with_user(user).plates_answer)

    def test_the_key_of_the_camera_is_not_in_an_error(self):
        secret = self.camera.event_secret
        self._on_list(self._card("CB1001AA"))
        with (
            patch.object(
                HikvisionCamera, "add_plate_to_list", side_effect=ValueError(secret)
            ),
            patch(
                "odoo.addons.polimex_ip_cam.models.cctv_camera_command._logger"
            ) as log,
        ):
            self._save()

        for command in self._commands():
            self.assertIn("***", command.response_data)
            self.assertNotIn(secret, command.response_data)
        self.assertIn("Traceback", str(log.mock_calls))
        self.assertNotIn(secret, str(log.mock_calls))

    # The upgrade -----------------------------------------------------------

    def _from_before(self, what, plate, state, **vals):
        return self.Command.with_context(no_hardware_commands=True).create(
            {
                "camera_id": self.camera.id,
                "command_type": what,
                "request_data": "plateNum=%s\nlistType=0" % plate,
                "state": state,
                **vals,
            }
        )

    def test_the_upgrade_sends_what_holds_and_not_the_old_orders(self):
        quiet = {"no_hardware_commands": True}
        rels = self.env["cctv.camera.rfid.rel"].with_context(**quiet)
        cards = {
            name: self._card("CB%dAA" % number)
            for number, name in enumerate(
                ("allowed_since", "stopped_since", "archived", "only_an_end"), 1001
            )
        }
        cards["only_an_end"].write(
            {"activate_on": False, "deactivate_on": self.start + timedelta(days=9)}
        )
        for name, card in cards.items():
            if name != "stopped_since":
                rels.create({"camera_id": self.camera.id, "card_id": card.id})
        cards["archived"].with_context(**quiet).action_archive()
        self.env.cr.postcommit.clear()
        old = self._from_before("remove_plate", "CB1001AA", "error")
        old += self._from_before("add_plate", "CB1002AA", "new")
        old += self._from_before("add_plate", "CB1002AA", "in_progress")
        barrier = self._from_before("barrier_control", "", "new")
        done = self._from_before("add_plate", "CB1009AA", "done")
        # What the camera held all along.
        self.device.plates = {"CB%dAA" % number: {} for number in range(1001, 1005)}

        self.Command._settle_old_plate_commands()
        self._save()
        self.assertFalse(self.device.asked, "the upgrade itself talks to nobody")
        self._round_after(1)

        self.assertEqual(set(self.device.plates), {"CB1001AA", "CB1004AA"})
        self.assertNotEqual(
            self.device.plates["CB1004AA"]["effectiveTime"], "2099-12-31T23:59:59"
        )
        self.assertEqual(set(old.mapped("state")), {"replaced"})
        self.assertEqual((barrier.state, done.state), ("new", "done"))

        self._counts(self.device)
        self.Command._settle_old_plate_commands()
        self.assertFalse(
            self._commands().filtered(
                lambda command: command.waiting_since
                and "CB1002AA" in command.request_data
            ),
            "a second run finds the old commands settled",
        )

    def test_an_archived_camera_gets_what_it_missed_when_it_is_back(self):
        """The upgrade settles its old commands as well: a plate stopped before
        it was put away must not open when it is used again."""
        self._from_before("remove_plate", "CB1001AA", "error")
        self.device.plates = {"CB1001AA": {}}
        self.camera.active = False

        self.Command._settle_old_plate_commands()
        self._save()
        self._round_after(1)
        self.assertFalse(self.device.calls, "an archived camera was called")

        self.camera.active = True
        self.assertEqual(self.camera.plates_waiting_count, 1)
        self._round_after(2)
        self.assertFalse(self.device.plates)
