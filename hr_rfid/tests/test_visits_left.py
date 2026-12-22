# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_visits")
class TestVisitsLeft(TransactionCase):
    def _is_active(self, counting, permitted, made):
        rel = self.env["hr.rfid.access.group.contact.rel"].new(
            {
                "visits_counting": counting,
                "permitted_visits": permitted,
                "visits_counter": made,
            }
        )
        return rel.active_for_visits()

    def test_it_is_active_until_the_last_visit(self):
        """It was the other way round: a sale was finished as soon as made."""
        self.assertTrue(self._is_active(True, 2, 0))
        self.assertTrue(self._is_active(True, 2, 1))
        self.assertFalse(self._is_active(True, 2, 2))

    def test_without_a_limit_it_is_always_active(self):
        self.assertTrue(self._is_active(False, 0, 5))
        self.assertTrue(self._is_active(True, 0, 5))

    def test_nothing_gives_no_access(self):
        self.assertFalse(
            self.env["hr.rfid.access.group.contact.rel"].active_for_visits()
        )
