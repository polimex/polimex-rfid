# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The check of every minute reads the accesses to be changed, and no others."""

from datetime import timedelta
from itertools import product

from odoo import fields
from odoo.tests import TransactionCase, tagged
from odoo.tools import SQL


def should_change(rel, now):
    """What the check did before, access by access: what has ended is taken
    away, what has begun and has visits left is given."""
    ended = bool(rel.expiration and rel.expiration < now)
    if rel.state:
        return ended
    return (
        rel.activate_on <= now
        and not ended
        and (
            not rel.visits_counting
            or rel.permitted_visits <= 0
            or rel.visits_counter < rel.permitted_visits
        )
    )


@tagged("post_install", "-at_install", "rfid", "rfid_every_minute")
class TestTheCheckOfEveryMinute(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.group = cls.env["hr.rfid.access.group"].create({"name": "Every minute"})
        cls.now = fields.Datetime.now()

    def _mix(self, model, holder, holder_model):
        """Every kind of access there may be, with a right and a wrong state."""
        day = timedelta(days=1)
        kinds = list(
            product(
                (self.now - 9 * day, self.now + day),
                (None, self.now - day, self.now + 9 * day),
                # counted, permitted, used
                (
                    (False, 0, 0),
                    (False, 3, 3),
                    (True, 0, 5),
                    (True, 3, 2),
                    (True, 3, 3),
                    (True, 3, 4),
                    (None, None, None),
                    (True, 3, None),
                ),
                (True, False),
            )
        )
        values = {}
        if holder == "employee_id":
            office = self.env["hr.department"].create({"name": "Every minute"})
            office.hr_rfid_allowed_access_groups = self.group
            # The group is given below. Given by the department as well, the two
            # overlap as soon as they fall in different seconds.
            office.hr_rfid_default_access_group = False
            values["department_id"] = office.id
        people = self.env[holder_model].create(
            [{"name": f"Holder {number}", **values} for number in range(len(kinds))]
        )
        rels = self.env[model].create(
            [{holder: person.id, "access_group_id": self.group.id} for person in people]
        )
        self.env.flush_all()
        for rel, (start, end, (counted, permitted, used), state) in zip(
            rels, kinds, strict=True
        ):
            # As the database may have it: the stored state is put aside from
            # what the dates say.
            self.env.cr.execute(
                SQL(
                    "UPDATE %s SET activate_on = %s, expiration = %s,"
                    " visits_counting = %s, permitted_visits = %s,"
                    " visits_counter = %s, state = %s, internal_state = %s"
                    " WHERE id = %s",
                    SQL.identifier(rels._table),
                    start,
                    end,
                    counted,
                    permitted,
                    used,
                    state,
                    state,
                    rel.id,
                )
            )
        self.env.invalidate_all()
        return rels

    def _the_same_as_before(self, model, holder, holder_model):
        rels = self._mix(model, holder, holder_model)
        before = {rel: rel.state for rel in rels}
        expected = {
            rel: not state if should_change(rel, self.now) else state
            for rel, state in before.items()
        }
        self.assertIn(True, [expected[rel] != before[rel] for rel in rels])

        self.env[model]._check_expirations()

        self.env.invalidate_all()
        self.assertEqual({rel: rel.state for rel in rels}, expected)
        self.assertEqual({rel: rel.internal_state for rel in rels}, expected)

    def test_employees(self):
        self._the_same_as_before(
            "hr.rfid.access.group.employee.rel", "employee_id", "hr.employee"
        )

    def test_contacts(self):
        self._the_same_as_before(
            "hr.rfid.access.group.contact.rel", "contact_id", "res.partner"
        )

    def test_used_up_visits_are_not_read_every_minute(self):
        """A gym keeps years of used passes with no end date."""
        model = "hr.rfid.access.group.contact.rel"
        people = self.env["res.partner"].create(
            [{"name": f"Used pass {number}"} for number in range(20)]
        )
        used = self.env[model].create(
            [
                {
                    "contact_id": person.id,
                    "access_group_id": self.group.id,
                    "visits_counting": True,
                    "permitted_visits": 1,
                    "visits_counter": 1,
                }
                for person in people
            ]
        )
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertFalse(any(used.mapped("state")))
        self.env.invalidate_all()

        self.env[model]._check_expirations()

        field = used._fields["visits_counter"]
        self.assertFalse(
            [rel for rel in used if field._get_cache(self.env).get(rel.id) is not None],
            "Accesses that do not change were read from the database",
        )
