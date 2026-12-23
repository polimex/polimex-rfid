"""An event the module sends again is recorded once.

A module that does not get the answer to its report in time keeps the event in
the controller and sends it again: delivery is "at least once", and telling a
repeat from a new event is the server's part. Measured on a test stand: one
door opening, sent four times while the first report was still being handled,
was counted twice (a card passage already had its own guard, five seconds on
the same card and reader). A repeat is the same event in the same place of the
controller's memory with the same moment; two different passages in one second
are both kept.
"""

from datetime import datetime, timedelta
from unittest.mock import patch

from odoo.tests import tagged

from .test_a_module_reports_and_is_answered import (
    NO_CARD,
    ConversationCase,
)

MOMENT = datetime(2026, 12, 9, 2, 49, 54)
DOOR_OPENED_FROM_THE_SOFTWARE = 31


@tagged("post_install", "-at_install", "rfid", "rfid_conversation")
class TestAnEventSentAgainIsRecordedOnce(ConversationCase):
    def _passages(self):
        return self.UserEvent.search_count([("door_id", "=", self.new_door.id)])

    def _door_openings_logged(self):
        return sum(
            self.SystemEvent.search(
                [
                    ("controller_id", "=", self.new_ctrl.id),
                    ("event_action", "=", str(DOOR_OPENED_FROM_THE_SOFTWARE)),
                ]
            ).mapped("occurrences")
        )

    def _door_opening(self, **changes):
        """The door opening as the module reports it inside JSON-RPC."""
        event = {
            "id": self.new_ctrl.ctrl_id,
            "cmd": "FA",
            "tos": 1,
            "bos": 1,
            "err": 0,
            "event_n": DOOR_OPENED_FROM_THE_SOFTWARE,
            "reader": 1,
            "card": NO_CARD,
            "dt": "0000",
            "date": "12.09.26",
            "time": "04:49:54",
            "day": 3,
        }
        event.update(changes)
        return event

    def test_the_same_door_opening_sent_again_is_logged_once(self):
        before = self._door_openings_logged()
        first = self.event(self.new_ctrl, DOOR_OPENED_FROM_THE_SOFTWARE, when=MOMENT)
        again = self.event(self.new_ctrl, DOOR_OPENED_FROM_THE_SOFTWARE, when=MOMENT)
        self.assertEqual(
            self._door_openings_logged(), before + 1, "one opening, counted once"
        )
        self.assertEqual(first.told.get("status"), 200)
        self.assertEqual(
            again.told.get("status"),
            200,
            "the repeat is accepted, so the module erases it from the controller",
        )

    def test_two_passages_in_the_same_second_are_both_recorded(self):
        before = self._passages()
        self.passage(self.new_ctrl, 1, when=MOMENT)
        self.passage(self.new_ctrl, 2, when=MOMENT)
        self.assertEqual(
            self._passages(),
            before + 2,
            "the way in and the way out in one second are two passages",
        )

    def test_a_badge_held_at_the_reader_is_one_passage_and_is_accepted(self):
        """The same badge at the same reader a second later is not recorded
        again, and the module is told "accepted": refused, it would send the
        event again and stop reporting everything after it."""
        before = self._passages()
        for seconds in (0, 1, 2):
            said = self.passage(
                self.new_ctrl, 1, when=MOMENT + timedelta(seconds=seconds)
            )
            self.assertEqual(said.told.get("status"), 200)
        self.assertEqual(self._passages(), before + 1, "one passage")

    def test_an_event_not_accepted_is_handled_when_sent_again(self):
        """Told anything but "accepted", the module keeps the event and sends
        it again; that report is handled, not turned away as a repeat."""
        webstack_class = type(self.env["hr.rfid.webstack"])
        handle = webstack_class._hw_parse_event
        calls = []

        def refuse_the_first(webstack, post_data):
            calls.append(1)
            if len(calls) == 1:
                return {"status": 400}
            return handle(webstack, post_data)

        before = self._door_openings_logged()
        with patch.object(webstack_class, "_hw_parse_event", refuse_the_first):
            first = self.say(self.new, {"event": self._door_opening()}, json_rpc=True)
            again = self.say(self.new, {"event": self._door_opening()}, json_rpc=True)
        self.assertEqual(first.told.get("status"), 400)
        self.assertEqual(len(calls), 2, "the report sent again is handled")
        self.assertEqual(again.told.get("status"), 200)
        self.assertEqual(self._door_openings_logged(), before + 1)

    def test_an_event_without_its_place_in_the_memory_is_handled_every_time(self):
        event = self._door_opening(bos=0)
        self.assertFalse(self.new._a_report_already_handled(event))
        self.assertFalse(
            self.new._a_report_already_handled(event),
            "without its place it cannot be told from another event that second",
        )

    def test_a_question_is_answered_every_time(self):
        question = self._door_opening(event_n=64, card=self.card.number)
        self.assertFalse(self.new._a_report_already_handled(question))
        self.assertFalse(
            self.new._a_report_already_handled(question),
            "may this card pass is asked again only when the answer was lost",
        )

    def _over_the_channel(self, event):
        """The module sends one event on the channel; what it is told about it."""
        self.new.sudo().ws_enabled = True
        with patch.object(type(self.env["bus.bus"]), "_sendone") as sendone:
            self.env["ir.websocket"]._serve_ir_websocket(
                "hr_rfid",
                {
                    "v": 3,
                    "s": self.new.serial,
                    "k": self.new.sudo().key,
                    "t": "ev",
                    "bid": 301,
                    "ev": [event],
                },
            )
        (told,) = [
            call.args[2]["res"]
            for call in sendone.call_args_list
            if call.args[1] == "hr_rfid.ev_ack"
        ]
        return told[0]

    def _is_claimed(self, event):
        Dedup = self.env["hr.rfid.ws.dedup"]
        return Dedup._seen(self.new, *self.new._report_key(event))

    def test_an_event_on_the_channel_is_claimed_before_it_is_handled(self):
        """The same event may be on its way over HTTP at that very moment: the
        claim is what holds it back, so it cannot come after the handling."""
        webstack_class = type(self.env["hr.rfid.webstack"])
        event = self._door_opening()
        claimed = []

        def handle(webstack, post_data):
            claimed.append(self._is_claimed(event))
            return {"status": 200}

        with patch.object(webstack_class, "_hw_parse_event", handle):
            self._over_the_channel(event)
        self.assertEqual(claimed, [True])

    def test_an_event_claimed_a_moment_ago_over_http_is_not_handled_on_the_channel(
        self,
    ):
        """HTTP took the event after the channel had looked and found nothing."""
        event = self._door_opening()
        self.assertFalse(self.new._a_report_already_handled(event))
        before = self._door_openings_logged()
        with patch.object(
            type(self.env["hr.rfid.ws.dedup"]), "_seen", lambda *a, **k: False
        ):
            told = self._over_the_channel(event)
        self.assertEqual((told["ok"], told["dup"]), (True, True))
        self.assertEqual(self._door_openings_logged(), before)

    def test_an_event_not_accepted_on_the_channel_is_handled_when_sent_again(self):
        """NEGATIVE: refused or failed, the event keeps no claim - whichever
        way the module sends it again, it is handled."""
        webstack_class = type(self.env["hr.rfid.webstack"])

        def refuse(webstack, post_data):
            return {"status": 400}

        def fail(webstack, post_data):
            raise ValueError("cannot be read")

        event = self._door_opening()
        for handle in (refuse, fail):
            with self.subTest(handle=handle.__name__):
                with patch.object(webstack_class, "_hw_parse_event", handle):
                    told = self._over_the_channel(event)
                self.assertFalse(told["ok"])
                self.assertFalse(self._is_claimed(event))
        before = self._door_openings_logged()
        again = self.say(self.new, {"event": event}, json_rpc=True)
        self.assertEqual(again.told.get("status"), 200)
        self.assertEqual(self._door_openings_logged(), before + 1)

    def test_an_event_that_came_over_the_channel_is_not_logged_again_over_http(self):
        """The module sends over HTTP what it could not confirm on the
        channel: the same key on both ways keeps it one event."""
        before = self._door_openings_logged()
        self._over_the_channel(self._door_opening())
        self.assertEqual(self._door_openings_logged(), before + 1)
        again = self.say(self.new, {"event": self._door_opening()}, json_rpc=True)
        self.assertEqual(again.told.get("status"), 200)
        self.assertEqual(
            self._door_openings_logged(), before + 1, "one opening, counted once"
        )
