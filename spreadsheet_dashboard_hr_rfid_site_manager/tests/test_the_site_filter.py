# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The Site filter of the two boards finds everything that happened there.

A fault of a device has no door: a module that lost its power or a controller
with a wiring problem is at the site of the controller or of the module.
Filtered through the door, those numbers were 0 for every site.
"""

import base64
import json

from odoo import fields
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import file_open

from odoo.addons.hr_rfid.tests.hardware import one_door
from odoo.addons.spreadsheet_dashboard_hr_rfid.tests.test_dashboard import (
    PLACES,
    check_denied_actions,
    check_filters_can_be_used,
)

BOARD = "spreadsheet_dashboard_hr_rfid.spreadsheet_dashboard_%s"
FORCED_DOOR = "26"
WIRING = "45"
POWER_ON = "30"
SIREN = "20"


@tagged("post_install", "-at_install", "rfid_site_filter")
class TestTheSiteFilter(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.building = cls.env["hr.rfid.site"].create({"name": "Filter Building"})
        cls.floor, cls.other = cls.env["hr.rfid.site"].create(
            [
                {"name": "Filter Floor", "parent_id": cls.building.id},
                {"name": "Filter Elsewhere"},
            ]
        )
        cls.door = one_door(cls.env, "Site Filter", 8492, 9)[0]
        cls.controller = cls.door.controller_id
        cls.module = cls.controller.webstack_id
        cls.officer = new_test_user(
            cls.env,
            "site_filter_officer",
            "hr_rfid.hr_rfid_group_officer,hr_rfid_site_manager.group_guard",
        )

    def _event(self, action, door=False, controller=True):
        return self.env["hr.rfid.event.system"].create(
            {
                "webstack_id": self.module.id,
                "controller_id": controller and self.controller.id,
                "door_id": door and door.id,
                "event_action": action,
                "timestamp": fields.Datetime.now(),
            }
        )

    def _parts(self, board):
        """(name, model, domain, field of the Site filter) of every number and
        chart on the board."""
        doc = json.loads(
            base64.b64decode(self.env.ref(BOARD % board).spreadsheet_binary_data)
        )
        site_filter = next(
            f["id"]
            for f in doc["globalFilters"]
            if f.get("modelName") == "hr.rfid.site"
        )
        for pivot in doc["pivots"].values():
            yield (
                pivot["name"],
                pivot["model"],
                pivot["domain"],
                pivot["fieldMatching"][site_filter]["chain"],
            )
        for sheet in doc["sheets"]:
            for figure in sheet["figures"]:
                data = figure["data"]
                if data.get("fieldMatching"):
                    yield (
                        data["title"]["text"],
                        data["metaData"]["resModel"],
                        data["searchParams"]["domain"],
                        data["fieldMatching"][site_filter]["chain"],
                    )

    def _found(self, name, operator, site):
        """How many of the test's events the part of the board counts."""
        counts = {
            self.env[model]
            .with_user(self.officer)
            .search_count(
                [
                    *domain,
                    (chain, operator, site.ids),
                    ("webstack_id", "=", self.module.id),
                ]
            )
            for part, model, domain, chain in self._parts("security_devices")
            if part == name
        }
        self.assertEqual(len(counts), 1, name)
        return counts.pop()

    def test_a_fault_is_at_the_site_of_its_controller_or_module(self):
        self.module.site_id = self.other
        self._event(WIRING)
        self._event(POWER_ON, controller=False)
        self.assertEqual(self._found("Device Faults", "in", self.other), 2)
        # The controller is somewhere else than its module.
        self.controller.site_id = self.floor
        self.assertEqual(self._found("Device Faults", "in", self.floor), 1)
        self.assertEqual(self._found("Device Faults", "in", self.other), 1)
        self._event(SIREN)
        self.assertEqual(
            self._found("Device Events by Controller", "in", self.floor), 2
        )

    def test_an_event_of_a_door_is_at_the_site_of_the_door(self):
        self.door.site_id = self.floor
        self.controller.site_id = self.other
        self.module.site_id = self.other
        self._event(FORCED_DOOR, door=self.door)
        self.assertEqual(self._found("Forced Door Open", "in", self.floor), 1)
        self.assertEqual(self._found("Forced Door Open", "in", self.other), 0)

    def test_a_building_finds_its_floors_when_asked_to(self):
        """The filter of the boards offers both "is" and "child of"."""
        self.controller.site_id = self.floor
        self._event(WIRING)
        self.assertEqual(self._found("Device Faults", "in", self.building), 0)
        self.assertEqual(self._found("Device Faults", "child_of", self.building), 1)
        self.assertEqual(
            self.env["hr.rfid.event.system"].search_count(
                [("site_id", "child_of", self.building.id)]
            ),
            1,
        )

    def test_the_site_of_an_event_is_the_one_it_is_found_by(self):
        self.module.site_id = self.other
        nowhere = self.env["hr.rfid.event.system"].create(
            {"event_action": POWER_ON, "timestamp": fields.Datetime.now()}
        )
        fault = self._event(WIRING)
        without_controller = self._event(POWER_ON, controller=False)
        self.controller.site_id = self.floor
        forced = self._event(FORCED_DOOR, door=self.door)
        self.door.site_id = self.building
        events = nowhere | fault | without_controller | forced
        events.invalidate_recordset()
        self.assertEqual(
            events.mapped("site_id.id"),
            [self.floor.id, self.other.id, self.building.id],
        )
        self.assertFalse(nowhere.site_id)
        Event = self.env["hr.rfid.event.system"].with_user(self.officer)
        ours = [("id", "in", events.ids)]
        for event in events:
            self.assertEqual(
                Event.search([*ours, ("site_id", "=", event.site_id.id)]), event
            )
        self.assertEqual(
            Event.search_count([*ours, ("site_id", "in", [False, self.floor.id])]), 2
        )
        self.assertEqual(Event.search_count([*ours, ("site_id", "!=", False)]), 3)

    def test_who_may_not_open_the_module_finds_its_events_too(self):
        """A guard sees the events and the sites, not the modules. The events
        of a company that is not theirs stay hidden."""
        guard = new_test_user(
            self.env,
            "site_filter_guard",
            "hr_rfid.hr_rfid_group_viewer,hr_rfid_site_manager.group_guard",
        )
        self.assertFalse(self.module.with_user(guard).has_access("read"))
        self.module.site_id = self.floor
        event = self._event(POWER_ON, controller=False)
        Event = self.env["hr.rfid.event.system"].with_user(guard)
        ours = [("webstack_id", "=", self.module.id)]
        own = [("id", "in", event.ids)]
        for operator, site, found in (
            ("in", self.floor, event),
            ("child_of", self.building, event),
            ("in", self.building, event.browse()),
            ("in", self.other, event.browse()),
        ):
            with self.subTest(operator=operator, site=site.name):
                self.assertEqual(
                    Event.search([*own, ("site_id", operator, site.ids)]), found
                )
        self.assertEqual(Event.search([*own, ("site_id", "!=", False)]), event)
        self.assertFalse(Event.search([*own, ("site_id", "=", False)]))
        # An archived floor is still where it happened.
        self.floor.active = False
        self.assertEqual(Event.search([*own, ("site_id", "=", self.floor.id)]), event)
        self.assertEqual(
            Event.search([*own, ("site_id", "child_of", self.building.id)]), event
        )
        elsewhere = self.env["res.company"].create({"name": "Filter Other Company"})
        self.module.company_id = elsewhere
        self.env.invalidate_all()
        self.assertTrue(event.search_count([*ours, ("site_id", "=", self.floor.id)]))
        self.assertFalse(Event.search([*own, ("site_id", "=", self.floor.id)]))

    def test_events_without_a_site_are_found_also_by_who_sees_no_sites(self):
        viewer = new_test_user(
            self.env, "site_filter_viewer", "hr_rfid.hr_rfid_group_viewer"
        )
        event = self._event(WIRING)
        Event = self.env["hr.rfid.event.system"].with_user(viewer)
        own = [("id", "in", event.ids)]
        self.assertEqual(Event.search([*own, ("site_id", "=", False)]), event)
        self.assertFalse(Event.search([*own, ("site_id", "!=", False)]))

    def test_denied_is_the_same_on_the_boards_with_sites(self):
        """They are documents of their own, not the ones of the other module."""
        path = "spreadsheet_dashboard_hr_rfid_site_manager/data/files/%s"
        with file_open(path % "access_control_site_dashboard.json") as board:
            check_denied_actions(self, json.load(board), PLACES)

    def test_every_filter_of_the_boards_asks_for_a_field_that_is_there(self):
        for board in ("access_control", "security_devices"):
            doc = json.loads(
                base64.b64decode(self.env.ref(BOARD % board).spreadsheet_binary_data)
            )
            check_filters_can_be_used(self, doc, self.officer)

    def test_every_part_of_the_boards_listens_to_the_filter(self):
        for board in ("access_control", "security_devices"):
            for name, model, domain, chain in self._parts(board):
                with self.subTest(board=board, part=name):
                    self.assertEqual(chain, "site_id")
                    self.env[model].with_user(self.officer).search_count(
                        [*domain, (chain, "in", self.floor.ids)]
                    )
