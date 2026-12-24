# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A card that changes hands opens what the new holder may open now.

It used to take the doors of every access the new holder ever had - expired,
not started yet or with its visits used up - and kept the previous holder's
schedule on the doors both may open.
"""

from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location

from odoo import fields
from odoo.modules.module import get_module_resource
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("standard", "at_install", "rfid", "rfid_card", "rfid_new_holder")
class TestACardOpensWhatItsHolderMayNow(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.now = fields.Datetime.now()
        cls.hall = one_door(cls.env, "Hall", 7181, 5)[0]
        cls.gym = one_door(cls.env, "Gym", 7182, 6)[0]
        cls.always, cls.other_schedule = cls.env["hr.rfid.time.schedule"].search(
            [], order="number", limit=2
        )
        cls.first, cls.second = cls.env["res.partner"].create(
            [{"name": "First holder"}, {"name": "Second holder"}]
        )
        cls._member(cls.first, cls._group("Hall", cls.hall))
        cls.card = cls.env["hr.rfid.card"].create(
            {
                "number": "0718100001",
                "card_type": cls.env.ref("hr_rfid.hr_rfid_card_type_def").id,
                "contact_id": cls.first.id,
            }
        )

    @classmethod
    def _group(cls, name, door, schedule=None):
        group = cls.env["hr.rfid.access.group"].create({"name": name})
        cls.env["hr.rfid.access.group.door.rel"].create(
            {
                "access_group_id": group.id,
                "door_id": door.id,
                "time_schedule_id": (schedule or cls.always).id,
            }
        )
        return group

    @classmethod
    def _member(cls, person, group, **values):
        return cls.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": group.id,
                "contact_id": person.id,
                "activate_on": cls.now - timedelta(days=30),
                **values,
            }
        )

    def _doors(self):
        return self.card.door_rel_ids.door_id

    def test_the_card_starts_with_the_doors_of_its_holder(self):
        self.assertEqual(self._doors(), self.hall)

    def test_access_that_gives_nothing_now_gives_no_door(self):
        for reason, values in (
            ("expired", {"expiration": self.now - timedelta(days=1)}),
            ("not started", {"activate_on": self.now + timedelta(days=1)}),
            (
                "used up",
                {"visits_counting": True, "permitted_visits": 1, "visits_counter": 1},
            ),
        ):
            with self.subTest(reason=reason):
                holder = self.env["res.partner"].create({"name": reason})
                self._member(holder, self._group(reason, self.gym), **values)

                self.card.contact_id = holder

                self.assertFalse(self._doors())
                self.card.contact_id = self.first
                self.assertEqual(self._doors(), self.hall)

    def test_access_with_visits_left_gives_its_doors(self):
        """NEGATIVE: the visits stop only the one who has none."""
        self._member(
            self.second,
            self._group("Gym", self.gym),
            visits_counting=True,
            permitted_visits=2,
            visits_counter=1,
        )

        self.card.contact_id = self.second

        self.assertEqual(self._doors(), self.gym)

    def test_the_schedule_is_the_new_holders(self):
        self._member(
            self.second, self._group("Hall by day", self.hall, self.other_schedule)
        )

        self.card.contact_id = self.second

        self.assertEqual(self._doors(), self.hall)
        self.assertEqual(self.card.door_rel_ids.time_schedule_id, self.other_schedule)

    def test_a_door_added_to_a_group_goes_to_those_who_may_enter_now(self):
        group = self._group("Season", self.hall)
        self._member(self.second, group, expiration=self.now - timedelta(days=1))
        self.card.contact_id = self.second

        self.env["hr.rfid.access.group.door.rel"].create(
            {
                "access_group_id": group.id,
                "door_id": self.gym.id,
                "time_schedule_id": self.always.id,
            }
        )

        self.assertFalse(self._doors())

    def test_the_controller_asks_for_the_pin_of_the_new_holder(self):
        self.first.hr_rfid_pin_code = "1111"
        self.second.hr_rfid_pin_code = "2222"
        self._member(self.second, self.first.hr_rfid_access_group_ids.access_group_id)
        commands = self.env["hr.rfid.command"].search(
            [("controller_id", "=", self.hall.controller_id.id)]
        )
        commands.status = "Success"

        self.card.contact_id = self.second

        written = commands.search(
            [("controller_id", "=", self.hall.controller_id.id), ("cmd", "=", "D1")],
            order="id desc",
            limit=1,
        )
        self.assertNotIn(written, commands)
        self.assertEqual(written.pin_code, "2222")

    def test_several_cards_change_hands_at_once(self):
        other = self.card.create(
            {
                "number": "0718100002",
                "card_type": self.card.card_type.id,
                "contact_id": self.first.id,
            }
        )
        self.assertEqual(other.door_rel_ids.door_id, self.hall)

        (self.card | other).write({"contact_id": self.second.id})

        self.assertFalse((self.card | other).door_rel_ids)

    def test_the_update_takes_away_doors_of_access_that_gives_nothing(self):
        self._member(
            self.first,
            self._group("Gym", self.gym),
            expiration=self.now - timedelta(days=1),
        )
        self.env["hr.rfid.card.door.rel"].create(
            {
                "card_id": self.card.id,
                "door_id": self.gym.id,
                "time_schedule_id": self.always.id,
            }
        )
        self.env["base"].flush()
        spec = spec_from_file_location(
            "holder_migration",
            get_module_resource(
                "hr_rfid", "migrations", "15.0.2.5.23", "post-migrate.py"
            ),
        )
        migration = module_from_spec(spec)
        spec.loader.exec_module(migration)

        migration.migrate(self.env.cr, "15.0.2.5.22")
        self.env.cache.invalidate()

        self.assertEqual(self._doors(), self.hall)
