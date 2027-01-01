# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An event says in which department the person was then, not is now."""

from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_event_department")
class TestAnEventKeepsItsDepartment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, cls.reader, _out = one_door(cls.env, "Moves", 7305, 9)
        cls.lab, cls.office = cls.env["hr.department"].create(
            [{"name": "Lab"}, {"name": "Office"}]
        )
        cls.now = fields.Datetime.now()
        cls.moved, cls.colleague = cls.env["hr.employee"].create(
            [
                {
                    "name": "Moved",
                    "department_id": cls.lab.id,
                    "date_version": "2020-01-01",
                },
                {"name": "Colleague", "department_id": cls.office.id},
            ]
        )

    def _event(self, days_ago=0, **values):
        return self.env["hr.rfid.event.user"].create(
            {
                "door_id": self.door.id,
                "reader_id": self.reader.id,
                "employee_id": self.moved.id,
                "event_action": "2",
                "event_time": self.now - timedelta(days=days_ago),
                **values,
            }
        )

    def test_a_move_does_not_rewrite_what_was(self):
        before = self._event(1)
        self.assertEqual(before.department_id, self.lab)

        self.moved.department_id = self.office
        self.env.flush_all()
        self.env.invalidate_all()

        self.assertEqual(before.department_id, self.lab)
        self.assertEqual(self._event().department_id, self.office)

    def test_an_event_given_to_another_person_follows_the_person(self):
        event = self._event()
        event.employee_id = self.colleague
        self.assertEqual(event.department_id, self.office)
        event.employee_id = False
        self.assertFalse(event.department_id)

    def test_the_card_says_who_and_in_which_department(self):
        card = self.env["hr.rfid.card"].create(
            {"number": "0730500001", "employee_id": self.moved.id}
        )
        event = self._event(employee_id=False, card_id=card.id)
        self.assertEqual(event.employee_id, self.moved)
        self.assertEqual(event.department_id, self.lab)

    def test_an_event_reported_after_the_move_is_of_the_old_department(self):
        self.moved.create_version(
            {
                "date_version": self.now.date() - timedelta(days=10),
                "department_id": self.office.id,
            }
        )
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(self._event(20).department_id, self.lab)
        self.assertEqual(self._event(5).department_id, self.office)

    def test_the_day_of_the_move_is_the_day_where_the_person_works(self):
        """At 23:00 UTC it is already the next day in Sofia."""
        self.moved.tz = "Europe/Sofia"
        self.moved.create_version(
            {"date_version": "2026-03-10", "department_id": self.office.id}
        )
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(
            self._event(event_time="2026-03-09 23:00:00").department_id, self.office
        )
        self.assertEqual(
            self._event(event_time="2026-03-09 21:00:00").department_id, self.lab
        )

    def test_an_event_leaves_no_note_that_it_was_created(self):
        """One such note for every passage filled the table of messages."""
        system = self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.door.controller_id.webstack_id.id,
                "timestamp": self.now,
                "event_action": "30",
            }
        )
        for event in self._event(), system:
            self.assertFalse(event.message_ids, event._name)
            self.assertFalse(
                event.env.context.get("mail_create_nolog"),
                "What is done with the event later is noted as before",
            )
