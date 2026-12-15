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

from .common import RFIDAppCase


@tagged("post_install", "-at_install", "rfid", "rfid_card")
class TestTheAssistantFindsCardsAndDoorsByName(RFIDAppCase):
    def test_card_and_door_declare_themselves(self):
        for model in ("hr.rfid.card", "hr.rfid.door"):
            with self.subTest(model=model):
                self.assertIs(
                    getattr(self.env.registry[model], "_mcp_search_by_name", None),
                    True,
                )

    def test_a_card_is_found_by_its_number(self):
        card = self.env["hr.rfid.card"].create(
            {
                "number": "0012345678",
                "employee_id": self.test_employee_id.id,
                "company_id": self.test_company_id,
            }
        )
        found = self.env["hr.rfid.card"].name_search("0012345678")
        self.assertEqual([row[0] for row in found], [card.id])

    def test_a_door_is_found_by_its_name(self):
        webstack = self.env["hr.rfid.webstack"].create(
            {
                "name": "Assistant Stack",
                "serial": "ASST00001",
                "company_id": self.test_company_id,
                "available": "a",
                "tz": "Europe/Sofia",
                "active": True,
            }
        )
        ctrl = self.env["hr.rfid.ctrl"].create(
            {"name": "Assistant Controller", "ctrl_id": 93, "webstack_id": webstack.id}
        )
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
        found = self.env["hr.rfid.door"].name_search("Archive Room")
        self.assertEqual([row[0] for row in found], [doors[0].id])
        self.assertFalse(self.env["hr.rfid.door"].name_search("Boiler House"))
