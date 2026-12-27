# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The dates of cards and accesses, set on the screen as an officer does it."""

from datetime import timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_tour", "rfid_dates_tour")
class TestDatesOfAccessTours(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.now = fields.Datetime.now()
        # The windows of the department are for the manager only.
        for role in ("officer", "manager"):
            new_test_user(
                cls.env,
                login=f"dates_{role}",
                groups=f"base.group_user,hr.group_hr_user,hr_rfid.hr_rfid_group_{role}",
                lang="en_US",
                tz="UTC",
            )
        cls.door = one_door(cls.env, "DatesTour", 7173, 5)[0]
        cls.group = cls.env["hr.rfid.access.group"].create({"name": "DatesTour Hall"})
        cls.group.add_doors(cls.door)
        cls.visitor = cls.env["res.partner"].create(
            {
                "name": "DatesTour Visitor",
                "hr_rfid_access_group_ids": [
                    Command.create({"access_group_id": cls.group.id})
                ],
            }
        )

    def _card(self, number, **values):
        return self.env["hr.rfid.card"].create(
            {"number": number, "contact_id": self.visitor.id, **values}
        )

    def _in_days(self, days):
        with freeze_time(self.now + timedelta(days=days)):
            self.env["hr.rfid.card"]._update_cards()
        self.env.invalidate_all()

    def test_a_card_issued_for_later_works_from_its_start(self):
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_card_action",
            "hr_rfid_card_begins_later_tour",
            login="dates_officer",
        )

        card = (
            self.env["hr.rfid.card"]
            .with_context(active_test=False)
            .search([("number", "=", "0717300001")])
        )
        self.assertEqual(card.contact_id, self.visitor)
        self.assertFalse(card.active)
        self.assertFalse(card.stopped_by, "It waits, nobody stopped it")

        self._in_days(1)
        self.assertFalse(card.active)
        self._in_days(3)
        self.assertTrue(card.active)
        self.assertEqual(card.door_ids, self.door)

    def test_the_number_of_a_lost_card_is_corrected(self):
        card = self._card("0717300011")
        card.active = False

        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_card_action/{card.id}",
            "hr_rfid_lost_card_number_tour",
            login="dates_officer",
        )

        self._in_days(1)
        self.assertEqual(card.number, "0717300012")
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)

    def test_a_card_lost_before_its_start_is_archived_from_the_list(self):
        card = self._card(
            "0717300021", active=False, activate_on=self.now + timedelta(days=2)
        )
        # In the list until the filter has worked.
        self._card("0717300022")

        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_card_action",
            "hr_rfid_waiting_card_archive_tour",
            login="dates_officer",
        )

        self._in_days(3)
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)

    def test_a_manager_changes_the_doors_of_a_zone_and_deletes_it(self):
        second = one_door(self.env, "DatesTour Second", 7174, 6)[0]
        zone = self.env["hr.rfid.zone"].create(
            {
                "name": "DatesTour Zone",
                "anti_pass_back": True,
                "door_ids": [Command.set(self.door.ids)],
            }
        )
        told_before = self.env["hr.rfid.command"].search([("cmd", "=", "DE")])

        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_zone_action/{zone.id}",
            "hr_rfid_zone_doors_tour",
            login="dates_manager",
        )

        self.assertFalse(zone.exists())
        self.assertFalse((self.door | second).filtered("apb_mode"))
        told = self.env["hr.rfid.command"].search([("cmd", "=", "DE")]) - told_before
        self.assertEqual(
            [
                (one.controller_id, one.cmd_data)
                for one in told.sorted("id")
                if one.controller_id == second.controller_id
            ][-1:],
            [(second.controller_id, "00")],
        )
        self.assertIn(self.door.controller_id, told.controller_id)

    def test_whose_access_has_expired_and_how_it_is_given_again(self):
        department = self.env["hr.department"].create(
            {
                "name": "DatesTour Office",
                "hr_rfid_allowed_access_groups": [Command.set(self.group.ids)],
            }
        )
        worker = self.env["hr.employee"].create(
            {
                "name": "DatesTour Worker",
                "department_id": department.id,
                "hr_rfid_access_group_ids": [
                    Command.create(
                        {
                            "access_group_id": self.group.id,
                            "activate_on": self.now - timedelta(days=9),
                            "expiration": self.now - timedelta(days=1),
                        }
                    )
                ],
            }
        )

        self.start_tour(
            f"/odoo/action-hr.hr_department_kanban_action/{department.id}",
            "hr_rfid_expired_access_tour",
            login="dates_manager",
        )

        self.assertFalse(worker.hr_rfid_access_group_ids.expiration)
        self.assertTrue(worker.hr_rfid_access_group_ids.state)
