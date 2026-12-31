"""What the filters of a list show, day by day."""

from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

from dateutil.relativedelta import relativedelta
from lxml import etree

from odoo.tools.safe_eval import safe_eval

THIS_WEEK = [date(2026, 12, 28) + timedelta(days=day) for day in range(7)]


class BrowserTime(datetime):
    """The time of the browser, here the same as the one of the server."""

    def to_utc(self):
        return self


def domain_of_the_filter(env, view, name, today):
    """What a filter asks for on that day.

    :param view: external ID of the search view
    :param name: name of the filter in it
    """
    arch = env["ir.ui.view"].browse(env.ref(view).id).arch
    chosen = etree.fromstring(arch).find(f".//filter[@name='{name}']")
    return safe_eval(
        chosen.get("domain"),
        {
            "datetime": SimpleNamespace(datetime=BrowserTime, time=time),
            "context_today": lambda: today,
            "relativedelta": relativedelta,
        },
    )


def weeks_shown(env, view, name):
    """The bounds of the week a filter shows, for each day from Monday to Sunday.

    :return: the different (from, before) pairs; one pair when the filter shows
             the same week on every day of the week
    """
    return {
        tuple(
            value
            for _field, _operator, value in domain_of_the_filter(env, view, name, today)
        )
        for today in THIS_WEEK
    }


LAST_WEEK = {("2026-12-21 00:00:00", "2026-12-28 00:00:00")}
