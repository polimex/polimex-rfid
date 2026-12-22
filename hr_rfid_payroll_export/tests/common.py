# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Shared by the tests of this module and of the payroll systems built on it."""


def set_passes_aside(env):
    """Move the passes already in the database ten years back.

    The file holds every pass of the company in the period, so a test that
    names its lines finds also the passes of the demo or of a customer's
    copy. In SQL: through the ORM a changed pass builds its attendance again.
    """
    env.flush_all()
    env.cr.execute(
        "UPDATE hr_rfid_event_user SET event_time = event_time - INTERVAL '10 years'"
    )
    env.invalidate_all()
