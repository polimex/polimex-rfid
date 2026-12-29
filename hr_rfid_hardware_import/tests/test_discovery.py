"""Narrative 1 (start) and 2: finding the modules, on the LAN and behind a router.

Owner: "Първо се прави автоматична детекция на модули и се дава списъкът им с
възможност да се добавят IP-та на модули, които не са намерени".
"""

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import (
    MODULE_A_IP,
    MODULE_A_SERIAL,
    MODULE_B_IP,
    MODULE_B_SERIAL,
    HwImportCase,
    site_script,
)


@tagged("post_install", "-at_install", "rfid_hw_import", "rfid_hw_import_discovery")
class TestDiscovery(HwImportCase):
    def test_the_network_search_lists_the_modules_it_hears(self):
        run = self._new_run()
        run.action_discover()
        self._work(run)
        self.assertEqual(run.state, "draft")
        module = run.module_ids
        self.assertEqual(len(module), 1)
        self.assertEqual(module.ip, MODULE_A_IP)
        self.assertEqual(module.serial, MODULE_A_SERIAL)
        self.assertEqual(module.status, "new")
        self.assertEqual(module.dev_found, 5)
        self.assertIn("old-server.example", module.server_url)
        self.assertTrue(module.include)
        self.assertNotIn(
            "secret", module.config_json, "keys and passwords never land in the survey"
        )

    def test_a_module_behind_a_router_is_added_by_address(self):
        run = self._new_run()
        module = self._add_module_b(run)
        self.assertEqual(module.source, "manual")
        self.assertEqual(module.serial, MODULE_B_SERIAL)
        self.assertEqual(module.hw_version, "10.3")
        self.assertEqual(module.status, "new")
        self.assertEqual(module.dev_found, 2)

    def test_adding_a_module_that_has_its_number_just_closes_the_window(self):
        """NEGATIVE: no warning about a module there is nothing to say about."""
        wiz = self.env["hr.rfid.hw.import.add.ip.wiz"].create(
            {"run_id": self._new_run().id, "ip": MODULE_B_IP}
        )
        self.assertEqual(wiz.action_add(), {"type": "ir.actions.act_window_close"})

    def test_an_address_that_does_not_answer_stays_listed_as_unreachable(self):
        run = self._new_run()
        wiz = self.env["hr.rfid.hw.import.add.ip.wiz"].create(
            {"run_id": run.id, "ip": "192.0.2.99"}
        )
        result = wiz.action_add()
        module = run.module_ids
        self.assertEqual(module.status, "unreachable")
        self.assertEqual(result["params"]["type"], "warning")
        with self.assertRaises(UserError):
            run.action_read()

    def test_a_module_already_registered_here_does_not_answer_the_search_and_is_added_by_address(
        self,
    ):
        """The network search is the access control module's own: a module it
        already knows is not listed. Added by address, it is shown as known
        and left out unless the operator ticks it."""
        self.env["hr.rfid.webstack"].sudo().create(
            {
                "name": "Existing module",
                "serial": MODULE_A_SERIAL,
                "active": False,
                "company_id": self.company.id,
            }
        )
        run = self._new_run()
        run.action_discover()
        self._work(run)
        self.assertFalse(
            run.module_ids, "the registered module did not answer the search"
        )
        module = self._add_module_a(run)
        self.assertEqual(module.status, "known")
        self.assertFalse(module.include)
        self.assertTrue(module.existing_webstack_id)

    def test_the_same_address_cannot_be_added_twice(self):
        """The operator who types an address that is already listed gets told
        so, and is pointed at 'Check again' on that row - never a database error."""
        run = self._new_run()
        self._add_module_b(run)
        with self.assertRaises(UserError) as caught:
            self._add_module_b(run)
        self.assertIn(MODULE_B_IP, str(caught.exception))
        self.assertEqual(len(run.module_ids), 1)

    def test_modules_without_a_number_are_not_taken_for_one_module(self):
        """A new 100.2 says 0 until it gets its number at the factory. Two of
        them are two modules in the list, and neither is given the number 0."""
        script = site_script()
        for ip in (MODULE_A_IP, MODULE_B_IP):
            script["modules"][ip]["config"].update(convertor=0, serial_issued=0)
        script["discovery"] = [
            {"ip": ip, "hw_version": "100.2", "serial": "0"}
            for ip in (MODULE_A_IP, MODULE_B_IP)
        ]
        self.patch(self.backend, "script", script)
        run = self._new_run()
        run.action_discover()
        self._work(run)
        self.assertEqual(
            run.module_ids.sorted("ip").mapped("ip"), sorted((MODULE_A_IP, MODULE_B_IP))
        )
        self.assertFalse(any(run.module_ids.mapped("serial")))
        self.assertFalse(any(run.module_ids.mapped("include")))
        self.assertEqual(
            len(run.issue_ids), 2, "nothing about one module at two addresses"
        )
        for module in run.module_ids:
            self.assertIn("no serial number yet", module.read_error)
            self.assertTrue(
                run.issue_ids.filtered(
                    lambda issue, module=module: (
                        issue.module_id == module
                        and "Contact the supplier" in issue.message
                    )
                )
            )

    def _module_b_says(self, **config):
        script = site_script()
        script["modules"][MODULE_B_IP]["config"].update(config)
        self.patch(self.backend, "script", script)

    def test_a_module_without_a_number_added_by_address_says_so(self):
        """The person reads why it is left out, and once it has its number
        "Check again" takes it in, with nothing left of the old finding."""
        run = self._new_run()
        self._module_b_says(convertor=0, serial_issued=0)
        told = (
            self.env["hr.rfid.hw.import.add.ip.wiz"]
            .create({"run_id": run.id, "ip": MODULE_B_IP})
            .action_add()
        )
        self.assertIn("no serial number yet", told["params"]["message"])
        self.assertIn(MODULE_B_IP, told["params"]["message"])
        module = run.module_ids
        self.assertFalse(module.include)

        told = module.action_probe()
        self.assertIn("no serial number yet", told["params"]["message"])
        self.assertEqual(len(run.issue_ids), 1, "said once, however often it is asked")

        self._module_b_says(convertor=480001, serial_issued=1)
        self.assertIs(module.action_probe(), True)
        self.assertEqual((module.serial, module.include), ("480001", True))
        self.assertFalse(module.read_error)
        self.assertFalse(run.issue_ids)

    def test_a_module_that_was_off_while_it_got_its_number_is_taken_in(self):
        """It is switched off at the factory, asked in vain, and comes back
        with its number."""
        run = self._new_run()
        self._module_b_says(convertor=0, serial_issued=0)
        module = self._add_module_b(run)

        script = site_script()
        del script["modules"][MODULE_B_IP]
        self.patch(self.backend, "script", script)
        module.action_probe()
        self.assertEqual((module.status, module.include), ("unreachable", False))

        self._module_b_says(convertor=480001, serial_issued=1)
        module.action_probe()
        self.assertEqual((module.serial, module.include), ("480001", True))
        self.assertFalse(run.issue_ids)

    def test_a_second_search_takes_in_the_module_that_got_its_number(self):
        run = self._new_run()
        for serial, issued in ((0, 0), (480001, 1)):
            script = site_script()
            script["modules"][MODULE_A_IP]["config"].update(
                convertor=serial, serial_issued=issued
            )
            script["discovery"] = [
                {"ip": MODULE_A_IP, "hw_version": "100.2", "serial": str(serial)}
            ]
            self.patch(self.backend, "script", script)
            run.action_discover()
            self._work(run)
            self.assertEqual(run.module_ids.include, bool(issued))
            self.assertEqual(len(run.issue_ids), 1 - issued)
        self.assertEqual(run.module_ids.serial, "480001")

    def test_one_module_at_two_addresses_that_got_its_number(self):
        """The second address is set aside as the same module, and nobody is
        told any more that it has no number."""
        run = self._new_run()
        for serial, issued in ((0, 0), (480001, 1)):
            script = site_script()
            script["discovery"] = []
            for ip in (MODULE_A_IP, MODULE_B_IP):
                script["modules"][ip]["config"].update(
                    convertor=serial, serial_issued=issued
                )
                script["discovery"].append(
                    {"ip": ip, "hw_version": "100.2", "serial": str(serial)}
                )
            self.patch(self.backend, "script", script)
            run.action_discover()
            self._work(run)
        self.assertEqual(
            sorted(run.module_ids.mapped("status")), ["new", "unreachable"]
        )
        self.assertFalse(any(run.module_ids.mapped("waits_for_number")))
        self.assertEqual(len(run.issue_ids), 1)
        self.assertNotIn("no serial number yet", run.issue_ids.message)

    def test_a_module_without_a_number_is_not_read(self):
        """Its tick is locked on the screen; a tick from elsewhere does not
        send the survey to its controllers either."""
        run = self._new_run()
        self._module_b_says(convertor=0, serial_issued=0)
        self._add_module_b(run).include = True
        with self.assertRaises(UserError):
            run.action_read()

    def test_a_number_that_comes_after_the_reading_does_not_tick_the_module(self):
        """NEGATIVE: its controllers were not read, so it would be imported
        without them."""
        run = self._new_run()
        self._module_b_says(convertor=0, serial_issued=0)
        module = self._add_module_b(run)
        run.state = "naming"
        self._module_b_says(convertor=480001, serial_issued=1)
        told = module.action_probe()
        self.assertEqual((module.serial, module.include), ("480001", False))
        self.assertIn("Start a new survey", told["params"]["message"])
        self.assertEqual(len(run.issue_ids), 1)
        self.assertIn("Start a new survey", run.issue_ids.message)

    def test_a_module_left_out_by_the_person_stays_out(self):
        """NEGATIVE: asking a module again does not tick what was unticked, nor
        removes what the survey found about it."""
        run = self._new_run()
        module = self._add_module_b(run)
        module.include = False
        run._log_issue(
            "warning", "warning", "Found", phase="discovery", module_id=module
        )
        module.action_probe()
        self.assertFalse(module.include)
        self.assertEqual(run.issue_ids.mapped("message"), ["Found"])

    def test_a_number_does_not_stay_on_the_row_of_another_module(self):
        """A new module without a number was put at the address of an old one,
        which is registered in Odoo."""
        self.env["hr.rfid.webstack"].sudo().create(
            {
                "name": "Old module",
                "serial": MODULE_B_SERIAL,
                "company_id": self.company.id,
            }
        )
        run = self._new_run()
        module = self._add_module_b(run)
        self.assertEqual(module.status, "known")
        self.assertTrue(module.existing_webstack_id)

        self._module_b_says(convertor=0, serial_issued=0)
        module.action_probe()

        self.assertFalse(module.serial)
        self.assertFalse(module.existing_webstack_id)
        self.assertEqual(module.status, "new")
        self.assertIn("no serial number yet", module.read_error)

    def test_discovery_sends_no_controller_command(self):
        run = self._new_run()
        run.action_discover()
        self._work(run)
        self._add_module_b(run)
        self.assertEqual(self.backend.commands_sent(), [])
        self.assertFalse(run.cmd_log_ids)
