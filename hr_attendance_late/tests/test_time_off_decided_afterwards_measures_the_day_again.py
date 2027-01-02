# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Time off decided after the day has passed changes the figures of that day.

Papers come late: the morning off is approved on Wednesday for Monday, a
refusal follows, a holiday is entered after it was worked. The daily figures
were measured when the person badged and nothing measured them again.
"""

from datetime import date, datetime, timedelta
from unittest.mock import patch

from odoo.tests import new_test_user
from odoo.tests.common import freeze_time, tagged

from odoo.addons.hr_rfid.tests.common import read_english

from .common import TestAttendanceLateCommon

MONDAY = date(2026, 11, 9)
WEDNESDAY = date(2026, 11, 11)


@tagged("post_install", "-at_install", "attendance_time_off_afterwards")
@freeze_time("2026-11-18 10:00:00")
class TestTimeOffDecidedAfterwards(TestAttendanceLateCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee.tz = "UTC"
        cls.env.user.tz = "UTC"
        # The days in the messages are written as this language does.
        read_english(cls.env)

    def setUp(self):
        super().setUp()
        # Their figures are kept since the Friday before.
        self._came(8 - 72, 17 - 72)

    def _at(self, hour):
        return datetime(2026, 11, 9) + timedelta(hours=hour)

    def _person(self, name, since_friday=True, **values):
        person = self.env["hr.employee"].create(
            {
                "name": name,
                "tz": "UTC",
                "company_id": self.company.id,
                "department_id": self.department.id,
                "resource_calendar_id": self.calendar.id,
                **values,
            }
        )
        if since_friday:
            self._came(8 - 72, 17 - 72, person)
        return person

    def _off(self, start, stop, person=None, **values):
        """An approved time off as the schedule keeps it; without a person, a holiday."""
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Off",
                "date_from": self._at(start),
                "date_to": self._at(stop),
                "resource_id": person.resource_id.id if person else False,
                "calendar_id": self.calendar.id,
                **values,
            }
        )

    def _row(self, day=MONDAY, person=None):
        return self.env["hr.attendance.extra"].search(
            [
                ("employee_id", "=", (person or self.employee).id),
                ("for_date", "=", day),
            ]
        )

    def _came(self, start, stop, person=None):
        self.create_attendance(person or self.employee, self._at(start), self._at(stop))

    # Approved, moved, taken back

    def test_approved_moved_and_taken_back(self):
        self._came(11, 17)
        self.assertAlmostEqual(self._row().late_time, 3.0, 2)

        off = self._off(8, 11, self.employee)
        self.assertAlmostEqual(self._row().late_time, 0.0, 2)
        self.assertAlmostEqual(self._row().theoretical_work_time, 5.0, 2)

        off.date_to = self._at(10)
        self.assertAlmostEqual(self._row().late_time, 1.0, 2)

        off.unlink()
        self.assertAlmostEqual(self._row().late_time, 3.0, 2)

    def test_nothing_is_left_of_the_lateness_when_nothing_was_owed(self):
        """In only over lunch: every figure of the new measure is zero."""
        self._came(12.25, 12.75)
        self.assertAlmostEqual(self._row().late_time, 4.25, 2)

        self._off(0, 23.9, self.employee)

        row = self._row()
        self.assertEqual(
            (row.late_time, row.early_leave_time, row.theoretical_work_time),
            (0, 0, 0),
        )
        self.assertAlmostEqual(row.first_in, 12.25, 2)

    def test_moved_to_another_day_both_days_follow(self):
        self._came(11, 17)
        self._came(24 + 11, 24 + 17)
        off = self._off(8, 11, self.employee)

        off.write({"date_from": self._at(24 + 8), "date_to": self._at(24 + 11)})

        self.assertAlmostEqual(self._row().late_time, 3.0, 2)
        self.assertAlmostEqual(self._row(date(2026, 11, 10)).late_time, 0.0, 2)

    def test_a_missed_day_is_an_absence_only_while_no_time_off_covers_it(self):
        self.employee.update_extra_attendance_data(
            MONDAY, MONDAY, overwrite_existing=True
        )
        self.assertEqual(self._row().theoretical_work_time, 8.0)

        off = self._off(0, 23.9, self.employee)
        self.assertFalse(self._row())

        off.unlink()
        self.assertEqual(self._row().theoretical_work_time, 8.0)

    def test_the_end_of_a_night_off_is_of_the_evening_it_began(self):
        """Off from midnight to six on Tuesday: Monday's shift owed two hours."""
        self.employee.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "Nights",
                "company_id": self.company.id,
                "attendance_ids": [
                    (5, 0, 0),
                    (
                        0,
                        0,
                        {
                            "dayofweek": "0",
                            "hour_from": 22,
                            "hour_to": 24,
                        },
                    ),
                    (
                        0,
                        0,
                        {
                            "dayofweek": "1",
                            "hour_from": 0,
                            "hour_to": 6,
                        },
                    ),
                ],
            }
        )
        self._came(22, 24)
        self.assertAlmostEqual(self._row().theoretical_work_time, 8.0, 2)

        self._off(
            24, 30, self.employee, calendar_id=self.employee.resource_calendar_id.id
        )

        self.assertAlmostEqual(self._row().theoretical_work_time, 2.0, 2)
        self.assertAlmostEqual(self._row().early_leave_time, 0.0, 2)

    # Public holidays

    def test_a_holiday_entered_afterwards_makes_the_day_extra_work(self):
        self._came(8, 17)
        self.assertAlmostEqual(self._row().actual_work_time, 8.0, 2)

        holiday = self._off(0, 23.9)
        self.assertAlmostEqual(self._row().extra_time, 9.0, 2)

        holiday.unlink()
        self.assertAlmostEqual(self._row().actual_work_time, 8.0, 2)
        self.assertEqual(self._row().extra_time, 0)

    def test_a_holiday_is_for_the_people_it_is_about(self):
        """NEGATIVE: another schedule and another company are not measured again."""
        other_schedule = self._person(
            "Other schedule", resource_calendar_id=self.calendar.copy().id
        )
        other_company = self.env["res.company"].create({"name": "Another"})
        stranger = self._person(
            "Stranger",
            company_id=other_company.id,
            department_id=False,
            resource_calendar_id=other_company.resource_calendar_id.id,
        )
        left = self._person("Left since")
        people = self.employee | other_schedule | stranger | left
        for person in people:
            self._came(8, 17, person)
        left.active = False

        self.assertEqual(
            self._measured(lambda: self._off(0, 23.9)),
            [(self.employee | left, MONDAY, MONDAY)],
        )

    def test_somebody_never_measured_stays_so(self):
        """NEGATIVE: a holiday taken back makes no absences for people with no figures at all."""
        never = self._person("Never badges", since_friday=False)
        holiday = self._off(0, 23.9)
        self.assertEqual(
            self._measured(holiday.unlink), [(self.employee, MONDAY, MONDAY)]
        )
        self.assertEqual(self._measured(lambda: self._off(8, 17, never)), [])

    def test_nobody_is_measured_from_before_their_first_figures(self):
        """NEGATIVE: off from Wednesday to Monday, kept since Friday."""
        friday = date(2026, 11, 6)
        measured = self._measured(lambda: self._off(8 - 5 * 24, 17, self.employee))
        self.assertEqual(measured, [(self.employee, friday, MONDAY)])

    def test_a_holiday_taken_back_makes_no_absence_for_who_has_left(self):
        """NEGATIVE: the last figures of the archived person are of Friday."""
        left = self._person("Left since")
        left.active = False
        holiday = self._off(0, 23.9)

        holiday.unlink()

        self.assertTrue(self._row(), "the one still here missed the day")
        self.assertFalse(self._row(person=left))

    # Not needlessly

    def _measured(self, action):
        """Who is measured again for which days while something is done."""
        calls = []
        with patch.object(
            type(self.env["hr.employee"]),
            "update_extra_attendance_data",
            lambda people, first, last=None, overwrite_existing=False: calls.append(
                (people.sudo(False), first, last)
            )
            or [],
        ):
            action()
        return [
            (people.with_env(self.env), first, last) for people, first, last in calls
        ]

    def test_many_at_once_are_measured_together(self):
        """Two hundred approvals of the same days are one measurement, not two hundred."""
        people = self.employee | self._person("Second") | self._person("Third")

        measured = self._measured(
            lambda: self.env["resource.calendar.leaves"].create(
                [
                    {
                        "name": "Off",
                        "date_from": self._at(start),
                        "date_to": self._at(stop),
                        "resource_id": person.resource_id.id,
                        "calendar_id": self.calendar.id,
                    }
                    for person in people
                    for start, stop in ((8, 17), (24 + 8, 24 + 17))
                ]
            )
        )

        self.assertEqual(measured, [(people, MONDAY, date(2026, 11, 10))])

    def test_a_persons_time_off_beside_a_holiday_is_only_theirs(self):
        """Monday was Second's own; the holiday of Tuesday is everybody's."""
        second = self._person("Second")

        measured = self._measured(
            lambda: self.env["resource.calendar.leaves"].create(
                [
                    {
                        "name": "Off",
                        "date_from": self._at(8),
                        "date_to": self._at(17),
                        "resource_id": second.resource_id.id,
                        "calendar_id": self.calendar.id,
                    },
                    {
                        "name": "Holiday",
                        "date_from": self._at(24),
                        "date_to": self._at(48),
                        "calendar_id": self.calendar.id,
                    },
                ]
            )
        )

        tuesday = date(2026, 11, 10)
        self.assertCountEqual(
            measured, [(second, MONDAY, tuesday), (self.employee, tuesday, tuesday)]
        )

    def test_days_apart_are_measured_without_the_days_between(self):
        off = self._off(8, 17, self.employee)
        measured = self._measured(
            lambda: off.write(
                {"date_from": self._at(72 + 8), "date_to": self._at(72 + 17)}
            )
        )
        self.assertEqual(
            measured,
            [
                (self.employee, MONDAY, MONDAY),
                (self.employee, date(2026, 11, 12), date(2026, 11, 12)),
            ],
        )

    def test_stays_days_apart_are_measured_the_same_way(self):
        """Two people corrected in one go: only the days of the stays."""
        second = self._person("Second")
        for person in self.employee | second:
            self._came(8, 17, person)
            self._came(72 + 8, 72 + 17, person)
        stays = self.env["hr.attendance"].search(
            [
                ("employee_id", "in", (self.employee | second).ids),
                ("check_in", ">=", self._at(0)),
            ]
        )
        thursday = date(2026, 11, 12)

        self.assertEqual(
            self._measured(stays.unlink),
            [
                (self.employee | second, MONDAY, MONDAY),
                (self.employee | second, thursday, thursday),
            ],
        )

    def test_days_to_come_are_not_measured(self):
        """Time off from today for a week: today only; from tomorrow: nothing."""
        measured = self._measured(
            lambda: self._off(9 * 24 + 8, 14 * 24 + 17, self.employee)
        )
        self.assertEqual(
            measured, [(self.employee, date(2026, 11, 18), date(2026, 11, 18))]
        )
        self.assertEqual(
            self._measured(lambda: self._off(15 * 24 + 8, 16 * 24 + 17, self.employee)),
            [],
        )

    def test_off_until_midnight_is_not_the_next_day(self):
        measured = self._measured(lambda: self._off(8, 24, self.employee))
        self.assertEqual(measured, [(self.employee, MONDAY, MONDAY)])

    def test_a_data_migration_measures_nothing(self):
        """As everywhere in the daily figures: a migration measures by itself."""
        leaves = self.env["resource.calendar.leaves"].with_context(migration_mode=True)
        measured = self._measured(
            lambda: leaves.create(
                {
                    "name": "Off",
                    "date_from": self._at(8),
                    "date_to": self._at(17),
                    "resource_id": self.employee.resource_id.id,
                }
            )
        )
        self.assertEqual(measured, [])

    def test_a_new_reason_changes_no_figures(self):
        off = self._off(8, 11, self.employee)
        self.assertEqual(self._measured(lambda: off.write({"name": "Doctor"})), [])

    def test_a_machine_off_duty_is_nobodys_day(self):
        machine = self.env["resource.resource"].create(
            {
                "name": "Press",
                "resource_type": "material",
                "company_id": self.company.id,
            }
        )
        self._came(8, 17)
        self.assertEqual(
            self._measured(
                lambda: self.env["resource.calendar.leaves"].create(
                    {
                        "name": "Repair",
                        "date_from": self._at(8),
                        "date_to": self._at(17),
                        "resource_id": machine.id,
                    }
                )
            ),
            [],
        )

    # The first and the last days there are

    def _absences(self, person):
        return (
            self.env["hr.attendance.extra"]
            .search([("employee_id", "=", person.id)])
            .mapped("for_date")
        )

    def _measure(self, person, first, last):
        person.update_extra_attendance_data(first, last, overwrite_existing=True)

    def test_absences_that_were_the_first_figures_come_back(self):
        """New since Monday and not seen until Wednesday: approved, then refused."""
        newcomer = self._person("Newcomer", since_friday=False)
        self._measure(newcomer, MONDAY, WEDNESDAY)
        days = self._absences(newcomer)
        self.assertEqual(len(days), 3)

        off = self._off(0, 71.9, newcomer)
        self.assertFalse(self._absences(newcomer))
        self._came(72 + 8, 72 + 17, newcomer)

        off.unlink()
        self.assertEqual(self._absences(newcomer), [*days, date(2026, 11, 12)])

    def test_absences_that_were_the_last_figures_come_back(self):
        """The same at the other end, for somebody who has left since."""
        left = self._person("Left since")
        self._measure(left, MONDAY, WEDNESDAY)
        days = self._absences(left)
        self.assertEqual(len(days), 4)
        left.active = False

        off = self._off(0, 5 * 24, left)
        self.assertEqual(self._absences(left), days[:1])

        off.unlink()
        self.assertEqual(self._absences(left), days, "and none after Wednesday")

    def test_off_since_before_the_days_were_measured(self):
        """Approved a week ahead: the days pass with no figures of their own."""
        newcomer = self._person("Newcomer", since_friday=False)
        with freeze_time("2026-11-02 10:00:00"):
            offs = self._off(0, 71.9, newcomer) | self._off(0, 71.9, self.employee)
        people = newcomer | self.employee
        self._measure(people, MONDAY, WEDNESDAY)
        self.assertFalse(self._absences(newcomer))

        offs.unlink()

        for person in people:
            with self.subTest(person=person.name):
                self.assertEqual(len(self._absences(person)[-3:]), 3)
                self.assertEqual(self._absences(person)[-1], WEDNESDAY)
        self.assertEqual(len(self._absences(newcomer)), 3)

    def test_first_figures_taken_by_a_holiday_come_back(self):
        """A holiday entered by mistake and removed, with a day of their own in it."""
        newcomer = self._person("Newcomer", since_friday=False)
        self._measure(newcomer, MONDAY, WEDNESDAY)
        off = self._off(24, 47.9, newcomer)

        holiday = self._off(0, 71.9)
        self.assertFalse(self._absences(newcomer))

        off.unlink()
        self.assertFalse(self._absences(newcomer), "still a holiday")
        holiday.unlink()
        self.assertEqual(len(self._absences(newcomer)), 3)

    def test_a_first_absence_whose_time_off_was_moved(self):
        newcomer = self._person("Newcomer", since_friday=False)
        self._measure(newcomer, MONDAY, date(2026, 11, 10))
        off = self._off(0, 23.9, newcomer)

        off.write({"date_from": self._at(24), "date_to": self._at(47.9)})
        self.assertEqual(self._absences(newcomer), [MONDAY])

        off.unlink()
        self.assertEqual(self._absences(newcomer), [MONDAY, date(2026, 11, 10)])

    def test_time_off_of_somebody_never_measured_makes_no_absences(self):
        """NEGATIVE: approved and refused, before and after the days."""
        never = self._person("Never badges", since_friday=False)
        self._off(0, 71.9, never).unlink()
        self.assertFalse(self._absences(never))

    def test_days_with_nothing_to_take_do_not_begin_the_figures(self):
        """NEGATIVE: a free Saturday, and time off that is still to come."""
        newcomer = self._person("Newcomer", since_friday=False)
        self._off(10 * 24, 11 * 24 - 0.1, newcomer)
        self._measure(newcomer, date(2026, 11, 14), date(2026, 11, 14))
        self._measure(newcomer, date(2026, 11, 19), date(2026, 11, 19))
        self.assertFalse(newcomer.day_off_measured_from)
        self.assertFalse(newcomer.day_off_measured_to)

    def test_the_same_days_off_measured_again_leave_the_employee_untouched(self):
        """A rebuild of the month does not write on everybody who was off."""
        self._off(0, 71.9, self.employee)
        write = self.registry["hr.employee"].write
        with patch.object(
            self.registry["hr.employee"], "write", autospec=True, side_effect=write
        ) as written:
            self._measure(self.employee, MONDAY, WEDNESDAY)
        written.assert_not_called()
        self.assertEqual(
            (self.employee.day_off_measured_from, self.employee.day_off_measured_to),
            (MONDAY, WEDNESDAY),
        )

    # A day that cannot be measured

    def _told(self, action):
        """The warnings on the screen of whoever does something."""
        with patch.object(self.registry["bus.bus"], "_sendone") as sent:
            action()
        return [
            call.args[2]["message"]
            for call in sent.call_args_list
            if call.args[1] == "simple_notification"
        ]

    def _with_monday_broken(self, action):
        details = self.registry["hr.employee"].get_work_time_details

        def broken_on_monday(people, for_date, *args, **kwargs):
            if for_date == MONDAY:
                raise ValueError
            return details(people, for_date, *args, **kwargs)

        with (
            patch.object(
                self.registry["hr.employee"], "get_work_time_details", broken_on_monday
            ),
            self.assertLogs(
                "odoo.addons.hr_attendance_late.models.hr_employee", "ERROR"
            ),
        ):
            return action()

    def test_whoever_approves_learns_which_day_was_not_measured(self):
        """The approval stands, the other day is measured, and they are told."""
        self._came(11, 17)
        self._came(24 + 11, 24 + 17)

        def approve():
            self.off = self._off(0, 24 + 11, self.employee)

        for action in (
            approve,
            lambda: self.off.write({"date_to": self._at(24 + 10)}),
            lambda: self.off.unlink(),
        ):
            messages = self._with_monday_broken(lambda act=action: self._told(act))
            self.assertEqual(len(messages), 1)
            self.assertIn(self.employee.name, messages[0])
            self.assertIn("11/09/2026", messages[0])
            self.assertNotIn("11/10/2026", messages[0])
            self.assertNotIn("more", messages[0])
        self.assertAlmostEqual(self._row(date(2026, 11, 10)).late_time, 3.0, 2)

    def test_whoever_corrects_an_attendance_learns_it_too(self):
        """At a screen, that is: a passage through a door comes with sudo."""
        self._came(11, 17)
        officer = new_test_user(
            self.env,
            "attendance_officer",
            groups="hr_attendance.group_hr_attendance_manager,hr.group_hr_user",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        came = (
            self.env["hr.attendance"]
            .search(
                [
                    ("employee_id", "=", self.employee.id),
                    ("check_in", "=", self._at(11)),
                ]
            )
            .filtered(lambda stay: stay._of_a_person())
        )
        of_the_officer = came.with_user(officer)
        rebuilt = of_the_officer.with_context(days_not_measured_are_reported=True)
        for whose, told in ((of_the_officer, 1), (rebuilt, 0), (came.sudo(), 0)):
            messages = self._with_monday_broken(
                lambda stay=whose: self._told(
                    lambda: stay.write(
                        {"check_out": stay.check_out + timedelta(hours=1)}
                    )
                )
            )
            self.assertEqual(len(messages), told)
        self.assertEqual(
            self._told(
                lambda: came.with_user(officer).write({"check_out": self._at(17)})
            ),
            [],
        )

    def test_the_recompute_says_what_it_could_not_measure(self):
        self._came(11, 17)
        wizard = self.env["hr.attendance.extra.wizard"].create(
            {
                "employee_ids": [(6, 0, self.employee.ids)],
                "start_date": MONDAY,
                "end_date": MONDAY,
                "overwrite_existing": True,
            }
        )
        messages = self._with_monday_broken(lambda: self._told(wizard.execute))
        self.assertEqual(len(messages), 1)
        self.assertIn("11/09/2026", messages[0])
        self.assertEqual(self._told(wizard.execute), [])

    def test_a_rebuild_returns_the_days_it_could_not_measure(self):
        self._came(11, 17)
        failed = self._with_monday_broken(
            lambda: self.employee._recompute_daily_figures(MONDAY, WEDNESDAY)
        )
        self.assertEqual(failed, [(self.employee.id, MONDAY)])

    def test_a_holiday_not_measured_for_many_names_a_few(self):
        for number in range(6):
            self._came(11, 17, self._person(f"Person {number}"))
        self._came(11, 17)
        messages = self._with_monday_broken(
            lambda: self._told(lambda: self._off(0, 23.9))
        )
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].count("11/09/2026"), 5)
        self.assertIn("2", messages[0].split("11/09/2026")[-1])

    def test_nobody_is_told_when_every_day_was_measured(self):
        """NEGATIVE"""
        self._came(11, 17)
        self.assertEqual(self._told(lambda: self._off(8, 11, self.employee)), [])

    def test_a_run_over_many_days_goes_on_after_the_one_that_broke(self):
        self._came(11, 17)
        self._came(24 + 11, 24 + 17)
        tuesday = date(2026, 11, 10)
        self._row(tuesday).late_time = 0
        messages = self._with_monday_broken(
            lambda: self._told(lambda: self._measure(self.employee, MONDAY, tuesday))
        )
        self.assertEqual(messages, [])
        self.assertAlmostEqual(self._row(tuesday).late_time, 3.0, 2)

    # By the people who do it

    def test_the_approver_needs_no_attendance_rights(self):
        """Approved, moved and refused by somebody who sees no attendance at all."""
        if "hr.leave" not in self.env:
            self.skipTest("hr_holidays is not installed")
        approver = new_test_user(
            self.env,
            "time_off_only",
            groups="base.group_user,hr_holidays.group_hr_holidays_manager",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
            tz="UTC",
        )
        kind = self.env["hr.work.entry.type"].create(
            {
                "name": "Whole days",
                "code": "TESTWHOLE",
                "country_id": False,
                "count_as": "absence",
                "request_unit": "day",
                "unit_of_measure": "day",
                "requires_allocation": False,
                "leave_validation_type": "hr",
            }
        )
        self.employee.update_extra_attendance_data(
            MONDAY, MONDAY, overwrite_existing=True
        )
        # Asked for by the person: what an officer enters for somebody else is
        # approved at once in Odoo 20 (hr.leave._process_auto_approve_activities).
        person = new_test_user(
            self.env,
            "asks_for_time_off",
            groups="hr_holidays.group_hr_holidays_employee",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
            tz="UTC",
        )
        self.employee.user_id = person
        leave = (
            self.env["hr.leave"]
            .with_user(person)
            .create(
                {
                    "employee_id": self.employee.id,
                    "work_entry_type_id": kind.id,
                    "request_date_from": MONDAY,
                    "request_date_to": MONDAY,
                }
            )
        )
        self.assertTrue(self._row(), "asked for, not yet approved: still an absence")

        leave = leave.with_user(approver)
        leave.action_approve()
        self.assertEqual(leave.state, "validate")
        self.assertFalse(self._row())

        # Core moves an approved request only in flows of its own
        # (hr_holidays, hr.leave._check_date_state).
        leave.with_context(leave_skip_state_check=True).write(
            {
                "request_date_from": date(2026, 11, 10),
                "request_date_to": date(2026, 11, 10),
            }
        )
        self.assertTrue(self._row(), "the time off was moved to Tuesday")
        self.assertFalse(self._row(date(2026, 11, 10)))

        leave.action_refuse()
        self.assertTrue(self._row(date(2026, 11, 10)))
