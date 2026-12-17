# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a service and a sold service by name.

A cashier asks the assistant "how many Day Pass cards did we sell?" or "is
sale <reference> still valid?": the AI connector finds the service by its
name and the sale by its reference.
"""

from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import assert_found_by_name


@tagged("post_install", "-at_install")
class TestTheAssistantFindsServicesByName(TransactionCase):
    def test_a_service_and_its_sale_are_found_by_name(self):
        service = self.env["rfid.service"].create(
            {
                "name": "Day Pass",
                "access_group_id": self.env["hr.rfid.access.group"]
                .create({"name": "Day Pass Holders"})
                .id,
            }
        )
        now = fields.Datetime.now()
        sale = self.env["rfid.service.sale"].create(
            {
                "service_id": service.id,
                "partner_id": self.env["res.partner"]
                .create({"name": "Day Visitor"})
                .id,
                "start_date": now,
                "end_date": now + timedelta(days=1),
            }
        )
        # A sale made outside the sale wizard gets its number from the same
        # numbering as the wizard's, so it can be named and found.
        sequence = self.env.ref("rfid_service_base.seq_base_service_reservation")
        prefix = sequence._get_prefix_suffix()[0]
        self.assertTrue(prefix)
        self.assertTrue(sale.name and sale.name.startswith(prefix))
        assert_found_by_name(self, [service, sale])
