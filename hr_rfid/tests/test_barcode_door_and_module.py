# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The door of the barcode readers in the hands of the operator: its buttons,
its zone, and what becomes of it when the module is replaced or deleted.

It is a door like the others, with one difference: no controller stands behind
it. The doors of the controllers are in every test too, working as before."""

from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.barcode import KEY, BarcodeCase


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestTheBarcodeDoorAmongTheOthers(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.barcode_door = cls._open_the_door_to_everybody()
        cls.barcode_door.name = "Ticket gate"
        cls.controller = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Ordinary controller",
                "ctrl_id": 91,
                "webstack_id": cls.test_webstack_10_3_id.id,
            }
        )
        cls.ordinary_door = cls.env["hr.rfid.door"].create(
            {
                "name": "Ordinary door",
                "number": 1,
                "controller_id": cls.controller.id,
            }
        )
        cls.env["hr.rfid.reader"].create(
            [
                {
                    "name": "R%s" % number,
                    "number": number,
                    "reader_type": str(number - 1),
                    "controller_id": cls.controller.id,
                    "door_id": cls.ordinary_door.id,
                }
                for number in (1, 2)
            ]
        )

    def _commands(self, kind):
        return self.env["hr.rfid.command"].search([("cmd", "=", kind)])

    def test_both_doors_in_a_zone_with_anti_passback(self):
        """The controller is told of its door; the barcode door has nobody to
        be told, and is in the zone all the same."""
        before = self._commands("DE")

        zone = self.env["hr.rfid.zone"].create(
            {
                "name": "Both doors",
                "company_id": self.company.id,
                "anti_pass_back": True,
                "door_ids": [(6, 0, (self.barcode_door | self.ordinary_door).ids)],
            }
        )

        self.assertEqual(zone.door_ids.mapped("apb_mode"), [True, True])
        self.assertEqual(
            (self._commands("DE") - before).mapped("controller_id"), self.controller
        )

        before = self._commands("DE")
        zone.anti_pass_back = False
        self.assertEqual(zone.door_ids.mapped("apb_mode"), [False, False])
        self.assertEqual(
            (self._commands("DE") - before).mapped("controller_id"), self.controller
        )

    def test_the_buttons_say_why_the_door_does_not_obey(self):
        for button in ("open_door", "close_door", "arm_door", "disarm_door"):
            said = getattr(self.barcode_door, button)()["params"]
            self.assertEqual(said["type"], "warning", button)
            self.assertIn("barcode or QR code", said["message"], button)
            self.assertNotIn("camera", said["message"], button)

    def _all_at_once(self, doors, button):
        """What the operator is told by the window for several doors, and the
        controllers that got the order."""
        wizard = self.env["hr.rfid.door.open.close.wiz"].create(
            {"doors": [(6, 0, doors.ids)], "time": 3}
        )
        ordered = []
        with patch.object(
            type(self.controller),
            "change_output_state",
            lambda controller, *args, **kwargs: ordered.append(controller),
        ):
            return getattr(wizard, button)()["params"], ordered

    def test_several_doors_at_once(self):
        for button in ("open_doors", "close_doors"):
            said, ordered = self._all_at_once(self.ordinary_door, button)
            self.assertEqual((said["type"], ordered), ("success", [self.controller]))

            both = self.barcode_door | self.ordinary_door
            said, ordered = self._all_at_once(both, button)
            self.assertEqual((said["type"], ordered), ("warning", [self.controller]))
            self.assertIn("Ticket gate", said["message"])
            self.assertNotIn("Ordinary door", said["message"])

            said, ordered = self._all_at_once(self.barcode_door, button)
            self.assertEqual((said["type"], ordered), ("warning", []))


class ManagedCase(BarcodeCase):
    """What the manager of the module's company does, and nobody else may."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = new_test_user(
            cls.env,
            login="barcode_manages_modules",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
        )

    def _refused_for_a_module_of_others(self, action):
        """Neither for one the manager does not see nor for one that is only
        shared with the manager's company."""
        self.module.company_id = self.env["res.company"].create(
            {"name": "Barcode Neighbour"}
        )
        for shared in (self.env["res.company"], self.company):
            self.module.shared_company_ids = shared
            with (
                self.subTest(shared=bool(shared)),
                mute_logger(
                    "odoo.addons.base.models.ir_access",
                    "odoo.addons.base.models.ir_model",
                ),
                self.assertRaises(AccessError),
            ):
                action()
            self.env.invalidate_all()
            self.assertEqual(self.module.barcode_door_id, self.door)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAModuleIsReplaced(ManagedCase):
    """The barcode module broke and another one is put in its place: people go
    on passing with the access they have."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()
        cls.readers = cls.module.barcode_reader_ids
        cls.new_module = cls._a_module("481340", "4B4B")

    def _replace(self, **how):
        self.env["hr.rfid.webstack.replace.wiz"].with_user(self.manager).create(
            {
                "source_webstack_id": self.module.id,
                "destination_webstack_id": self.new_module.id,
                **how,
            }
        ).confirm_transfer()
        self.env.invalidate_all()

    def _passes_at_the_new_module(self):
        reply = self._scans(
            [self._quick(self.employee_card.barcode_number)],
            module=self.new_module,
            key="4B4B",
        )
        self.assertEqual(reply.json()[0]["cmd"], {"reader": 1, "type": 0})

    def _the_door_came(self):
        self.assertEqual(self.new_module.barcode_reader_ids, self.readers)
        self.assertEqual(self.new_module.barcode_door_id, self.door)
        self.assertFalse(self.module.barcode_reader_ids)
        self.assertEqual(self.door.reader_ids, self.readers)

    def test_the_door_and_its_access_come_along(self):
        old_scan = self._scan_of(self._ask(self.employee_card.barcode_number))

        self._replace()

        self._the_door_came()
        self.assertFalse(self.module.active)
        self.assertEqual(old_scan.door_id, self.door, "its history stays with it")
        self.assertIn(self.door.name, self.new_module.message_ids[0].body)
        self._passes_at_the_new_module()

    def test_a_module_of_another_company_is_not_replaced(self):
        self._refused_for_a_module_of_others(self._replace)
        self.assertFalse(self.new_module.barcode_reader_ids)

    def test_the_people_of_a_company_it_is_shared_with_go_on_passing(self):
        other = self.env["res.company"].create({"name": "Barcode Tenant"})
        self.module.shared_company_ids = other
        guest = self.env["res.partner"].create(
            {"name": "Tenant", "company_id": other.id}
        )
        group = self.env["hr.rfid.access.group"].create(
            {"name": "Tenants", "company_id": other.id}
        )
        group.add_doors(self.door)
        card = self.env["hr.rfid.card"].create(
            {
                "number": "2222233333",
                "card_input_type": "w34",
                "card_type": self.barcode_type.id,
                "contact_id": guest.id,
                "company_id": other.id,
            }
        )
        guest.add_acc_gr(group)
        given = self.env["hr.rfid.card.door.rel"].search([("card_id", "=", card.id)])
        self.assertEqual(given.door_id, self.door)

        self._replace()

        self.assertEqual(self.new_module.shared_company_ids, other)
        self.assertTrue(given.exists())
        reply = self._scans(
            [self._quick(card.barcode_number)], module=self.new_module, key="4B4B"
        )
        self.assertEqual(reply.json()[0]["cmd"], {"reader": 1, "type": 0})

    def test_the_new_module_was_already_scanned_at(self):
        """Its first scan made it readers and a door of its own."""
        answer = self._scans(
            [self._quick("FIRST")], module=self.new_module, key="4B4B"
        ).json()[0]
        scan = self._scan_of(answer)
        own_door, own_reader = scan.door_id, scan.reader_id
        self.assertNotEqual(own_door, self.door)
        validator = self.env["hr.rfid.barcode.validator"].create(
            {"name": "Of that door", "door_ids": [(6, 0, own_door.ids)]}
        )

        self._replace()

        self._the_door_came()
        self.assertFalse(own_door.exists())
        self.assertFalse(own_reader.exists())
        self.assertEqual(scan.door_id, self.door)
        self.assertEqual(scan.reader_id, self.readers.filtered(lambda r: r.number == 1))
        self.assertEqual(scan.system_event_id.door_id, self.door)
        self.assertEqual(validator.door_ids, self.door)
        self._passes_at_the_new_module()

    def test_access_already_given_to_the_new_door_is_not_lost_unasked(self):
        own_door = self.new_module._bc_reader(1).door_ids
        self.test_ag_partner_1.add_doors(own_door)

        with self.assertRaisesRegex(ValidationError, "Replace Existing"):
            self._replace()
        self._replace(replace_existing=True)

        self._the_door_came()
        self.assertFalse(own_door.exists())
        self.assertIn(self.door, self.test_ag_partner_1.door_ids.door_id)

    def test_a_reader_only_the_new_module_has_joins_the_door(self):
        self.readers.filtered(lambda r: r.number == 2).unlink()
        self.readers = self.readers.exists()
        self.new_module._bc_reader(1)
        second = self.new_module._bc_reader(2)

        self._replace()

        self.assertEqual(self.new_module.barcode_reader_ids, self.readers | second)
        self.assertEqual(self.door.reader_ids, self.readers | second)

    def test_a_module_without_barcode_readers_is_replaced_as_before(self):
        """NEGATIVE: and what the new one has of its own is left alone."""
        own_door = self.new_module._bc_reader(1).door_ids
        self.module = self._a_module("481341", "4C4C")

        self._replace()

        self.assertEqual(self.new_module.barcode_door_id, own_door)
        self.assertFalse(self.module.active)


@tagged("post_install", "-at_install", "rfid", "rfid_barcode")
class TestAModuleOrAReaderIsDeleted(ManagedCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door = cls._open_the_door_to_everybody()

    def test_the_door_goes_with_the_module(self):
        """A door of nobody would stay, seen by every company."""
        self._ask(self.employee_card.barcode_number)
        other_door = self._a_module("481350", "5A5A")._bc_reader(1).door_ids

        self.module.with_user(self.manager).unlink()

        self.assertFalse(self.door.exists())
        self.assertFalse(self.employee_card.door_rel_ids)
        self.assertTrue(other_door.exists())

    def test_a_module_of_another_company_is_not_deleted(self):
        self._refused_for_a_module_of_others(self.module.with_user(self.manager).unlink)

    def test_the_door_goes_with_its_last_reader(self):
        first, second = self.module.barcode_reader_ids

        first.unlink()
        self.assertTrue(self.door.exists())
        self.assertEqual(self.door.reader_ids, second)

        second.unlink()
        self.assertFalse(self.door.exists())
        self.assertEqual(
            self._scans([self._quick("X")], key=KEY).json()[0]["cmd"]["type"],
            1,
            "the next scan makes a new door, with access for nobody",
        )

    def test_the_door_of_a_controller_stays_without_its_readers(self):
        """NEGATIVE: as before."""
        controller = self.env["hr.rfid.ctrl"].create(
            {
                "name": "Ordinary controller",
                "ctrl_id": 92,
                "webstack_id": self.test_webstack_10_3_id.id,
            }
        )
        door = self.env["hr.rfid.door"].create(
            {"name": "Ordinary", "number": 1, "controller_id": controller.id}
        )
        reader = self.env["hr.rfid.reader"].create(
            {
                "name": "R1",
                "number": 1,
                "reader_type": "0",
                "controller_id": controller.id,
                "door_id": door.id,
            }
        )

        reader.unlink()

        self.assertTrue(door.exists())
