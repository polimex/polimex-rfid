"""The scheduled check settles the same stays without asking about each one.

Every few hours the check looks for stays that outlasted the day of their
person. With one short schedule anywhere in the database every ordinary day of
the whole history is long enough to be looked at, and each one cost several
questions to the database.

What is promised: the same stays are settled as if each had been judged by
itself - whatever the schedule, the leave, the holiday, the change of schedule
or the time zone - and a longer history of ordinary days asks no more of the
database than a short one.
"""

from datetime import date, timedelta

from odoo import Command, fields
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from .common import in_sofia
from .test_a_new_entry_after_a_forgotten_badge import ForgottenBadgeCase

DAY = (("morning", 8.0, 12.0), ("lunch", 12.0, 13.0), ("afternoon", 13.0, 17.0))

# Two weeks of winter, a Monday to a Sunday, and the Sunday the clocks change.
MONDAY = date(2026, 3, 16)
THE_CLOCKS_CHANGE = date(2026, 3, 29)


@tagged("post_install", "-at_install", "rfid_attendance_zone", "rfid_alike_days")
class TestTheCheckAsksEachKindOfDayOnce(ForgottenBadgeCase):
    time_zone = "Europe/Sofia"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["hr.attendance"].search([]).unlink()
        cls.env.company.auto_check_out_tolerance = 1.0
        cls.short = cls._weekly_calendar(
            "Four hours", {"01234": DAY[:1]}, hours_per_day=4.0
        )
        cls.full = cls._weekly_calendar(
            "Eight hours", {"01234": DAY}, hours_per_day=8.0
        )

    def _two_weeks_in_turn(self, name, even, odd):
        """A schedule whose weeks take turns, from long before the stays on."""
        first = MONDAY - timedelta(weeks=20)
        return self.env["resource.calendar"].create(
            {
                "name": name,
                "company_id": self.company.id,
                "calendar_type": "variable",
                "hours_per_week": 30.0,
                "days_per_week": 5.0,
                "hours_per_day": 8.0,
                "attendance_ids": [
                    Command.create(
                        {
                            "date": first + timedelta(weeks=week, days=day),
                            "hour_from": start,
                            "hour_to": stop,
                            "recurrency": True,
                            "recurrency_type": "weeks",
                            "recurrency_interval": 2,
                            "recurrency_end_type": "forever",
                        }
                    )
                    for week, periods in enumerate((even, odd))
                    for day in range(5)
                    for period, start, stop in periods
                    if period != "lunch"
                ],
            }
        )

    def _stay_of(self, person, day, hours, came=8, **values):
        start = in_sofia(day, came)
        return {
            "employee_id": person.id,
            "check_in": start,
            "check_out": start + timedelta(hours=hours),
            "in_mode": "rfid",
            **values,
        }

    def _create(self, stays):
        return (
            self.env["hr.attendance"].with_context(no_validity_check=True).create(stays)
        )

    def _settled_by_the_check(self, stays):
        with mute_logger("odoo.addons.hr_attendance_multi_rfid.models.hr_attendance"):
            self.env["hr.attendance"].check_for_incomplete_attendances()
        return stays.filtered("forgotten_badge")

    def _asked(self):
        """How many questions the check asks when there is nothing to settle."""
        self.env.flush_all()
        self.env.invalidate_all()
        before = self.env.cr.sql_log_count
        self.env["hr.attendance"].check_for_incomplete_attendances()
        return self.env.cr.sql_log_count - before

    def _on_leave(self, person, day, hour_from, hour_to):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": "Off",
                "resource_id": person.resource_id.id if person else False,
                "calendar_id": person.resource_calendar_id.id if person else False,
                "company_id": self.company.id,
                "date_from": in_sofia(day, hour_from),
                "date_to": in_sofia(day, hour_to),
                "count_as": "absence",
            }
        )

    def _with_history(self, person, schedules, first=None):
        """The person with a contract, and the schedules that came later.

        :param first: the first schedule is entered from this day only, later
                      than the contract
        """
        begins = person.version_id
        begins.contract_date_start = date(2025, 1, 1)
        for day, calendar in schedules.items():
            person.create_version(
                {"date_version": day, "resource_calendar_id": calendar.id}
            )
        if first:
            begins.date_version = first
        return person

    def test_the_same_stays_are_settled(self):
        """Every kind of person and day the limit depends on, judged both ways."""
        friday = {"0123": DAY, "4": DAY[:1]}
        moved = self._with_history(
            self._person("Moved to a short day", self.full),
            {MONDAY + timedelta(days=8): self.short},
        )
        abroad = self.env["res.company"].create({"name": "Another tolerance"})
        abroad.write({"auto_check_out": True, "auto_check_out_tolerance": 3.0})
        off = self.env["res.company"].create({"name": "Without the check"})
        off.auto_check_out = False
        two_weeks = self._two_weeks_in_turn("Two weeks", DAY, DAY[:1])
        no_fixed_hours = self._weekly_calendar(
            "No fixed hours",
            {},
            calendar_type="undefined",
            hours_per_day=0.0,
            hours_per_week=0.0,
        )
        nights = self._weekly_calendar(
            "Night",
            {"01234": (("morning", 0.0, 6.0), ("afternoon", 22.0, 24.0))},
            hours_per_day=8.0,
        )
        # The schedule of the company stands in where a person has none.
        self.company.resource_calendar_id = self.full
        this_monday = fields.Date.today() - timedelta(
            days=fields.Date.today().weekday()
        )
        people = {
            "full": self._person("Full", self.full),
            "short": self._person("Short", self.short),
            "friday": self._person(
                "Short Friday",
                self._weekly_calendar("Short Friday", friday, hours_per_day=7.2),
            ),
            "two weeks": self._person("Two weeks", two_weeks),
            "night": self._person("Night", nights),
            "floating": self._person(
                "Floating",
                self._weekly_calendar(
                    "Floating", {}, hours_per_day=6.0, calendar_type="undefined"
                ),
            ),
            "every day": self._person(
                "Every day from two",
                self._every_day_calendar(
                    "From two", (("morning", 2.0, 8.0),), hours_per_day=6.0
                ),
            ),
            "moved": moved,
            "off": self._person("On leave", self.full),
            "elsewhere": self._person("New York", self.full, tz="America/New_York"),
            # Odoo 20 keeps nobody without a time zone: theirs is the company's.
            "no zone": self._person("No zone", self.full, tz=self.company.tz or "UTC"),
            "abroad": self._person("Abroad", self.full, company_id=abroad.id),
            "unchecked": self._person("Unchecked", self.full, company_id=off.id),
            # Core gives the day of somebody with no fixed hours all its hours,
            # whatever schedule the company or the person has now.
            "free": self._person("Free", no_fixed_hours),
            "was free": self._with_history(
                self._person("Was free", no_fixed_hours),
                {MONDAY + timedelta(days=30): self.full},
            ),
            # The contract is older than the first schedule entered for it.
            "before the first": self._with_history(
                self._person("Before the first", self.short),
                {MONDAY + timedelta(days=60): self.full},
                first=MONDAY + timedelta(days=30),
            ),
            # Their day off is measured by the nights they work now.
            "nights now": self._with_history(
                self._person("Nights now", self.full),
                {MONDAY + timedelta(days=30): nights},
            ),
            "nights until Monday": self._with_history(
                self._person("Nights until Monday", self.full),
                {
                    MONDAY + timedelta(days=30): nights,
                    this_monday + timedelta(days=7): no_fixed_hours,
                },
            ),
        }
        self._on_leave(people["off"], MONDAY + timedelta(days=1), 12, 17)
        self._on_leave(None, MONDAY + timedelta(days=2), 13, 23)
        stays = self._create(
            [
                self._stay_of(person, MONDAY + timedelta(days=n), hours, came)
                for person in people.values()
                for n in range(14)
                for came, hours in (
                    # Around each of the limits, one after the other.
                    (0, (5.5, 7.5, 9.5, 11.5)[n % 4]),
                    (12, (9.5, 5.5, 11.5, 7.5)[n % 4]),
                )
            ]
        )
        stays |= self._create(
            [
                self._stay_of(
                    self._person("Typed", self.full), MONDAY, 30, in_mode="manual"
                )
            ]
        )
        by_itself = stays.filtered(lambda stay: stay.stay_is_not_credible())
        self.assertGreater(len(by_itself), 50)
        self.assertGreater(len(stays - by_itself), 50)

        # Whoever is asked first must not lend the others a limit not theirs.
        closed = [
            (stay.id, stay.employee_id.id, stay.check_in, stay.check_out)
            for stay in stays
            if stay.in_mode != "manual"
        ]
        for in_this_order in (closed, closed[::-1]):
            self.assertEqual(
                self.env["hr.attendance"]._closed_too_late(in_this_order), by_itself
            )

        self.assertEqual(self._settled_by_the_check(stays), by_itself)

    def test_a_longer_history_asks_no_more(self):
        """Two weeks of ordinary days, then ten: the same questions."""
        person = self._person("Always there", self.full)

        def weeks(first, last):
            return self._create(
                [
                    self._stay_of(person, MONDAY - timedelta(days=7 * week - n), 9)
                    for week in range(first, last)
                    for n in range(5)
                ]
            )

        weeks(1, 3)
        short_history = self._asked()
        weeks(3, 11)

        self.assertLessEqual(self._asked(), short_history)

    def test_a_shorter_day_does_not_lend_its_limit(self):
        """NEGATIVE: one Monday of leave says nothing about the other Mondays."""
        person = self._person("Half a day off", self.full)
        self._on_leave(person, MONDAY, 12, 17)
        off, ordinary = (
            self._create([self._stay_of(person, day, 9)])
            for day in (MONDAY, MONDAY + timedelta(days=7))
        )

        self.assertEqual(self._settled_by_the_check(off | ordinary), off)

    def test_nor_does_the_other_week(self):
        """NEGATIVE: full days one week, four hours the next, a Monday each."""
        person = self._person(
            "In turn", self._two_weeks_in_turn("In turn", DAY, DAY[:1])
        )
        full, short = (
            self._create([self._stay_of(person, day, 6)])
            for day in (MONDAY, MONDAY + timedelta(days=7))
        )

        self.assertEqual(self._settled_by_the_check(full | short), short)

    def test_nor_does_a_holiday(self):
        person, other = (self._person(name, self.full) for name in ("One", "Two"))
        self._on_leave(None, MONDAY, 12, 17)
        stays = self._create(
            [
                self._stay_of(who, MONDAY + timedelta(days=n), 9)
                for who in (person, other)
                for n in (0, 7)
            ]
        )

        self.assertEqual(self._settled_by_the_check(stays), stays[0] | stays[2])

    def test_the_day_the_clocks_change_is_its_own(self):
        """From one to eight is seven hours; on the last Sunday of March, six."""
        rows = (("morning", 1.0, 2.0), ("lunch", 2.0, 5.0), ("afternoon", 5.0, 8.0))
        person = self._person(
            "From one", self._every_day_calendar("From one", rows, hours_per_day=4.0)
        )
        ordinary, shorter = (
            self._create(
                [self._stay_of(person, THE_CLOCKS_CHANGE - timedelta(days=ago), 6.5, 1)]
            )
            for ago in (7, 0)
        )

        self.assertEqual(self._settled_by_the_check(ordinary | shorter), shorter)

    def test_the_days_after_a_change_of_schedule_have_the_new_limit(self):
        """From full days to four hours: the same day of the two weeks, two limits."""
        changed = MONDAY + timedelta(days=7)
        person = self._with_history(
            self._person("From full to short", self.full), {changed: self.short}
        )
        before, after = (
            self._create([self._stay_of(person, day, 6)])
            for day in (changed - timedelta(days=14), changed)
        )
        later = self._create([self._stay_of(person, changed + timedelta(days=7), 6)])

        self.assertEqual(
            self._settled_by_the_check(before | after | later), after | later
        )

    def test_an_open_stay_past_its_day_is_still_settled(self):
        person = self._person("Forgot", self.full)
        stay = self._create(
            [
                {
                    "employee_id": person.id,
                    "in_mode": "rfid",
                    "check_in": fields.Datetime.now() - timedelta(days=2),
                }
            ]
        )

        self.assertEqual(self._settled_by_the_check(stay), stay)
