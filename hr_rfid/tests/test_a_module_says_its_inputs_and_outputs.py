"""A 100.1 module has inputs and outputs of its own and tells about them.

What the people who look after a site need:

- the form of the module shows what its inputs and outputs are now, and when
  the module said so; nothing is shown for a module that never did;
- every change is in the system events of the module once, with the time it
  happened, however many times the module had to send it;
- a module without a password is seen on its form and found in the list, until
  it has one;
- a module that says nothing of all this is answered exactly as before.
"""

import json
from datetime import timedelta
from unittest.mock import patch

from psycopg2 import errors as pg_errors

from odoo import fields
from odoo.exceptions import AccessError, ConcurrencyError
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.controllers.main import WebRfidController
from odoo.addons.hr_rfid.models import hr_rfid_webstack_ws
from odoo.addons.hr_rfid.tests.ws_common import RealTimeModule

from .test_a_module_is_asked_with_its_password import Module, TourOfAModule
from .test_a_module_reports_and_is_answered import ConversationCase

BOOT = 3141592653
MOMENT = "2026-12-30 19:40:05"
UNREADABLE = (
    "The module reported a change of its inputs or outputs that Odoo could not read."
)
# What a module says about its condition, as measured with firmware g29b794b.
SAID = {
    "rst": 9,
    "cnt": 2,
    "img": "iCON1XX-100.1 v2.0 (g29b794b)",
    "elf": "0a1b2c3d",
    "up": 3600,
    "mem": 81234,
    "blk": 65536,
}
STALL = {"c": 1, "a": 35, "s": 612, "n": 1}
ROLLBACK = {"c": 2, "a": 40, "fw": "0123abcd"}


def block(n=17, **changes):
    """What the module sends when its input 2 closes; None takes a part out."""
    said = {
        "boot": BOOT,
        "n": n,
        "kind": "in",
        "num": 2,
        "on": 1,
        "ts": MOMENT,
        "in": [0, 1, 0, 0],
        "out": [0, 0],
        "lost": 0,
        **changes,
    }
    return {name: value for name, value in said.items() if value is not None}


def state(n=17, **changes):
    """The state of everything, without a change."""
    return block(n, kind=None, num=None, on=None, **changes)


