# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Whoever may see the controllers and the doors can open them.

A viewer watches, an officer gives access, a manager sets the hardware up. The
officer has the controllers and the doors in the menu, the viewer gets to them
from the events: each of these screens opens for them, without what only the
others work with.
"""

from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import Form
from odoo.tests.common import new_test_user, tagged

from odoo.addons.hr_rfid.tests.test_webstack_sharing import SharedModuleCase


@tagged("standard", "post_install", "-at_install", "rfid", "rfid_security")
class TestEveryRoleOpensWhatItIsShown(SharedModuleCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        def user(role, company):
            return new_test_user(
                cls.env,
                login=f"opens_{role}_{company.id}",
                groups=f"base.group_user,hr_rfid.hr_rfid_group_{role}",
                company_id=company.id,
                company_ids=[Command.set(company.ids)],
            )

        cls.viewer = user("viewer", cls.company_a)
        cls.officer = user("officer", cls.company_a)
        cls.viewer_b = user("viewer", cls.company_b)
        cls.officer_b = user("officer", cls.company_b)
        cls.viewer_c = user("viewer", cls.company_c)

        cls.controller = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Entrance controller",
                "ctrl_id": 7,
                "hw_version": "6",
                "outputs": 4,
                "inputs": 4,
                "time_schedules": 15,
                "webstack_id": cls.test_webstack_10_3_id.id,
            }
        )
        cls.entrance = cls.env["hr.rfid.door"].create(
            {
                "name": "Entrance",
                "number": 1,
                "controller_id": cls.controller.id,
            }
        )
        reader = cls.env["hr.rfid.reader"].create(
            {
                "name": "Entrance reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": cls.controller.id,
                "door_id": cls.entrance.id,
            }
        )
        cls.schedule = cls.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", cls.company_a.id), ("number", ">", 0)], limit=1
        )
        cls.output_schedule = cls.env["hr.rfid.ctrl.output.ts"].create(
            {
                "controller_id": cls.controller.id,
                "output_number": 1,
                "time_schedule_id": cls.schedule.id,
            }
        )
        cls.input_mask = cls.env["hr.rfid.ctrl.input.mask"].create(
            {
                "controller_id": cls.controller.id,
                "i_number": 1,
                "i_mask": True,
            }
        )
        cls.zone = cls.env["hr.rfid.zone"].create(
            {
                "name": "Ground floor",
                "company_id": cls.company_a.id,
                "door_ids": [Command.set(cls.entrance.ids)],
            }
        )
        cls.controller.read_status()
        cls.env["hr.rfid.ctrl.emergency.group"].create(
            {
                "name": "Fire",
                "controller_ids": [Command.set(cls.controller.ids)],
            }
        )
        cls.system_event = cls.env["hr.rfid.event.system"].create(
            {
                "webstack_id": cls.test_webstack_10_3_id.id,
                "controller_id": cls.controller.id,
                "door_id": cls.entrance.id,
                "event_action": "25",
                "timestamp": fields.Datetime.now(),
            }
        )
        cls.env["hr.rfid.event.user"].create(
            {
                "ctrl_addr": 7,
                "reader_id": reader.id,
                "door_id": cls.entrance.id,
                "employee_id": cls.test_employee_id.id,
                "card_id": cls.test_card_employee.id,
                "event_action": "1",
                "event_time": fields.Datetime.now(),
            }
        )
        cls.env.flush_all()

    def _open_everything(self, user):
        """Open one record of every kind the user may read in its forms, and
        the lists and cards it is shown in.

        :return: the kinds that were opened, and what was refused
        """
        opened, refused = set(), []
        for name in sorted(self.registry):
            model = self.env[name]
            if (
                not name.startswith("hr.rfid.")
                or model._abstract
                or model._transient
                or not model._auto
            ):
                continue
            as_user = model.with_user(user)
            if not as_user.has_access("read"):
                continue
            record = as_user.search([], limit=1)
            if not record:
                continue
            for view in self.env["ir.ui.view"].search(
                [
                    ("model", "=", name),
                    ("mode", "=", "primary"),
                    ("type", "in", ("form", "list", "kanban")),
                ]
            ):
                self.env.invalidate_all()
                try:
                    if view.type == "form":
                        Form(record, view=view)
                    else:
                        arch = etree.fromstring(
                            as_user.get_view(view.id, view.type)["arch"]
                        )
                        as_user.web_search_read(
                            [],
                            {
                                node.get("name"): {}
                                for node in arch.iter("field")
                                if node.get("name") in model._fields
                            },
                            limit=5,
                        )
                    opened.add(name)
                except AccessError as error:
                    refused.append(f"{view.xml_id}: {error}")
        return opened, refused

    def test_every_role_opens_its_screens(self):
        for user in (self.viewer, self.officer, self.manager_a):
            with self.subTest(user=user.login):
                opened, refused = self._open_everything(user)
                self.assertFalse(refused, "\n".join(refused))
                self.assertLessEqual(
                    {
                        "hr.rfid.ctrl",
                        "hr.rfid.door",
                        "hr.rfid.reader",
                        "hr.rfid.event.system",
                        "hr.rfid.event.user",
                        "hr.rfid.ctrl.emergency.group",
                        "hr.rfid.card",
                    },
                    opened,
                )

    def test_the_company_a_module_is_shared_with_opens_them_too(self):
        self.test_webstack_10_3_id.shared_company_ids = [
            Command.set(self.company_b.ids)
        ]
        for user in (self.viewer_b, self.officer_b, self.manager_b):
            with self.subTest(user=user.login):
                opened, refused = self._open_everything(user)
                self.assertFalse(refused, "\n".join(refused))
                self.assertLessEqual(
                    {"hr.rfid.ctrl", "hr.rfid.door", "hr.rfid.event.system"}, opened
                )

    def test_the_viewer_reads_when_an_output_works_and_does_not_change_it(self):
        shown = self.controller.with_user(self.viewer).web_read(
            {
                "output_ts_ids": {
                    "fields": {
                        "output_number": {},
                        "time_schedule_id": {"fields": {"display_name": {}}},
                    }
                }
            }
        )[0]["output_ts_ids"][0]
        self.assertEqual(shown["output_number"], 1)
        self.assertEqual(
            shown["time_schedule_id"]["display_name"], self.schedule.display_name
        )
        for user in (self.viewer, self.officer):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                self.output_schedule.with_user(user).output_number = 2
        self.assertIn(
            self.schedule.name, self.output_schedule.with_user(self.viewer).display_name
        )

    def test_the_viewer_is_shown_no_zones_and_no_commands(self):
        entrance, controller = (
            self.entrance.with_user(self.viewer),
            self.controller.with_user(self.viewer),
        )
        self.assertEqual((entrance.zone_count, controller.commands_count), ("0", "0"))
        self.assertNotIn("hr.rfid.zone", entrance.get_view(view_type="form")["arch"])
        self.assertNotIn(
            "hr_rfid_command_action", controller.get_view(view_type="form")["arch"]
        )

    def test_the_officer_is_shown_the_zones_and_the_commands(self):
        entrance, controller = (
            self.entrance.with_user(self.officer),
            self.controller.with_user(self.officer),
        )
        self.assertEqual(entrance.zone_count, "1")
        self.assertGreater(int(controller.commands_count), 0)
        self.assertIn("hr.rfid.zone", entrance.get_view(view_type="form")["arch"])
        self.assertIn(
            "hr_rfid_command_action", controller.get_view(view_type="form")["arch"]
        )

    def test_a_system_event_says_where_it_happened_to_the_viewer(self):
        name = self.system_event.with_user(self.viewer).name
        self.assertIn(self.test_webstack_10_3_id.name, name)
        self.assertIn(self.controller.name, name)

    def test_an_event_of_the_module_alone_names_only_the_module(self):
        self.system_event.controller_id = False
        self.assertTrue(
            self.system_event.name.endswith(f" on {self.test_webstack_10_3_id.name}")
        )

    def test_the_inputs_and_outputs_are_seen_by_whom_the_controller_is(self):
        for record in (self.output_schedule, self.input_mask):
            with self.subTest(model=record._name):

                def seen_by(user, record=record):
                    return record in record.with_user(user).search([])

                self.assertTrue(seen_by(self.viewer))
                self.assertFalse(seen_by(self.viewer_b))
                self.assertFalse(seen_by(self.manager_c))
        self.test_webstack_10_3_id.shared_company_ids = [
            Command.set(self.company_b.ids)
        ]
        for record in (self.output_schedule, self.input_mask):
            with self.subTest(model=record._name, shared=True):
                self.assertIn(record, record.with_user(self.viewer_b).search([]))
                self.assertFalse(record.with_user(self.manager_b).has_access("write"))
                self.assertTrue(record.with_user(self.manager_a).has_access("write"))
                self.assertFalse(record.with_user(self.viewer_c).search([]) & record)

    def test_only_the_owner_of_the_module_sets_its_outputs(self):
        self.test_webstack_10_3_id.shared_company_ids = [
            Command.set(self.company_b.ids)
        ]
        schedules = self.env["hr.rfid.ctrl.output.ts"]
        vals = {
            "controller_id": self.controller.id,
            "output_number": 2,
            "time_schedule_id": self.schedule.id,
        }
        with self.assertRaises(AccessError):
            schedules.with_user(self.manager_b).create(vals)
        with self.assertRaises(AccessError):
            self.output_schedule.with_user(self.manager_b).unlink()
        schedules.with_user(self.manager_a).create(vals).unlink()
