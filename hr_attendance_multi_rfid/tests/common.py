"""Moments of a Sofia day, as the database keeps them.

Sofia is two or three hours ahead of UTC, which is exactly what makes a day
there and the same date in UTC different stretches of time - the shape every
test of "the person's own day" has to build. Shared by the attendance tests of
this module and of the modules built on it.
"""

from datetime import datetime, time, timedelta
from types import SimpleNamespace

from lxml import etree
from pytz import timezone, utc

from odoo.tools.safe_eval import safe_eval

from odoo.addons.hr_rfid.tests.hardware import (
    one_door,  # noqa: F401  (the tests of this module take it from here)
)

SOFIA = timezone("Europe/Sofia")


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
    moment = SOFIA.localize(datetime.combine(day, time(hour, minute)))
    return moment.astimezone(utc).replace(tzinfo=None)


def set_public_holidays_aside(env):
    """Hold the public holidays already in the database off every schedule.

    A public holiday with no schedule holds for every schedule of its company
    (resource/models/resource_calendar.py:515) - the demo's, a localisation's,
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
    zone = timezone(tz)

    class BrowserTime(datetime):
        def to_utc(self):
            return zone.localize(self).astimezone(utc)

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
