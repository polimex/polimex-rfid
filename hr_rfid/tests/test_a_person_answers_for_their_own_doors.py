"""Saving a person asks about that person's doors, not about a colleague's.

A person may not hold one door through two access groups: the controller keeps
one right per card and door. The check for it used to look at EVERYBODY in the
groups the person was given, so one colleague who held a door twice - from the
days the rule only wrote to the log, or archived long ago - kept every
newcomer out of those groups, with a message about doors the newcomer's own
groups did not share.

What is promised:

- a new employee is saved into groups in which somebody else holds a door
  twice;
- the same when that somebody is archived;
- the same for a contact;
- a person who would hold a door twice themselves is refused, by their name;
- a door that reaches a group through the group it inherits counts as its
  door;
- the question of the GROUP is still asked of everybody: a door added to a
  group is refused when it gives one of its people that door twice.
"""

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_access_group", "rfid_own_doors")
class TestAPersonAnswersForTheirOwnDoors(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, no_hardware_commands=True))
        cls.Settings = cls.env["ir.config_parameter"].sudo()
        company = cls.env.company
        module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Own Doors Module",
                "serial": "234741",
                "key": "0000",
                "hw_version": "10.3",
                "version": "1.35",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": company.id,
            }
        )
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Own Doors Ctrl",
                "ctrl_id": 41,
                "serial_number": "7741",
                "webstack_id": module.id,
                "hw_version": "12",
                "sw_version": "030",
                "mode": 1,
                "inputs": 1,
                "outputs": 1,
                "readers": 1,
            }
        )
        cls.front, cls.back, cls.store = (
            cls.env["hr.rfid.door"].create(
                {
                    "name": name,
                    "number": number,
                    "controller_id": ctrl.id,
                    "company_id": company.id,
                }
            )
            for number, name in enumerate(("Front", "Back", "Store"), start=1)
        )
        Group = cls.env["hr.rfid.access.group"]
        cls.office, cls.yard, cls.cleaners = (
            Group.create({"name": name, "company_id": company.id})
            for name in ("Office", "Yard", "Cleaners")
        )
        cls.office.add_doors(cls.front)
        cls.yard.add_doors(cls.back)
        cls.cleaners.add_doors(cls.front)  # the door Office opens too
        cls.department = cls.env["hr.department"].create(
            {
                "name": "Own Doors Department",
                "company_id": company.id,
                "hr_rfid_allowed_access_groups": [
                    (6, 0, (cls.office | cls.yard | cls.cleaners).ids)
                ],
            }
        )
        # Somebody who holds Front twice, from the days it was only logged.
        cls.Settings.set_param("hr_rfid.raise_if_duplicate_doors", "False")
        cls.colleague = cls._employee("Colleague Of Old", cls.office | cls.cleaners)
        cls.visitor_of_old = cls._contact("Visitor Of Old", cls.office | cls.cleaners)
        cls.Settings.set_param("hr_rfid.raise_if_duplicate_doors", "True")

    @classmethod
    def _employee(cls, name, groups):
        employee = cls.env["hr.employee"].create(
            {
                "name": name,
                "department_id": cls.department.id,
                "company_id": cls.env.company.id,
            }
        )
        employee.write(
            {
                "hr_rfid_access_group_ids": [
                    (0, 0, {"access_group_id": group.id}) for group in groups
                ]
            }
        )
        return employee

    @classmethod
    def _contact(cls, name, groups):
        contact = cls.env["res.partner"].create({"name": name})
        contact.write(
            {
                "hr_rfid_access_group_ids": [
                    (0, 0, {"access_group_id": group.id}) for group in groups
                ]
            }
        )
        return contact

    def _groups_of(self, person):
        return person.hr_rfid_access_group_ids.mapped("access_group_id")

    def test_a_new_employee_is_not_refused_for_a_colleague(self):
        newcomer = self._employee("Newcomer", self.office | self.yard)

        self.assertEqual(self._groups_of(newcomer), self.office | self.yard)

    def test_an_archived_colleague_keeps_nobody_out(self):
        self.colleague.active = False

        newcomer = self._employee("Newcomer", self.office | self.yard)

        self.assertEqual(self._groups_of(newcomer), self.office | self.yard)

    def test_a_new_contact_is_not_refused_for_another_visitor(self):
        visitor = self._contact("New Visitor", self.office | self.yard)

        self.assertEqual(self._groups_of(visitor), self.office | self.yard)

    def test_a_contact_given_a_group_is_not_refused_for_another_visitor(self):
        visitor = self.env["res.partner"].create({"name": "New Visitor"})

        visitor.add_acc_gr(self.office)

        self.assertEqual(self._groups_of(visitor), self.office)

    def test_an_employee_who_holds_a_door_twice_is_refused_by_name(self):
        """NEGATIVE: the rule itself stands."""
        with self.assertRaises(ValidationError) as refusal:
            self._employee("Twice At The Front", self.office | self.cleaners)

        self.assertIn("Twice At The Front", refusal.exception.args[0])
        self.assertIn("Front", refusal.exception.args[0])

    def test_a_contact_who_holds_a_door_twice_is_refused_by_name(self):
        """NEGATIVE: the rule itself stands for a contact too."""
        with self.assertRaises(ValidationError) as refusal:
            self._contact("Visitor Twice", self.office | self.cleaners)

        self.assertIn("Visitor Twice", refusal.exception.args[0])

    def test_a_door_of_an_inherited_group_is_a_door_of_the_group(self):
        """NEGATIVE: Night opens Store itself and Front through Office."""
        night = self.env["hr.rfid.access.group"].create(
            {"name": "Night", "company_id": self.env.company.id}
        )
        night.add_doors(self.store)
        night.inherited_ids = [(4, self.office.id)]
        self.department.hr_rfid_allowed_access_groups = [(4, night.id)]

        with self.assertRaises(ValidationError) as refusal:
            self._employee("Day And Night", self.office | night)

        self.assertIn("Front", refusal.exception.args[0])

    def test_a_door_added_to_a_group_still_asks_everybody_in_it(self):
        """NEGATIVE: the group's own question is asked of all its people."""
        guard = self._employee("Guard", self.yard | self.office)

        with self.assertRaises(ValidationError) as refusal:
            self.yard.add_doors(self.front)

        self.assertIn(guard.name, refusal.exception.args[0])
