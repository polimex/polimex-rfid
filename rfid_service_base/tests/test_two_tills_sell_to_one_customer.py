# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Two tills sell the same service to one customer in the same moment.

The customer asks at both tills, with two cards. The starts of the two sales
are seconds apart, so nothing in the database refuses the second one, and
neither till sees what the other has not finished: the customer paid twice for
the same days.

Two REAL transactions: what both of them work on has to be committed first,
as in core (onboarding/tests/test_onboarding_concurrency.py), and stays in the
database. Hence "-standard" and "database_breaking": run it on a copy that is
thrown away, with --test-tags=rfid_service_two_tills
"""

import time
from datetime import timedelta

from odoo import SUPERUSER_ID, api
from odoo.exceptions import LockError, UserError
from odoo.modules.registry import Registry
from odoo.service.model import retrying
from odoo.tests.common import BaseCase, get_db_name, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged(
    "-standard",
    "-at_install",
    "post_install",
    "database_breaking",
    "rfid_service_two_tills",
)
class TestTwoTillsSellToOneCustomer(BaseCase):
    def setUp(self):
        super().setUp()
        self.registry = Registry(get_db_name())
        stamp = str(time.time_ns())[-6:]
        with self.registry.cursor() as cr:
            env = self._env(cr)
            number = int(stamp) % 9000 + 1000
            door, _reader_in, _reader_out = one_door(
                env, f"Two tills {stamp}", number, number % 200 + 1
            )
            group = env["hr.rfid.access.group"].create({"name": f"Two tills {stamp}"})
            group.add_doors(door)
            service = env["rfid.service"].create(
                {
                    "name": f"Pass for two tills {stamp}",
                    "service_type": "time",
                    "fixed_time": False,
                    "time_interval_number": 1,
                    "time_interval_type": "months",
                    "access_group_id": group.id,
                }
            )
            customer = env["res.partner"].create({"name": f"Asks twice {stamp}"})
            self.customer_id = customer.id
            tills = env["rfid.service.sale.wiz"].create(
                [
                    {
                        "service_id": service.id,
                        "partner_id": customer.id,
                        "card_number": f"{till}00{stamp}0",
                    }
                    for till in (1, 2)
                ]
            )
            tills[1].start_date += timedelta(seconds=3)
            self.wizard_ids = tills.ids

    def _env(self, cr):
        return api.Environment(cr, SUPERUSER_ID, {"lang": "en_US"})

    def _register(self, env, till):
        env["rfid.service.sale.wiz"].browse(self.wizard_ids[till]).write_card()
        env.flush_all()

    def _assert_sold_once(self):
        with self.registry.cursor() as cr:
            customer = self._env(cr)["res.partner"].browse(self.customer_id)
            self.assertEqual(len(customer.hr_rfid_access_group_ids), 1)
            self.assertEqual(
                customer.env["rfid.service.sale"].search_count(
                    [("partner_id", "=", customer.id)]
                ),
                1,
            )

    def test_while_one_till_is_selling_the_other_is_asked_to_wait(self):
        with self.registry.cursor() as first, self.registry.cursor() as second:
            self._register(self._env(first), 0)

            with self.assertRaises(UserError) as refused:
                self._register(self._env(second), 1)

            self.assertIn("another till", str(refused.exception))
            self.assertIsInstance(refused.exception.__cause__, LockError)
            second.rollback()
        self._assert_sold_once()

    @mute_logger("odoo.sql_db", "odoo.service.model")
    def test_a_sale_begun_before_the_other_was_ready_is_refused(self):
        """It looked before the first one was there, and presses after it."""
        with self.registry.cursor() as late:
            env = self._env(late)
            customer = env["res.partner"].browse(self.customer_id)
            self.assertFalse(customer.hr_rfid_access_group_ids)
            with self.registry.cursor() as first:
                self._register(self._env(first), 0)

            with self.assertRaises(UserError) as refused:
                # As every click on a button is served (odoo/http.py).
                retrying(lambda: self._register(env, 1), env)

            self.assertIn("already has access", str(refused.exception))
        self._assert_sold_once()
