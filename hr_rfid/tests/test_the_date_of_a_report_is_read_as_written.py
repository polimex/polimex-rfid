"""The day of a passage is the day the controller wrote, whoever carried it.

Modules write the date of an event in two orders. The old cloud modules
(10.3) write the day first. A 100.1 writes the month first when it is set to
report to Odoo - it then wraps every report in JSON-RPC - and the DAY first
when it is left as it leaves the factory: then it reports the way the old
modules do, with no envelope. The newer firmware also names itself in the
User-Agent of the request; the older ones (1.66, 1.69) send no such header.
The firmware version is the same in both settings, so it cannot tell them
apart; the request can: a 100.1 is known by its serial, and its report
either has the envelope or has not.

Read by its version, a 100.1 in the factory setting had its passages of the
1st to the 12th written down on another day of another month, and those of
the 13th onward thrown away as "an invalid date".

What is promised:

- a passage is recorded on the day and month the controller wrote, in both
  settings of a 100.1;
- a passage of the 13th or later of a module in the factory setting is a
  passage, not an invalid date;
- a module that reports to Odoo is read right from its first report, before
  Odoo has heard what version it is;
- the old modules are read as they always were;
- a 100.1 in the factory setting is read right also when its firmware does
  not name itself;
- a module that is not a 100.1 is read by its version, as it was until now.
"""

import json
from datetime import datetime, timedelta

from odoo import fields
from odoo.tests.common import tagged

from .test_a_module_reports_and_is_answered import ConversationCase

FACTORY_AGENT = "Polimex-Device/1.99"
DAY_FIRST = "%d.%m.%y"
MONTH_FIRST = "%m.%d.%y"


def _a_recent_day(wanted):
    """Noon of the last day before today that satisfies ``wanted``."""
    day = fields.Datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    for _step in range(400):
        day -= timedelta(days=1)
        if wanted(day):
            return day
    raise AssertionError("no such day in a year")


