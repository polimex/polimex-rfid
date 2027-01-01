# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A stopped plate must not go on opening without somebody being told: half an
hour after the change at the latest, whatever keeps it from the camera."""

from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import Command
from odoo.tests.common import new_test_user, tagged

from .fake_camera import Answer, WaitingCase


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestSomebodyIsToldOfWaitingPlates(WaitingCase):
    def setUp(self):
        super().setUp()
        self.person = self._somebody("looks_after_gates")
        self.camera.message_unsubscribe(self.camera.message_partner_ids.ids)
        self.camera.message_subscribe(self.person.partner_id.ids)

    def _somebody(self, login, group="polimex_ip_cam.group_cctv_user", **vals):
        return new_test_user(
            self.env,
            login=login,
            groups=group,
            **{"company_id": self.env.company.id, "lang": "en_US", **vals},
        )

    def _stop_a_plate(self, **device):
        """The change does not get through, for the reason given."""
        rel = self._let_in()
        for name, value in device.items():
            setattr(self.device, name, value)
        with self._saved():
            rel.unlink()

    def _a_mistake_in_the_program(self):
        return patch.object(
            type(self.camera), "_plates_to_hold", side_effect=ValueError("odd")
        )

    def test_what_was_sent_meanwhile_does_not_stop_the_telling(self):
        """Between looking what waits and telling of it a person sends some."""
        self.device.refuses = True
        for number in ("CB1001AA", "CB1002AA"):
            with self._saved():
                self.Command.create(
                    {
                        "camera_id": self.camera.id,
                        "command_type": "add_plate",
                        "request_data": '[{"plateNum": "%s"}]' % number,
                        "retry_count": 1,
                    }
                )
        waiting = self._commands()
        waiting.write({"waiting_since": self.start, "retry_count": 1})
        waiting[0].waiting_since = False

        with freeze_time(self.start + timedelta(minutes=31)):
            waiting._tell_of_a_long_wait(self.camera)

        self.assertEqual(self._to_dos().user_id, self.person)

    # When ------------------------------------------------------------------

    def test_a_refused_change_is_told_after_half_an_hour(self):
        """Not after the fifth refusal, almost two days later."""
        self._stop_a_plate(refuses=True)

        self._round_after(28)
        self.assertFalse(self._to_dos(), "a short trouble is nobody's work")
        self._round_after(31)

        self.assertEqual(self._to_dos().user_id, self.person)
        self.assertIn("refuses", self._to_dos().note)
        self.assertIn("a stopped plate may still open", self._to_dos().note)
        self.assertIn("with access may not be let in", self._to_dos().note)
        self.assertFalse(self._notes(), "somebody was told")

    def test_who_was_told_is_not_told_again_at_every_refusal(self):
        self._stop_a_plate(refuses=True)
        self._round_after(31)
        self._to_dos().action_done()

        for hour in range(1, 60):
            self._round_after(hour * 60 + 5)

        self.assertEqual(self._commands()[-1].retry_count, 5)
        self.assertFalse(self._to_dos())

    def test_sent_again_by_hand_and_refused_again_is_told_again(self):
        """Who pressed the button and left would think that it is done."""
        self._stop_a_plate(refuses=True)
        self._round_after(31)
        self._to_dos().action_done()

        with freeze_time(self.start + timedelta(minutes=40)), self._saved():
            self.camera.action_send_waiting_plates()
        self._round_after(41)

        self.assertEqual(len(self._to_dos()), 1)

    def test_a_refused_list_is_told_though_it_is_split_all_the_time(self):
        """Every refusal cuts it in two; the halves are as old as the whole."""
        self.device.refuses = True
        numbers = ["CB10%02dAA" % number for number in range(16)]
        rels = self.env["cctv.camera.rfid.rel"].with_context(no_hardware_commands=True)
        for number in numbers:
            rels.create({"camera_id": self.camera.id, "card_id": self._card(number).id})
        with self._saved():
            self._order("add_plate", *numbers)
        self.assertFalse(self._commands().filtered("retry_count"), "all are lists")

        self._round_after(31)

        self.assertEqual(self._to_dos().user_id, self.person)

    def test_changing_it_every_day_does_not_put_off_the_word(self):
        """A newer word about a plate does not make the trouble younger."""
        self._stop_a_plate(refuses=True)
        with freeze_time(self.start + timedelta(minutes=20)), self._saved():
            self._on_list(self.holder.hr_rfid_card_ids[:1])

        self._round_after(31)

        self.assertTrue(self._to_dos())

    def test_a_turned_order_is_as_old_as_the_order(self):
        """Not sent for so long that it is made anew from what holds now."""
        self.device.silent = True
        rel = self._let_in()
        rel.card_id.with_context(no_hardware_commands=True).active = False
        since = self._commands().waiting_since
        self.assertTrue(since)

        with freeze_time(self.start + timedelta(minutes=62)):
            self._round()

        turned = self._commands()[-1]
        self.assertEqual(turned.command_type, "remove_plate")
        self.assertEqual(turned.waiting_since, since)

    def test_plates_that_only_wait_for_their_turn_are_nobodys_work(self):
        """The job itself did not run for an hour: the plates go now."""
        self._on_list(self._card("CB1001AA"))
        self.env.cr.postcommit.clear()

        self._round_after(60)

        self.assertIn("CB1001AA", self.device.plates)
        self.assertFalse(self._to_dos())

    # The true reason ---------------------------------------------------------

    def test_who_is_told_of_a_wrong_address_reads_that(self):
        """Not that the camera refuses, nor that the program is wrong."""
        rel = self._let_in()
        self.camera.ip_address = "192.168..10"
        with self._saved():
            rel.unlink()
        self._round_after(31)

        note = self._to_dos().note
        self.assertIn("192.168..10", note)
        self.assertIn("Check its address and port", note)
        self.assertNotIn("refuses", note)
        self.assertNotIn("error in the program", note)
        self.assertNotIn("does not answer", note)

    def test_who_is_told_of_a_camera_that_is_not_ready_reads_that(self):
        rel = self._let_in()
        self.device.instead = lambda what, plates: (
            what != "probe" and Answer(503, "still starting")
        )
        with self._saved():
            rel.unlink()
        for minute in range(5, 34, 7):
            self._round_after(minute)

        note = self._to_dos().note
        self.assertIn("not ready", note)
        self.assertIn("HTTP 503 still starting", note)
        self.assertNotIn("does not answer", note)

        # Now it is off: what is on the form is no longer what it once said.
        self.device.silent = True
        self._round_after(50)
        self.assertFalse(self.camera.plates_reason)
        self.assertTrue(self.camera.plates_silent_since)

    # Mistakes of the program -----------------------------------------------

    def test_a_mistake_at_every_turn_is_told(self):
        """Only the log knew of it, for ever."""
        self._stop_a_plate(silent=True)
        self.device.silent = False
        with self._a_mistake_in_the_program():
            for minute in range(10, 40, 5):
                self._round_after(minute)
            self.assertFalse(self._to_dos())
            self.assertTrue(self.camera.plates_failing_since)
            for minute in range(41, 60, 5):
                self._round_after(minute)

        self.assertEqual(self._to_dos().user_id, self.person)
        self.assertIn("server log", self._to_dos().note)

        self._round_after(70)
        self.assertFalse(self.camera.plates_failing_since)
        self.assertFalse(self.device.plates)

    def test_a_refusal_after_a_mistake_is_told_as_well(self):
        """The error is put right and the camera refuses the same changes: that
        is another matter for another person."""
        self._stop_a_plate(silent=True)
        self.device.silent = False
        with self._a_mistake_in_the_program():
            for minute in (2, 33):
                self._round_after(minute)
        self.assertIn("server log", self._to_dos().note)
        self._to_dos().action_done()

        self.device.refuses = True
        self._round_after(40)
        self.assertIn("refuses", self._to_dos().note)

        self._to_dos().action_done()
        for hour in range(1, 60):
            self._round_after(hour * 60 + 41)
        self.assertFalse(self._to_dos(), "of one reason once")

    def test_a_single_mistake_is_not_told(self):
        self._stop_a_plate(silent=True)
        self.device.silent = False
        with self._a_mistake_in_the_program():
            self._round_after(29)

        self._round_after(31)

        self.assertFalse(self._to_dos())
        self.assertFalse(self.device.plates)

    def test_a_mistake_that_cannot_even_be_noted_does_not_stop_the_round(self):
        other = self._new_camera("192.0.2.12")
        self._stop_a_plate(silent=True)
        self.devices["192.0.2.12"].silent = True
        self._let_in("CB2002BB", other)
        self.device.silent = self.devices["192.0.2.12"].silent = False
        cameras = type(self.camera)
        write = cameras.write

        def refuse(camera, vals):
            if "plates_failing_since" in vals:
                raise ValueError("odd")
            return write(camera, vals)

        real = cameras._plates_to_hold

        def broken(camera, *args, **kwargs):
            if camera == self.camera:
                raise ValueError("odd")
            return real(camera, *args, **kwargs)

        with (
            patch.object(cameras, "_plates_to_hold", broken),
            patch.object(cameras, "write", refuse),
        ):
            self._round_after(10)

        self.assertIn("CB2002BB", self.devices["192.0.2.12"].plates)

    def test_a_mistake_in_telling_does_not_take_back_what_was_sent(self):
        self._stop_a_plate(refuses=True)
        other = self._new_camera("192.0.2.12")
        other.message_subscribe(self.person.partner_id.ids)
        self.devices["192.0.2.12"].refuses = True
        self._let_in("CB2002BB", other)
        self.devices["192.0.2.12"].refuses = ()
        schedule = type(self.camera).activity_schedule

        def broken(camera, *args, **kwargs):
            if camera == self.camera:
                raise ValueError("odd")
            return schedule(camera, *args, **kwargs)

        with patch.object(type(self.camera), "activity_schedule", broken):
            self._round_after(62)
        self.assertFalse(other.plates_waiting_count)
        self.assertFalse(self._to_dos())

        self._round_after(63)
        self.assertTrue(self._to_dos(), "nobody was told, so it is tried again")

    # Another matter --------------------------------------------------------

    def test_a_to_do_of_the_person_himself_does_not_silence_the_warning(self):
        self.camera.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=self.person.id,
            summary="Clean the lens",
        )
        self._stop_a_plate(silent=True)

        self._round_after(31)

        self.assertEqual(len(self._to_dos()), 2)
        self.assertIn("does not answer", self._to_dos()[-1].note)

    def test_another_reason_renews_the_warning(self):
        """Silent, then on and refusing: the changes do not go by themselves
        when it answers, so the first warning is not true any more."""
        self._stop_a_plate(silent=True)
        self._round_after(31)
        first = self._to_dos()
        self.assertIn("does not answer", first.note)

        self.device.silent, self.device.refuses = False, True
        self._round_after(40)

        self.assertEqual(self._to_dos(), first)
        self.assertIn("refuses", first.note)
        self.assertNotIn("does not answer", first.note)

    # Nobody ----------------------------------------------------------------

    def _notes(self):
        return self.camera.message_ids.filtered(
            lambda message: "nobody could be told" in (message.body or "")
        )

    def test_with_nobody_to_tell_it_is_written_on_the_camera(self):
        """And whoever begins to look after the camera is told then."""
        self.camera.message_unsubscribe(self.person.partner_id.ids)
        nobodys = self.env["res.company"].create({"name": "Nobody's"})
        self.camera.company_id = nobodys
        self._stop_a_plate(silent=True)

        logger = "odoo.addons.polimex_ip_cam.models.cctv_camera"
        with self.assertLogs(logger, "WARNING") as logs:
            self._round_after(31)
        self.assertIn("nobody", "".join(logs.output))
        self.assertFalse(self._to_dos())
        self.assertFalse(self.camera.plates_silence_told)
        self.assertEqual(len(self._notes()), 1)

        for minute in (37, 45, 600):
            self._round_after(minute)
        self.assertEqual(len(self._notes()), 1, "a note every minute")
        self._round_after(32 + 24 * 60)
        self.assertEqual(len(self._notes()), 2)

        manager = self._somebody(
            "new_manager",
            "polimex_ip_cam.group_cctv_manager",
            company_id=nobodys.id,
            company_ids=[Command.set(nobodys.ids)],
        )
        self._round_after(40 + 24 * 60)
        self.assertEqual(self._to_dos().user_id, manager)
        self.assertTrue(self.camera.plates_silence_told)
        self.assertEqual(len(self._notes()), 2)
        self.assertFalse(self.camera.plates_nobody_told_on)

    def test_a_refusal_with_nobody_to_tell_waits_for_somebody(self):
        self.camera.message_unsubscribe(self.person.partner_id.ids)
        self.camera.company_id = self.env["res.company"].create({"name": "Nobody's"})
        self._stop_a_plate(refuses=True)
        self._round_after(31)
        self.assertEqual(len(self._notes()), 1)

        self.camera.company_id = self.env.company
        self.camera.message_subscribe(self.person.partner_id.ids)
        self._round_after(32)

        self.assertEqual(self._to_dos().user_id, self.person)

    def test_a_follower_who_may_not_open_the_camera_is_not_the_one_to_tell(self):
        """He follows it, but the warning leads him nowhere; the managers can
        do something."""
        self.camera.message_unsubscribe(self.person.partner_id.ids)
        stranger = self._somebody("only_an_employee", "base.group_user")
        self.camera.message_subscribe(stranger.partner_id.ids)
        manager = self._somebody("manager", "polimex_ip_cam.group_cctv_manager")
        self._stop_a_plate(silent=True)

        self._round_after(31)

        self.assertIn(manager, self._to_dos().user_id)
        self.assertNotIn(stranger, self._to_dos().user_id)
