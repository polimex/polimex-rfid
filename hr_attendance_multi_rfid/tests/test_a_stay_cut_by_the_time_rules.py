# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A stay longer than the schedule is still one stay.

Odoo 20 writes the hours over the schedule as attendance of their own: from
eight to seven becomes eight to five and five to seven. The person came once and
left once, so the doors, the rebuild, the check for forgotten badges and the
operator's corrections all have to read the two records as one.
"""

from datetime import UTC, timedelta

from freezegun import freeze_time

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged

from .common import let_core_cut_long_stays
from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase


class CutStayCase(ForgottenBadgeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.rule = let_core_cut_long_stays(cls.env)
        # Core compares a stay with the schedule the person had that day; before
        # their first one every hour is extra.
        cls.employee.contract_date_start = cls.monday.date() - timedelta(days=30)

    def _hours(self, employee=None):
        return sum(self._stays(employee).mapped("worked_hours"))

    def _times(self, employee=None):
        return [(stay.check_in, stay.check_out) for stay in self._stays(employee)]

    def _a_long_monday(self):
        """In at eight, out at seven in the evening: nine and one is ten hours."""
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 19))
        self.assertEqual(
            self._times(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 17)),
                (self.at(self.monday, 17), self.at(self.monday, 19)),
            ],
        )


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_cut_stay")
class TestAStayCutByTheTimeRules(CutStayCase):
    def test_both_parts_say_the_door_made_them(self):
        self._a_long_monday()

        stays = self._stays()
        self.assertEqual(stays.mapped("in_mode"), ["rfid", "rfid"])
        self.assertEqual(stays.mapped("out_mode"), ["rfid", "rfid"])
        self.assertAlmostEqual(self._hours(), 10.0)

    def test_the_doors_and_the_rebuild_tell_one_story(self):
        self._a_long_monday()
        self._in(self.at(self.tuesday, 8))
        self._out(self.at(self.tuesday, 17))

        self._assert_the_doors_tell_one_story()
        self.assertEqual(len(self._stays()), 3)

    def test_the_last_exit_moves_the_end_of_the_whole_stay(self):
        """Out at seven, back at the door at half past: half an hour more, once."""
        self.zone.overwrite_check_out = True
        self._a_long_monday()

        self._out(self.at(self.monday, 19.5))

        self.assertEqual(
            self._times(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 17)),
                (self.at(self.monday, 17), self.at(self.monday, 19.5)),
            ],
        )
        self.assertAlmostEqual(self._hours(), 10.5)
        self._assert_the_doors_tell_one_story()

    def test_a_door_without_a_clock_moves_it_too(self):
        """Taken off the zone by hand, with no passage: the end is now, once."""
        self.zone.overwrite_check_out = True
        self._a_long_monday()

        with freeze_time(self.at(self.monday, 20)):
            self.zone.person_left(self.employee)

        self.assertEqual(
            self._times(),
            [
                (self.at(self.monday, 8), self.at(self.monday, 17)),
                (self.at(self.monday, 17), self.at(self.monday, 20)),
            ],
        )
        self.assertAlmostEqual(self._hours(), 11.0)

    def test_a_forgotten_badge_closed_days_later_is_settled_once(self):
        """In on Monday at eight, a record closed on Tuesday evening.

        Cut at five on Monday, neither part looks too long by itself.
        """
        stay = self._machine_stay(self.at(self.monday, 8), self.at(self.tuesday, 16))
        self.assertGreater(len(self._stays()), 1, "the starting point")

        self.env["hr.attendance"].check_for_incomplete_attendances()

        self.assertEqual(
            self._story(),
            [(self.at(self.monday, 8), self.at(self.monday, 17), True)],
        )
        self.assertAlmostEqual(stay.worked_hours, 8.0)

    def test_a_day_of_extra_hours_alone_is_settled_to_an_ordinary_one(self):
        """On a day off the whole stay is extra hours, and is settled as such."""
        self.calendar.attendance_ids.filtered(
            lambda row: row.dayofweek == str(self.monday.weekday())
        ).unlink()
        stay = self._machine_stay(self.at(self.monday, 8), self.at(self.tuesday, 7))
        self.assertTrue(stay.time_rule_id, "the starting point")

        self.env["hr.attendance"].check_for_incomplete_attendances()

        self.assertEqual(
            self._story(),
            [(self.at(self.monday, 8), self.at(self.monday, 16), True)],
        )
        self.assertTrue(stay.time_rule_id, "still a day of extra hours")

    def test_in_one_piece_again_it_is_ordinary_work(self):
        """A day of extra hours alone, about to be measured anew."""
        self.calendar.attendance_ids.unlink()
        stay = self._machine_stay(self.at(self.monday, 8), self.at(self.monday, 12))
        extra = stay.work_entry_type_id
        self.assertTrue(stay.time_rule_id, "the starting point")

        stay._as_one_record()

        self.assertFalse(stay.time_rule_id)
        self.assertEqual(
            stay.work_entry_type_id, self.company.attendance_work_entry_type_id
        )
        self.assertNotEqual(stay.work_entry_type_id, extra)

    def test_in_one_piece_again_it_keeps_the_kind_of_work_chosen(self):
        """NEGATIVE: the office said what work it was, no rule did."""
        self._a_long_monday()
        stay = self._stays()[0]
        chosen = self.company.attendance_work_entry_type_id.copy(
            {"name": "Work elsewhere", "code": "RFIDELSE"}
        )
        stay.with_context(skip_time_rules=True).work_entry_type_id = chosen

        stay._as_one_record()

        self.assertEqual(self._times(), [(stay.check_in, self.at(self.monday, 19))])
        self.assertEqual(stay.work_entry_type_id, chosen)

    def test_a_stay_opened_again_has_no_end(self):
        """NEGATIVE: the extra hours cut off it do not say when they left."""
        self._a_long_monday()
        stay = self._stays()[0]
        stay.with_context(no_validity_check=True, skip_time_rules=True).write(
            {"check_out": False, "break_duration": 0.0}
        )

        self.assertFalse(stay._left_at())

    def test_with_count_nothing_every_part_is_marked(self):
        self.company.forgotten_badge_policy = "ignore"
        self._machine_stay(self.at(self.monday, 8), self.at(self.tuesday, 7))
        before = self._times()

        self.env["hr.attendance"].check_for_incomplete_attendances()

        self.assertEqual(self._times(), before)
        self.assertTrue(all(self._stays().mapped("forgotten_badge")))

    def test_a_long_day_inside_its_limit_is_left_alone(self):
        """NEGATIVE: ten hours on an eight-hour day with two of tolerance."""
        self._a_long_monday()
        self.company.auto_check_out_tolerance = 4.0
        before = self._story()

        self.env["hr.attendance"].check_for_incomplete_attendances()

        self.assertEqual(self._story(), before)

    def test_what_the_operator_corrects_is_theirs_whole(self):
        """They type that the person came at nine: a rebuild keeps all of it."""
        self._a_long_monday()

        self._stays()[0].check_in = self.at(self.monday, 9)
        before = self._times()
        self._rebuild()

        self.assertEqual(self._stays().mapped("in_mode"), ["manual"] * len(before))
        self.assertEqual(self._times(), before)

    def test_a_refused_day_does_not_come_back(self):
        """NEGATIVE: the manager refused it; the rebuild does not approve it again."""
        self._a_long_monday()
        self._stays()[0].action_refuse()

        self._rebuild()

        self.assertEqual(set(self._stays().mapped("state")), {"refused"})
        self.assertEqual(len(self._stays()), 2)

    def test_a_rebuild_from_the_second_day_leaves_the_night_before(self):
        """A stay from Monday evening to Tuesday, cut after midnight."""
        self._in(self.at(self.monday, 16))
        self._out(self.at(self.tuesday, 1.5))
        self._in(self.at(self.tuesday, 8))
        self._out(self.at(self.tuesday, 17))
        before = self._times()
        day = self.tuesday.date()

        self.employee.recalc_attendance(day, day)

        self.assertEqual(self._times(), before)

    def test_hours_nobody_was_there_are_no_stay(self):
        """A company that writes the missing hours down as attendance too."""
        self._in(self.at(self.monday, 8))
        self._out(self.at(self.monday, 12))
        stay = self._stays()
        missing = self.env["hr.time.rule"].create(
            {
                "name": "Missing hours (test)",
                "threshold_operator": "less_than",
                "calendar_source": "employee",
                "work_entry_type_id": self.rule.work_entry_type_id.id,
            }
        )
        vals = stay._get_time_rule_output_vals(
            missing, self.at(self.monday, 13), self.at(self.monday, 17), 0
        )
        mark = self.env["hr.attendance"].with_context(skip_time_rules=True).create(vals)

        self.assertEqual(mark.in_mode, "technical")
        self.assertFalse(mark._of_a_person())
        self.assertEqual(stay._parts_of_the_stay(), stay)
        self.assertEqual(self.employee._last_stay(), stay)


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_break")
class TestTheBreakOfTheSchedule(ForgottenBadgeCase):
    """Eight to five on 08-12 / 13-17 is eight hours, as it was in Odoo 19."""

    def _monday(self, start, stop, **values):
        return self.env["hr.attendance"].create(
            {
                "employee_id": self.employee.id,
                "check_in": self.at(self.monday, start),
                "check_out": self.at(self.monday, stop) if stop else False,
                **values,
            }
        )

    def test_the_break_is_written_on_the_record(self):
        stay = self._monday(8, 17)

        self.assertEqual((stay.break_duration, stay.worked_hours), (1.0, 8.0))

    def test_only_the_part_of_it_inside_the_stay(self):
        """In at half past twelve: half the break was before they came."""
        stay = self._monday(12.5, 17)

        self.assertEqual((stay.break_duration, stay.worked_hours), (0.5, 4.0))

    def test_it_follows_the_times(self):
        stay = self._monday(8, False)
        self.assertEqual(stay.break_duration, 0.0)

        stay.check_out = self.at(self.monday, 17)
        self.assertEqual(stay.worked_hours, 8.0)

        stay.check_out = self.at(self.monday, 12)
        self.assertEqual((stay.break_duration, stay.worked_hours), (0.0, 4.0))

        stay.check_out = False
        self.assertEqual(stay.break_duration, 0.0)

    def test_a_break_somebody_typed_stays(self):
        """Half an hour only, says the operator, and then corrects the exit."""
        stay = self._monday(8, 17, break_duration=0.5)

        stay.check_out = self.at(self.monday, 18)

        self.assertEqual((stay.break_duration, stay.worked_hours), (0.5, 9.5))

    def test_a_door_never_fails_on_a_break_longer_than_the_stay(self):
        """Three hours of break typed; the doors then shorten the day to two."""
        stay = self._monday(8, 17, break_duration=3.0)

        stay.with_context(rfid_machinery_write=True).check_out = self.at(
            self.monday, 10
        )

        self.assertEqual((stay.break_duration, stay.worked_hours), (2.0, 0.0))

    def test_an_operator_is_told_of_a_break_longer_than_the_stay(self):
        """NEGATIVE: what a person typed is not changed behind their back."""
        stay = self._monday(8, 17, break_duration=3.0).with_context(lang="en_US")

        with self.assertRaises(ValidationError) as caught:
            stay.check_out = self.at(self.monday, 10)

        self.assertIn("Breaks cannot be longer", str(caught.exception))

    def test_it_follows_a_corrected_arrival(self):
        """In at one, not at eight: the break was before they came."""
        stay = self._monday(8, 17)

        stay.check_in = self.at(self.monday, 13)

        self.assertEqual((stay.break_duration, stay.worked_hours), (0.0, 4.0))

    def test_it_follows_the_person(self):
        """Entered for the wrong person: the break is of the right one."""
        straight = self._person(
            "Without a break",
            self._every_day_calendar("Straight 8-17", (("morning", 8.0, 17.0),)),
        )
        stay = self._monday(8, 17)

        stay.employee_id = straight

        self.assertEqual((stay.break_duration, stay.worked_hours), (0.0, 9.0))

    def test_a_break_outside_the_stretch_asked_about_is_not_given(self):
        """NEGATIVE: from eight to eleven, and the break begins at noon."""
        begins, ends = (
            self.at(self.monday, hour).replace(tzinfo=UTC) for hour in (8, 11)
        )

        self.assertEqual(
            self.employee._schedule_breaks(self.calendar, begins, ends), []
        )

    def test_a_schedule_without_hours_of_the_clock_has_no_break(self):
        """NEGATIVE: 22 hours a day, no matter when, on call at the site."""
        self.employee.resource_calendar_id = self.env["resource.calendar"].create(
            {
                "name": "On call",
                "company_id": self.company.id,
                "attendance_ids": [
                    Command.create({"dayofweek": str(day), "duration_hours": 22.0})
                    for day in range(7)
                ],
            }
        )
        self.assertTrue(self.employee.resource_calendar_id._is_duration_based())

        stay = self._machine_stay(self.at(self.monday, 20), self.at(self.tuesday, 4))

        self.assertEqual((stay.break_duration, stay.worked_hours), (0.0, 8.0))

    def test_two_people_in_one_write_have_each_their_own(self):
        straight = self._person(
            "No break",
            self._every_day_calendar("Straight 8-16", (("morning", 8.0, 16.0),)),
        )
        stays = self._monday(8, 10) | self.env["hr.attendance"].create(
            {
                "employee_id": straight.id,
                "check_in": self.at(self.monday, 8),
                "check_out": self.at(self.monday, 10),
            }
        )

        stays.check_out = self.at(self.monday, 16)

        self.assertEqual(stays.mapped("break_duration"), [1.0, 0.0])

    def test_the_time_between_two_shifts_is_no_break(self):
        """NEGATIVE: eight to eleven and three to seven, four hours between."""
        self.employee.resource_calendar_id = self._every_day_calendar(
            "Split", (("morning", 8.0, 11.0), ("afternoon", 15.0, 19.0))
        )

        self.assertEqual(self._monday(8, 19).break_duration, 0.0)

    def test_the_operator_sees_it_before_saving(self):
        form = Form(self.env["hr.attendance"])
        form.employee_id = self.employee
        form.check_in = self.at(self.monday, 8)
        form.check_out = self.at(self.monday, 17)

        self.assertEqual(form.break_duration, 1.0)
        stay = form.save()
        self.assertEqual((stay.break_duration, stay.worked_hours), (1.0, 8.0))

    def test_the_break_just_typed_stays_when_the_times_change(self):
        """Typed first, the times corrected after it, all before saving."""
        for existing in (False, True):
            with self.subTest(existing=existing):
                form = Form(
                    self._monday(8, 17) if existing else self.env["hr.attendance"]
                )
                form.employee_id = self.employee
                form.check_in = self.at(self.monday, 8)
                form.check_out = self.at(self.monday, 17)
                form.break_duration = 0.5

                form.check_out = self.at(self.monday, 18)

                self.assertEqual(form.break_duration, 0.5)
                stay = form.save()
                self.assertEqual(stay.break_duration, 0.5)
                stay.unlink()

    def test_the_break_of_the_schedule_follows_each_change_of_the_times(self):
        """NEGATIVE: nobody typed it, so it is the schedule's every time."""
        form = Form(self._monday(8, 17))

        form.check_out = self.at(self.monday, 11)
        self.assertEqual(form.break_duration, 0.0)
        form.check_out = self.at(self.monday, 16)
        self.assertEqual(form.break_duration, 1.0)


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_check_out_hour")
class TestACompanyThatClosesAtAFixedHour(ForgottenBadgeCase):
    """Odoo 20 can also check everybody out at one hour of the day."""

    def test_the_hour_of_the_company_ends_the_stay(self):
        self.company.write(
            {"auto_check_out_mode": "specific_time", "auto_check_out_specific_time": 20}
        )
        stay = self._machine_stay(self.at(self.monday, 8))

        self.env["hr.attendance"]._cron_auto_check_out()

        self.assertEqual(stay.check_out, self.at(self.monday, 20))
        self.assertEqual(stay.out_mode, "auto_check_out")
        self.assertEqual(stay.in_mode, "rfid", "nobody corrected it by hand")

    def test_one_that_cannot_be_closed_does_not_keep_the_others_open(self):
        """Somebody typed a day over an open stay; everybody else goes home."""
        self.company.write(
            {"auto_check_out_mode": "specific_time", "auto_check_out_specific_time": 20}
        )
        blocked = self._machine_stay(self.at(self.monday, 8))
        typed = self._machine_stay(self.at(self.monday, 9), self.at(self.monday, 10))
        other = self.env["hr.employee"].create(
            {
                "name": "Goes Home",
                "tz": self.employee.tz,
                "resource_calendar_id": self.employee.resource_calendar_id.id,
            }
        )
        home = self._machine_stay(self.at(self.monday, 9), employee=other)

        with self.assertLogs(
            "odoo.addons.hr_attendance_multi_rfid.models.hr_attendance", "WARNING"
        ):
            self.env["hr.attendance"]._cron_auto_check_out()

        self.assertEqual(home.check_out, self.at(self.monday, 20))
        self.assertFalse(blocked.check_out)
        self.assertTrue(blocked.forgotten_badge, "somebody is told to correct it")
        self.assertFalse(
            blocked.message_ids.filtered(
                lambda m: "automatically checked out" in (m.body or "")
            ),
            "nobody is told that it was closed",
        )

        typed.unlink()
        self.env["hr.attendance"]._cron_auto_check_out()

        self.assertEqual(blocked.check_out, self.at(self.monday, 20))
        self.assertFalse(blocked.forgotten_badge, "closed like everybody else's")

    def test_one_it_could_not_close_stays_marked_when_they_leave_the_next_day(self):
        """NEGATIVE: thirty-three hours are not to pass for a day of work."""
        self._in(self.at(self.monday, 8))
        stay = self._stays()
        stay.with_context(rfid_machinery_write=True).forgotten_badge = True

        self._out(self.at(self.monday, 41))

        self.assertEqual(stay.check_out, self.at(self.monday, 41))
        self.assertTrue(stay.forgotten_badge)

    def test_a_long_stay_is_not_moved_there(self):
        """NEGATIVE: the tolerance says nothing in such a company."""
        self.company.auto_check_out_mode = "specific_time"
        stay = self._machine_stay(
            self.at(self.monday, 8), self.at(self.monday, 8) + timedelta(hours=14)
        )

        self.env["hr.attendance"]._cron_auto_check_out()

        self.assertFalse(stay.forgotten_badge)
        self.assertEqual(stay.check_out, self.at(self.monday, 22))
