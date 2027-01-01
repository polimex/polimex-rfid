# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A plate whose access was taken away is not let in again by an order decided
before that, and one order that does not get through does not hold the others."""

from collections import Counter
from datetime import timedelta
from functools import partial
from itertools import product
from unittest.mock import patch

import requests
from freezegun import freeze_time
from psycopg2.errors import SerializationFailure

from odoo.tests.common import tagged

from odoo.addons.polimex_ip_cam.helpers.camera_api import HikvisionCamera
from odoo.addons.polimex_ip_cam.models import cctv_camera_command

from .fake_camera import (
    LOST,
    Answer,
    FakeCamera,
    TwoPeopleCase,
    WaitingCase,
    allow_plates,
)


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestNoOldOrderWins(WaitingCase):
    def test_an_order_decided_before_the_stop_does_not_let_the_plate_in(self):
        """The halves of a refused list and the plates of a reload are written
        after the stop, but were decided before it."""
        for stop_is_waiting in (True, False):
            with self.subTest(stop_is_waiting=stop_is_waiting):
                number = "CB100%dAA" % stop_is_waiting
                rel = self._let_in(number)
                rel.with_context(no_hardware_commands=True).unlink()
                if stop_is_waiting:
                    self._order("remove_plate", number)
                self.device.asked.clear()

                with self._saved():
                    self._order("add_plate", number)

                self.assertFalse(self.device.plates)
                self.assertEqual(self.device.asked, [("remove", number)])
                self.assertFalse(self.camera.plates_waiting_count)

    def test_an_order_decided_before_the_access_does_not_take_it_away(self):
        self._let_in()

        with self._saved():
            self._order("remove_plate", "CB1001AA")

        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    def test_a_new_order_goes_as_it_holds_and_not_as_it_was_written(self):
        """A term that was changed without a word is in the first sending."""
        rel = self._on_list(self._card("CB1001AA"))
        rel.card_id.with_context(no_hardware_commands=True).write(
            {"deactivate_on": self.start + timedelta(days=9)}
        )
        self._save()

        self.assertNotEqual(
            self.device.plates["CB1001AA"]["effectiveTime"], "2099-12-31T23:59:59"
        )

    def test_a_plate_reported_lost_is_taken_off_until_it_is_found(self):
        rel = self._let_in()
        with self._saved():
            rel.card_id.action_report_lost()
        self.assertFalse(self.device.plates)

        with self._saved():
            rel.card_id.action_found()
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    # One order does not hold the others ------------------------------------

    def _lose_lists(self, how=None):
        """The camera does not manage a list of plates, one plate it does."""

        def lose(what, plates):
            if len(plates) > 1:
                raise how or LOST["no answer in time"]

        self.device.meanwhile = lose

    def test_a_list_the_camera_does_not_manage_does_not_hold_a_stop(self):
        rel = self._let_in("CB9009AA")
        numbers = ["CB100%dAA" % number for number in range(4)]
        self._lose_lists()
        with self._saved():
            self._send_list(numbers)
        with self._saved():
            self._on_list(self._card("CB8008AA"))
            rel.unlink()
        self.assertIn("CB9009AA", self.device.plates)
        self.device.asked.clear()

        self._round_after(2)

        self.assertEqual(
            self.device.asked[:2], [("remove", "CB9009AA"), ("add", "CB8008AA")]
        )
        self.assertEqual(set(self.device.plates), {"CB8008AA"})

        # Lost for the second time it goes on in halves, to its end.
        for minute in range(3, 40):
            self._round_after(minute)
        self.assertEqual(set(self.device.plates), {"CB8008AA", *numbers})
        self.assertFalse(self.camera.plates_waiting_count)
        self.assertFalse(self.camera.plates_silent_since)

    def test_every_lost_answer_counts_as_one(self):
        for number, (name, how) in enumerate(LOST.items()):
            with self.subTest(name):
                self._lose_lists(how)
                with self._saved():
                    order = self._send_list(
                        ["CB1%d01AA" % number, "CB1%d02AA" % number]
                    )
                self.assertTrue(self.camera.plates_silent_since)
                self.assertEqual((order.retry_count, order.set_back), (0, True))
                self.assertIn("did not answer", order.response_data)

                self._round_after(2)
                halves = self._commands() - order
                self.assertEqual(len(halves), 2)
                self.assertEqual(halves.mapped("set_back"), [True, True])
                self.assertFalse(order.waiting_since)

                self.device.meanwhile = lambda what, plates: None
                self._round_after(8)
                self.assertFalse(self.camera.plates_waiting_count)
                self._commands().unlink()

    def test_a_request_that_cannot_be_made_is_no_silence(self):
        """The camera was not asked at all, so nobody is sent to look at its
        power and network; what is wrong is written on the command."""

        def odd(what, plates):
            raise requests.exceptions.InvalidURL("odd address")

        self.device.meanwhile = odd
        for command_type in ("add_plate", "remove_plate"):
            with self.subTest(command_type):
                self.camera.plates_next_try = False
                number = "CB1%s1AA" % len(command_type)
                if command_type == "add_plate":
                    allow_plates(self.camera, number)
                with self._saved():
                    order = self._order(command_type, number)
                self.assertFalse(self.camera.plates_silent_since)
                self.assertTrue(self.camera.plates_failing_since)
                self.assertEqual((order.state, order.retry_count), ("error", 0))
                self.assertIn("odd address", order.plates_answer)
                self.assertNotIn("did not answer", order.plates_answer)

    def test_one_plate_that_cannot_be_asked_about_does_not_keep_the_others(self):
        self.device.plates = {"CB1001AA": {}, "CB1002AA": {}}

        def odd(what, plates):
            if "CB1001AA" in plates:
                raise requests.exceptions.InvalidURL("odd address")

        self.device.meanwhile = odd
        self._order("remove_plate", "CB1001AA", "CB1002AA")
        self.env.cr.postcommit.clear()

        self._round()

        self.assertEqual(
            self.device.asked[:2], [("remove", "CB1001AA"), ("remove", "CB1002AA")]
        )
        self.assertEqual(set(self.device.plates), {"CB1001AA"})

    def test_a_list_lost_once_is_not_cut(self):
        self._lose_lists()
        with self._saved():
            order = self._send_list(["CB1001AA", "CB1002AA"])
        self.assertTrue(order.set_back)
        self.device.meanwhile = lambda what, plates: None

        self._round_after(2)

        self.assertEqual(self._commands(), order)
        self.assertEqual((order.state, order.set_back), ("done", False))

    def test_a_camera_that_is_off_cuts_no_list(self):
        """It says nothing about the list: after a weekend it is sent whole and
        in its turn."""
        self.device.silent = True
        with self._saved():
            order = self._send_list(["CB1001AA", "CB1002AA"])
        for minute in range(2, 60, 6):
            self._round_after(minute)
        self.assertEqual(self._commands(), order)
        self.assertFalse(order.set_back)

    def test_a_plate_the_camera_never_answers_about_is_told(self):
        """The others get through, so the camera is not silent; this one is
        nevertheless not in it."""

        def lose(what, plates):
            if "CB1001AA" in plates:
                raise LOST["no answer in time"]

        self.device.meanwhile = lose
        self._let_in()
        for minute in range(2, 60, 4):
            with freeze_time(self.start + timedelta(minutes=minute)):
                self._on_list(self._card("CB20%02dBB" % minute))
            self.env.cr.postcommit.clear()
            self._round_after(minute)
            if minute < 30:
                self.assertFalse(self.camera.activity_ids)
        self.assertGreater(len(self.device.plates), 10)
        self.assertIn("does not answer", self.camera.activity_ids[:1].note)

        self.camera.activity_ids.unlink()
        self._round_after(70)
        self.assertFalse(self.camera.activity_ids, "of one reason once")

    def test_the_older_camera_may_hold_what_it_did_not_answer_about(self):
        """It took the plate and the answer was lost; it refuses a plate it
        holds, so the plate is taken off before it is sent again."""
        camera = self._new_camera("192.0.2.13", legacy=True)
        device = self.devices["192.0.2.13"]

        def take_and_lose(what, plates):
            device.plates.update({plate: {} for plate in plates})
            raise LOST["no answer in time"]

        device.meanwhile = take_and_lose
        self._let_in(camera=camera)
        device.meanwhile = lambda what, plates: None

        self._round_after(2)

        self.assertFalse(camera.plates_waiting_count)
        self.assertEqual(device.plates["CB1001AA"]["listType"], "0")

    # A camera that is still starting ---------------------------------------

    def _older_camera_with_a_stop(self, number):
        address = "192.0.2.%d" % number
        camera = self._new_camera(address, legacy=True)
        rel = self._let_in("CB60%dAA" % number, camera)
        return camera, self.devices[address], rel

    def test_a_stop_goes_in_a_minute_when_the_older_camera_is_still_starting(self):
        """Nobody knows yet which list it has: the wrong one is not asked, and
        that it does not know the wrong one is no refusal of the plate."""

        def no_answer(what, plates):
            if what == "probe":
                raise requests.exceptions.ConnectTimeout("timed out")

        for number, probe in enumerate(
            (
                no_answer,
                lambda what, plates: what == "probe" and Answer(503, "starting"),
                lambda what, plates: what == "probe"
                and Answer(403, "<a><subStatusCode>deviceBusy</subStatusCode></a>"),
            ),
            31,
        ):
            with self.subTest(number):
                camera, device, rel = self._older_camera_with_a_stop(number)
                device.asked.clear()
                device.instead = probe
                with self._saved():
                    rel.unlink()
                command = self._commands(camera)[-1]
                self.assertFalse(device.asked)
                self.assertFalse(command.retry_count, "no refusal")
                self.assertTrue(camera.plates_silent_since)
                self.assertFalse(command.set_back, "it was not sent to it")

                device.instead = lambda what, plates: None
                self._round_after(2)
                self.assertFalse(device.plates)
                self.assertEqual(command.state, "done")

    #: What a camera says that cannot do it now.
    NOT_NOW = (
        (503, "<html>Service Unavailable</html>"),
        (500, '{"statusCode":3,"statusString":"Device Error"}'),
        (403, '{"statusCode":2,"subStatusCode":"deviceBusy"}'),
        (200, '{"statusCode":2,"statusString":"Device Busy"}'),
    )

    def test_not_now_is_no_refusal(self):
        """A stopped plate is taken off in a minute and not in an hour."""
        for number, (legacy, (code, text)) in enumerate(
            product((False, True), self.NOT_NOW), 41
        ):
            if legacy and code == 200:
                continue  # The older list says so with the code alone.
            with self.subTest(legacy=legacy, code=code):
                address = "192.0.2.%d" % number
                camera = self._new_camera(address, legacy)
                device = self.devices[address]
                rel = self._let_in("CB50%dAA" % number, camera)
                device.instead = lambda what, plates, code=code, text=text: (
                    what != "probe" and Answer(code, text)
                )
                with self._saved():
                    rel.unlink()
                    self._on_list(self._card("CB70%dAA" % number), camera)
                stop, let_in = self._commands(camera)[-2:]
                self.assertFalse(stop.retry_count or let_in.retry_count)
                self.assertTrue(camera.plates_silent_since)
                self.assertIn("not ready", stop.plates_answer)
                self.assertNotIn("did not answer", stop.plates_answer)

                device.instead = lambda what, plates: None
                self._round_after(2)
                self.assertEqual(set(device.plates), {"CB70%dAA" % number})

    def test_the_older_camera_is_not_ready_for_a_new_plate(self):
        camera = self._new_camera("192.0.2.51", legacy=True)
        device = self.devices[camera.ip_address]
        device.instead = lambda what, plates: what == "add" and Answer(503, "busy")
        self._let_in(camera=camera)

        self.assertFalse(self._commands(camera).retry_count, "no refusal")
        self.assertTrue(camera.plates_silent_since)

        device.instead = lambda what, plates: None
        self._round_after(2)
        self.assertEqual(set(device.plates), {"CB1001AA"})

    def test_the_older_camera_refuses_to_take_a_plate_off(self):
        camera, device, rel = self._older_camera_with_a_stop(52)
        device.refuses = True
        with self._saved():
            rel.unlink()

        stop = self._commands(camera)[-1]
        self.assertEqual((stop.state, stop.retry_count), ("error", 1))
        self.assertFalse(camera.plates_silent_since, "it answered")

    def test_a_plate_is_not_taken_off_because_the_camera_is_busy(self):
        """It is let in as before until the camera takes the change."""
        rel = self._let_in()
        self.device.asked.clear()
        self.device.instead = lambda what, plates: what == "add" and Answer(503, "")
        with self._saved():
            rel.card_id.deactivate_on = self.start + timedelta(days=9)

        self.assertEqual(self.device.asked, [("add", "CB1001AA")])
        self.assertIn("CB1001AA", self.device.plates)

    def test_a_plate_the_camera_trips_over_does_not_hold_the_others(self):
        self.device.instead = lambda what, plates: (
            "CB1002AA" in plates and Answer(500, "internal error")
        )
        numbers = ["CB100%dAA" % number for number in range(1, 5)]
        with self._saved():
            self._send_list(numbers)
        for minute in range(2, 60, 6):
            self._round_after(minute)

        self.assertEqual(set(self.device.plates), {*numbers} - {"CB1002AA"})

    def test_a_stopped_plate_is_still_first_when_the_camera_has_started(self):
        """The camera said "not now" of itself, not of this plate."""
        self.device.plates = {"CB1001AA": {}}
        self.device.instead = lambda what, plates: (
            what != "probe" and Answer(503, "starting")
        )
        with self._saved():
            self._order("remove_plate", "CB1001AA")
        with self._saved():
            self._send_list(["CB1002AA"])
        self._round_after(2)
        self.device.instead = lambda what, plates: None
        self.device.asked.clear()

        self._round_after(5)

        self.assertEqual(
            self.device.asked, [("remove", "CB1001AA"), ("add", "CB1002AA")]
        )

    def test_a_stopped_plate_it_never_has_time_for_does_not_hold_the_others(self):
        self.device.plates = {"CB1001AA": {}}
        self.device.instead = lambda what, plates: (
            "CB1001AA" in plates and Answer(503, "busy")
        )
        with self._saved():
            self._order("remove_plate", "CB1001AA")
        with self._saved():
            self._send_list(["CB1002AA"])
        for minute in range(1, 9):
            self._round_after(minute)
        self.assertNotIn("CB1002AA", self.device.plates)

        for minute in range(9, 25):
            self._round_after(minute)
        self.assertIn("CB1002AA", self.device.plates)

    # An error in the program ------------------------------------------------

    def test_what_breaks_after_it_was_sent_does_not_hold_the_others(self):
        Commands = type(self.Command)
        note = Commands._note_when_again

        def breaks(command, *args):
            if "CB1001AA" in command.request_data:
                raise ValueError("cannot be written")
            return note(command, *args)

        self.device.plates = {"CB1001AA": {}, "CB1002AA": {}}
        with patch.object(Commands, "_note_when_again", breaks):
            with self._saved():
                self._order("remove_plate", "CB1001AA")
            with self._saved():
                self._order("remove_plate", "CB1002AA")
            self._round_after(2)

        self.assertNotIn("CB1002AA", self.device.plates)
        self.assertEqual(self._commands()[-1].state, "done")

    def test_an_answer_with_a_zero_byte_is_kept_without_it(self):
        self.device.instead = lambda what, plates: (
            what == "remove" and Answer(400, "bad\0 words")
        )
        with self._saved():
            order = self._order("remove_plate", "CB1001AA")

        self.assertEqual((order.state, order.retry_count), ("error", 1))
        self.assertIn("bad words", order.plates_answer)

    @staticmethod
    def _busy_at(moment, times, what, plates):
        """Busy only this time: ("add" | "remove", which one in a row)."""
        times[what] += 1
        return (what, times[what]) == moment and Answer(503, "busy")

    def test_taken_off_and_then_not_ready_is_written(self):
        """The camera took a plate off to change it and has no time for the
        rest: whose plate it is, is not let in meanwhile."""
        for number, busy_at in enumerate((("remove", 2), ("add", 2)), 71):
            with self.subTest(busy_at):
                address = "192.0.2.%d" % number
                camera = self._new_camera(address)
                device = self.devices[address]
                plates = ["CB%d01AA" % number, "CB%d02AA" % number]
                device.plates = {plate: {} for plate in plates}
                device.instead = partial(self._busy_at, busy_at, Counter())
                with self._saved():
                    order = self._send_list(plates, camera)
                self.assertNotEqual(set(device.plates), set(plates))
                self.assertTrue(order.taken_off)
                self.assertTrue(camera.plates_silent_since)

                self._round_after(2)
                self.assertEqual(set(device.plates), set(plates))

    def test_an_odd_answer_is_an_answer(self):
        """The camera was asked: it stays a refusal, with its pauses."""
        for number, odd in enumerate(
            (
                requests.exceptions.TooManyRedirects("round and round"),
                requests.exceptions.ContentDecodingError("not what it says"),
            )
        ):
            with self.subTest(str(odd)):

                def answer(what, plates, odd=odd):
                    if what == "add":
                        raise odd

                self.device.instead = answer
                with self._saved():
                    order = self._send_list(["CB30%dAA" % number])
                self.assertEqual(order.retry_count, 1)
                self.assertFalse(self.camera.plates_failing_since)

    # An address that cannot be asked ----------------------------------------

    def test_a_mistyped_address_is_no_refusal_and_goes_when_corrected(self):
        """Nothing was asked: neither the plate nor the camera is to blame."""
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                address = "192.0.2.6%d" % legacy
                camera = self._new_camera(address, legacy)
                rel = self._let_in("CB400%dAA" % legacy, camera)
                camera.ip_address = "192.168..10"
                with self._saved():
                    rel.unlink()
                for hour in range(1, 9):
                    self._round_after(hour * 60)
                command = self._commands(camera)[-1]
                self.assertEqual((command.state, command.retry_count), ("error", 0))
                self.assertIn("192.168..10", command.plates_answer)
                self.assertIn("192.168..10", camera.plates_reason)
                self.assertTrue(camera.plates_failing_since)
                self.assertFalse(camera.plates_silent_since)

                camera.ip_address = address
                self._round_after(9 * 60)
                self.assertFalse(self.devices[address].plates)
                self.assertFalse(camera.plates_failing_since or camera.plates_reason)

    def test_a_mistyped_address_does_not_fill_the_log(self):
        self.camera.ip_address = "192.168..10"
        log = "odoo.addons.polimex_ip_cam.helpers.camera_api"
        with self.assertLogs(log, "WARNING") as said:
            with self._saved():
                self._order("remove_plate", "CB1001AA")
            for minute in range(1, 61):
                self._round_after(minute)

        # Every minute would be four times as many.
        self.assertLess(len(said.records), 40)
        self.assertEqual({record.levelname for record in said.records}, {"WARNING"})
        self.assertFalse(any(record.exc_info for record in said.records))

    def test_only_of_the_address_is_said_that_it_is_the_address(self):
        """A name the client cannot send is an error to look for in the log."""

        def odd(what, plates):
            "Иван".encode("latin-1")

        self.device.meanwhile = odd
        with self._saved():
            order = self._order("remove_plate", "CB1001AA")

        self.assertTrue(self.camera.plates_failing_since)
        self.assertFalse(self.camera.plates_reason)
        self.assertIn("latin-1", order.plates_answer)

    # A plate that was taken off --------------------------------------------

    def _change_and_lose(self, lost_add, legacy=False, address="192.0.2.14"):
        """A new term: the camera takes the plate off, and the answer to the
        given request to add it is cut."""
        camera = self._new_camera(address, legacy)
        device = self.devices[address]
        rel = self._let_in("CB700%dAA" % lost_add, camera)
        device.refuses = (rel.card_id.number,)
        adds = []

        def lose(what, plates):
            adds.extend(plates if what == "add" else ())
            if len(adds) == lost_add:
                raise LOST["cut in the middle"]

        device.meanwhile = lose
        with self._saved():
            rel.card_id.deactivate_on = self.start + timedelta(days=9)
        device.meanwhile = lambda what, plates: None
        self.assertFalse(device.plates)
        return camera, device

    def test_a_plate_taken_off_whose_answer_is_lost_is_soon_back(self):
        """The person is not let in meanwhile; it is written that the plate is
        off and it does not wait an hour as a refusal does."""
        for number, (lost_add, legacy) in enumerate(
            ((2, False), (3, False), (1, True)), 21
        ):
            with self.subTest(lost_add=lost_add, legacy=legacy):
                camera, device = self._change_and_lose(
                    lost_add, legacy, "192.0.2.%d" % number
                )
                command = self._commands(camera)[-1]
                self.assertTrue(command.taken_off)
                self.assertFalse(command.retry_count)
                self.assertTrue(camera.plates_silent_since)

                # Refused at first, and taken a minute later.
                self._round_after(2)
                self.assertEqual(command.retry_count, 1)
                device.refuses = ()
                self._round_after(4)
                self.assertTrue(device.plates, "the person waits for an hour")
                self.assertFalse(command.taken_off, "it is in the camera again")

    def test_a_lost_answer_to_taking_off_is_no_refusal(self):
        """Nobody knows whether the plate is off: asked again in a minute."""
        rel = self._let_in()
        self.device.refuses = ("CB1001AA",)

        def lose(what, plates):
            if what == "remove":
                self.device.plates.clear()
                raise LOST["no answer in time"]

        self.device.meanwhile = lose
        with self._saved():
            rel.card_id.deactivate_on = self.start + timedelta(days=9)
        self.assertTrue(self.camera.plates_silent_since)
        self.assertFalse(self._commands()[-1].retry_count)

        self.device.refuses = ()
        self.device.meanwhile = lambda what, plates: None
        self._round_after(2)
        self.assertIn("CB1001AA", self.device.plates)

    # A mistake of the program ----------------------------------------------

    def test_a_mistake_in_sending_is_no_refusal_and_holds_nobody(self):
        """The camera is not blamed, the sending does not come to an end, and
        the plates after it go."""
        real = HikvisionCamera.add_plate_to_list

        def broken(api_, entries):
            if entries[0]["plateNum"] == "CB1001AA":
                raise ValueError("odd")
            return real(api_, entries)

        with patch.object(HikvisionCamera, "add_plate_to_list", broken):
            self._on_list(self._card("CB1001AA"))
            self._on_list(self._card("CB1002AA"))
            self.env.cr.postcommit.clear()
            self._round()
            command = self._commands()[0]
            self.assertEqual((command.state, command.retry_count), ("error", 0))
            since = self.camera.plates_failing_since
            self.assertTrue(since)
            self.assertFalse(self.camera.plates_silent_since)
            self.assertFalse(self.device.asked, "the rest waits for the next round")

            for minute in range(1, 29):
                self._round_after(minute)
            self.assertEqual(set(self.device.plates), {"CB1002AA"})
            self.assertEqual(self.camera.plates_failing_since, since)
            self.assertFalse(self.camera.activity_ids)
            for hour in range(1, 60):
                self._round_after(hour * 60)
            self.assertIn("server log", self.camera.activity_ids[:1].note)
            self.assertFalse(command.retry_count)

        self._round_after(61 * 60)
        self.assertIn("CB1001AA", self.device.plates)
        self.assertFalse(self.camera.plates_failing_since)

    def test_two_transactions_at_once_are_no_mistake(self):
        with patch.object(
            HikvisionCamera, "add_plate_to_list", side_effect=SerializationFailure()
        ):
            self._let_in()
        command = self._commands()
        self.assertFalse(self.camera.plates_failing_since)
        self.assertEqual((command.state, command.retry_count), ("new", 0))

        self._round_after(1)
        self.assertIn("CB1001AA", self.device.plates)

    def test_a_mistake_after_a_wrong_address_does_not_blame_the_address(self):
        self.camera.ip_address = "192.168..10"
        self._let_in()
        self.assertTrue(self.camera.plates_reason)
        self.camera.ip_address = "192.0.2.11"

        with patch.object(
            HikvisionCamera, "add_plate_to_list", side_effect=ValueError("odd")
        ):
            self._round_after(1)

        self.assertTrue(self.camera.plates_failing_since)
        self.assertFalse(self.camera.plates_reason)

    def test_an_answer_of_an_unknown_kind_is_a_refusal(self):
        """Success, but not in the words of the camera: a list, a number."""
        for text in ("[]", "1", "null", "not json"):
            with (
                self.subTest(text),
                patch.object(
                    FakeCamera, "_add", lambda *_args, text=text: Answer(text=text)
                ),
                self._saved(),
            ):
                command = self._send_list(["CB%dAA" % (1000 + len(text))])
            self.assertEqual((command.state, command.retry_count), ("error", 1))
            self.assertFalse(self.camera.plates_failing_since)
            command.unlink()


@tagged("post_install", "-at_install", "polimex_ip_cam", "ipcam_plates")
class TestTwoPeopleAtOnce(TwoPeopleCase):
    """Two real transactions: a person stops a card while the camera is busy
    with what another one asked for. Saved for real and taken away after."""

    def _stop_during(self, moment):
        """The card is stopped, and what follows its saving happens, once,
        while the camera is at this."""
        done = []

        def stop(what, plates):
            if what == moment and not done:
                done.append(what)
                with self._another() as env:
                    env["hr.rfid.card"].browse(self.stopped_id).active = False
                self.device.asked.append(("stopped", "CB1001AA"))

        self.device.meanwhile = stop
        return done

    def test_a_card_stopped_while_the_list_is_read_stays_out(self):
        with self._another() as env:
            env["cctv.camera"].browse(self.camera_id).action_reload_whitelist()
        self.assertIn("CB1001AA", self.device.plates)
        stopped = self._stop_during("read")

        with self._another() as env:
            env["cctv.camera"].browse(self.camera_id).action_reload_whitelist()

        self.assertTrue(stopped)
        self.assertEqual(set(self.device.plates), {"CB1002AA", "CB1003AA", "CB1004AA"})
        asked = self.device.asked
        since = asked[asked.index(("stopped", "CB1001AA")) :]
        self.assertNotIn(("add", "CB1001AA"), since)

    def test_a_card_stopped_while_a_list_is_refused_is_not_in_its_halves(self):
        self.device.refuses = ("CB1002AA",)
        stopped = self._stop_during("add")

        with (
            patch.object(cctv_camera_command, "PLATE_COMMANDS_PER_TURN", 1),
            self._another() as env,
        ):
            env["cctv.camera"].browse(self.camera_id).action_reload_whitelist()

        self.assertTrue(stopped)
        self.assertEqual(set(self.device.plates), {"CB1003AA", "CB1004AA"})
        # The list itself was on its way; after it nobody puts the plate back.
        about = [what for what, plate in self.device.asked if plate == "CB1001AA"]
        self.assertEqual(about[-1], "remove")
