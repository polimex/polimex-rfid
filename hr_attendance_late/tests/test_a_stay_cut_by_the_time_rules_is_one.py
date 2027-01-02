# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The daily figures of a stay that Odoo 20 keeps as two attendances.

Whoever stays past the schedule has the extra hours as an attendance of their
own (hr.time.rule). Late, overtime, the time they came and the time they left
are those of the one stay, as they were with one record.
"""

from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo.tests import tagged

from odoo.addons.hr_attendance_multi_rfid.tests.common import let_core_cut_long_stays

from .common import TestAttendanceLateCommon

MONDAY = date(2026, 11, 9)


@tagged("post_install", "-at_install", "hr_attendance_late", "rfid_cut_stay")
class TestAStayCutByTheTimeRulesIsOne(TestAttendanceLateCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rule = let_core_cut_long_stays(cls.env)

    def _at(self, hour):
        return datetime(2026, 11, 9) + timedelta(hours=hour)

    def _came(self, start, stop):
        """Came and left; the stay is several records after it."""
        stay = self.create_attendance(self.employee, self._at(start), self._at(stop))
        self.assertGreater(
            len(stay._parts_of_the_stay()), 1, "the starting point: core cut the stay"
        )
        return stay

    def _day(self, day=MONDAY):
        return self.env["hr.attendance.extra"].search(
            [("employee_id", "=", self.employee.id), ("for_date", "=", day)]
        )

    def test_the_overtime_and_the_time_of_leaving_are_the_persons(self):
        """In at nine, an hour late, and out at eight in the evening."""
        stay = self._came(9, 20)

        self.assertEqual(stay._there_until(self._at(20)), [(self._at(9), self._at(20))])
        row = self._day()
        self.assertAlmostEqual(row.late_time, 1.0, 2)
        self.assertAlmostEqual(row.overtime, 3.0, 2)
        self.assertAlmostEqual(row.actual_work_time, 7.0, 2)
        self.assertEqual((row.first_in, row.last_out), (9.0, 20.0))

    def test_after_midnight_it_is_still_mondays(self):
        """Out at two at night: what core cut off belongs to the day they came."""
        stay = self._came(8, 26)

        self.assertAlmostEqual(self._day().overtime, 9.0, 2)
        # Core cuts at midnight as well: until 17:00, until midnight, until two.
        self.assertEqual(len(stay._parts_of_the_stay()), 3)
        self.assertEqual(self._day().attendance_count, 3)
        tuesday = self._day(MONDAY + timedelta(days=1))
        self.assertTrue(tuesday, "nobody came on Tuesday, and its row says so")
        self.assertFalse(tuesday.filtered("extra_time") or tuesday.filtered("first_in"))

    def test_a_stay_in_two_records_is_measured_once(self):
        """Every badge of a big company measures its day: not once a record."""
        attendances = self.registry["hr.attendance"]
        with patch.object(
            attendances,
            "_batch_update_extra_attendance",
            autospec=True,
            side_effect=attendances._batch_update_extra_attendance,
        ) as measured:
            stay = self._came(8, 19)
            self.assertEqual(measured.call_count, 1)

            stay._parts_of_the_stay()[-1].check_out = self._at(20)
            self.assertEqual(measured.call_count, 2)
        self.assertAlmostEqual(self._day().overtime, 3.0, 2)

    def test_the_button_opens_every_record_behind_the_row(self):
        stay = self._came(8, 19)

        row = self._day()
        opened = self.env["hr.attendance"].search(row.open_attendance_logs()["domain"])
        self.assertEqual(opened, stay._parts_of_the_stay())
        self.assertEqual(row.attendance_count, len(opened))

    def test_a_forgotten_badge_earns_nothing_past_the_schedule(self):
        """NEGATIVE: closed at four the next morning, twenty hours after."""
        stay = self._came(8, 28)
        stay.with_context(rfid_machinery_write=True).in_mode = "rfid"

        self.employee.update_extra_attendance_data(MONDAY, overwrite_existing=True)

        self.assertAlmostEqual(self._day().actual_work_time, 8.0, 2)
        self.assertEqual(self._day().overtime, 0.0)

    def test_the_hours_between_two_corrected_records_are_not_counted(self):
        """The officer ends the first record at three; the second stays from five."""
        stay = self._came(8, 19)
        extra = stay._parts_of_the_stay() - stay

        stay.check_out = self._at(15)
        self.employee.update_extra_attendance_data(MONDAY, overwrite_existing=True)

        self.assertTrue(extra.exists())
        self.assertAlmostEqual(self._day().actual_work_time, 6.0, 2)
        self.assertAlmostEqual(self._day().overtime, 2.0, 2)

    def test_a_refused_day_is_an_absence(self):
        """What the manager refuses did not happen, and comes back with a reset."""
        stay = self._came(8, 19)

        stay.action_refuse()
        self.assertEqual(self._day().actual_work_time, 0.0)
        self.assertEqual(self._day().first_in, 0.0)
        self.assertAlmostEqual(self._day().theoretical_work_time, 8.0, 2)

        stay.action_reset_to_draft()
        self.assertAlmostEqual(self._day().actual_work_time, 8.0, 2)
