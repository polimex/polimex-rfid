# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from pytz import timezone, utc

from odoo.tests.common import TransactionCase, freeze_time, new_test_user, tagged

from odoo.addons.hr_attendance_multi_rfid.tests.common import (
    one_door,
    passage,
    set_public_holidays_aside,
)

SOFIA = timezone('Europe/Sofia')
SATURDAY = date(2026, 6, 6)


@tagged("post_install", "-at_install", "rfid_hourly_cost", "rfid_cost_rates")
class TestAttendanceCostRates(TransactionCase):
    """Day-cost breakdown using dated legal rates + holiday detection.

    Hourly cost 10.0; КТ multipliers workday 1.5 / weekend 1.75 / holiday 2.0;
    night supplement +0.51/hour (additive). Holidays seeded for 2026 so
    2026-05-24 (Culture Day) is an official holiday.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.Rate = cls.env['hr.legal.rate']
        # Ensure rates exist independent of l10n_bg seed order.
        cls._ensure_rate('overtime_workday', '2020-01-01', 1.5)
        cls._ensure_rate('overtime_weekend', '2020-01-01', 1.75)
        cls._ensure_rate('overtime_holiday', '2020-01-01', 2.0)
        cls._ensure_rate('night_supplement', '2026-01-01', 0.51)
        if not cls.company.resource_calendar_id:
            cls.company.resource_calendar_id = cls.env['resource.calendar'].create(
                {'name': 'Cost Test Cal', 'company_id': cls.company.id})
        # Where the company and the person work. Sofia is ahead of UTC, so a
        # day there and the same date in UTC are different stretches of time -
        # exactly what tells a holiday from the evening before it.
        cls.company.resource_calendar_id.tz = 'Europe/Sofia'
        # ...and the HR officer who enters the holidays sits there too, as
        # the Public Holidays form takes the day in the user's own zone.
        cls.env.user.tz = 'Europe/Sofia'
        # Seed known official holidays (2026-05-24 Culture Day - a Sunday,
        # 2026-09-22 Independence Day - a Tuesday) on the company calendar, in
        # the shape Time Off -> Public Holidays creates: the whole local day,
        # midnight to midnight in Sofia, stored in UTC. Seeded directly so the
        # tests stay inside this module's dependency closure. The holidays the
        # database already holds (the demo's, a localisation's) are set aside
        # first: made in the zone of the database's schedule, they would cover
        # the first hour of the Sofia day after them.
        set_public_holidays_aside(cls.env)
        for day, name in ((date(2026, 5, 24), 'Culture Day'),
                          (date(2026, 9, 22), 'Independence Day')):
            day_from, day_to = cls._sofia_day(day)
            cls.env['resource.calendar.leaves'].create({
                'name': name,
                'calendar_id': cls.company.resource_calendar_id.id,
                'resource_id': False,
                'date_from': day_from,
                'date_to': day_to,
                'time_type': 'leave',
            })
        cls.emp = cls.env['hr.employee'].create({
            'name': 'Cost Rate Emp', 'company_id': cls.company.id, 'hourly_cost': 10.0,
            'tz': 'Europe/Sofia',
        })

    # A day keeps the rate it was computed with.

    def test_a_raise_does_not_rewrite_the_days_before_it(self):
        day = self._mk('2026-06-10', actual_work_time=8, overtime=1)
        self.assertAlmostEqual(day.actual_work_time_cost, 95.0, 2)

        self.emp.hourly_cost = 20.0
        self.env.flush_all()
        self.env.invalidate_all()

        self.assertAlmostEqual(day.hourly_cost, 10.0, 2)
        self.assertAlmostEqual(day.actual_work_time_cost, 95.0, 2)
        after = self._mk('2026-06-11', actual_work_time=8)
        self.assertAlmostEqual(after.actual_work_time_cost, 160.0, 2)

    def test_hours_corrected_after_a_raise_cost_what_they_did_then(self):
        day = self._mk('2026-06-10', actual_work_time=8)
        self.emp.hourly_cost = 20.0

        day.actual_work_time = 6

        self.assertAlmostEqual(day.actual_work_time_cost, 60.0, 2)

    # ...also when the day is deleted and made again.

    def _worked(self, day, hours=6):
        came = self._sofia_day(day)[0] + timedelta(hours=8)
        return self.env['hr.attendance'].create({
            'employee_id': self.emp.id, 'check_in': came, 'check_out': came + timedelta(hours=hours)})

    def _day_of(self, day):
        return self.env['hr.attendance.extra'].search(
            [('employee_id', '=', self.emp.id), ('for_date', '=', day)])

    def _the_next_request(self):
        """Another transaction: what the last one remembered is gone."""
        self.env.flush_all()
        self.env.cr.cache.clear()
        self.env.invalidate_all()

    def test_a_worked_saturday_rebuilt_after_a_raise_costs_what_it_did(self):
        """The rebuild deletes the stays, and with them the row of a day off."""
        door, reader_in, reader_out = one_door(self.env, 'Cost', 5587, 9)
        self.env['hr.rfid.zone'].create({
            'name': 'Cost zone', 'company_id': self.company.id, 'attendance': True,
            'door_ids': [(4, door.id)]})
        came = self._sofia_day(SATURDAY)[0] + timedelta(hours=8)
        passage(self.emp, door, reader_in, came)
        passage(self.emp, door, reader_out, came + timedelta(hours=6))
        self.assertAlmostEqual(self._day_of(SATURDAY).cost_extra, 105.0, 2)
        self._the_next_request()
        self.emp.hourly_cost = 20.0
        self._the_next_request()

        before = self._day_of(SATURDAY)
        self.emp.recalc_attendance(SATURDAY, SATURDAY)

        day = self._day_of(SATURDAY)
        self.assertNotEqual(day, before, 'the row was made anew')
        self.assertAlmostEqual(day.hourly_cost, 10.0, 2)
        self.assertAlmostEqual(day.cost_extra, 105.0, 2)

    def test_a_past_day_entered_anew_takes_the_rate_of_the_day_before_it(self):
        """The wrong stay is deleted today, the right one is typed later."""
        self._worked(SATURDAY - timedelta(days=1), 8)
        wrong = self._worked(SATURDAY)
        self._the_next_request()
        self.emp.hourly_cost = 20.0
        self._worked(SATURDAY + timedelta(days=2), 8)
        self._the_next_request()

        wrong.unlink()
        self.assertFalse(self._day_of(SATURDAY))
        self._the_next_request()
        self._worked(SATURDAY, 4)

        self.assertAlmostEqual(self._day_of(SATURDAY).hourly_cost, 10.0, 2)
        self.assertAlmostEqual(self._day_of(SATURDAY).cost_extra, 70.0, 2)

    def test_a_new_day_takes_the_rate_of_the_employee(self):
        """NEGATIVE: no later day is there, or no earlier one to ask."""
        self._worked(SATURDAY)
        self._the_next_request()
        self.emp.hourly_cost = 20.0
        self._worked(SATURDAY + timedelta(days=1))
        self.assertAlmostEqual(self._day_of(SATURDAY + timedelta(days=1)).hourly_cost, 20.0, 2)
        self._worked(SATURDAY - timedelta(days=1))
        self.assertAlmostEqual(self._day_of(SATURDAY - timedelta(days=1)).hourly_cost, 20.0, 2)

    def test_the_days_of_somebody_else_say_nothing(self):
        colleague = self.env['hr.employee'].create(
            {'name': 'Colleague', 'company_id': self.company.id, 'hourly_cost': 30.0})
        for day in ('2026-06-05', '2026-06-08'):
            self._mk(day, employee_id=colleague.id)
        self.assertAlmostEqual(self._mk('2026-06-06').hourly_cost, 10.0, 2)

    # The rate of the day itself, by the history of the employee's cost.

    def _cost_since(self, moment, cost, **context):
        """The new cost is entered at that moment (UTC) and stays in the chatter."""
        self.env.flush_all()
        self.env.cr.flush()  # whoever is made in this transaction has no history yet
        with freeze_time(moment):
            self.emp.with_context(**context).hourly_cost = cost
            self.env.flush_all()
            self.env.cr.flush()
        self._the_next_request()

    def test_time_off_refused_after_a_raise_costs_the_new_rate(self):
        """Off on the first days of the raise: the row before them is of ten."""
        self._worked(date(2026, 5, 29), 8)
        self._cost_since('2026-06-01 06:00:00', 12.0)
        self._worked(date(2026, 6, 8), 8)

        self._worked(date(2026, 6, 3), 8)

        self.assertAlmostEqual(self._day_of(date(2026, 6, 3)).hourly_cost, 12.0, 2)

    def test_the_last_day_before_a_raise_typed_again_costs_the_old_rate(self):
        """Nothing is measured after it yet."""
        stay = self._worked(date(2026, 5, 30))
        self._cost_since('2026-06-01 06:00:00', 12.0)
        stay.unlink()
        self._the_next_request()

        self._worked(date(2026, 5, 30), 4)

        self.assertAlmostEqual(self._day_of(date(2026, 5, 30)).cost_extra, 70.0, 2)

    def test_each_day_between_raises_is_of_its_own(self):
        """Up to midnight where the person lives the raise is of that day."""
        self._cost_since('2026-06-02 06:00:00', 12.0)
        self._cost_since('2026-06-02 20:30:00', 13.0)
        self._cost_since('2026-06-04 21:30:00', 14.0)
        rates = {
            day: self._mk(date(2026, 6, day)).hourly_cost for day in range(1, 7)}
        self.assertEqual(rates, {1: 10, 2: 13, 3: 13, 4: 13, 5: 14, 6: 14})

    def test_a_day_before_the_first_rate_gets_the_first_one(self):
        """Not that of the raise which came later."""
        self.emp.hourly_cost = 0
        self._cost_since('2026-06-05 06:00:00', 10.0)
        self._cost_since('2026-07-01 06:00:00', 20.0)
        self.assertAlmostEqual(self._mk('2026-06-02').hourly_cost, 10.0, 2)

    def test_a_day_brought_without_a_rate_gets_that_of_its_date(self):
        """The transfer writes the days with SQL; each is measured again later."""
        self._worked(date(2026, 6, 3), 9)
        self._worked(date(2026, 6, 4), 9)
        self._cost_since('2026-06-08 06:00:00', 20.0)
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_attendance_extra SET hourly_cost = NULL WHERE employee_id = %s", [self.emp.id])
        self.env.invalidate_all()

        self.emp.update_extra_attendance_data(date(2026, 6, 3), overwrite_existing=True)

        self.assertEqual(self._day_of(date(2026, 6, 3)).cost_regular, 80.0)
        self.assertEqual(self._day_of(date(2026, 6, 4)).hourly_cost, 0.0)

    def test_the_cost_of_nobody_else_is_read(self):
        """NEGATIVE: neither a colleague's history nor another field's."""
        colleague = self.env['hr.employee'].create(
            {'name': 'Colleague', 'company_id': self.company.id, 'hourly_cost': 30.0})
        this, self.emp = self.emp, colleague
        self._cost_since('2026-06-05 06:00:00', 40.0)
        self.emp = this
        self._cost_since('2026-06-05 06:00:00', 10.0)
        with freeze_time('2026-06-05 07:00:00'):
            this.tz = 'UTC'
            self.env.flush_all()
            self.env.cr.flush()
        this.with_context(tracking_disable=True).hourly_cost = 11.0
        self.assertAlmostEqual(self._mk('2026-06-02').hourly_cost, 11.0, 2)

    def test_a_cost_changed_with_no_trace_is_of_the_days_after_the_last_known(self):
        """An import writes no history: ten, twelve, and now thirty."""
        self._cost_since('2026-06-02 06:00:00', 12.0)
        self._cost_since('2026-06-05 06:00:00', 30.0, tracking_disable=True)
        self.assertAlmostEqual(self._mk('2026-06-10').hourly_cost, 30.0, 2)
        self.assertAlmostEqual(self._mk('2026-06-01').hourly_cost, 10.0, 2)

    def test_the_history_is_read_once_for_all_the_days(self):
        self._cost_since('2026-06-03 06:00:00', 12.0)
        search = self.registry['mail.tracking.value'].search
        with patch.object(
                self.registry['mail.tracking.value'], 'search', autospec=True, side_effect=search) as read:
            self.emp.update_extra_attendance_data(date(2026, 6, 1), date(2026, 6, 5))
            self.assertEqual(read.call_count, 1)
            self.env['hr.attendance.extra'].create([
                {'employee_id': self.emp.id, 'for_date': date(2026, 6, day)} for day in (8, 9, 10)])
            self.assertEqual(read.call_count, 2)
        self.assertEqual(
            [self._day_of(date(2026, 6, day)).hourly_cost for day in (1, 2, 3, 4, 5)],
            [10, 10, 12, 12, 12])

    # Past days at the cost of today, on purpose (README, "After a raise").

    def _recompute_as_the_administrator(self, first, last, **values):
        administrator = new_test_user(
            self.env, login='attendance_admin',
            groups='hr_attendance.group_hr_attendance_manager,hr.group_hr_user')
        self.env['hr.attendance.extra.wizard'].with_user(administrator).create({
            'employee_ids': [(6, 0, self.emp.ids)],
            'start_date': first, 'end_date': last, **values,
        }).execute()

    def test_days_deleted_and_recomputed_cost_what_the_hour_costs_now(self):
        """Somebody comes in between the two steps, and a later day is there."""
        for day in (3, 4, 5, 9):
            self._worked(date(2026, 6, day), 9)
        self._cost_since('2026-06-08 06:00:00', 20.0)

        (self._day_of(date(2026, 6, 4)) | self._day_of(date(2026, 6, 5))).unlink()
        self._the_next_request()
        self._worked(date(2026, 6, 10), 9)
        self._the_next_request()
        self._recompute_as_the_administrator(
            date(2026, 6, 3), date(2026, 6, 5), overwrite_existing=True, at_present_cost=True)

        self.assertEqual(
            [self._day_of(date(2026, 6, day)).cost_regular for day in (3, 4, 5, 9, 10)],
            [80, 160, 160, 80, 160])

    def test_days_recomputed_for_the_first_time_cost_what_the_hour_cost_then(self):
        """Nobody asked for the present cost: an absence of the fourth gets its
        row after the raise, and the attendance entered later is paid by it."""
        self._cost_since('2026-06-08 06:00:00', 20.0)
        self._recompute_as_the_administrator(date(2026, 6, 3), date(2026, 6, 9))
        self._the_next_request()
        self._worked(date(2026, 6, 4), 8)
        self.assertEqual(
            [self._day_of(date(2026, 6, day)).hourly_cost for day in (3, 4, 5, 8, 9)],
            [10, 10, 10, 20, 20])

    def test_a_day_measured_by_itself_never_costs_what_the_hour_costs_now(self):
        """NEGATIVE: the same deleted day, but the attendance is rebuilt."""
        self._worked(date(2026, 6, 4), 8)
        self._cost_since('2026-06-08 06:00:00', 20.0)
        self._day_of(date(2026, 6, 4)).unlink()
        self._the_next_request()

        self.emp.recalc_attendance(date(2026, 6, 4), date(2026, 6, 4))

        self.assertAlmostEqual(self._day_of(date(2026, 6, 4)).hourly_cost, 10.0, 2)

    # A day of nobody's rate yet waits for the first one.

    def test_the_first_rate_is_of_the_days_that_had_none(self):
        """In on the first, the rate entered on the fifth - as the demo does."""
        self.emp.hourly_cost = 0
        newcomers = self.emp | self.env['hr.employee'].create(
            {'name': 'Also new', 'company_id': self.company.id})
        days = self._mk('2026-06-10', actual_work_time=8)
        days |= self._mk('2026-06-11', actual_work_time=8, employee_id=newcomers[1].id)
        never = self._mk('2026-06-12', actual_work_time=8)
        self._the_next_request()
        self.env.cr.execute(
            'UPDATE hr_attendance_extra SET hourly_cost = NULL WHERE id = %s', [never.id])
        self.env.invalidate_all()
        self.assertEqual((days | never).mapped('actual_work_time_cost'), [0, 0, 0])

        newcomers.hourly_cost = 10.0
        # What hr_rfid_demo asks for right after it has entered the rates.
        (days | never)._compute_actual_work_time_cost()
        self._the_next_request()

        self.assertEqual((days | never).mapped('hourly_cost'), [10, 10, 10])
        self.assertEqual((days | never).mapped('actual_work_time_cost'), [80, 80, 80])

    def test_a_rate_taken_away_and_given_back_leaves_the_days_with_one(self):
        """NEGATIVE: a day of ten stays of ten; only the one without is filled."""
        rated = self._mk('2026-06-10', actual_work_time=8)
        self._the_next_request()
        self.emp.hourly_cost = 0
        without = self._mk('2026-06-11', actual_work_time=8)
        self._the_next_request()
        self.assertEqual(without.hourly_cost, 0)

        self.emp.hourly_cost = 15.0

        self.assertEqual((rated.hourly_cost, without.hourly_cost), (10, 15))
        self.assertEqual((rated.actual_work_time_cost, without.actual_work_time_cost), (80, 120))

    def test_the_first_rate_needs_no_attendance_rights(self):
        self.emp.hourly_cost = 0
        day = self._mk('2026-06-10', actual_work_time=8)
        self._the_next_request()
        officer = new_test_user(self.env, login='cost_hr', groups='hr.group_hr_user')
        self.emp.with_user(officer).hourly_cost = 10.0
        self.assertEqual(day.hourly_cost, 10)

    def test_the_upgrade_gives_the_days_their_rate_and_moves_no_cost(self):
        """Up to 19.0.1.3.4 the rate was read off the employee, with no column."""
        day = self._mk('2026-06-10', actual_work_time=8)
        self.env.flush_all()
        self.env.cr.execute(
            'UPDATE hr_attendance_extra SET actual_work_time_cost = 80.37 WHERE id = %s', [day.id])
        self.env.cr.execute('ALTER TABLE hr_attendance_extra DROP COLUMN hourly_cost')
        self.env.invalidate_all()

        def upgrade():
            self.registry.init_models(self.env.cr, ['hr.attendance.extra'], {'module': 'test'})
            self.env.flush_all()
            self.env.invalidate_all()

        # Years of days are given their rate at once, not one after another.
        with patch.object(self.registry['hr.attendance.extra'], '_rate_kept_for') as one_by_one:
            upgrade()
        one_by_one.assert_not_called()

        self.assertAlmostEqual(day.hourly_cost, 10.0, 2)
        self.assertAlmostEqual(day.actual_work_time_cost, 80.37, 2)

        # The upgrade after it finds the rates there and leaves them.
        self.emp.hourly_cost = 20.0
        upgrade()
        self.assertAlmostEqual(day.hourly_cost, 10.0, 2)

    def test_the_rate_in_the_list_of_days_is_an_average(self):
        """Three days at ten are not a rate of thirty."""
        days = self._mk('2026-06-10') | self._mk('2026-06-11') | self._mk('2026-06-12')
        groups = self.env['hr.attendance.extra']._read_group(
            [('id', 'in', days.ids)], ['employee_id'], ['hourly_cost:avg'])
        self.assertEqual(groups, [(self.emp, 10.0)])
        self.assertEqual(days._fields['hourly_cost'].aggregator, 'avg')

    def test_a_holiday_entered_on_a_worked_saturday_is_paid_as_one(self):
        """The hours stay the same six; the day they are paid as changes."""
        came = self._sofia_day(date(2026, 6, 6))[0] + timedelta(hours=8)
        self.env['hr.attendance'].create(
            {'employee_id': self.emp.id, 'check_in': came, 'check_out': came + timedelta(hours=6)})
        day = self.env['hr.attendance.extra'].search([('employee_id', '=', self.emp.id)])
        self.assertAlmostEqual(day.cost_extra, 105.0, 2)

        day_from, day_to = self._sofia_day(date(2026, 6, 6))
        holiday = self.env['resource.calendar.leaves'].create(
            {'name': 'Declared later', 'date_from': day_from, 'date_to': day_to})
        self.assertAlmostEqual(day.cost_extra, 120.0, 2)

        holiday.unlink()
        self.assertAlmostEqual(day.cost_extra, 105.0, 2)

    @staticmethod
    def _sofia_day(day):
        """A Sofia day as the database stores it: its first and last moment in UTC."""
        start = SOFIA.localize(datetime.combine(day, time.min))
        stop = SOFIA.localize(datetime.combine(day, time.max))
        return (start.astimezone(utc).replace(tzinfo=None),
                stop.astimezone(utc).replace(tzinfo=None))

    @classmethod
    def _ensure_rate(cls, code, date_from, value):
        existing = cls.env['hr.legal.rate'].search([
            ('code', '=', code), ('company_id', '=', False)], limit=1)
        if not existing:
            cls.env['hr.legal.rate'].create(
                {'code': code, 'date_from': date_from, 'value': value})

    def _mk(self, for_date, **kw):
        return self.env['hr.attendance.extra'].create({
            'employee_id': self.emp.id, 'for_date': for_date, **kw})

    def test_workday_overtime(self):
        rec = self._mk('2026-06-01', actual_work_time=8.0, overtime=2.0)
        self.assertEqual(rec.cost_regular, 80.0)
        self.assertEqual(rec.cost_overtime, 30.0)   # 2 * 10 * 1.5
        self.assertEqual(rec.actual_work_time_cost, 110.0)

    def test_weekend_extra(self):
        rec = self._mk('2026-06-06', extra_time=6.0)  # Saturday, not a holiday
        self.assertFalse(rec._is_public_holiday())
        self.assertEqual(rec.cost_extra, 105.0)       # 6 * 10 * 1.75
        self.assertEqual(rec.actual_work_time_cost, 105.0)

    def test_holiday_extra_uses_higher_rate(self):
        rec = self._mk('2026-05-24', extra_time=6.0)  # Culture Day (seeded)
        self.assertTrue(rec._is_public_holiday())
        self.assertEqual(rec.cost_extra, 120.0)       # 6 * 10 * 2.0
        self.assertEqual(rec.actual_work_time_cost, 120.0)

    def test_the_days_around_a_holiday_are_not_holidays(self):
        """Saturday before Culture Day is paid as a rest day, not a holiday.

        Culture Day 2026 is a Sunday. The Saturday before it is a rest day:
        six hours worked there are paid at the rest-day rate (1.75), and the
        Monday after is an ordinary day. The holiday begins at midnight in
        Sofia - 21:00 UTC on Saturday - and a day read in UTC ran into it,
        paying the whole Saturday at the holiday rate.
        """
        saturday = self._mk('2026-05-23', extra_time=6.0)
        self.assertFalse(saturday._is_public_holiday(),
                         "the eve of a holiday is not the holiday")
        self.assertAlmostEqual(saturday.cost_extra, 105.0,
                               msg="6 * 10 * 1.75, the rest-day rate")
        monday = self._mk('2026-05-25', extra_time=6.0)
        self.assertFalse(monday._is_public_holiday(),
                         "nor is the day after it")
        self.assertTrue(self._mk('2026-05-24', extra_time=6.0)._is_public_holiday(),
                        "while the day itself is")

    def test_a_holiday_ending_at_midnight_leaves_the_next_day_alone(self):
        """A holiday entered as 00:00 to 00:00 next day covers its own day only.

        Typed in the Public Holidays form as midnight to midnight, a holiday
        ends at the very moment the next day begins; that day is ordinary.
        """
        day = self._a_day_nobody_has_declared_yet()
        self.env['resource.calendar.leaves'].create({
            'name': 'Midnight to midnight (test)',
            'calendar_id': self.company.resource_calendar_id.id,
            'resource_id': False,
            'date_from': self._sofia_day(day)[0],
            'date_to': self._sofia_day(day + timedelta(days=1))[0],
            'time_type': 'leave',
        })
        self.assertTrue(self._mk(day.strftime('%Y-%m-%d'))._is_public_holiday())
        after = day + timedelta(days=1)
        self.assertFalse(self._mk(after.strftime('%Y-%m-%d'))._is_public_holiday(),
                         "the day the holiday ends at is not part of it")

    def _a_day_nobody_has_declared_yet(self):
        """A working day in 2026 that carries no official day yet.

        The point of the test below is the SHAPE of the record - a holiday
        typed into the Public Holidays form binds to no calendar - not the
        date. Picking one at random from the calendar is what makes it survive
        a database where the localisation has already declared the whole year;
        a hardcoded 24 December collides with Christmas Eve and takes the test
        down for a reason that has nothing to do with what it checks.
        """
        Leaves = self.env['resource.calendar.leaves']
        day = date(2026, 1, 5)
        while day.year == 2026:
            day_from, day_to = self._sofia_day(day)
            if day.weekday() < 5 and not Leaves.search_count([
                ('date_from', '<=', day_to),
                ('date_to', '>=', day_from),
            ]):
                return day
            day += timedelta(days=1)
        self.fail("2026 holds no free working day to declare a holiday on")

    def test_menu_entered_global_holiday_pays_holiday_rate(self):
        """A holiday typed into Time Off -> Public Holidays binds to NO
        calendar (that form's records are global) - the person working it is
        still paid the holiday rate, not the rest-day one. The strict
        calendar match used before silently downgraded exactly these."""
        day = self._a_day_nobody_has_declared_yet()
        day_from, day_to = self._sofia_day(day)
        self.env['resource.calendar.leaves'].create({
            'name': 'Global Holiday (menu form)',
            # No company here on purpose: this IS the calendar-less shape the
            # Public Holidays form creates, and core resolves its company from
            # whoever is active - which in a test is this module's company.
            'calendar_id': False,
            'resource_id': False,
            'date_from': day_from,
            'date_to': day_to,
            'time_type': 'leave',
        })
        rec = self._mk(day.strftime('%Y-%m-%d'), extra_time=6.0)
        self.assertTrue(rec._is_public_holiday(),
                        "a menu-entered (global) holiday must be recognised")
        self.assertEqual(rec.cost_extra, 120.0)       # 6 * 10 * 2.0

    def test_another_companys_holiday_is_not_this_employees(self):
        """NEGATIVE: a holiday declared by ANOTHER company does not raise
        this employee's pay - a day off is the company's to declare."""
        other = self.env['res.company'].create({'name': 'Other Cost Co'})
        day_from, day_to = self._sofia_day(date(2026, 12, 27))
        self.env['resource.calendar.leaves'].create({
            'name': 'Their Holiday',
            # Their working schedule is what makes it theirs: company_id on a
            # calendar leave is readonly and computed from the calendar, so a
            # company passed in is ignored and a calendar-less holiday lands
            # on whichever company happens to be active.
            'calendar_id': other.resource_calendar_id.id,
            'resource_id': False,
            'date_from': day_from,
            'date_to': day_to,
            'time_type': 'leave',
        })
        rec = self._mk('2026-12-27', extra_time=6.0)  # a Sunday elsewhere off
        self.assertFalse(
            rec._is_public_holiday(),
            "another company's holiday must not change this employee's rate")

    def test_night_supplement_additive(self):
        rec = self._mk('2026-06-02', actual_work_time=8.0, actual_work_time_night=4.0)
        self.assertEqual(rec.cost_regular, 80.0)
        self.assertAlmostEqual(rec.cost_night_supplement, 2.04)  # 4 * 0.51
        self.assertAlmostEqual(rec.actual_work_time_cost, 82.04)

    def test_night_supplement_on_overtime_and_extra(self):
        """Night supplement covers night hours regardless of class."""
        rec = self._mk('2026-06-06', extra_time=6.0, extra_night=3.0)
        # extra cost 6*10*1.75=105 ; night supp 3*0.51=1.53
        self.assertAlmostEqual(rec.cost_night_supplement, 1.53)
        self.assertAlmostEqual(rec.actual_work_time_cost, 106.53)

    def test_no_rates_falls_back_to_flat(self):
        """A night worked before any night supplement existed is paid flat.

        The day is taken from BEFORE the earliest night rate on this database
        rather than hardcoded: which years carry a supplement is a matter of
        the data an installation holds, and the claim under test - "no
        multiplier for that class means no premium" - has to hold on all of
        them.
        """
        earliest = self.Rate.search(
            [('code', '=', 'night_supplement')], order='date_from asc', limit=1)
        day = (earliest.date_from - timedelta(days=1)) if earliest else date(2000, 1, 1)

        rec = self._mk(day.strftime('%Y-%m-%d'),
                       actual_work_time=8.0, actual_work_time_night=4.0)
        self.assertEqual(
            rec.cost_night_supplement, 0.0,
            "No night rate applies to that day, so nothing is added for night work",
        )
        self.assertEqual(rec.actual_work_time_cost, 80.0)

    def test_historical_rate_preserved(self):
        """A later night-rate row must not change a past day's cost on recompute."""
        rec = self._mk('2026-06-02', actual_work_time=0.0, actual_work_time_night=10.0)
        self.assertAlmostEqual(rec.cost_night_supplement, 5.10)  # 10 * 0.51
        # Add a 2027 rate; recompute 2026 record — must still use 0.51.
        self.Rate.create({'code': 'night_supplement', 'date_from': '2027-01-01', 'value': 0.70})
        rec.invalidate_recordset(['cost_night_supplement', 'actual_work_time_cost'])
        rec._compute_actual_work_time_cost()
        self.assertAlmostEqual(rec.cost_night_supplement, 5.10)

    def test_holiday_worked_hours_flow_from_badge_to_holiday_pay(self):
        """End to end (owner decision 2): hours badged on an official public
        holiday reach payroll as extra time at the HOLIDAY multiplier. The
        measurement layer zeroes the plan for the day (the holiday clears the
        schedule) and classes the whole presence as extra time; the cost
        layer then prices it at 2.0 - never at the 1.75 rest-day rate.

        2026-09-22 (Independence Day, a Tuesday) is seeded by
        _generate_bg_public_holidays in setUpClass."""
        day = date(2026, 9, 22)
        self.env['hr.attendance'].create({
            'employee_id': self.emp.id,
            'check_in': datetime.combine(day, time(9, 0)),
            'check_out': datetime.combine(day, time(15, 0)),
        })
        self.emp.update_extra_attendance_data(day, overwrite_existing=True)
        extra = self.env['hr.attendance.extra'].search([
            ('employee_id', '=', self.emp.id), ('for_date', '=', day)])
        self.assertTrue(extra, "worked holiday must produce a daily row")
        self.assertTrue(extra._is_public_holiday())
        # NEGATIVE: the holiday plans no work and the presence is not
        # ordinary worked time.
        self.assertAlmostEqual(extra.theoretical_work_time, 0.0, places=2)
        self.assertAlmostEqual(extra.actual_work_time, 0.0, places=2)
        self.assertAlmostEqual(extra.extra_time, 6.0, places=2)
        # 6h * 10.0/h * 2.0 (holiday multiplier), not 1.75 (weekend).
        self.assertAlmostEqual(extra.cost_extra, 120.0, places=2)
        self.assertAlmostEqual(extra.actual_work_time_cost, 120.0, places=2)
