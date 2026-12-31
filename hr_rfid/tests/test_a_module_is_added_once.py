# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A person who adds a module by hand is told when it was not added.

The two refusals were made and never said: the window closed as if the module
had been added.
"""

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_webstack")
class TestAModuleIsAddedOnce(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env["res.lang"]._activate_lang("en_US")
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

    def test_a_number_of_another_company_is_refused_the_same_way(self):
        """The person cannot see that module, so the message says whom to ask."""
        ours, theirs = self.env["res.company"].create(
            [{"name": "Added Here"}, {"name": "Added There"}]
        )
        self.modules.create(
            {"name": "Gate", "serial": "470301", "company_id": theirs.id}
        )
        manager = new_test_user(
            self.env,
            "adds_modules",
            "base.group_user,hr_rfid.hr_rfid_group_manager",
            company_id=ours.id,
            company_ids=[(6, 0, ours.ids)],
        )
        window = self._window(webstack_serial="470301").with_user(manager)
        self.assertFalse(
            self.modules.with_user(manager).search([("serial", "=", "470301")])
        )
        with self.assertRaises(ValidationError) as caught:
            window.create_webstack()
        self.assertIn("belongs to another company", str(caught.exception))

    def test_without_a_number_the_person_is_asked_for_it(self):
        with self.assertRaises(ValidationError) as caught:
            self._window().create_webstack()
        self.assertIn("provide module serial number", str(caught.exception))
