# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import fields
from odoo.fields import Command
from odoo.tests import HttpCase, new_test_user, tagged

from .test_a_module_is_approved_once import Firmware


@tagged("post_install", "-at_install", "rfid_tour")
class TestHrRfidTours(HttpCase):

    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company

        # The tours read the screens in English, whatever the language of the
        # database they run on: English is installed for the user first.
        cls.env["res.lang"]._activate_lang("en_US")
        admin = cls.env["res.users"].search([("login", "=", "admin")], limit=1)
        admin.write({"lang": "en_US", "tz": "Europe/Sofia"})

        # Hardware seed used by the AG-add-door tour.
        cls.webstack = cls.env["hr.rfid.webstack"].create({
            "name": "AGTour Stack",
            "serial": "AGTOUR00001",
            "company_id": cls.company.id,
            "available": "a",
            "tz": "Europe/Sofia",
            "active": True,
        })
        cls.controller = cls.env["hr.rfid.ctrl"].create({
            "name": "AGTour Controller",
            "ctrl_id": 82,
            "webstack_id": cls.webstack.id,
        })
        cls.door = cls.env["hr.rfid.door"].create({
            "name": "AGTour Door",
            "number": 8201,
            "controller_id": cls.controller.id,
            "company_id": cls.company.id,
        })

        # Owner used by the card-assign tour.
        cls.contact = cls.env["res.partner"].create({
            "name": "CardTour Contact A",
            "company_id": cls.company.id,
        })

    def test_event_search_by_name_tour(self):
        """Process: an officer finds a person's events by typing the name.

        Live case, 10.11.2026: Enter in this search box ended in an error
        dialog; the tour types and presses Enter exactly as the officer did.
        """
        reader = self.env["hr.rfid.reader"].create({
            "name": "SearchTour Reader", "number": 1, "reader_type": "0",
            "controller_id": self.controller.id,
        })
        for name in ("SearchTour Petrova", "SearchTour Kolev"):
            self.env["hr.rfid.event.user"].create({
                "reader_id": reader.id, "door_id": self.door.id,
                "employee_id": self.env["hr.employee"].create({"name": name}).id,
                "event_action": "2", "event_time": fields.Datetime.now(),
            })
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_event_user_action",
            "hr_rfid_event_search_by_name_tour",
            login="admin",
        )

    def test_command_unanswered_tour(self):
        """Process: an officer opens the commands and reads why one was not carried out.

        Live case, 13.11.2026: on a site whose controller did not answer, the
        commands that were given up showed "No Error" as their reason.
        """
        command = self.controller.read_controller_information_cmd()
        command.send_command(200)
        command._close_unanswered()
        self.assertEqual((command.status, command.error), ("Failure", "30"))
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_command_action",
            "hr_rfid_command_unanswered_tour",
            login="admin",
        )

    def test_add_webstack_tour(self):
        """Process 1: admin registers a brand-new RFID module."""
        before = self.env["hr.rfid.webstack"].search_count([
            ("serial", "=", "TOURWS9000042"),
        ])
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_webstack_action",
            "hr_rfid_add_webstack_tour",
            login="admin",
        )
        after = self.env["hr.rfid.webstack"].search_count([
            ("serial", "=", "TOURWS9000042"),
        ])
        self.assertEqual(
            after, before + 1,
            "The webstack tour should create exactly one hr.rfid.webstack",
        )
        new_ws = self.env["hr.rfid.webstack"].search([
            ("serial", "=", "TOURWS9000042"),
        ], limit=1)
        # The wizard's onchange seeds a friendly name from the serial.
        self.assertIn("TOURWS9000042", new_ws.name)
        self.assertTrue(new_ws.active)

    def test_realtime_channel_tour(self):
        """Process: an operator enables the real-time channel on a module
        from its form and sees the state flip (button + online field)."""
        self.assertFalse(self.webstack.ws_enabled)
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_webstack_action/%d" % self.webstack.id,
            "hr_rfid_realtime_channel_tour",
            login="admin",
        )
        self.assertTrue(
            self.webstack.ws_enabled,
            "The real-time tour should enable the channel on the module",
        )
        # proto 3 has no server-issued token: the channel credential is the
        # device key (TOFU). Enabling only queues provisioning so the next
        # heartbeat tells the device to open its socket.
        self.assertTrue(
            self.webstack.ws_provision_pending,
            "Enabling the channel queues device provisioning",
        )

    def test_module_approval_tour(self):
        """Process: a module with newer firmware waits; an officer finds it by
        the filter, compares the code and approves it."""
        module = self.env["hr.rfid.webstack"].create({
            "name": "Approval tour module",
            "serial": "470020",
            "hw_version": "100.1",
            "tz": "Europe/Sofia",
            "active": True,
        })
        module.copy({"name": "Tour module without a key", "serial": "470021"})
        Firmware(self.env, "470020").hello(enroll=True)
        identity = self.env["polimex.ws.identity"].search([
            ("endpoint_id", "=", module.endpoint_id.id),
        ])
        new_test_user(self.env, "approval_tour_officer", "hr_rfid.hr_rfid_group_officer")
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_webstack_action",
            "hr_rfid_module_approval_tour",
            login="approval_tour_officer",
        )
        self.assertEqual(module.ws_key_state, "allowed")
        self.assertTrue(module.ws_enabled)
        self.assertEqual(identity.allowed_by_id.login, "approval_tour_officer")

    def test_a_schedule_that_does_not_work_is_refused_on_the_screen(self):
        """An administrator gives a door of an iCON115 schedule 9: refused with
        the numbers that work, and with schedule 8 the door is added."""
        self.controller.hw_version = "11"
        for number in (8, 9):
            schedule = self.env["hr.rfid.time.schedule"].search([("number", "=", number)], limit=1)
            schedule.name = "NineTour %d" % number
        group = self.env["hr.rfid.access.group"].create({
            "name": "NineTour Group", "company_id": self.company.id,
        })
        self.start_tour(
            f"/odoo/action-hr_rfid.hr_rfid_access_group_action/{group.id}",
            "hr_rfid_schedule_that_does_not_work_tour",
            login="admin",
        )
        self.assertEqual(group.door_ids.door_id, self.door)
        self.assertEqual(group.door_ids.time_schedule_id.number, 8)

    def test_access_group_add_door_tour(self):
        """Process 2: admin creates an Access Group and attaches a door."""
        before = self.env["hr.rfid.access.group"].search_count([
            ("name", "=", "AGTour Lobby Access"),
        ])
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_access_group_action",
            "hr_rfid_access_group_add_door_tour",
            login="admin",
        )
        after = self.env["hr.rfid.access.group"].search_count([
            ("name", "=", "AGTour Lobby Access"),
        ])
        self.assertEqual(
            after, before + 1,
            "The AG tour should create exactly one hr.rfid.access.group",
        )
        new_ag = self.env["hr.rfid.access.group"].search([
            ("name", "=", "AGTour Lobby Access"),
        ], limit=1)
        # door_ids is the AccessGroupDoorRel One2many - verify our seeded
        # door is now attached.
        self.assertIn(self.door, new_ag.door_ids.mapped("door_id"))

    def test_onboarding_panel_tour(self):
        """Process 0: a new admin lands on User Events and is guided by the
        native onboarding banner, then opens a step's action."""
        # The panel guides an admin who has not set the system up yet, and it
        # tells the truth: our own code marks a step done as soon as the thing
        # it asks for EXISTS - a controller, an access group with doors, an
        # active card (models/onboarding_onboarding.py). Deleting the progress
        # records does not help: they are recomputed from the data on the next
        # render. Measured on a copy of a customer database, four of the five
        # steps came straight back as done.
        #
        # The panel is per COMPANY, though, and a company that has just been
        # created genuinely has nothing set up - which is the situation this
        # tour is about, and a real one: it is what the operator sees the day
        # a second company is added. So the test makes that company and looks
        # at the panel through it, and then it runs everywhere: on a fresh
        # database and on a copy of a customer's alike.
        fresh = self.env['res.company'].create({'name': 'Onboarding Tour Co'})
        admin = self.env.ref('base.user_admin')
        admin.sudo().write({
            'company_ids': [(4, fresh.id)],
            'company_id': fresh.id,
        })
        onboarding = self.env['onboarding.onboarding'].sudo().search([
            ('route_name', '=', 'hr_rfid_setup')])
        self.env['onboarding.progress.step'].sudo().search([
            ('step_id', 'in', onboarding.step_ids.ids),
            ('company_id', '=', fresh.id)]).unlink()
        self.env['onboarding.progress'].sudo().search([
            ('onboarding_id', '=', onboarding.id),
            ('company_id', '=', fresh.id)]).unlink()
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_event_user_action",
            "hr_rfid_onboarding_panel_tour",
            login="admin",
        )

    def _opened_hardware(self):
        controller = self.env["hr.rfid.ctrl"].create({
            "name": "OpenTour Controller", "ctrl_id": 83, "hw_version": "6", "outputs": 4,
            "time_schedules": 15, "webstack_id": self.webstack.id,
        })
        door = self.env["hr.rfid.door"].create({
            "name": "OpenTour Door", "number": 1, "controller_id": controller.id, "company_id": self.company.id,
        })
        self.env["hr.rfid.zone"].create({
            "name": "OpenTour Zone", "company_id": self.company.id, "door_ids": [Command.set(door.ids)],
        })
        schedule = self.env["hr.rfid.time.schedule"].search(
            [("company_id", "=", self.company.id), ("number", ">", 0)], limit=1)
        schedule.name = "OpenTour Schedule"
        self.env["hr.rfid.ctrl.output.ts"].create({
            "controller_id": controller.id, "output_number": 1, "time_schedule_id": schedule.id,
        })

    def _role(self, role, *rights):
        login = f"opentour_{role}"
        new_test_user(
            self.env, login=login, groups=",".join(["base.group_user", f"hr_rfid.hr_rfid_group_{role}", *rights]),
            company_id=self.company.id, lang="en_US", tz="Europe/Sofia")
        return login

    def test_an_officer_opens_a_controller_tour(self):
        self._opened_hardware()
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_ctrl_action", "hr_rfid_officer_opens_a_controller_tour",
            login=self._role("officer"))

    def _commanded_hardware(self):
        """The door of the other tours, its alarm line and an emergency group."""
        self._opened_hardware()
        controller = self.env["hr.rfid.ctrl"].search([("name", "=", "OpenTour Controller")])
        controller.write({"inputs": 14, "outputs": 12, "alarm_lines": 4, "alarm_line_states": "02" * 4})
        self.env["hr.rfid.ctrl.alarm.group"].create({
            "name": "OpenTour Alarm", "company_id": self.company.id,
            "alarm_line_ids": [Command.create({
                "name": "OpenTour Motion", "line_number": 1, "control_output": 11,
                "controller_id": controller.id,
            })],
        })
        self.env["hr.rfid.ctrl.emergency.group"].create({
            "name": "OpenTour Fire", "company_id": self.company.id,
            "controller_ids": [Command.set(controller.ids)],
        })
        return controller

    def _outputs_asked(self, controller):
        return self.env["hr.rfid.command"].search([
            ("controller_id", "=", controller.id), ("cmd", "=", "DB"),
        ], order="id").mapped("cmd_data")

    def _command_tours(self, suffix, login):
        for action, tour in (
            ("hr_rfid_door_action", "doors"),
            ("hr_rfid_ctrl_alarm_group_action", "alarm"),
            ("emergency_group_act", "emergency"),
            # The siren of a controller is on its page for the developer mode.
            ("hr_rfid_ctrl_action?debug=1", "siren"),
        ):
            self.start_tour("/odoo/action-hr_rfid." + action, f"hr_rfid_{suffix}_{tour}_tour", login=login)

    def test_a_doorman_commands_the_hardware_tour(self):
        """Process: who has the rights opens a door from its card and from the
        window, arms the alarm, switches the emergency and sounds the siren."""
        controller = self._commanded_hardware()
        login = self._role(
            "officer", "hr_rfid.hr_rfid_view_door_open_close",
            "hr_rfid.hr_rfid_view_door_arm_disarm", "hr_rfid.hr_rfid_view_emergency_on_off")
        self._command_tours("commands", login)
        self.assertEqual(self._outputs_asked(controller), [
            "000163", "000107", "0b0163", "630163", "0a0163"])
        self.assertTrue(controller.siren_state)

    def test_an_officer_is_offered_no_command_tour(self):
        """Process: without the rights the same screens offer none of it."""
        controller = self._commanded_hardware()
        self._command_tours("no_command", self._role("officer"))
        self.assertFalse(self._outputs_asked(controller))

    def test_a_viewer_opens_a_door_tour(self):
        self._opened_hardware()
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_door_action", "hr_rfid_viewer_opens_a_door_tour",
            login=self._role("viewer"))

    def test_card_assign_tour(self):
        """Process 3: admin issues a card to a contact."""
        before = self.env["hr.rfid.card"].search_count([
            ("number", "=", "8000000123"),
        ])
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_card_action",
            "hr_rfid_card_assign_tour",
            login="admin",
        )
        after = self.env["hr.rfid.card"].search_count([
            ("number", "=", "8000000123"),
        ])
        self.assertEqual(
            after, before + 1,
            "The card tour should create exactly one hr.rfid.card",
        )
        new_card = self.env["hr.rfid.card"].search([
            ("number", "=", "8000000123"),
        ], limit=1)
        self.assertEqual(new_card.contact_id, self.contact)