@tagged("post_install", "-at_install", "rfid", "rfid_conversation", "rfid_date_order")
class TestTheDateOfAReportIsReadAsWritten(ConversationCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A day that reads as another real day when day and month are
        # swapped, and one that reads as no day at all.
        cls.early = _a_recent_day(lambda d: d.day <= 12 and d.day != d.month)
        cls.late = _a_recent_day(lambda d: d.day > 12)

    def _passage_written(
        self,
        module,
        ctrl_number,
        when,
        written,
        agent=None,
        json_rpc=False,
        key=None,
        event_n=3,
    ):
        """A granted passage at ``when`` (local to the module), its date
        written in the order ``written``; returns the reply."""
        payload = {
            "convertor": module.serial,
            "key": key or module.key,
            "event": {
                "id": ctrl_number,
                "cmd": "FA",
                "tos": 9,
                "bos": 8,
                "err": 0,
                "event_n": event_n,
                "reader": 1,
                "card": self.card.number,
                "dt": "0000",
                "date": when.strftime(written),
                "time": when.strftime("%H:%M:%S"),
                "day": when.isoweekday(),
            },
        }
        if json_rpc:
            payload = {"jsonrpc": "2.0", "id": 7, "params": payload}
        headers = {"Content-Type": "application/json"}
        if agent:
            headers["User-Agent"] = agent
        response = self.url_open(
            self.URL, data=json.dumps(payload), timeout=60, headers=headers
        )
        self.env.invalidate_all()
        self.assertEqual(response.status_code, 200, response.text[:2000])
        return response

    def _recorded(self, module):
        """When the passages of this module are recorded to have happened."""
        events = self.UserEvent.search(
            [("door_id.controller_id.webstack_id", "=", module.id)], order="id"
        )
        return events.mapped("event_time")

    def _as_kept(self, module, when):
        return module._utc_of_the_clock(when)

    def _refused_dates(self, module):
        return self.SystemEvent.search(
            [
                ("webstack_id", "=", module.id),
                ("error_description", "like", "invalid date or time"),
            ]
        )

    def test_a_factory_set_module_has_its_day_and_month_kept_apart(self):
        self._passage_written(self.new, 34, self.early, DAY_FIRST, agent=FACTORY_AGENT)

        self.assertEqual(
            self._recorded(self.new), [self._as_kept(self.new, self.early)]
        )

    def test_a_factory_set_module_keeps_its_passages_after_the_twelfth(self):
        self._passage_written(self.new, 34, self.late, DAY_FIRST, agent=FACTORY_AGENT)

        self.assertFalse(self._refused_dates(self.new))
        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_the_next_firmware_names_itself_the_same_way(self):
        self._passage_written(
            self.new, 34, self.late, DAY_FIRST, agent="Polimex-Device/2.07"
        )

        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_a_module_reporting_to_odoo_is_read_month_first(self):
        self._passage_written(self.new, 34, self.late, MONTH_FIRST, json_rpc=True)

        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_it_is_read_right_before_its_version_is_known(self):
        """The first reports of a module come before its first heartbeat."""
        self.new.write({"version": False, "hw_version": False})

        self._passage_written(self.new, 34, self.late, MONTH_FIRST, json_rpc=True)

        self.assertFalse(self._refused_dates(self.new))
        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_the_envelope_is_believed_before_the_name(self):
        """A module set to report to Odoo writes the month first, whatever it calls itself."""
        self._passage_written(
            self.new, 34, self.late, MONTH_FIRST, agent=FACTORY_AGENT, json_rpc=True
        )

        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_a_card_asked_about_is_dated_the_same_way(self):
        """A controller that asks "may this card pass" writes its date like any event."""
        response = self._passage_written(
            self.new, 34, self.early, DAY_FIRST, agent=FACTORY_AGENT, event_n=64
        )

        self.assertEqual(response.json()["cmd"]["c"], "DB")
        self.assertEqual(
            self._recorded(self.new), [self._as_kept(self.new, self.early)]
        )

    def test_a_refused_report_is_logged_when_it_was_refused(self):
        """A module with a wrong key hands over old passages again and again: the
        row says when Odoo refused it. Where all reports are kept, the date of
        the passage is in the report."""
        self.env["ir.config_parameter"].set_param(
            "hr_rfid.save_webstack_communications", "True"
        )
        before = fields.Datetime.now()
        self._passage_written(
            self.new, 34, self.early, DAY_FIRST, agent=FACTORY_AGENT, key="FFFF"
        )

        refusal = self.SystemEvent.search(
            [("webstack_id", "=", self.new.id)], order="id desc", limit=1
        )
        self.assertIn("key", refusal.error_description)
        self.assertGreaterEqual(refusal.timestamp, before)
        self.assertLessEqual(refusal.timestamp, fields.Datetime.now())
        self.assertIn(self.early.strftime(DAY_FIRST), refusal.input_js)
        self.assertFalse(self._recorded(self.new))

    def test_one_report_does_not_change_how_the_module_is_described(self):
        """NEGATIVE: what one request said is not remembered for the next."""
        self._passage_written(self.new, 34, self.late, DAY_FIRST, agent=FACTORY_AGENT)

        self.assertEqual(self.new.time_format, "%m.%d.%y %H:%M:%S")
        self._passage_written(
            self.new, 34, self.late - timedelta(days=1), MONTH_FIRST, json_rpc=True
        )
        self.assertEqual(
            self._recorded(self.new),
            [
                self._as_kept(self.new, self.late),
                self._as_kept(self.new, self.late - timedelta(days=1)),
            ],
        )

    def test_a_new_firmware_version_is_heard_in_the_same_request(self):
        """The order follows the version the module has just reported."""
        self.new.write({"version": "1.35", "hw_version": False})
        self.assertEqual(self.new.time_format, "%d.%m.%y %H:%M:%S")

        self.new.version = "1.99"

        self.assertEqual(self.new.time_format, "%m.%d.%y %H:%M:%S")

    def test_an_old_module_is_read_day_first_as_always(self):
        """NEGATIVE: nothing changes for the modules that never said a word."""
        self._passage_written(self.old, 33, self.late, DAY_FIRST)

        self.assertEqual(self._recorded(self.old), [self._as_kept(self.old, self.late)])

    def test_an_older_firmware_that_does_not_name_itself_keeps_day_and_month_apart(
        self,
    ):
        """Firmware 1.66 and 1.69 send no User-Agent at all in the factory setting."""
        self.new.version = "1.69"

        self._passage_written(self.new, 34, self.early, DAY_FIRST)

        self.assertEqual(
            self._recorded(self.new), [self._as_kept(self.new, self.early)]
        )

    def test_an_older_firmware_keeps_its_passages_after_the_twelfth(self):
        self.new.version = "1.66"

        self._passage_written(self.new, 34, self.late, DAY_FIRST)

        self.assertFalse(self._refused_dates(self.new))
        self.assertEqual(self._recorded(self.new), [self._as_kept(self.new, self.late)])

    def test_a_module_that_is_not_a_100_1_is_read_by_its_version_as_before(self):
        """NEGATIVE: with no envelope, only a 100.1 is known to write the day first."""
        self.old.hw_version = "50.1"

        self._passage_written(self.old, 33, self.late, MONTH_FIRST)

        self.assertEqual(self._recorded(self.old), [self._as_kept(self.old, self.late)])

    def test_another_client_is_not_taken_for_the_factory_setting(self):
        """NEGATIVE: a name that only resembles it changes nothing."""
        self.old.hw_version = "50.1"

        self._passage_written(
            self.old,
            33,
            self.late,
            MONTH_FIRST,
            agent="Mozilla/5.0 Polimex-Device/1.99",
        )

        self.assertEqual(self._recorded(self.old), [self._as_kept(self.old, self.late)])

    def test_the_format_shown_on_the_module_is_its_own(self):
        """NEGATIVE: outside a report the module is described by its version."""
        self.assertEqual(self.new.time_format, "%m.%d.%y %H:%M:%S")
        self.assertEqual(self.old.time_format, "%d.%m.%y %H:%M:%S")
        self.assertIsInstance(
            datetime.strptime("03.05.26 10:00:00", self.new.time_format), datetime
        )
