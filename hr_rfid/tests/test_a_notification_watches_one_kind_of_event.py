# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A zone tells about the event it was asked to watch, and about no other.

The numbers of the events of people and of the system overlap: "8" is a card
refused at a slot for the ones and a refused card of reader 2 for the others.
"""

from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door, run_post_migration


@tagged("post_install", "-at_install", "rfid", "rfid_notification_kind")
class TestANotificationWatchesOneKindOfEvent(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, cls.reader, _out = one_door(cls.env, "Watched", 7303, 7)
        cls.guard = new_test_user(cls.env, login="zone_guard").partner_id
        cls.lab, cls.office = cls.env["hr.department"].create(
            [{"name": "Lab"}, {"name": "Office"}]
        )
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Of the lab", "department_id": cls.lab.id}
        )
        cls.zone = cls._zone()

    @classmethod
    def _zone(cls, **values):
        return cls.env["hr.rfid.zone"].create(
            {"name": "Watched", "door_ids": [Command.set(cls.door.ids)], **values}
        )

    def _notification(self, zone=None, **watched):
        return self.env["hr.rfid.notification"].create(
            {
                "zone_id": (zone or self.zone).id,
                "notify_followers": False,
                "notify_partner_ids": [Command.set(self.guard.ids)],
                **watched,
            }
        )

    def _told(self, make):
        """The notifications that spoke, in the order they did."""
        told = []
        with patch.object(
            type(self.env["hr.rfid.notification"]),
            "notify_by_discuss",
            lambda notification, *_args: told.append(notification),
        ):
            make()
        return told

    def _system_event(self, action):
        return self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.door.controller_id.webstack_id.id,
                "controller_id": self.door.controller_id.id,
                "door_id": self.door.id,
                "timestamp": fields.Datetime.now(),
                "event_action": action,
            }
        )

    def _passage(self, action):
        return self.env["hr.rfid.event.user"].create(
            {
                "door_id": self.door.id,
                "reader_id": self.reader.id,
                "employee_id": self.employee.id,
                "event_time": fields.Datetime.now(),
                "event_action": action,
            }
        )

    def test_a_system_event_does_not_speak_for_a_passage_of_the_same_number(self):
        refused = self._notification(user_event="8")

        self.assertFalse(self._told(lambda: self._system_event("8")))
        self.assertEqual(self._told(lambda: self._passage("8")), [refused])

    def test_a_passage_does_not_speak_for_a_system_event_of_the_same_number(self):
        # "Request Instructions" of a card, "Cloud Card Request" of the system.
        unknown = self._notification(system_event="64")

        self.assertFalse(self._told(lambda: self._passage("64")))
        self.assertEqual(self._told(lambda: self._system_event("64")), [unknown])

    def test_a_rule_of_before_is_still_told_of_both_requests(self):
        """A rule for "64" heard the request of a known card, recorded for the
        person, and the one of an unknown card, recorded for the system. The
        update of the module makes the rule ask for both."""
        for_the_system = self._notification(system_event="64")
        for_people = self._notification(user_event="64")
        other = self._notification(system_event="30")
        both = self._notification(user_event="2", system_event="64")
        both.notify_partner_ids = new_test_user(self.env, "notified_guard").partner_id
        rules = self.env["hr.rfid.notification"].search([])

        run_post_migration(self.env, "19.0.2.38.12", "19.0.2.38.8")

        for rule in for_the_system, for_people:
            self.assertEqual((rule.user_event, rule.system_event), ("64", "64"))
        self.assertEqual((other.user_event, other.system_event), (False, "30"))
        self.assertEqual((both.user_event, both.system_event), ("2", "64"))
        beside = self.env["hr.rfid.notification"].search([]) - rules
        self.assertEqual((beside.user_event, beside.system_event), ("64", False))
        self.assertEqual(beside.zone_id, both.zone_id)
        self.assertEqual(beside.notify_partner_ids, both.notify_partner_ids)
        for make in self._passage, self._system_event:
            told = self._told(lambda make=make: make("64"))
            self.assertIn(for_the_system, told)
            self.assertIn(for_people, told)

    def test_the_codes_people_and_the_system_share(self):
        """Another shared code would need the same care as "64"."""
        fields_ = self.env["hr.rfid.notification"]._fields
        of_people, of_the_system = (
            {code for code, _label in fields_[name].selection}
            for name in ("user_event", "system_event")
        )
        self.assertEqual(of_people & of_the_system, {"64"})

    def test_asked_directly_it_answers_the_same(self):
        refused = self._notification(user_event="8")
        event = self._system_event("8")

        self.assertFalse(self._told(lambda: refused.process_event(event)))

    def test_each_zone_asks_for_its_own_departments(self):
        of_the_office = self._zone(
            permitted_department_ids=[Command.set(self.office.ids)]
        )
        of_the_lab = self._zone(permitted_department_ids=[Command.set(self.lab.ids)])
        self._notification(zone=of_the_office, user_event="2")
        heard = self._notification(zone=of_the_lab, user_event="2")

        self.assertEqual(self._told(lambda: self._passage("2")), [heard])