class InputsAndOutputsCase(ConversationCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The system events are written in the language of the company.
        cls.env.company.partner_id.lang = "en_US"

    def tell(self, said, module=None, **how):
        return self.say(module or self.new, {"FW": "2.01", "io_event": said}, **how)

    def beat(self, module=None, **more):
        module = module or self.new
        how = {name: more.pop(name) for name in ("json_rpc", "key") if name in more}
        return self.say(module, {"FW": "2.01", "heartbeat": 1, **more}, **how)

    def changes(self, module=None):
        """What the system events of the module say of its own accord."""
        events = self.SystemEvent.search(
            [
                ("webstack_id", "=", (module or self.new).id),
                ("controller_id", "=", False),
            ],
            order="id",
        )
        return events.mapped("error_description")

    def reports(self, description):
        """What the module sent, as kept in the events with this text."""
        events = self.SystemEvent.search(
            [
                ("webstack_id", "=", self.new.id),
                ("error_description", "=", description),
            ],
            order="id",
        )
        return [json.loads(event.input_js) for event in events]

    def shown(self, module=None):
        module = (module or self.new).with_context(lang="en_US")
        return module.io_inputs, module.io_outputs


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_io")
class TestAModuleSaysItsInputsAndOutputs(InputsAndOutputsCase):
    def test_a_change_is_one_event_with_its_own_time_and_the_state_is_shown(self):
        for json_rpc in (False, True):
            with self.subTest(json_rpc=json_rpc):
                self.SystemEvent.search([("webstack_id", "=", self.new.id)]).unlink()
                reply = self.tell(block(20 + json_rpc), json_rpc=json_rpc)
                self.assertEqual(reply.told, {"status": 200})
                event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
                self.assertEqual(event.error_description, "Input 2 closed")
                self.assertEqual(fields.Datetime.to_string(event.timestamp), MOMENT)
                self.assertEqual(event.occurrences, 1)
        self.assertEqual(
            self.shown(), ("1 open, 2 closed, 3 open, 4 open", "1 off, 2 off")
        )

    def test_each_kind_of_change_is_said_in_its_words(self):
        for n, (kind, num, on, words) in enumerate(
            (
                ("in", 1, 1, "Input 1 closed"),
                ("in", 1, 0, "Input 1 open"),
                ("out", 2, 1, "Output 2 on"),
                ("out", 2, 0, "Output 2 off"),
            ),
            start=1,
        ):
            self.tell(block(n, kind=kind, num=num, on=on))
            self.assertEqual(self.changes()[-1], words)
        self.assertEqual(len(self.changes()), 4)

    def test_the_state_of_each_input_and_output_is_said_in_its_words(self):
        self.tell(state(**{"in": [1, 0], "out": [0, 1]}))
        self.assertEqual(self.shown(), ("1 closed, 2 open", "1 off, 2 on"))

    def test_a_contact_that_opens_and_closes_twice_is_four_events(self):
        """Within the minutes in which other events are counted together."""
        for n in range(4):
            self.tell(block(n + 1, on=1 - n % 2, ts=f"2026-12-30 19:40:0{n}"))
        self.assertEqual(
            self.changes(),
            ["Input 2 closed", "Input 2 open", "Input 2 closed", "Input 2 open"],
        )

    def test_the_same_moment_and_words_are_two_events_when_the_module_says_two(self):
        self.tell(block(1))
        self.tell(block(2))
        self.assertEqual(self.changes(), ["Input 2 closed"] * 2)

    def test_other_events_are_still_counted_together(self):
        for _turn in range(2):
            self.new.report_sys_ev("Something else", sys_ev_dict={"event_action": "99"})
        event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        self.assertEqual(event.occurrences, 2)

    def test_a_block_sent_again_is_accepted_and_is_no_second_event(self):
        self.tell(block())
        self.assertEqual(self.tell(block()).told, {"status": 200})
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_the_numbers_start_again_after_a_restart(self):
        self.tell(block(17))
        self.tell(block(17, boot=5, **{"in": [1, 1, 0, 0]}))
        self.assertEqual(len(self.changes()), 2)
        self.assertIn("1 closed", self.shown()[0])
        self.tell(block(1, boot=6))
        self.assertIn("1 open", self.shown()[0], "a lower number, but a new start")

    def test_the_state_alone_is_shown_and_is_no_event(self):
        """Also with the number of the last change, and as the very first."""
        self.assertEqual(self.tell(state(0)).told, {"status": 200})
        self.assertEqual(self.changes(), [])
        self.assertEqual(self.shown()[0], "1 open, 2 closed, 3 open, 4 open")
        self.tell(block(17))
        self.tell(state(17, **{"in": [1, 1, 1, 1]}))
        self.assertEqual(self.changes(), ["Input 2 closed"])
        self.assertEqual(self.shown()[0], "1 closed, 2 closed, 3 closed, 4 closed")

    def test_the_state_alone_does_not_hide_the_change_with_its_number(self):
        self.tell(state(17))
        self.tell(block(17))
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_a_late_change_is_recorded_and_does_not_undo_a_newer_state(self):
        self.tell(block(18, on=0, **{"in": [0, 0, 0, 0]}))
        self.tell(block(17))
        self.assertEqual(self.changes(), ["Input 2 open", "Input 2 closed"])
        self.assertEqual(self.shown()[0], "1 open, 2 open, 3 open, 4 open")

    def test_without_a_time_of_its_own_the_change_has_the_time_it_came(self):
        before = fields.Datetime.now()
        self.tell(block(ts=None))
        event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        self.assertLessEqual(before, event.timestamp)
        self.assertLessEqual(event.timestamp, fields.Datetime.now())
        self.assertLessEqual(before, self.new.io_reported_at)
        no_time = (
            "Input 2 closed. The module did not say when it happened, "
            "so the time is when Odoo received it"
        )
        self.assertEqual(event.error_description, no_time)
        self.tell(block(18, ts=None, lost=2))
        self.assertEqual(
            self.changes()[-1],
            no_time + ". Changes before it that did not reach Odoo: 2",
        )

    def test_changes_the_module_lost_are_said(self):
        self.tell(block(20, lost=3))
        self.assertEqual(self.new.io_lost, 3)
        self.tell(block(21, lost=3))
        self.tell(block(22, lost=4))
        self.assertEqual(
            self.changes(),
            [
                "Input 2 closed. Changes before it that did not reach Odoo: 3",
                "Input 2 closed",
                "Input 2 closed. Changes before it that did not reach Odoo: 1",
            ],
        )
        self.tell(block(1, boot=5, lost=2))
        self.assertIn("did not reach Odoo: 2", self.changes()[-1])
        self.tell(state(1, boot=6))
        self.assertEqual(self.new.io_lost, 0)

    def test_what_cannot_be_read_is_refused_and_the_operator_is_told(self):
        refused = {
            "no block": 1,
            "a list": [1],
            "no start number": block(boot=None),
            "a start of 0": block(boot=0),
            "a start that is text": block(boot="7"),
            "a start over 32 bits": block(boot=2**32),
            "no number": block(None),
            "a negative number": block(-1),
            "a number that is true": block(True),
            "another kind": block(kind="fan"),
            "a kind that is a list": block(kind=["in"]),
            "a change of nothing": block(kind=None),
            "a change without its place": block(num=None),
            "place 0": block(num=0),
            "a place the module does not have": block(num=5),
            "neither on nor off": block(on=2),
            "without on or off": block(on=None),
            "no inputs": block(**{"in": None}),
            "outputs that are a number": block(out=1),
            "an input that is neither": block(**{"in": [0, 1, 2, 0]}),
            "an input below no answer": block(**{"in": [0, 1, -2, 0]}),
            "an input that is true": block(**{"in": [0, 1, True, 0]}),
            "a change to no answer": block(on=-1),
            "lost below zero": block(lost=-1),
            "a time that is none": block(ts="yesterday"),
            "a time that is a number": block(ts=5),
        }
        for why, said in refused.items():
            with self.subTest(why):
                self.assertEqual(self.tell(said).told, {"status": 400})
        self.assertFalse(self.new.io_reported_at)
        self.assertEqual(
            self.reports(UNREADABLE),
            [{"io_event": said} for said in refused.values()],
            "each report is kept as it came, though communication is not saved",
        )
        self.tell(block())
        self.assertIn("Input 2 closed", self.changes(), "a refusal keeps no claim")

    def test_the_same_unreadable_report_again_is_the_same_event(self):
        for said in (block(num=9), block(num=9), block(num=8)):
            self.tell(said)
        events = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id)], order="id"
        )
        self.assertEqual(events.mapped("occurrences"), [2, 1])

    def test_changes_the_module_lost_are_said_also_without_a_new_change(self):
        """The state alone comes first after the connection is back."""
        for said in (state(20, lost=3), state(20, lost=3), block(21, lost=3)):
            self.tell(said)
        self.assertEqual(
            self.changes(), ["Changes that did not reach Odoo: 3", "Input 2 closed"]
        )
        self.assertEqual(self.new.io_lost, 3)

    def test_a_loss_told_by_late_changes_is_said_once(self):
        """The state comes first, then what waited; more is lost meanwhile."""
        for said in (
            state(20, lost=3),
            block(18, lost=4),
            block(19, lost=4),
            block(21, lost=4),
        ):
            self.tell(said)
        self.assertEqual(
            self.changes(),
            [
                "Changes that did not reach Odoo: 3",
                "Input 2 closed. Changes before it that did not reach Odoo: 1",
                "Input 2 closed",
                "Input 2 closed",
            ],
        )
        self.assertEqual(self.new.io_lost, 4)

    def test_each_loss_is_an_event_of_its_own(self):
        self.tell(state(20, lost=1))
        self.tell(state(21, lost=2))
        self.assertEqual(self.changes(), ["Changes that did not reach Odoo: 1"] * 2)

    def test_the_state_before_the_first_change_is_number_zero(self):
        self.assertEqual(self.tell(state(0)).told, {"status": 200})
        self.assertTrue(self.new.io_reported_at)
        self.assertEqual(self.changes(), [])

    def test_the_largest_numbers_of_the_firmware_fit(self):
        top = 2**32 - 1
        self.assertEqual(self.tell(block(top, boot=top)).told, {"status": 200})
        self.tell(block(top, boot=top))
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_a_module_without_outputs_shows_only_its_inputs(self):
        self.tell(state(1, out=[]))
        self.assertEqual(self.shown(), ("1 open, 2 closed, 3 open, 4 open", ""))

    def test_a_failure_here_is_told_to_the_module_and_the_change_comes_again(self):
        broken = patch.object(
            type(self.new), "_io_keep_state", side_effect=RuntimeError("no room")
        )
        with broken, mute_logger("odoo.addons.hr_rfid.controllers.main"):
            reply = self.tell(block(), expect_failure=True)
        self.assertEqual(reply.told, {"status": 500})
        self.assertNotIn("Input 2 closed", self.changes())
        self.assertEqual(self.tell(block()).told, {"status": 200})
        self.assertIn("Input 2 closed", self.changes())

    def test_a_clash_is_run_again_by_odoo_and_gives_one_event(self):
        """Two copies at the same moment: the second is refused by the database."""
        keep = type(self.new)._io_keep_state
        clashes = iter([ConcurrencyError("clash")])

        def clash_once(module, said):
            for clash in clashes:
                raise clash
            return keep(module, said)

        with (
            patch.object(type(self.new), "_io_keep_state", clash_once),
            patch("odoo.service.model.time.sleep"),
        ):
            self.assertEqual(self.tell(block()).told, {"status": 200})
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_a_copy_nobody_saw_is_stopped_by_the_database(self):
        """The other copy is being handled at this moment, so the search does not
        find it; the claim does."""
        self.tell(block())
        Dedup = type(self.env["hr.rfid.ws.dedup"])
        with patch.object(Dedup, "_seen", return_value=False):
            self.assertEqual(self.tell(block()).told, {"status": 200})
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_two_modules_with_the_same_numbers_are_two(self):
        other = self.new.copy({"serial": "400713", "key": "C3D4", "active": True})
        self.assertFalse(other.io_reported_at)
        self.tell(block())
        self.tell(block(), module=other)
        self.assertEqual(self.changes(other), ["Input 2 closed"])

    def test_a_stranger_changes_nothing(self):
        self.assertEqual(
            self.tell(block(), key="FFFF").told, self.beat(key="FFFF").told
        )
        self.assertFalse(self.new.io_reported_at)
        self.assertNotIn("Input 2 closed", self.changes())

    def test_the_events_go_with_the_other_events_of_the_company(self):
        self.new.company_id.event_lifetime = 30
        now = fields.Datetime.now()
        for n, days in ((1, 31), (2, 29)):
            when = fields.Datetime.to_string(now - timedelta(days=days))
            self.tell(block(n, num=n, ts=when))
        with patch.object(self.env.cr, "commit", self.env.flush_all):
            self.SystemEvent._gc_events_life()
        self.env.invalidate_all()
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_a_row_that_still_repeats_stays(self):
        """One row is all the repeats: it is as old as the last of them."""
        self.new.company_id.event_lifetime = 30
        now = fields.Datetime.now()
        still, over = self.SystemEvent.create(
            [
                {"webstack_id": self.new.id, "timestamp": now - timedelta(days=90)}
                for _n in range(2)
            ]
        )
        still.last_occurrence = now - timedelta(days=1)
        over.last_occurrence = now - timedelta(days=31)
        self.env.flush_all()
        with patch.object(self.env.cr, "commit", self.env.flush_all):
            self.SystemEvent._gc_events_life()
        self.env.invalidate_all()
        self.assertEqual((still | over).exists(), still)

    def test_another_company_sees_neither_the_state_nor_the_events(self):
        self.tell(block())
        event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        other = self.env["res.company"].create({"name": "Another Company"})
        theirs = new_test_user(
            self.env,
            "io_other_company",
            "base.group_user,hr_rfid.hr_rfid_group_manager",
            company_id=other.id,
            company_ids=[(6, 0, other.ids)],
        )
        ours = new_test_user(
            self.env, "io_officer", "base.group_user,hr_rfid.hr_rfid_group_officer"
        )
        self.assertIn("2 closed", self.new.with_user(ours).io_inputs)
        self.assertEqual(event.with_user(ours).occurrences, 1)
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.new.with_user(theirs).read(["io_inputs"])
        with self.assertRaises(AccessError):
            event.with_user(theirs).read(["error_description"])


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_io")
class TestTheConnectedDevicesAreSeenToo(InputsAndOutputsCase):
    """A device with more inputs and outputs is connected to the module.

    The module has 4 inputs and 2 outputs of its own; the device brings inputs 5
    and 6 and output 4, and there is no output 3.
    """

    ANSWERS = {"in": [0, 1, 0, 0, 1, 0], "out": [0, 0, None, 1]}
    SILENT = {"in": [0, 1, 0, 0, -1, -1], "out": [0, 0, None, -1]}

    def test_a_change_on_the_device_is_an_event_and_its_state_is_shown(self):
        said = block(1, num=5, **self.ANSWERS)
        self.assertEqual(self.tell(said).told, {"status": 200})
        self.tell(block(2, kind="out", num=4, **self.ANSWERS))
        self.assertEqual(self.changes(), ["Input 5 closed", "Output 4 on"])
        self.assertEqual(
            self.shown(),
            (
                "1 open, 2 closed, 3 open, 4 open, 5 closed, 6 open",
                "1 off, 2 off, 4 on",
            ),
            "what does not exist is not shown, and the numbers stay",
        )

    def test_a_device_that_stops_and_comes_back_is_one_event_each_time(self):
        self.tell(state(1, **self.ANSWERS))
        for _again in range(2):
            self.tell(state(2, **self.SILENT))
        stopped = "No answer from: input 5, input 6, output 4"
        self.assertEqual(self.changes(), [stopped])
        self.assertEqual(
            self.shown(),
            (
                "1 open, 2 closed, 3 open, 4 open; no answer: 5, 6",
                "1 off, 2 off; no answer: 4",
            ),
        )
        for _again in range(2):
            self.tell(state(3, **self.ANSWERS))
        back = "Answering again: input 5, input 6, output 4"
        self.assertEqual(self.changes(), [stopped, back])

    def test_a_device_that_stopped_while_the_module_restarted_is_told(self):
        self.tell(state(9, **self.ANSWERS))
        self.tell(state(0, boot=5, **self.SILENT))
        self.tell(state(0, boot=6, **self.SILENT))
        self.assertEqual(self.changes(), ["No answer from: input 5, input 6, output 4"])
        self.tell(state(0, boot=7, **self.ANSWERS))
        self.assertEqual(len(self.changes()), 2)

    def test_a_device_that_was_taken_away_did_not_come_back(self):
        self.tell(state(1, **self.SILENT))
        self.tell(state(1, **{"in": [0, 1, 0, 0], "out": [0, 0, None, None]}))
        self.assertEqual(len(self.changes()), 1)
        self.assertEqual(
            self.shown(), ("1 open, 2 closed, 3 open, 4 open", "1 off, 2 off")
        )

    def test_a_late_change_does_not_say_that_the_device_is_back(self):
        self.tell(state(18, **self.SILENT))
        self.tell(block(17, num=5, **self.ANSWERS))
        self.assertEqual(self.changes()[1:], ["Input 5 closed"])
        self.assertIn("no answer: 5, 6", self.shown()[0])

    def test_a_device_stops_at_the_time_of_its_own_block(self):
        """A change may come with the device already silent; the time of the
        change is not the time it stopped."""
        self.tell(state(1, **self.ANSWERS))
        self.tell(block(2, num=5, on=0, **self.SILENT))
        self.assertEqual(self.changes(), ["Input 5 open"])
        self.assertIn("no answer: 5, 6", self.shown()[0])
        later = "2026-12-30 19:45:00"
        self.tell(state(3, ts=later, **self.SILENT))
        self.tell(block(4, num=5, **self.ANSWERS))
        self.tell(state(5, ts="2026-12-30 19:50:00", **self.ANSWERS))
        self.assertEqual(
            self.changes()[1:],
            [
                "No answer from: input 5, input 6, output 4",
                "Input 5 closed",
                "Answering again: input 5, input 6, output 4",
            ],
        )
        events = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id)], order="id"
        )
        self.assertEqual(
            [fields.Datetime.to_string(at) for at in events.mapped("timestamp")],
            [MOMENT, later, MOMENT, "2026-12-30 19:50:00"],
        )

    def test_without_a_time_the_event_says_that_it_is_when_it_came(self):
        self.tell(state(1, **self.ANSWERS))
        for n, states, words in (
            (2, self.SILENT, "No answer from: "),
            (3, self.ANSWERS, "Answering again: "),
        ):
            self.tell(state(n, ts=None, **states))
            self.assertEqual(
                self.changes()[-1],
                words + "input 5, input 6, output 4. The module did not say when it "
                "happened, so the time is when Odoo received it",
            )

    def test_two_devices_stop_and_come_back_each_by_itself(self):
        for n, (five, six) in enumerate(
            ((1, 0), (-1, 0), (-1, -1), (0, -1), (-1, 1)), start=1
        ):
            self.tell(state(n, **{"in": [0, 1, 0, 0, five, six]}))
        self.assertEqual(
            self.changes(),
            [
                "No answer from: input 5",
                "No answer from: input 6",
                "Answering again: input 5",
                "No answer from: input 5",
                "Answering again: input 6",
            ],
        )

    def test_when_nothing_answers_only_that_is_shown(self):
        self.tell(state(1, **{"in": [-1, None, -1], "out": [None]}))
        self.assertEqual(self.shown(), ("no answer: 1, 3", ""))

    def test_a_late_block_of_the_device_says_nothing_any_more(self):
        self.tell(state(1, **self.ANSWERS))
        self.tell(state(3, **self.SILENT))
        self.tell(state(2, **self.ANSWERS))
        self.assertEqual(len(self.changes()), 1)
        self.tell(state(4, **self.ANSWERS))
        self.tell(state(3, **self.SILENT))
        self.assertEqual(len(self.changes()), 2)
        self.assertNotIn("no answer", self.shown()[0])

    def test_after_a_loss_the_state_alone_settles_what_was_not_told(self):
        """The module dropped the block that the device is back, and sends the
        state alone after what waited."""
        self.tell(state(1, **self.SILENT))
        self.tell(block(9, num=5, lost=3, **self.ANSWERS))
        later = "2026-12-30 19:45:00"
        self.tell(state(10, ts=later, lost=3, **self.ANSWERS))
        self.tell(state(11, lost=3, **self.SILENT))
        self.assertEqual(
            self.changes()[1:],
            [
                "Input 5 closed. Changes before it that did not reach Odoo: 3",
                "Answering again: input 5, input 6, output 4",
                "No answer from: input 5, input 6, output 4",
            ],
        )
        events = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id)], order="id"
        )
        self.assertEqual(fields.Datetime.to_string(events[2].timestamp), later)

    def test_the_block_of_the_contract_is_read_as_it_is_written_there(self):
        """The example of the protocol, with a place for everything a module can
        have connected."""
        said = json.loads(
            """{"boot": 3141592653, "n": 18, "kind": "out", "num": 3, "on": 1,
            "ts": "2027-01-01 16:40:05",
            "in": [0, 1, 0, 0, 1, -1, null, null, null, null, null, null],
            "out": [0, 0, 1, -1, null, null, null, null, null, null], "lost": 0}"""
        )
        self.assertEqual(self.tell(said).told, {"status": 200})
        self.assertEqual(self.changes(), ["Output 3 on"])
        self.assertEqual(
            self.shown(),
            (
                "1 open, 2 closed, 3 open, 4 open, 5 closed; no answer: 6",
                "1 off, 2 off, 3 on; no answer: 4",
            ),
        )

    def test_only_a_module_that_announces_them_is_told_they_are_welcome(self):
        for json_rpc in (False, True):
            for said, welcome in (
                ({"io_event": 1}, {"io_event": 1}),
                ({"io_event": 1, "io_points": 0}, {"io_event": 1}),
                ({"io_event": 1, "io_points": 1}, {"io_event": 1, "io_points": 1}),
                ({"io_points": 1}, {}),
            ):
                with self.subTest(json_rpc=json_rpc, said=said):
                    silent = self.beat(json_rpc=json_rpc).told
                    self.assertEqual(
                        self.beat(json_rpc=json_rpc, **said).told, {**silent, **welcome}
                    )
                    self.assertEqual(
                        self.new._ws_hello_ack_from({"cap": said}), welcome
                    )


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_io")
class TestOldModulesAreAnsweredAsBefore(InputsAndOutputsCase):
    def test_only_a_module_that_announces_it_is_asked_for_its_changes(self):
        for json_rpc in (False, True):
            for command_waits in (False, True):
                with self.subTest(json_rpc=json_rpc, command_waits=command_waits):
                    self.Command.search([("webstack_id", "=", self.new.id)]).unlink()
                    said = []
                    for more in ({}, {"io_event": 1}, {"io_event": 0}, {}):
                        if command_waits:
                            self.Command.search(
                                [("webstack_id", "=", self.new.id)]
                            ).unlink()
                            self.a_change_of_access(self.new_ctrl)
                        said.append(self.beat(json_rpc=json_rpc, **more).told)
                    silent, announced, off, after = said
                    self.assertEqual("cmd" in silent, command_waits)
                    self.assertNotIn("io_event", silent)
                    self.assertEqual(announced, {**silent, "io_event": 1})
                    self.assertEqual(off, silent)
                    self.assertEqual(after, silent)

    def test_a_10_3_gets_the_same_bytes(self):
        for command_waits in (False, True):
            texts = []
            for more in ({}, {"io_event": 1}):
                self.Command.search([("webstack_id", "=", self.old.id)]).unlink()
                if command_waits:
                    self.a_change_of_access(self.old_ctrl)
                texts.append(self.beat(self.old, **more).text)
            self.assertEqual(texts[0], texts[1])
            self.assertEqual(bool(texts[0]), command_waits)
            if command_waits:
                self.assertTrue(texts[0].startswith('{"cmd": {"id": '))
                self.assertNotIn("status", texts[0])

    def test_the_sign_comes_together_with_the_real_time_settings(self):
        self.new.action_ws_enable()
        self.assertEqual(
            sorted(self.beat(io_event=1).told), ["io_event", "status", "ws"]
        )

    def test_a_command_still_goes_alone_when_the_request_gave_no_parameters(self):
        """Such a request does not come from the tests' own client, so what
        makes the reply is asked itself."""
        result = {"status": 200, "cmd": {"id": 5}}
        reply = WebRfidController()._reply_with_settings
        self.assertEqual(reply(self.new, {}, result, plain=True), {"cmd": {"id": 5}})
        self.assertEqual(reply(self.new, {}, result, plain=False), result)

    def test_other_reports_carry_no_sign(self):
        reply = self.event(self.new_ctrl, 30)
        self.assertNotIn("io_event", reply.told)

    def test_a_report_nobody_knows_is_refused_in_the_reply_as_before(self):
        reply = self.say(self.new, {"something": 1})
        self.assertEqual((reply.http_status, reply.told), (200, {"status": 400}))


