"""Moments of a Sofia day, as the database keeps them.

Sofia is two or three hours ahead of UTC, which is exactly what makes a day
there and the same date in UTC different stretches of time - the shape every
test of "the person's own day" has to build. Shared by the attendance tests of
this module and of the modules built on it.
"""

from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from lxml import etree

from odoo import Command
from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.tests.hardware import (
    one_door,  # noqa: F401  (the tests of this module take it from here)
)

SOFIA = ZoneInfo("Europe/Sofia")


def work_rows(days, periods):
    """The rows of a schedule that has the same hours on each of these days.

    :param days: days of the week, as core counts them
    :param periods: (what it is, hour_from, hour_to) of such a day. The one
        called "lunch" only says where the break is: a schedule of Odoo 20
        holds its work, and a break is the time between two rows of it
    """
    return [
        Command.create({"dayofweek": str(day), "hour_from": start, "hour_to": stop})
        for day in days
        for period, start, stop in periods
        if period != "lunch"
    ]


def office_hours(calendar):
    """Eight to noon and one to five, Monday to Friday.

    The schedule a new company gets says only how many hours a day since Odoo
    20; a test about when somebody came needs one that says which.
    """
    calendar.attendance_ids = [
        Command.clear(),
        *work_rows(range(5), (("morning", 8, 12), ("afternoon", 13, 17))),
    ]


def set_core_extra_hours_aside(env):
    """Stop the rules by which core gives extra hours a kind of their own.

    One of them is on in every new database of Odoo 20 and cuts a stay longer
    than the schedule into two records (hr.time.rule). A test about when
    somebody came and left reads one record a stay without it; what holds with
    the rule on is said in test_a_stay_cut_by_the_time_rules.py.
    """
    env["hr.time.rule"].search([]).active = False


def let_core_cut_long_stays(env):
    """The rule of a new database, by which hours over the schedule are extra.

    It counts the time of the kinds of work that are of no country. A company in
    a country with kinds of its own has attendance of those, and no such rule
    until somebody makes one: here the rule counts them as well.
    """
    rule = env.ref("hr_work_entry.hr_time_rule_employee_schedule")
    rule.active = True
    rule.condition_work_entry_type_ids |= env.company.attendance_work_entry_type_id
    return rule


def passage(employee, door, reader, moment):
    """Somebody walks through the door and is let in."""
    return employee.env["hr.rfid.event.user"].create(
        {
            "employee_id": employee.id,
            "door_id": door.id,
            "reader_id": reader.id,
            "event_time": moment,
            "event_action": "1",
        }
    )


def in_sofia(day, hour, minute=0):
    """The moment the clock on a Sofia wall says, as naive UTC."""
    moment = datetime.combine(day, time(hour, minute), SOFIA)
    return moment.astimezone(UTC).replace(tzinfo=None)


def set_public_holidays_aside(env):
    """Hold the public holidays already in the database off every schedule.

    A public holiday with no schedule holds for every schedule of its company
    (resource.calendar, _leave_intervals_batch) - the demo's, a localisation's,
    a customer's - so a test that speaks of an ordinary day finds a holiday on
    it on such a database. They are moved to a schedule nobody in the test
    works on, in SQL: through the ORM core would plan everybody's time off
    again (hr_holidays/models/resource.py, write). Each test then makes the
    holidays it talks about (skill odoo19-gotchas, tests.md).
    """
    aside = env["resource.calendar"].create(
        {"name": "Public holidays set aside (test)"}
    )
    env.flush_all()
    env.cr.execute(
        "UPDATE resource_calendar_leaves SET calendar_id = %s WHERE resource_id IS NULL",
        [aside.id],
    )
    env.invalidate_all()
    return aside


def domain_of_the_filter(view, name, today, tz="UTC"):
    """What a filter of a search view asks for on that day, for a person whose
    clock shows the time of ``tz``. The browser reads the domain; its ``to_utc``
    is not one of Python's."""
    zone = ZoneInfo(tz)

    class BrowserTime(datetime):
        def to_utc(self):
            return self.replace(tzinfo=zone).astimezone(UTC)

    chosen = etree.fromstring(view.arch).find(f".//filter[@name='{name}']")
    return safe_eval(
        chosen.get("domain"),
        {
            "datetime": SimpleNamespace(
                datetime=BrowserTime, time=time, timedelta=timedelta
            ),
            "context_today": lambda: today,
        },
    )
