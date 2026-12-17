# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a card by its number and a door by its name.

A person asks the assistant "whose is card 0012345678?" or "what happened at
the Front Entrance today?". The AI connector looks such words up only in the
objects that say they may be found by name: the card and the door say so.
The attribute is read by the connector with getattr, so this module does not
depend on it; the test checks the declaration and that the search by name it
leads to finds the right record.
"""

from odoo.tests.common import tagged

from .common import RFIDAppCase, assert_found_by_name, create_controller


@tagged("post_install", "-at_install", "rfid", "rfid_card")
class TestTheAssistantFindsCardsAndDoorsByName(RFIDAppCase):
    def test_a_card_is_found_by_its_number(self):
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0012345678",
                "employee_id": self.test_employee_id.id,
                "company_id": self.test_company_id,
            }
        )
        self.assertIs(self.env.registry["hr.rfid.card"]._mcp_search_by_name, True)
        found = self.env["hr.rfid.card"].name_search("0012345678")
        self.assertEqual([row[0] for row in found], [card.id])

    def test_a_door_is_found_by_its_name(self):
        ctrl = create_controller(self.env, "ASST00001", 93)
        doors = self.env["hr.rfid.door"].create(
            [
                {
                    "name": name,
                    "number": number,
                    "controller_id": ctrl.id,
                    "company_id": self.test_company_id,
                }
                for name, number in (("Archive Room", 9301), ("Loading Bay", 9302))
            ]
        )
        assert_found_by_name(self, doors[0])
        found = self.env["hr.rfid.door"].name_search("Archive Room")
        self.assertEqual([row[0] for row in found], [doors[0].id])
        self.assertFalse(self.env["hr.rfid.door"].name_search("Boiler House"))

    def test_the_hardware_and_the_access_setup_are_found_by_name(self):
        """A person asks about "the Garage controller", "the Night Shift
        schedule" or "the Visitors group": every object of access control a
        person names is found by its name."""
        env = self.env
        ctrl = create_controller(env, "ASST00002", 94, name="Garage Controller")
        records = [
            ctrl.webstack_id,
            ctrl,
            env["hr.rfid.reader"].create(
                {
                    "name": "Garage Entry Reader",
                    "controller_id": ctrl.id,
                    "number": 1,
                    "reader_type": "0",
                }
            ),
            env["hr.rfid.access.group"].create(
                {"name": "Visitors Group", "company_id": self.test_company_id}
            ),
            env["hr.rfid.zone"].create(
                {"name": "Parking Zone", "company_id": self.test_company_id}
            ),
            env["hr.rfid.time.schedule"].create({"name": "Night Shift", "number": 50}),
            env["hr.rfid.workcode"].create({"name": "Lunch Break", "workcode": "0077"}),
            env["hr.rfid.card.type"].create({"name": "Visitor Badge"}),
            env["hr.rfid.ctrl.alarm.group"].create(
                {
                    "name": "Warehouse Alarm",
                    "company_id": self.test_company_id,
                    "alarm_line_ids": [
                        (
                            0,
                            0,
                            {
                                "name": "Warehouse Door Sensor",
                                "line_number": 1,
                                "controller_id": ctrl.id,
                            },
                        )
                    ],
                }
            ),
            env["hr.rfid.ctrl.emergency.group"].create(
                {"name": "Fire Exits Group", "company_id": self.test_company_id}
            ),
            env["hr.rfid.ctrl.th"].create(
                {
                    "name": "Server Room Sensor",
                    "sensor_number": 1,
                    "controller_id": ctrl.id,
                }
            ),
        ]
        assert_found_by_name(self, records)
