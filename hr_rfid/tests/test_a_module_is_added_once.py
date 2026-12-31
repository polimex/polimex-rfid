# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A person who adds a module by hand is told when it was not added.

The two refusals were made and never said: the window closed as if the module
had been added.
"""

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_webstack")
class TestAModuleIsAddedOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env = self.env(context=dict(self.env.context, lang="en_US"))
        self.modules = self.env["hr.rfid.webstack"].with_context(active_test=False)

    def _window(self, **vals):
        return self.env["hr.rfid.webstack.manual.create"].new(
            {"webstack_name": "Gate", "behind_nat": True, **vals}
        )

    def test_a_new_number_is_added(self):
        self._window(webstack_serial="470301").create_webstack()
        self.assertEqual(
            self.modules.search_count(
                [("serial", "=", "470301"), ("active", "=", True)]
            ),
            1,
        )

    def test_a_number_that_is_here_is_refused_out_loud(self):
        self._window(webstack_serial="470301").create_webstack()
        with self.assertRaises(ValidationError) as caught:
            self._window(webstack_serial="470301").create_webstack()
        self.assertIn("is already registered", str(caught.exception))

    def test_a_number_of_a_switched_off_module_is_refused_the_same_way(self):
        self._window(webstack_serial="470301").create_webstack()
        self.modules.search([("serial", "=", "470301")]).active = False
        with self.assertRaises(ValidationError) as caught:
            self._window(webstack_serial="470301").create_webstack()
        self.assertIn("is already registered", str(caught.exception))

    def test_without_a_number_the_person_is_asked_for_it(self):
        with self.assertRaises(ValidationError) as caught:
            self._window().create_webstack()
        self.assertIn("provide module serial number", str(caught.exception))
