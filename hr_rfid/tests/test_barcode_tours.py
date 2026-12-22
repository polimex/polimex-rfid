# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The barcode screens, worked with as the people who use them do."""

from odoo.tests.common import new_test_user, tagged

from odoo.addons.hr_rfid.tests.barcode import BarcodeCase


@tagged("post_install", "-at_install", "rfid_tour", "rfid_barcode", "rfid_barcode_tour")
class TestBarcodeTours(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for role, groups in (
            ("officer", "hr_rfid.hr_rfid_group_officer"),
            ("manager", "hr_rfid.hr_rfid_group_manager"),
            ("administrator", "hr_rfid.hr_rfid_group_manager,base.group_system"),
        ):
            new_test_user(
                cls.env,
                login="barcode_tour_%s" % role,
                groups=groups,
                lang="en_US",
                tz="Europe/Sofia",
                company_id=cls.company.id,
                company_ids=[(6, 0, cls.company.ids)],
            )
        cls.module.name = "BarcodeTour Module"
        cls.test_employee_id.name = "BarcodeTour Petrova"
        cls.healthy = cls._a_module("481320", "5C5C", name="BarcodeTour Healthy")
        cls._open_the_door_to_everybody()

    def setUp(self):
        super().setUp()
        self._ask("TOUR-UNKNOWN")
        self._scans([self._quick("TOUR-ELSEWHERE")], module=self.healthy, key="5C5C")

    def test_the_officer_finds_out_why_a_code_did_not_open(self):
        self._report(self._ask(self.employee_card.barcode_number), result=11)

        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_barcode_scan_action",
            "hr_rfid_barcode_scans_tour",
            login="barcode_tour_officer",
        )

    def test_the_manager_handles_a_failed_request_again(self):
        exchange = self._a_failed_request("TOUR-LATER")

        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_barcode_exchange_action",
            "hr_rfid_barcode_exchange_tour",
            login="barcode_tour_manager",
        )

        self.assertEqual((exchange.state, exchange.error), ("done", False))
        self.assertEqual(exchange.scan_ids.mapped("code"), ["TOUR-LATER"])

    def test_the_manager_adds_and_orders_the_validators(self):
        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_barcode_validator_action",
            "hr_rfid_barcode_validators_tour",
            login="barcode_tour_manager",
        )

        validators = self.env["hr.rfid.barcode.validator"].search([])
        self.assertEqual(validators[0].name, "BarcodeTour Validator")
        self.assertEqual(validators[0].pattern, "T[0-9]{4}")
        self.assertTrue(validators[0].active)
        self.assertEqual(validators[0].company_id, self.company)

    def test_the_administrator_drags_the_validators(self):
        validators = self.env["hr.rfid.barcode.validator"]
        mine = validators.create({"name": "BarcodeTour Validator", "sequence": 90})

        self.start_tour(
            "/odoo/action-hr_rfid.hr_rfid_barcode_validator_action",
            "hr_rfid_barcode_validators_order_tour",
            login="barcode_tour_administrator",
        )

        self.env.invalidate_all()
        self.assertEqual(validators.search([])[0], mine)

    def test_the_installer_finds_the_readers_and_the_door(self):
        self.module.barcode_local_fiscal = True

        self.start_tour(
            "/odoo/hr.rfid.webstack/%s" % self.module.id,
            "hr_rfid_barcode_module_tour",
            login="barcode_tour_manager",
        )
