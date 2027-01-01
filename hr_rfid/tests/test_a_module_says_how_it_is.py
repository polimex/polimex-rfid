"""A 100.1 module says how it is: since when it runs, why it last started, which
firmware it has, and what it did by itself.

What the people who look after a site need:

- the form of the module shows it, also for a module that only reports over HTTP;
- a restart or a return to the previous firmware the module did by itself is in
  its system events once, with the time it happened, however many times and over
  whichever connection the module says it;
- a module that says nothing of all this is answered exactly as before;
- whatever is wrong with what it says, its heartbeat is answered.
"""

from unittest.mock import patch

from psycopg2 import errors as pg_errors

from odoo import fields
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from .test_a_module_is_approved_once import Firmware
from .test_a_module_says_its_inputs_and_outputs import (
    ROLLBACK,
    SAID,
    STALL,
    InputsAndOutputsCase,
)

MIXIN = "odoo.addons.polimex_ws.models.ws_mixin"
STALL_TEXT = (
    "The module restarted by itself: it had not asked its controllers for 612 seconds"
)
ROLLBACK_TEXT = (
    "The module went back to its previous firmware by itself: "
    "the newer one had failed several times"
)


class ConditionCase(InputsAndOutputsCase):
    def assertAgo(self, moment, seconds):
        ago = (fields.Datetime.now() - moment).total_seconds()
        self.assertAlmostEqual(ago, seconds, delta=30)


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_health")
class TestAModuleSaysHowItIs(ConditionCase):
    def test_a_heartbeat_over_http_tells_it(self):
        self.assertEqual(self.beat(health=SAID).told, {"status": 200})
        self.assertEqual(self.new.ws_restart_reason, "low_voltage")
        self.assertEqual(self.new.ws_start_count, 3)
        self.assertEqual(self.new.ws_image, SAID["img"])
        self.assertAgo(self.new.ws_started_at, 3600)
        self.assertEqual(self.changes(), [], "nothing happened by itself")

    def test_older_firmware_is_answered_as_before(self):
        """The oldest heartbeats have no firmware in them either."""
        for body in ({"FW": "1.35", "heartbeat": 1}, {"heartbeat": 1}):
            with self.subTest(body=body):
                self.assertEqual(self.say(self.new, body).told, {"status": 200})
                self.assertFalse(self.new.ws_health_at)
                self.assertFalse(self.new.ws_started_at)
        self.assertEqual(self.changes(), [])

    def test_a_heartbeat_without_it_keeps_what_is_known(self):
        self.beat(health=SAID)
        self.beat()
        self.assertEqual(self.new.ws_image, SAID["img"])

    def test_what_makes_no_sense_is_passed_over(self):
        for health in (None, 1, "ok", [], {}, {"up": "x", "img": 5}, {"evt": [1]}):
            with self.subTest(health=health):
                self.assertEqual(self.beat(health=health).told, {"status": 200})
                self.assertFalse(self.new.ws_health_at)
        self.assertEqual(self.changes(), [])

    def test_what_it_did_by_itself_is_written_once(self):
        # What the module sent is kept only where the site asked for it.
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.save_webstack_communications", "True"
        )
        for event, text, ago in (
            (STALL, STALL_TEXT, 35),
            (ROLLBACK, ROLLBACK_TEXT, 40),
        ):
            with self.subTest(event=event):
                before = len(self.changes())
                for _again in range(3):
                    self.beat(health={**SAID, "evt": event})
                self.assertEqual(self.changes()[before:], [text])
                written = self.SystemEvent.search(
                    [
                        ("webstack_id", "=", self.new.id),
                        ("error_description", "=", text),
                    ]
                )
                self.assertAgo(written.timestamp, ago)
                for said in (event.get("s"), event.get("n"), event.get("fw")):
                    if said is not None:
                        self.assertIn(f'"{said}"', written.input_js)

    def test_two_different_times_are_two_lines(self):
        """The same twice within minutes would only count up the first one."""
        self.beat(health={**SAID, "evt": {**STALL, "a": 300}})
        self.beat(health={**SAID, "evt": {**STALL, "a": 5}})
        self.assertEqual(self.changes(), [STALL_TEXT, STALL_TEXT])

    def test_it_may_not_know_for_how_long(self):
        self.beat(health={"evt": {"c": 1, "a": 35}})
        self.assertEqual(
            self.changes(),
            ["The module restarted by itself: it had stopped asking its controllers"],
        )

    def test_the_line_is_in_the_language_of_the_company(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        self.new.company_id.partner_id.lang = "bg_BG"
        for event, said in (
            (STALL, "рестартира сам"),
            (ROLLBACK, "предишния си фърмуер"),
        ):
            with self.subTest(event=event):
                self.beat(health={**SAID, "evt": event})
                self.assertIn(said, self.changes()[-1])

    def test_something_a_newer_base_tells_is_passed_over(self):
        self.new._ws_on_health_event({"ws_something_new_at": fields.Datetime.now()})
        self.assertEqual(self.changes(), [])

    @mute_logger(MIXIN)
    def test_a_failure_does_not_take_the_answer_away(self):
        def fail(module, health, hello=False):
            module.env.cr.execute("SELECT 1/0")

        self.patch(type(self.new), "_ws_take_health", fail)
        with mute_logger("odoo.sql_db"):
            for _again in range(2):
                self.assertEqual(self.beat(health=SAID).told, {"status": 200})
        self.assertEqual(
            self.changes(),
            ["What the module says about its condition could not be processed"],
        )
        note = self.SystemEvent.search([("webstack_id", "=", self.new.id)])
        self.assertEqual(note.occurrences, 2, "the same fault is one line")

    @mute_logger(MIXIN)
    def test_a_line_that_cannot_be_written_takes_nothing_else_away(self):
        """What the module says of itself stays, and the people are told that the
        line is missing."""
        tell = type(self.new)._bc_tell

        def fail(module, description, payload, **vals):
            if description == STALL_TEXT:
                module.env.cr.execute("SELECT 1/0")
            return tell(module, description, payload, **vals)

        self.patch(type(self.new), "_bc_tell", fail)
        with mute_logger("odoo.sql_db"):
            told = self.beat(health={**SAID, "evt": STALL}).told
        self.assertEqual(told, {"status": 200})
        self.assertEqual(self.new.ws_image, SAID["img"])
        self.assertAgo(self.new.ws_stall_at, STALL["a"])
        self.assertEqual(len(self.changes()), 1)
        self.assertNotIn(STALL_TEXT, self.changes())

    def test_a_clash_with_another_message_is_run_again(self):
        """It is not the fault of the module, so it is not written down as one."""
        post = {"FW": "2.01", "heartbeat": 1, "health": SAID}
        with (
            patch.object(
                type(self.new),
                "_ws_take_health",
                side_effect=pg_errors.SerializationFailure,
            ),
            self.assertRaises(pg_errors.SerializationFailure),
        ):
            self.new.parse_heartbeat(post)

    def test_the_screens_are_not_refreshed_by_it(self):
        """Every module says it every minute; a write on the module refreshes each
        open screen that shows it."""
        self.beat(health=SAID)
        written = []
        write = type(self.new).write

        def note(module, vals):
            written.extend(vals)
            return write(module, vals)

        self.patch(type(self.new), "write", note)
        self.beat(health={**SAID, "up": 3660, "mem": 80000})
        self.assertEqual(self.new.ws_memory_lowest, 80000)
        self.assertFalse([name for name in written if name.startswith("ws_")])


@tagged("post_install", "-at_install", "rfid", "rfid_ws", "rfid_health")
class TestItIsSaidOverBothConnections(ConditionCase):
    def setUp(self):
        super().setUp()
        self.firmware = Firmware(self.env, self.new.serial)
        self.firmware.hello(enroll=True)
        self.new.with_context(ws_check_code=self.new.ws_check_code).action_ws_allow()
        self.env.invalidate_all()

    def test_one_event_over_both_is_one_line(self):
        self.firmware.hello(health={**SAID, "evt": STALL})
        self.beat(health={**SAID, "evt": {**STALL, "a": STALL["a"] + 20}})
        self.assertEqual(self.changes(), [STALL_TEXT])
        self.assertEqual(self.new.ws_restart_reason, "low_voltage")
