# -*- coding: utf-8 -*-
# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
from datetime import date, datetime, timedelta

from freezegun import freeze_time

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install', 'hr_attendance_late', 'att_no_show')
class TestNoShowDigestKpi(TransactionCase):
    """The no-show digest KPI counts distinct employees with a 'technical'
    attendance (core absence detection's marker for scheduled-but-absent) in
    the digest window."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        # Whoever did not come in the demo data is not of these tests.
        cls.env['hr.attendance.extra'].search([]).unlink()
        cls.digest = cls.env['digest.digest'].create({
            'name': 'Att Digest', 'company_id': cls.company.id,
            'periodicity': 'daily', 'kpi_hr_rfid_att_no_show': True,
        })
        cls.e1 = cls.env['hr.employee'].create({'name': 'NS1', 'company_id': cls.company.id})
        cls.e2 = cls.env['hr.employee'].create({'name': 'NS2', 'company_id': cls.company.id})

    def _technical(self, employee, day_offset):
        """Mimic core absence detection: 1-second technical attendance."""
        check_in = datetime.now() - timedelta(days=day_offset)
        return self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': check_in,
            'check_out': check_in + timedelta(seconds=1),
            'in_mode': 'technical', 'out_mode': 'technical',
        })

    def _kpi(self):
        # The window comes from context (core passes start/end at send time).
        start = datetime.now() - timedelta(days=2)
        end = datetime.now() + timedelta(days=1)
        digest = self.digest.with_context(start_datetime=start, end_datetime=end)
        digest.invalidate_recordset(['kpi_hr_rfid_att_no_show_value'])
        return digest.sudo().kpi_hr_rfid_att_no_show_value

    def test_counts_distinct_absent_employees(self):
        self._technical(self.e1, 0)
        self._technical(self.e2, 0)
        self.assertEqual(self._kpi(), 2)

    def test_same_employee_counted_once(self):
        # Two technical records for the same employee in the window → 1.
        self._technical(self.e1, 0)
        self.assertEqual(self._kpi(), 1)

    def test_core_forgets_its_mark_and_the_absence_is_counted(self):
        """The task finds somebody who did not come and deletes its own mark."""
        monday = date(2026, 11, 9)
        self.company.absence_management = True
        self.e1.write({
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.env['resource.calendar'].create({
                'name': 'Weekdays (test)',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 16})],
            }).id,
        })
        with freeze_time(datetime(2026, 11, 10, 12)):
            self.env['hr.attendance']._cron_absence_detection()
            self.assertFalse(
                self.env['hr.attendance'].search_count([('employee_id', '=', self.e1.id)]),
                "the starting point: core kept no mark")
        digest = self.digest.with_context(
            start_datetime=datetime(2026, 11, 9), end_datetime=datetime(2026, 11, 10))
        self.env['hr.attendance.extra'].search([
            ('employee_id', '!=', self.e1.id), ('for_date', '=', monday)]).unlink()

        self.assertEqual(digest.sudo().kpi_hr_rfid_att_no_show_value, 1)

    def test_who_came_and_forgot_to_badge_out_is_no_missed_day(self):
        """NEGATIVE: the company counts nothing for such a day, but they were there."""
        monday = date(2026, 11, 9)
        self.company.forgotten_badge_policy = 'ignore'
        self.e1.write({
            'tz': 'UTC',
            'contract_date_start': date(2026, 1, 1),
            'resource_calendar_id': self.env['resource.calendar'].create({
                'name': 'Weekdays (test)',
                'attendance_ids': [
                    (0, 0, {'dayofweek': '0', 'hour_from': 8, 'hour_to': 16})],
            }).id,
        })
        self.env['hr.attendance'].with_context(rfid_machinery_write=True).create({
            'employee_id': self.e1.id, 'in_mode': 'rfid', 'check_in': datetime(2026, 11, 9, 8),
        }).autoclose_attendance()
        self.e1.update_extra_attendance_data(monday, overwrite_existing=True)
        day = self.env['hr.attendance.extra'].search([
            ('employee_id', '=', self.e1.id), ('for_date', '=', monday)])
        self.assertEqual((day.theoretical_work_time, day.actual_work_time, day.first_in),
                         (8.0, 0.0, 0.0), "the starting point: it measures as an absence")
        digest = self.digest.with_context(
            start_datetime=datetime(2026, 11, 9), end_datetime=datetime(2026, 11, 10))
        self.env['hr.attendance.extra'].search([
            ('employee_id', '!=', self.e1.id), ('for_date', '=', monday)]).unlink()

        self.assertEqual(digest.sudo().kpi_hr_rfid_att_no_show_value, 0)

    def test_hours_missing_from_a_day_are_no_missed_day(self):
        """NEGATIVE: whoever left early was there, whatever a rule wrote down."""
        came = self.env['hr.attendance'].create({
            'employee_id': self.e1.id, 'check_in': datetime.now() - timedelta(hours=8),
            'check_out': datetime.now() - timedelta(hours=4),
        })
        self.env['hr.attendance'].with_context(skip_time_rules=True).create({
            'employee_id': self.e1.id, 'check_in': datetime.now() - timedelta(hours=4),
            'check_out': datetime.now(), 'source_attendance_id': came.id,
            'in_mode': 'technical', 'out_mode': 'technical',
        })

        self.assertEqual(self._kpi(), 0)

    def test_real_attendance_not_counted(self):
        """A genuine (non-technical) attendance is not a no-show."""
        check_in = datetime.now()
        self.env['hr.attendance'].create({
            'employee_id': self.e1.id, 'check_in': check_in,
            'check_out': check_in + timedelta(hours=8),
            'in_mode': 'kiosk', 'out_mode': 'kiosk',
        })
        self.assertEqual(self._kpi(), 0)