@tagged("post_install", "-at_install", "rfid", "rfid_ws", "rfid_io")
class TestTheSameOverTheRealTimeConnection(InputsAndOutputsCase):
    def setUp(self):
        super().setUp()
        self.device = RealTimeModule.live(self.new)

    def acks(self, said):
        self.device.say("io_event", io_event=said)
        return self.device.told("hr_rfid.io_ack")

    def test_a_change_is_one_event_and_is_acknowledged_each_time(self):
        taken = [{"boot": BOOT, "n": 17, "status": 200}]
        self.assertEqual(self.acks(block()), taken)
        self.assertEqual(self.acks(block()), taken)
        self.assertEqual(self.changes(), ["Input 2 closed"])
        self.assertIn("2 closed", self.shown()[0])
        event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        self.assertEqual(fields.Datetime.to_string(event.timestamp), MOMENT)

    def test_a_connected_device_that_stops_is_told_this_way_too(self):
        said = state(18, **{"in": [0, 1, 0, 0, -1, None], "out": [0, 0, -1]})
        for _again in range(2):
            self.assertEqual(self.acks(said), [{"boot": BOOT, "n": 18, "status": 200}])
        self.assertEqual(self.changes(), ["No answer from: input 5, output 3"])

    def test_the_same_change_by_both_ways_is_one_event(self):
        self.acks(block())
        self.tell(block())
        self.assertEqual(self.changes(), ["Input 2 closed"])

    def test_what_cannot_be_read_is_refused_and_never_raises(self):
        blocks = (
            (block(num=9), (BOOT, 17)),
            (block(boot="x" * 50, n=[1]), (None, None)),
            (None, (None, None)),
            ("text", (None, None)),
        )
        for said, names in blocks:
            with self.subTest(said=said):
                boot, n = names
                self.assertEqual(
                    self.acks(said), [{"boot": boot, "n": n, "status": 400}]
                )
        self.assertEqual(
            self.reports(UNREADABLE), [{"io_event": said} for said, _names in blocks]
        )

    def test_a_failure_here_is_told_and_seen_and_the_change_comes_again(self):
        broken = patch.object(
            type(self.new), "_io_keep_state", side_effect=RuntimeError("no room")
        )
        with broken, mute_logger(hr_rfid_webstack_ws.__name__):
            self.assertEqual(
                self.acks(block()), [{"boot": BOOT, "n": 17, "status": 500}]
            )
        event = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        self.assertEqual(
            event.error_description, "Real-time event could not be processed"
        )
        self.assertIn("no room", event.input_js)
        self.assertEqual(self.acks(block())[0]["status"], 200)
        self.assertIn("Input 2 closed", self.changes())

    def test_a_clash_is_left_to_odoo_to_replay(self):
        clash = patch.object(
            type(self.new),
            "_io_keep_state",
            side_effect=pg_errors.SerializationFailure("clash"),
        )
        with clash, self.assertRaises(pg_errors.SerializationFailure):
            self.device.say("io_event", io_event=block())

    def test_the_answer_to_a_hello_has_the_sign_only_for_a_module_that_says_it(self):
        """What is given to the shared layer for the answer."""
        ask = self.new._ws_hello_ack_from
        self.assertEqual(ask({"cap": {"io_event": 1}}), {"io_event": 1})
        for hello in (
            {},
            {"cap": None},
            {"cap": [1]},
            {"cap": "io_event"},
            {"cap": {}},
            {"cap": {"io_event": 0}},
            {"cap": {"io_event": "1"}},
            {"io_event": 1},
        ):
            with self.subTest(hello=hello):
                self.assertEqual(ask(hello), {})
        self.assertEqual(self.new._ws_hello_ack_extra(), {"ev_batch": 20})

    def test_what_the_shared_layer_says_itself_stays_in_the_answer(self):
        mixin = type(self.env["polimex.ws.mixin"])
        with patch.object(
            mixin, "_ws_hello_ack_from", lambda _self, _data: {"more": 1}
        ):
            self.assertEqual(
                self.new._ws_hello_ack_from({"cap": {"io_event": 1}}),
                {"more": 1, "io_event": 1},
            )

    def test_a_hello_that_announces_it_is_told_that_it_is_welcome(self):
        """From the hello as it comes to the answer as it leaves."""
        for cap, sign, points in (
            ({"io_event": 1}, 1, None),
            ({"io_event": 1, "io_points": 1}, 1, 1),
            ({"io_points": 1}, None, None),
            ({"io_event": 0}, None, None),
            ({}, None, None),
            (["io_event"], None, None),
            ("io_event", None, None),
            (None, None, None),
        ):
            with self.subTest(cap=cap):
                self.device.say("hello", fw="2.01", cap=cap)
                answer = self.device.answer_to_hello()
                self.assertTrue(answer["ok"])
                self.assertEqual(answer["ev_batch"], 20)
                self.assertEqual(answer.get("io_event"), sign)
                self.assertEqual(answer.get("io_points"), points)

    def test_a_hello_that_says_nothing_of_it_is_answered_without_it(self):
        self.device.say("hello", fw="2.01")
        self.assertEqual(
            sorted(self.device.answer_to_hello()),
            [
                "ack_timeout",
                "err",
                "ev_batch",
                "hb_interval",
                "ok",
                "proto",
                "snonce",
                "srv_ts",
            ],
        )

    def test_the_missing_password_is_heard_in_a_hello_and_in_a_heartbeat(self):
        for kind in ("hello", "hb"):
            with self.subTest(kind=kind):
                self.device.say(kind, health={"no_password": ["admin"]})
                self.assertEqual(self.new.no_password, "admin")
                self.device.say(kind)
                self.assertFalse(self.new.no_password)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_io")
