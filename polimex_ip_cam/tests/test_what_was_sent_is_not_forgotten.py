# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A camera reports itself every half a minute, also while it is sent plates.
Neither may undo the other: what was sent stays sent, and the camera was heard."""

import json
from contextlib import contextmanager
from datetime import timedelta
from functools import partial
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import ConcurrencyError
from odoo.service.model import retrying
from odoo.tests.common import tagged

from odoo.addons.polimex_ip_cam.models.cctv_camera_command import SENT_BY_THE_CALLER

from .fake_camera import LOST, NOT_ACCEPTED, Answer, TwoPeopleCase

NUMBERS = ("CB1001AA", "CB1002AA", "CB1003AA", "CB1004AA")


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestTheCameraReportsMeanwhile(TwoPeopleCase):
    def setUp(self):
        super().setUp()
        self.now = fields.Datetime.now()
        self.reports = 0

    def _report(self, *_what):
        """The camera reports itself, as its heartbeat does."""
        self.reports += 1
        with self._another() as env:
            env["cctv.camera"].browse(self.camera_id).last_heart_beat = (
                self.now + timedelta(seconds=self.reports)
            )

    def _was_silent_for(self, minutes):
        with self._another() as env:
            env["cctv.camera"].browse(self.camera_id).write(
                {
                    "plates_silent_since": self.now - timedelta(minutes=minutes),
                    "plates_next_try": self.now - timedelta(seconds=1),
                }
            )

    def _wait(self, *lists):
        """An order for each list of plates waits; nobody sends it yet."""
        with self._another() as env:
            Orders = env["cctv.camera.command"].with_context(**{SENT_BY_THE_CALLER: 1})
            Orders.create(
                [
                    {
                        "camera_id": self.camera_id,
                        "command_type": "add_plate",
                        "request_data": json.dumps(
                            [{"plateNum": number, "listType": "0"} for number in plates]
                        ),
                        "waiting_since": self.now - timedelta(minutes=40),
                    }
                    for plates in lists
                ]
            )

    def _job(self):
        with self._another() as env:
            if env["cctv.camera.command"].search_count(
                [("waiting_since", "!=", False), ("camera_id", "!=", self.camera_id)],
                limit=1,
            ):
                self.skipTest("Plates of other cameras wait in this database.")
            env.ref(
                "polimex_ip_cam.ir_cron_send_waiting_plates"
            ).method_direct_trigger()

    def _send_now(self):
        with self._another() as env:
            env["cctv.camera"].browse(self.camera_id).action_send_waiting_plates()

    @contextmanager
    def _after(self):
        """The camera and its commands as they are saved."""
        with self._another() as env:
            camera = env["cctv.camera"].browse(self.camera_id)
            commands = env["cctv.camera.command"].search(
                [("camera_id", "=", self.camera_id)], order="id"
            )
            yield camera, commands

    def _heard(self, camera):
        self.assertTrue(self.reports)
        self.assertEqual(
            camera.last_heart_beat, self.now + timedelta(seconds=self.reports)
        )

    # The camera is back ----------------------------------------------------

    def _all_is_sent_once(self):
        with self._after() as (camera, commands):
            self.assertEqual(commands.mapped("state"), ["done"] * 3)
            self.assertFalse(any(commands.mapped("waiting_since")))
            self.assertFalse(camera.plates_silent_since)
            self.assertFalse(camera.plates_failing_since)
            self.assertFalse(camera.activity_ids, "it answers, so nobody is told")
            self._heard(camera)
        self.assertEqual(self.device.asked, [("add", number) for number in NUMBERS[:3]])

    def test_the_job_sends_every_plate_once(self):
        self._was_silent_for(40)
        self._wait(*([number] for number in NUMBERS[:3]))
        self.device.meanwhile = self._report

        self._job()

        self._all_is_sent_once()

    def test_send_now_sends_every_plate_once(self):
        self._was_silent_for(40)
        self._wait(*([number] for number in NUMBERS[:3]))
        self.device.meanwhile = self._report

        self._send_now()

        self._all_is_sent_once()

    def test_send_now_that_odoo_repeats_sends_every_plate_once(self):
        """Two people press at once: Odoo runs the second request again."""
        self._was_silent_for(40)
        self._wait(*([number] for number in NUMBERS[:3]))
        self.device.meanwhile = self._report
        pressed = []

        def press(camera):
            camera.action_send_waiting_plates()
            pressed.append(True)
            if len(pressed) == 1:
                raise ConcurrencyError("somebody else pressed as well")

        with self._another() as env, patch("odoo.service.model.time.sleep"):
            retrying(partial(press, env["cctv.camera"].browse(self.camera_id)), env)

        self.assertEqual(len(pressed), 2)
        self._all_is_sent_once()

    # It reports itself and does not answer about the list ------------------

    def test_a_list_it_does_not_answer_about_is_set_back_and_cut(self):
        self._wait(NUMBERS)

        def lose(what, plates):
            self._report()
            if len(plates) > 1:
                raise LOST["no answer in time"]

        self.device.meanwhile = lose

        self._send_now()
        with self._after() as (camera, commands):
            self.assertTrue(commands.set_back)
            self.assertTrue(camera.plates_silent_since)
            self.assertTrue(camera.plates_next_try)
            self._heard(camera)

        self._send_now()
        with self._after() as (camera, commands):
            whole, *halves = commands
            self.assertFalse(whole.waiting_since)
            self.assertEqual(len(halves), 2)
            self.assertTrue(all(half.waiting_since for half in halves))
            self._heard(camera)

    def test_a_first_silence_is_noted_beside_a_report(self):
        self._wait([NUMBERS[0]])

        def silent(what, plates):
            self._report()
            raise LOST["hung up"]

        self.device.meanwhile = silent

        self._job()

        with self._after() as (camera, commands):
            self.assertTrue(camera.plates_silent_since)
            self.assertFalse(camera.plates_failing_since, "no error of the program")
            self.assertEqual((commands.state, commands.retry_count), ("error", 0))
            self._heard(camera)

    # What the turn learns of the camera ------------------------------------

    def test_the_form_of_the_record_it_takes_is_kept(self):
        with self._another() as env:
            other_card = env["hr.rfid.card"].with_context(no_hardware_commands=True)
            holder = env["hr.rfid.card"].browse(self.stopped_id).contact_id
            other_card = other_card.create(
                {
                    "number": "0000012345",
                    "contact_id": holder.id,
                    "company_id": env.company.id,
                    "card_type": env.ref("hr_rfid.hr_rfid_card_type_def").id,
                }
            )
            self.made["hr.rfid.card"].append(other_card.id)
        self._wait([NUMBERS[0]], [NUMBERS[1]])
        self.device.meanwhile = self._report
        real, records = self.device._add, []

        def without_a_card(plates):
            records.extend(plates.values())
            if any(record["cardNo"] for record in plates.values()):
                return Answer(400, NOT_ACCEPTED)
            return real(plates)

        self.device._add = without_a_card

        self._job()

        with self._after() as (camera, commands):
            self.assertEqual(commands.mapped("state"), ["done", "done"])
            self.assertEqual(camera.lp_record_shape, "no_card")
            notes = camera.message_ids.filtered(lambda m: "part of the" in m.body)
            self.assertEqual(len(notes), 1)
            self._heard(camera)
        second = [record for record in records if record["id"] == NUMBERS[1]]
        self.assertEqual(len(second), 1, "refused again what is known to be refused")

    def test_a_note_and_a_report_at_the_same_moment_both_stay(self):
        self._was_silent_for(40)
        self._wait([NUMBERS[0]])
        Camera = type(self.env["cctv.camera"])
        note = Camera._note_plates_answer

        def beside_a_report(camera):
            self.assertTrue(camera.plates_silent_since)
            if not self.reports:
                self._report()
            return note(camera)

        with patch.object(Camera, "_note_plates_answer", beside_a_report):
            self._job()

        with self._after() as (camera, commands):
            self.assertEqual(commands.state, "done")
            self.assertFalse(camera.plates_silent_since)
            self._heard(camera)

    def test_a_note_that_never_gets_through_forgets_nothing_that_was_sent(self):
        self._was_silent_for(4)
        self._wait([NUMBERS[0]], [NUMBERS[1]])
        Camera = type(self.env["cctv.camera"])
        note = Camera._note_plates_answer

        def beside_a_report(camera):
            self.assertTrue(camera.plates_silent_since)
            self._report()
            return note(camera)

        with patch.object(Camera, "_note_plates_answer", beside_a_report):
            self._job()

        with self._after() as (camera, commands):
            self.assertEqual(commands.mapped("state"), ["done", "done"])
            self.assertFalse(camera.plates_failing_since)
            self._heard(camera)

    def test_who_is_told_is_told_once_beside_a_report(self):
        self._was_silent_for(40)
        with self._another() as env:
            camera = env["cctv.camera"].browse(self.camera_id)
            camera.message_subscribe(env.ref("base.user_admin").partner_id.ids)
        self._wait([NUMBERS[0]])
        self.device.silent = True
        Camera = type(self.env["cctv.camera"])
        tell = Camera._tell_of_the_plates

        def beside_a_report(camera, in_words):
            if not self.reports:
                self._report()
            return tell(camera, in_words)

        with patch.object(Camera, "_tell_of_the_plates", beside_a_report):
            self._job()

        with self._after() as (camera, _commands):
            self.assertTrue(camera.plates_silence_told)
            self.assertEqual(len(camera.activity_ids), 1)
            self._heard(camera)

    # The commands themselves -----------------------------------------------

    def test_what_was_sent_stays_when_the_process_is_killed(self):
        self._wait(*([number] for number in NUMBERS[:3]))

        def killed(what, plates):
            if plates == [NUMBERS[2]]:
                raise KeyboardInterrupt()

        self.device.meanwhile = killed
        with self.assertRaises(KeyboardInterrupt):
            self._send_now()

        with self._after() as (_camera, commands):
            self.assertEqual(commands.mapped("state"), ["done", "done", "new"])
            self.assertTrue(commands[2].waiting_since)

    def test_a_card_stopped_between_two_commands_of_a_turn_stays_out(self):
        self._wait([NUMBERS[1]], [NUMBERS[0]])
        stopped = []

        def stop(what, plates):
            if not stopped:
                stopped.append(True)
                with self._another() as env:
                    env["hr.rfid.card"].browse(self.stopped_id).active = False

        self.device.meanwhile = stop

        self._job()

        self.assertTrue(stopped)
        self.assertNotIn(("add", NUMBERS[0]), self.device.asked)
        self.assertEqual(set(self.device.plates), {NUMBERS[1]})

    def test_who_comes_second_leaves_the_plates_and_blames_nobody(self):
        """Between looking what waits and taking it somebody else changed it."""
        self._wait([NUMBERS[0]])
        Commands = type(self.env["cctv.camera.command"])
        take = Commands.try_lock_for_update
        changed = []

        def too_late(commands, **kwargs):
            if commands and not changed:
                changed.append(True)
                with self._another() as env:
                    env["cctv.camera.command"].browse(commands.ids).retry_count = 1
            return take(commands, **kwargs)

        with patch.object(Commands, "try_lock_for_update", too_late):
            self._job()

        self.assertTrue(changed)
        self.assertFalse(self.device.asked)
        with self._after() as (camera, commands):
            self.assertFalse(camera.plates_failing_since)
            self.assertTrue(commands.waiting_since)

        self._job()
        self.assertEqual(self.device.asked, [("add", NUMBERS[0])])
