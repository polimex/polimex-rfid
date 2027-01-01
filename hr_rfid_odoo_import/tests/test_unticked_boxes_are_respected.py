"""What the operator ticks in the wizard is what the transfer does.

From the box on the screen, through the transfer that is queued, to the records
that are here afterwards - the cards, the users and their groups.
"""

import json
from unittest.mock import patch

from odoo.tests import Form
from odoo.tests.common import tagged

from .common import SOURCE_COMPANY, SOURCE_MODULES, TransferCase
from .test_second_run_changes_nothing import SOURCE_DB

EMPLOYEE, USER, CARD, CARD_TYPE, OFFICER = 100, 300, 130, 1, 3


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_boxes")
class TestUntickedBoxesAreRespected(TransferCase):
    def _data(self):
        return {
            "ir.model.data": [
                {
                    "id": 900,
                    "module": "hr_rfid",
                    "name": "hr_rfid_card_type_def",
                    "model": "hr.rfid.card.type",
                    "res_id": CARD_TYPE,
                },
                {
                    "id": 901,
                    "module": "hr",
                    "name": "group_hr_user",
                    "model": "res.groups",
                    "res_id": OFFICER,
                },
            ],
            "hr.rfid.card.type": [{"id": CARD_TYPE, "name": "Standard card"}],
            "hr.employee": [self.person(EMPLOYEE, "Holder", user_id=[USER, "h"])],
            "res.users": [
                self.user(USER, "boxes.holder@example.com", groups_id=[OFFICER])
            ],
            "res.partner": [],
            "hr.rfid.card": [
                {
                    "id": CARD,
                    "number": "0000770009",
                    "company_id": self.there,
                    "active": True,
                    "card_type": [CARD_TYPE, "t"],
                    "employee_id": [EMPLOYEE, "Holder"],
                    "contact_id": False,
                }
            ],
        }

    def _through_the_wizard(self, **boxes):
        """Tick and untick on the second page, start, and let the worker work."""
        cron = self.env.ref("hr_rfid_odoo_import.ir_cron_import_run")
        cron.sudo().active = True
        wizard = self.env["hr.rfid.odoo.import.wiz"].create(
            {
                "source_url": "http://localhost:1",
                "source_db": SOURCE_DB,
                "source_login": "admin",
                "source_password": "x",
                "state": "configure",
                "installed_modules_json": json.dumps(sorted(SOURCE_MODULES)),
                "company_line_ids": [
                    (
                        0,
                        0,
                        {
                            "source_id": SOURCE_COMPANY,
                            "source_name": "Receiving Company",
                            "target_company_id": self.company.id,
                            "do_import": True,
                        },
                    )
                ],
            }
        )
        with Form(wizard) as screen:
            for name, ticked in boxes.items():
                screen[name] = ticked
        with patch.object(
            type(self.env["hr.rfid.odoo.import.run"]),
            "_wake_the_worker",
            lambda records: None,
        ):
            action = wizard.action_import()
        run = self.env["hr.rfid.odoo.import.run"].browse(action["res_id"])
        self.work_off(run, self._data())
        return json.loads(run.options_json)

    def test_cards_unticked_on_the_screen_stay_behind(self):
        options = self._through_the_wizard(import_cards=False)

        self.assertIs(options["import_cards"], False)
        self.assertTrue(self.here("hr.employee", EMPLOYEE))
        self.assertFalse(self.here("hr.rfid.card", CARD))

    def test_left_as_offered_the_cards_come_and_the_users_do_not(self):
        options = self._through_the_wizard()

        self.assertIs(options["import_cards"], True)
        self.assertIs(options["import_users"], False)
        self.assertTrue(self.here("hr.rfid.card", CARD))
        self.assertFalse(self.here("res.users", USER))

    def test_users_ticked_without_their_groups(self):
        options = self._through_the_wizard(import_users=True)

        self.assertIs(options["import_user_groups"], False)
        user = self.here("res.users", USER)
        self.assertEqual(self.here("hr.employee", EMPLOYEE).user_id, user)
        self.assertNotIn(self.env.ref("hr.group_hr_user"), user.group_ids)

    def test_users_ticked_with_their_groups(self):
        options = self._through_the_wizard(import_users=True, import_user_groups=True)

        self.assertIs(options["import_user_groups"], True)
        self.assertIn(
            self.env.ref("hr.group_hr_user"), self.here("res.users", USER).group_ids
        )