class TestAModuleWithoutAPassword(InputsAndOutputsCase):
    def test_it_is_known_while_the_module_says_it(self):
        for said, kept in (
            (["admin"], "admin"),
            (["sdk"], "sdk"),
            (["sdk", "admin"], "both"),
            (["admin", "something new"], "admin"),
        ):
            with self.subTest(said=said):
                told = self.beat(health={"no_password": said}).told
                self.assertEqual(told, {"status": 200}, "nothing is blocked")
                self.assertEqual(self.new.no_password, kept)
        self.beat()
        self.assertFalse(self.new.no_password)

    def test_what_makes_no_sense_is_no_warning(self):
        for health in (
            None,
            1,
            [],
            {},
            {"no_password": []},
            {"no_password": "admin"},
            {"no_password": [["admin"], {"a": 1}, None]},
        ):
            with self.subTest(health=health):
                self.assertEqual(self.beat(health=health).told, {"status": 200})
                self.assertFalse(self.new.no_password)

    def test_the_same_is_written_once(self):
        """Each write refreshes the screens that show the module."""
        self.beat(health={"no_password": ["sdk"]})
        told = []
        field = type(self.new).no_password
        self.patch(field, "write", lambda records, value: told.append(value))
        self.new._note_no_password({"no_password": ["sdk"]})
        self.assertEqual(told, [])
        self.new._note_no_password({})
        self.assertEqual(told, [False])


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour", "rfid_io")
class TestThePersonSeesInputsAndOutputs(TourOfAModule):
    """The person opens the module and looks; then reads what happened."""

    def _gates(self):
        Webstack = self.env["hr.rfid.webstack"]
        common = {
            "hw_version": "100.1",
            "key": "A1B2",
            "active": True,
            "tz": "Europe/Sofia",
        }
        front = Webstack.create({"name": "FRONT GATE", "serial": "470201", **common})
        back = Webstack.create({"name": "BACK GATE", "serial": "470202", **common})
        self.env["res.lang"]._activate_lang("en_US")
        front.company_id.partner_id.lang = "en_US"
        now = fields.Datetime.to_string(fields.Datetime.now())
        front._io_take_block(block(17, ts=now))
        front._io_take_block(block(18, ts=now, kind="out", num=1, out=[1, 0], lost=2))
        return front, back

    def test_the_state_of_the_module_and_what_changed(self):
        self._gates()
        self._walk(
            Module(),
            "hr_rfid_the_inputs_of_a_module_are_seen_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_action",
        )

    def test_the_devices_connected_to_the_module(self):
        """As many as a module can have: 8 inputs and 8 outputs after its own."""
        front, _back = self._gates()
        now = fields.Datetime.to_string(fields.Datetime.now())
        for n, on in enumerate((0, -1, 0, -1), start=19):
            states = {"in": [0, 1, 0, 0] + [0] * 6 + [on] * 2, "out": [1, 0] + [on] * 8}
            front._io_take_block(state(n, ts=now, lost=2, **states))
        self._walk(
            Module(),
            "hr_rfid_the_devices_of_a_module_are_seen_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_action",
        )

    def _strange_gate(self):
        front, _back = self._gates()
        for event in (STALL, ROLLBACK):
            front._take_health_from_heartbeat({"health": {**SAID, "evt": event}})
        return front

    def test_why_the_module_behaves_strangely(self):
        self._strange_gate()
        self._walk(
            Module(),
            "hr_rfid_the_condition_of_a_module_is_seen_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_action",
        )

    def test_the_numbers_for_the_support(self):
        gate = self._strange_gate()
        self._walk(
            Module(),
            "hr_rfid_the_numbers_for_the_support_are_seen_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_action/%s?debug=1" % gate.id,
        )

    def test_a_module_without_a_password_is_found_and_read(self):
        front, back = self._gates()
        front._note_no_password({"no_password": ["admin", "sdk"]})
        self._walk(
            Module(),
            "hr_rfid_a_module_without_a_password_is_found_tour",
            "/odoo/action-hr_rfid.hr_rfid_webstack_action?view_type=list",
        )

    def test_the_warning_names_the_password_that_is_missing(self):
        front, _back = self._gates()
        for which, behind_nat, tour in (
            ("admin", True, "hr_rfid_no_password_for_the_settings_tour"),
            ("sdk", False, "hr_rfid_no_password_for_the_commands_tour"),
        ):
            front.behind_nat = behind_nat
            front._note_no_password({"no_password": [which]})
            self._look(front, tour)

    def _look(self, gate, tour):
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_webstack_action/{gate.id}",
            tour,
            login=self._manager(),
        )

    def _manager(self):
        if not self.env["res.users"].search([("login", "=", "io_manager")]):
            self.env["res.lang"]._activate_lang("en_US")
            new_test_user(
                self.env,
                "io_manager",
                "base.group_user,hr_rfid.hr_rfid_group_manager",
                lang="en_US",
                tz="Europe/Sofia",
            )
        return "io_manager"


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour", "rfid_io")
class TestInputsAndOutputsAreSeenOnAPhone(TestThePersonSeesInputsAndOutputs):
    allow_inherited_tests_method = True
    browser_size = "375x667"
    touch_enabled = True


@tagged("post_install", "-at_install", "rfid_webstack", "rfid_tour", "rfid_io")
class TestInputsAndOutputsAreSeenOnATablet(TestThePersonSeesInputsAndOutputs):
    allow_inherited_tests_method = True
    browser_size = "820x1180"
    touch_enabled = True
