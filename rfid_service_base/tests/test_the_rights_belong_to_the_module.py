# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid_service")
class TestTheRightsBelongToTheModule(TransactionCase):
    def test_the_rights_on_the_services_go_with_the_module(self):
        """A right filed under another module's name stays after the uninstall."""
        rights = self.env["ir.access"].search(
            [("model_id.model", "=like", "rfid.service%")]
        )
        names = rights.get_external_id()
        for name in (
            "access_service.user",
            "access_service.manager",
            "access_service.erp.manager",
            "access_service_sale.user",
            "access_service_sale.manager",
            "access_service_sale.erp.manager",
            "access_service_sale_wiz.user",
        ):
            with self.subTest(name=name):
                self.assertIn("rfid_service_base.%s" % name, names.values())
