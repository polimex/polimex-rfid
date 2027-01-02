# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Who goes out of a zone is taken off it, and off Odoo where the zone says so.

"Logout on Exit" looked for the sessions where Odoo does not keep them, so
nobody was ever logged out; and of a contact it took the salesperson.
"""

from unittest.mock import patch

from psycopg2.errors import SerializationFailure

from odoo import Command, fields
from odoo.http.session import STORED_SESSION_BYTES, session_store
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.addons.hr_rfid.tests.hardware import one_door


def goes_out(env, reader, **person):
    return env["hr.rfid.event.user"].create(
        {
            "door_id": reader.door_id.id,
            "reader_id": reader.id,
            "event_action": "1",
            "event_time": fields.Datetime.now(),
            **person,
        }
    )


class PeopleInOdoo:
    """For an HttpCase: people who have Odoo open, and whether they still do."""

    def _works_in_odoo(self, user):
        """The user is logged in and has opened a page."""
        self.session = None  # the session of the user before stays
        session = self.authenticate(
            user.login, user.login, session_extra={"_trace_disable": False}
        )
        self.addCleanup(session_store().delete, session)
        self.url_open("/web/session/get_session_info", json={"params": {}})
        self.env.invalidate_all()
        self.assertTrue(self._is_logged_in(session))
        return session

    def _is_logged_in(self, session):
        identifier = session.sid[:STORED_SESSION_BYTES]
        return not session_store().get_missing_session_identifiers({identifier})


@tagged("post_install", "-at_install", "rfid", "rfid_zone_logout")
class TestLeavingAZoneLogsOut(PeopleInOdoo, HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, _reader_in, cls.reader_out = one_door(cls.env, "Vault", 7301, 5)
        cls.worker = new_test_user(cls.env, login="zone_worker")
        cls.seller = new_test_user(cls.env, login="zone_seller")
        cls.visitor = new_test_user(
            cls.env, login="zone_visitor", groups="base.group_portal"
        )
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Zone worker", "user_id": cls.worker.id}
        )
        cls.contact = cls.visitor.partner_id
        cls.contact.user_id = cls.seller
        cls.zone = cls.env["hr.rfid.zone"].create(
            {
                "name": "Vault",
                "log_out_on_exit": True,
                "door_ids": [Command.set(cls.door.ids)],
                "employee_ids": [Command.set(cls.employee.ids)],
                "contact_ids": [Command.set(cls.contact.ids)],
            }
        )

    def test_an_employee_who_goes_out_is_logged_out_everywhere(self):
        at_the_desk = self._works_in_odoo(self.worker)
        on_the_phone = self._works_in_odoo(self.worker)
        other = self._works_in_odoo(self.seller)

        goes_out(self.env, self.reader_out, employee_id=self.employee.id)

        self.assertFalse(self.zone.employee_ids)
        self.assertFalse(self._is_logged_in(at_the_desk))
        self.assertFalse(self._is_logged_in(on_the_phone))
        self.assertTrue(self._is_logged_in(other), "Somebody else stays logged in")

    def test_a_contact_is_logged_out_and_not_the_salesperson(self):
        contact = self._works_in_odoo(self.visitor)
        salesperson = self._works_in_odoo(self.seller)

        goes_out(self.env, self.reader_out, contact_id=self.contact.id)

        self.assertFalse(self.zone.contact_ids)
        self.assertFalse(self._is_logged_in(contact))
        self.assertTrue(self._is_logged_in(salesperson))

    def test_a_zone_without_the_option_logs_nobody_out(self):
        self.zone.log_out_on_exit = False
        session = self._works_in_odoo(self.worker)

        goes_out(self.env, self.reader_out, employee_id=self.employee.id)

        self.assertFalse(self.zone.employee_ids)
        self.assertTrue(self._is_logged_in(session))

    def test_who_is_only_taken_off_the_list_stays_logged_in(self):
        """A forgotten stay settled by hand, and "clear employees": nobody
        has passed through the door."""
        session = self._works_in_odoo(self.worker)
        for take_off in (
            lambda: self.zone.person_left(self.employee),
            self.zone.clear_employees,
        ):
            self.zone.employee_ids = self.employee
            take_off()
            self.assertFalse(self.zone.employee_ids)
            self.assertTrue(self._is_logged_in(session))

    def test_who_has_no_user_goes_out_as_everybody(self):
        nobody = self.env["hr.employee"].create({"name": "No user"})
        self.zone.employee_ids = nobody

        goes_out(self.env, self.reader_out, employee_id=nobody.id)

        self.assertFalse(self.zone.employee_ids)

    def test_a_logout_that_fails_does_not_stop_the_passage(self):
        with (
            patch.object(
                type(self.env["res.users"]),
                "_action_revoke_all_devices",
                side_effect=OSError("the disk is full"),
            ),
            self.assertLogs("odoo.addons.hr_rfid.models.hr_rfid_zone", "ERROR") as log,
        ):
            event = goes_out(self.env, self.reader_out, employee_id=self.employee.id)

        self.assertTrue(event.exists())
        self.assertFalse(self.zone.employee_ids, "The person is out")
        self.assertIn("could not be logged out", log.output[0])

    def test_a_row_held_by_somebody_else_makes_the_passage_run_again(self):
        """Odoo repeats the request itself then: it is not an error to skip."""
        with (
            patch.object(
                type(self.env["res.users"]),
                "_action_revoke_all_devices",
                side_effect=SerializationFailure("held by another one"),
            ),
            self.assertRaises(SerializationFailure),
        ):
            goes_out(self.env, self.reader_out, employee_id=self.employee.id)


@tagged("post_install", "-at_install", "rfid", "rfid_zone_logout")
class TestTheModuleReportsTheExit(PeopleInOdoo, RFIDController, HttpCase):
    """The whole way: the card at the exit reader, the report of the module
    over its address, and the person is out of the zone and out of Odoo."""

    _registry_readonly_enabled = False

    def test_the_card_at_the_exit_logs_the_person_out(self):
        self._add_iCon110()
        way_out = self.c_110.door_ids.reader_ids[-1]
        way_out.with_context(no_hardware_commands=True).reader_type = "1"
        worker = new_test_user(self.env, login="zone_worker_110")
        person = self.test_employee_id
        person.user_id = worker
        zone = self.env["hr.rfid.zone"].create(
            {
                "name": "Vault",
                "company_id": self.test_company_id,
                "log_out_on_exit": True,
                "door_ids": [Command.set(way_out.door_id.ids)],
                "employee_ids": [Command.set(person.ids)],
            }
        )
        session = self._works_in_odoo(worker)
        self.session = None
        self.authenticate(None, None)

        self._make_event(
            self.c_110,
            card=self.test_card_employee.number,
            reader=way_out.number,
            event_code=3 + 4 * (way_out.number - 1),
        )

        self.env.invalidate_all()
        self.assertFalse(zone.employee_ids)
        self.assertFalse(self._is_logged_in(session))


@tagged("post_install", "-at_install", "rfid", "rfid_zone_leave")
class TestWhoIsInsideCanLeave(TransactionCase):
    """A zone for one department or tag lets go of a person who changed it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.door, cls.reader_in, cls.reader_out = one_door(cls.env, "Lab", 7302, 6)
        cls.lab, cls.office = cls.env["hr.department"].create(
            [{"name": "Lab"}, {"name": "Office"}]
        )
        cls.tag = cls.env["hr.employee.category"].create({"name": "Lab coat"})
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Moved",
                "department_id": cls.lab.id,
                "category_ids": [Command.set(cls.tag.ids)],
            }
        )
        cls.zone = cls.env["hr.rfid.zone"].create(
            {
                "name": "Lab",
                "door_ids": [Command.set(cls.door.ids)],
                "permitted_department_ids": [Command.set(cls.lab.ids)],
                "permitted_employee_category_ids": [Command.set(cls.tag.ids)],
            }
        )
        goes_out(cls.env, cls.reader_in, employee_id=cls.employee.id)

    def test_after_a_change_of_department(self):
        self.assertEqual(self.zone.employee_ids, self.employee)
        self.employee.department_id = self.office
        self.env.flush_all()
        self.env.invalidate_all()

        goes_out(self.env, self.reader_out, employee_id=self.employee.id)

        self.assertFalse(self.zone.employee_ids)

    def test_after_a_change_of_tag(self):
        self.employee.category_ids = False

        goes_out(self.env, self.reader_out, employee_id=self.employee.id)

        self.assertFalse(self.zone.employee_ids)

    def test_clear_employees_takes_everybody_off(self):
        self.employee.department_id = self.office

        self.zone.clear_employees()

        self.assertFalse(self.zone.employee_ids)

    def test_who_may_not_be_in_the_zone_still_does_not_enter(self):
        goes_out(self.env, self.reader_out, employee_id=self.employee.id)
        self.employee.department_id = self.office
        self.env.flush_all()
        self.env.invalidate_all()

        goes_out(self.env, self.reader_in, employee_id=self.employee.id)

        self.assertFalse(self.zone.employee_ids)
