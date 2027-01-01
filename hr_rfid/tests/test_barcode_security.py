# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Who sees and does what with the barcode records, by role and by company.

Both halves each time: what is forbidden is not there, and what the role needs
for its work is.
"""

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import new_test_user, tagged

from odoo.addons.hr_rfid.tests.barcode import KEY_AS_NUMBER, SERIAL, BarcodeCase
from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid", "rfid_security", "rfid_barcode")
class TestWhoSeesTheBarcodeRecords(BarcodeCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.other_company = cls.env["res.company"].create(
            {"name": "Barcode Security Company B"}
        )
        cls.other_module = cls._a_module("481310", "7B7B", company=cls.other_company)
        users = {}
        for role in ("viewer", "officer", "manager"):
            users[role] = new_test_user(
                cls.env,
                login="barcode_%s" % role,
                groups="hr_rfid.hr_rfid_group_%s" % role,
                company_id=cls.company.id,
                company_ids=[(6, 0, cls.company.ids)],
            )
        cls.viewer, cls.officer, cls.manager = users.values()
        cls.outsider = new_test_user(
            cls.env, login="barcode_outsider", groups="base.group_user"
        )

    def setUp(self):
        super().setUp()
        self._ask("CODE-OF-A")
        self._scans([self._quick("CODE-OF-B")], module=self.other_module, key="7B7B")
        self.scan_a = self.Scan.search([("code", "=", "CODE-OF-A")])
        self.scan_b = self.Scan.search([("code", "=", "CODE-OF-B")])
        self.assertEqual((len(self.scan_a), len(self.scan_b)), (1, 1))

    def _sees(self, user, records):
        return records.with_user(user).search([("id", "in", records.ids)])

    def test_the_scans_of_the_own_company_only(self):
        both = self.scan_a | self.scan_b
        for user in (self.viewer, self.officer, self.manager):
            self.assertEqual(self._sees(user, both), self.scan_a, user.login)
            with self.assertRaises(AccessError):
                self.scan_b.with_user(user).read(["code"])
        with self.assertRaises(AccessError):
            self._sees(self.outsider, both)

    def test_what_hangs_on_a_barcode_reader_follows_the_module(self):
        """The reader, the door and the event of a scan have no controller to
        tell the company by."""
        for field in ("reader_id", "door_id", "system_event_id"):
            both = self.scan_a[field] | self.scan_b[field]
            self.assertEqual(len(both), 2, field)
            self.assertEqual(self._sees(self.officer, both), self.scan_a[field], field)

    def test_the_passes_of_the_own_company_only(self):
        cards = {}
        for module, key in ((self.module, "1A2B"), (self.other_module, "7B7B")):
            person = self.env["res.partner"].create(
                {
                    "name": "Client of %s" % module.name,
                    "company_id": module.company_id.id,
                }
            )
            card = self.env["hr.rfid.card"].create(
                {
                    "number": "1111144444",
                    "card_input_type": "w34",
                    "card_type": self.barcode_type.id,
                    "contact_id": person.id,
                    "company_id": module.company_id.id,
                }
            )
            self._scans(
                [self._kept(card.barcode_number, 0, 900)], module=module, key=key
            )
            cards[module] = self.UserEvent.search([("card_id", "=", card.id)])
            self.assertEqual(len(cards[module]), 1)

        both = cards[self.module] | cards[self.other_module]
        self.assertEqual(self._sees(self.viewer, both), cards[self.module])

    def test_a_guest_of_no_company_passes_before_the_company_of_the_module_only(self):
        """A pass at a barcode reader carries the code that opens the door: a
        company the module is only shared with does not see it either."""
        guest = self.env["res.partner"].create({"name": "Guest", "company_id": False})
        passes = {}
        for company in (self.company, self.other_company, self.env["res.company"]):
            module = self._a_module(
                "48132%s" % len(passes), "7E7E", company_id=company.id
            )
            if company == self.other_company:
                module.shared_company_ids = self.company
            reader = module._bc_reader(1)
            passes[company] = self.UserEvent.create(
                {
                    "reader_id": reader.id,
                    "door_id": reader.door_ids.id,
                    "contact_id": guest.id,
                    "event_action": "1",
                    "event_time": fields.Datetime.now(),
                }
            )
        ours, theirs, nobodys = passes.values()
        for user in (self.viewer, self.manager):
            self.assertEqual(
                self._sees(user, ours | theirs | nobodys), ours | nobodys, user.login
            )
        may = self.UserEvent.with_user(self.manager).browse((ours | theirs).ids)
        self.assertEqual(may._filtered_access("write").ids, ours.ids)

    def test_the_same_number_in_two_companies_is_the_person_of_the_module(self):
        """A code is looked up in the company of the module that read it."""
        stranger = self.env["res.partner"].create(
            {"name": "Stranger", "company_id": self.other_company.id}
        )
        self.env["hr.rfid.card"].create(
            {
                "number": "1111155555",
                "card_input_type": "w34",
                "card_type": self.barcode_type.id,
                "contact_id": stranger.id,
                "company_id": self.other_company.id,
            }
        )
        code = (
            self.env["hr.rfid.card"]
            .search([("contact_id", "=", stranger.id)])
            .barcode_number
        )

        command = self._ask(code)

        self.assertEqual(self._scan_of(command).verdict, "unknown")
        self.assertFalse(self._scan_of(command).contact_id)

    def test_nobody_rewrites_a_scan(self):
        for user in (self.viewer, self.officer, self.manager):
            with self.assertRaises(AccessError):
                self.scan_a.with_user(user).write({"reason": "no_holder"})
            with self.assertRaises(AccessError):
                self.scan_a.with_user(user).unlink()

    def test_the_requests_are_for_the_manager(self):
        both = self.scan_a.exchange_id | self.scan_b.exchange_id
        self.assertEqual(self._sees(self.manager, both), self.scan_a.exchange_id)
        for user in (self.viewer, self.officer, self.outsider):
            with self.assertRaises(AccessError):
                self._sees(user, both)

    def test_the_manager_handles_a_failed_request_again(self):
        exchange = self._a_failed_request("LATER")

        exchange.with_user(self.manager).action_reprocess()

        self.assertEqual((exchange.state, exchange.error), ("done", False))
        self.assertEqual(exchange.scan_ids.mapped("code"), ["LATER"])

    def test_nobody_else_handles_it(self):
        exchange = self._a_failed_request("LATER")
        for user in (self.viewer, self.officer):
            with self.assertRaises(AccessError):
                exchange.with_user(user).action_reprocess()
        other = self._a_failed_request("LATER", module=self.other_module, key="7B7B")
        self.assertNotEqual(other, exchange)
        with self.assertRaises(AccessError):
            other.with_user(self.manager).action_reprocess()
        self.assertEqual((exchange | other).mapped("state"), ["failed", "failed"])

    def test_the_validators_are_set_by_the_manager(self):
        """Of his company. The one of every company decides at the doors of the
        others too, so it is the system administrator's."""
        cards = self.env.ref("hr_rfid.hr_rfid_barcode_validator_card")
        theirs = cards.copy({"name": "Theirs", "company_id": self.other_company.id})
        ours = cards.with_user(self.manager).create({"name": "Ours"})
        self.assertEqual(ours.company_id, self.company, "by default, of his company")
        administrator = new_test_user(
            self.env,
            login="barcode_administrator",
            groups="hr_rfid.hr_rfid_group_manager,base.group_system",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        self.assertEqual(
            self._sees(self.officer, cards | theirs | ours), cards | ours.sudo()
        )
        for user, may in (
            (self.officer, cards.browse()),
            (self.manager, ours),
            (administrator, cards | ours),
        ):
            for validator in cards | theirs | ours:
                if validator in may:
                    validator.with_user(user).write({"sequence": 3})
                    self.assertTrue(validator.with_user(user).can_be_changed)
                    continue
                with self.assertRaises(AccessError):
                    validator.with_user(user).write({"sequence": 3})
        self.assertFalse(cards.with_user(self.manager).can_be_changed)
        with self.assertRaises(AccessError):
            ours.with_user(self.manager).company_id = False
        with self.assertRaises(AccessError):
            cards.with_user(self.manager).unlink()

    def test_a_validator_of_another_company_does_not_decide_here(self):
        self._open_the_door_to_everybody()
        self.env.ref(
            "hr_rfid.hr_rfid_barcode_validator_card"
        ).company_id = self.other_company

        command = self._ask(self.employee_card.barcode_number)

        self.assertEqual(self._scan_of(command).verdict, "unknown")

    def _events_that_name_no_door(self):
        """One of each module: the lock after wrong keys, a reported error."""
        for _attempt in range(10):
            self._scans([self._quick("X")], module=self.other_module, key="BAD1")
        self._post({"err": 12, "security": KEY_AS_NUMBER, "serial": str(SERIAL)})
        ours, theirs = (
            self.SystemEvent.search(
                [("webstack_id", "=", module.id), ("door_id", "=", False)]
            )
            for module in (self.module, self.other_module)
        )
        self.assertTrue(ours)
        self.assertTrue(theirs)
        return ours, theirs

    def test_what_a_module_says_of_itself_is_for_its_company(self):
        ours, theirs = self._events_that_name_no_door()

        for user in (self.viewer, self.officer, self.manager):
            self.assertEqual(self._sees(user, ours | theirs), ours, user.login)

    def test_a_company_the_module_is_shared_with_reads_and_does_not_change(self):
        _ours, theirs = self._events_that_name_no_door()
        self.other_module.shared_company_ids = [(4, self.company.id)]

        self.assertEqual(self._sees(self.manager, theirs), theirs)
        with self.assertRaises(AccessError):
            theirs.with_user(self.manager).write({"error_description": "x"})

    def test_what_a_plain_module_says_is_for_its_company_too(self):
        """A module with no controller found yet and no barcode reader: a wrong
        key, a report nobody could read."""
        said = {"timestamp": fields.Datetime.now(), "error_description": "x"}
        ours, theirs, shared, of_no_company, of_no_module = self.SystemEvent.create(
            [
                {**said, "webstack_id": module.id}
                for module in (
                    self._a_module("481311", "7C7C"),
                    self._a_module("481312", "7C7C", company=self.other_company),
                    self._a_module(
                        "481313",
                        "7C7C",
                        company=self.other_company,
                        shared_company_ids=[(4, self.company.id)],
                    ),
                    self._a_module("481314", "7C7C", company_id=False),
                )
            ]
            + [said]
        )

        everything = ours | theirs | shared | of_no_company | of_no_module
        for user in (self.viewer, self.officer, self.manager):
            self.assertEqual(
                self._sees(user, everything), everything - theirs, user.login
            )
        may = self.env["hr.rfid.event.system"].with_user(self.manager)
        self.assertEqual(
            may.browse(everything.ids)._filtered_access("write").ids,
            (ours | of_no_company | of_no_module).ids,
        )

    def test_the_receipts_of_the_own_company_only(self):
        """A receipt has no card and no person to tell the company by."""
        for number, (module, key) in enumerate(
            ((self.module, "1A2B"), (self.other_module, "7B7B"))
        ):
            code = "XX00000%s*0042" % number
            self._scans([self._kept(code, 0, 900)], module=module, key=key)
        ours, theirs = (
            self.UserEvent.search([("reader_id.barcode_webstack_id", "=", module.id)])
            for module in (self.module, self.other_module)
        )
        self.assertEqual((len(ours), len(theirs)), (1, 1))

        self.assertEqual(self._sees(self.viewer, ours | theirs), ours)
        may = self.UserEvent.with_user(self.manager).browse((ours | theirs).ids)
        self.assertEqual(may._filtered_access("write").ids, ours.ids)
        self.other_module.shared_company_ids = [(4, self.company.id)]
        self.assertEqual(may._filtered_access("write").ids, ours.ids)

    def test_a_shared_module_opens_for_the_people_of_both_companies(self):
        """The guest company's person is let in by a card only it holds; where
        both companies hold the number, the card with rights here counts."""
        self.module.shared_company_ids = [(4, self.other_company.id)]
        door = self._open_the_door_to_everybody()
        group = self.env["hr.rfid.access.group"].create(
            {"name": "Guests", "company_id": self.other_company.id}
        )
        group.sudo().add_doors(door)
        guest = self.env["res.partner"].create(
            {"name": "Guest", "company_id": self.other_company.id}
        )
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": guest.id}
        )
        local = self.env["res.partner"].create(
            {"name": "Local without rights", "company_id": self.company.id}
        )
        only_theirs, theirs = (
            self._a_barcode_card(
                number, contact_id=guest.id, company_id=self.other_company.id
            )
            for number in ("1111133331", "1111133332")
        )
        self._a_barcode_card("1111133332", contact_id=local.id)
        guest_viewer = new_test_user(
            self.env,
            login="barcode_guest_viewer",
            groups="hr_rfid.hr_rfid_group_viewer",
            company_id=self.other_company.id,
            company_ids=[(6, 0, self.other_company.ids)],
        )

        for card in (only_theirs, theirs):
            command = self._ask(card.barcode_number)
            scan = self._scan_of(command)
            self.assertEqual(command["cmd"]["type"], 0, scan.reason)
            self.assertEqual((scan.card_id, scan.contact_id), (card, guest))
            self.assertEqual(self._sees(guest_viewer, scan), scan)
        self.assertEqual(self._sees(guest_viewer, door), door)

        self.module.shared_company_ids = [(5, 0, 0)]

        self.assertFalse(group.door_ids, "no longer shared: the grant is gone")
        self.assertEqual(self._ask(only_theirs.barcode_number)["cmd"]["type"], 1)

    def _the_other_company_has(self, number):
        """Its manager, an access group of its own, and a person with a card."""
        manager = new_test_user(
            self.env,
            login="barcode_other_manager",
            groups="hr_rfid.hr_rfid_group_manager",
            company_id=self.other_company.id,
            company_ids=[(6, 0, self.other_company.ids)],
        )
        group = self.env["hr.rfid.access.group"].create(
            {"name": "Theirs", "company_id": self.other_company.id}
        )
        person = self.env["res.partner"].create(
            {"name": "Guest", "company_id": self.other_company.id}
        )
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": person.id}
        )
        card = self._a_barcode_card(
            number, contact_id=person.id, company_id=self.other_company.id
        )
        return manager, group, card

    def _gives_the_door(self, manager, group, door):
        """As the form of the access group does it, with the manager's rights."""
        schedule = (
            self.env["hr.rfid.time.schedule"]
            .sudo()
            .search(
                [("company_id", "=", group.company_id.id), ("number", "=", 0)], limit=1
            )
        )
        return (
            self.env["hr.rfid.access.group.door.rel"]
            .with_user(manager)
            .create(
                {
                    "access_group_id": group.id,
                    "door_id": door.id,
                    "time_schedule_id": schedule.id,
                }
            )
        )

    def test_a_company_the_module_is_not_shared_with_gets_nothing(self):
        """NEGATIVE: before the sharing, without it, and after it ends."""
        manager, group, card = self._the_other_company_has("1111133336")
        door = self._open_the_door_to_everybody()
        readers = self.module.barcode_reader_ids
        third = self.env["res.company"].create({"name": "Barcode Company C"})
        third_group = self.env["hr.rfid.access.group"].create(
            {"name": "Of C", "company_id": third.id}
        )
        third_viewer = new_test_user(
            self.env,
            login="barcode_third_viewer",
            groups="hr_rfid.hr_rfid_group_viewer",
            company_id=third.id,
            company_ids=[(6, 0, third.ids)],
        )
        with self.assertRaises(ValidationError):
            group.sudo().add_doors(door)
        self.assertFalse(self._sees(manager, door))

        self.module.shared_company_ids = [(4, self.other_company.id)]

        with self.assertRaises(ValidationError):
            third_group.sudo().add_doors(door)
        self.assertFalse(self._sees(third_viewer, door))
        self.assertFalse(self._sees(third_viewer, readers))
        self._gives_the_door(manager, group, door)
        self.assertEqual(card.door_rel_ids.door_id, door)

        self.module.shared_company_ids = [(5, 0, 0)]

        self.assertFalse(card.door_rel_ids)
        self.assertFalse(self._sees(manager, door))

    def test_the_manager_of_the_other_company_gives_its_people_the_door(self):
        """With his own rights, start to end; he sees the door and what is his,
        and nothing of the company that owns the module."""
        manager, group, card = self._the_other_company_has("1111133337")
        door = self._open_the_door_to_everybody()
        self.module.shared_company_ids = [(4, self.other_company.id)]

        given = self._gives_the_door(manager, group, door)

        theirs = self._ask(card.barcode_number)
        self.assertEqual(theirs["cmd"]["type"], 0, self._scan_of(theirs).reason)
        self._report(theirs)
        ours = self._ask(self.employee_card.barcode_number)
        self._report(ours)
        unknown = self._ask("CODE-OF-NOBODY")
        self._scans([self._kept("XX000009*0042", 0, 900)])

        scan, our_scan, no_scan = map(self._scan_of, (theirs, ours, unknown))
        self.assertEqual(self._sees(manager, door), door)
        self.assertEqual(
            self._sees(manager, self.module.barcode_reader_ids),
            self.module.barcode_reader_ids,
        )
        self.assertEqual(self._sees(manager, given), given)
        self.assertEqual(self._sees(manager, card.door_rel_ids), card.door_rel_ids)
        self.assertEqual(self._sees(manager, scan | our_scan | no_scan), scan)
        passes = scan.pass_event_id | our_scan.pass_event_id
        self.assertEqual(len(passes), 2)
        self.assertEqual(self._sees(manager, passes), scan.pass_event_id)

        receipt = self.UserEvent.search(
            [("reader_id.barcode_webstack_id", "=", self.module.id)]
        ).filtered(lambda e: not e.card_id)
        self.assertEqual(len(receipt), 1)
        said = no_scan.system_event_id
        self.assertTrue(said.door_id)
        requests = self.Exchange.search([("webstack_id", "=", self.module.id)])
        self.assertTrue(requests)
        for records in (receipt, said, requests):
            self.assertFalse(self._sees(manager, records), records._name)
        # The owner sees what is of its people and of nobody.
        for records in (our_scan | no_scan, receipt, said, requests):
            self.assertEqual(self._sees(self.manager, records), records, records._name)

    def test_an_old_scan_of_a_guest_is_not_shown_to_the_owner_of_the_module(self):
        """Whatever the module made of the code: a code opens the door for
        whoever shows it, so the owner reads no code of the guest company, not in
        the scan and not in the system event."""
        self._keep_what_modules_say()
        manager, group, card = self._the_other_company_has("1111133338")
        self.module.shared_company_ids = [(4, self.other_company.id)]
        self._gives_the_door(manager, group, self._open_the_door_to_everybody())
        code = card.barcode_number
        for event_type in (0, 1, 2, 3, 4, 5, 6, 7):
            with self.subTest(event_type=event_type):
                self._scans([self._kept(code, event_type, 900 + event_type)])

                scan = self.Scan.search(
                    [("code", "=", code), ("fw_type", "=", str(event_type))]
                )
                self.assertEqual(
                    (scan.card_id, scan.contact_id), (card, card.contact_id)
                )
                self.assertFalse(self._sees(self.manager, scan))
                self.assertEqual(self._sees(manager, scan), scan)
                self.assertNotIn(code, scan.system_event_id.input_js or "")

    def test_a_number_already_let_in_here_is_not_let_in_twice(self):
        """Two people of two companies with one number at one door: nobody could
        tell which of them passed."""
        self.module.shared_company_ids = [(4, self.other_company.id)]
        door = self._open_the_door_to_everybody()
        group = self.env["hr.rfid.access.group"].create(
            {"name": "Guests", "company_id": self.other_company.id}
        )
        guest = self.env["res.partner"].create(
            {"name": "Guest", "company_id": self.other_company.id}
        )
        self.env["hr.rfid.access.group.contact.rel"].create(
            {"access_group_id": group.id, "contact_id": guest.id}
        )
        ours = self._a_barcode_card("1111133334", contact_id=self.test_partner.id)
        self.assertIn(door, ours.door_rel_ids.door_id)
        self._a_barcode_card(
            "1111133334", contact_id=guest.id, company_id=self.other_company.id
        )

        with self.assertRaises(ValidationError):
            group.sudo().add_doors(door)

    def test_with_no_rights_on_either_side_the_card_of_the_owner_counts(self):
        self.module.shared_company_ids = [(4, self.other_company.id)]
        guest, local = self.env["res.partner"].create(
            [
                {"name": "Guest", "company_id": self.other_company.id},
                {"name": "Local", "company_id": self.company.id},
            ]
        )
        self._a_barcode_card(
            "1111133335", contact_id=guest.id, company_id=self.other_company.id
        )
        ours = self._a_barcode_card("1111133335", contact_id=local.id)

        command = self._ask(ours.barcode_number)

        self.assertEqual(command["cmd"]["type"], 1)
        self.assertEqual(self._scan_of(command).card_id, ours)

    def test_the_wrong_keys_are_for_the_administrator(self):
        for user in (self.viewer, self.officer, self.manager):
            with self.assertRaises(AccessError):
                self.env["hr.rfid.barcode.auth.fail"].with_user(user).search([])

    # -- nobody makes a request, a scan or a reader pass for another module's --
    def _an_administrator(self, login, groups):
        return new_test_user(
            self.env,
            login=login,
            groups=groups,
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )

    def test_nobody_rewrites_a_request(self):
        """The cron handles a failed request with all rights, as sent by the
        module that is written in it."""
        exchange = self._a_failed_request("LATER")
        administrator = self._an_administrator(
            "barcode_rights", "base.group_erp_manager,hr_rfid.hr_rfid_group_manager"
        )
        for user in (self.manager, administrator):
            for vals in (
                {"webstack_id": self.other_module.id},
                {"body": '{"events":[]}'},
                {"state": "failed"},
                {"attempts": 0},
            ):
                with self.subTest(user=user.login, vals=vals):
                    with self.assertRaises(AccessError):
                        exchange.with_user(user).write(vals)
            with self.assertRaises(AccessError):
                self.Exchange.with_user(user).create(
                    {
                        "webstack_id": self.module.id,
                        "body": '{"events":[]}',
                        "state": "failed",
                    }
                )
            with self.assertRaises(AccessError):
                self.scan_a.with_user(user).write(
                    {"webstack_id": self.other_module.id, "state": "decided"}
                )

    def _readers(self):
        ours = self.module._bc_reader(1)
        theirs = self.other_module._bc_reader(1)
        return ours, theirs

    def test_nobody_gives_a_reader_to_another_module(self):
        ours, theirs = self._readers()
        _door, plain, _out = one_door(self.env, "Plain", 7411, 5)
        administrator = self._an_administrator(
            "barcode_settings", "base.group_system,hr_rfid.hr_rfid_group_manager"
        )
        # The reader number 2 of the other module is still free.
        plain.number = 2
        for user in (self.officer, self.manager, administrator):
            for what, write in {
                "a plain reader": lambda user=user: plain.with_user(user).write(
                    {"barcode_webstack_id": self.other_module.id}
                ),
                "our barcode reader": lambda user=user: ours.with_user(user).write(
                    {"barcode_webstack_id": self.other_module.id, "number": 2}
                ),
                "taken off its module": lambda user=user: ours.with_user(user).write(
                    {"barcode_webstack_id": False}
                ),
                "through the module": lambda user=user: self.module.with_user(
                    user
                ).write({"barcode_reader_ids": [(4, plain.id)]}),
                "through the door": lambda user=user: ours.door_ids.with_user(
                    user
                ).write(
                    {
                        "reader_ids": [
                            (1, ours.id, {"barcode_webstack_id": self.other_module.id})
                        ]
                    }
                ),
            }.items():
                with self.subTest(user=user.login, what=what):
                    with self.assertRaises(AccessError):
                        write()
        self.assertEqual(ours.barcode_webstack_id, self.module)
        self.assertFalse(plain.barcode_webstack_id)

    def test_nobody_moves_a_barcode_reader_to_another_door(self):
        """The door of the reader decides who is let in."""
        ours, theirs = self._readers()
        door, plain, _out = one_door(self.env, "Plain", 7412, 5)
        for what, write in {
            "their reader to our door": lambda: ours.door_ids.with_user(
                self.officer
            ).write({"reader_ids": [(4, theirs.id)]}),
            "their reader to a plain door": lambda: door.with_user(self.officer).write(
                {"reader_ids": [(4, theirs.id)]}
            ),
            "our reader to their door": lambda: ours.with_user(self.officer).write(
                {"door_ids": [(4, theirs.door_ids.id)]}
            ),
            "our reader away": lambda: ours.with_user(self.officer).write(
                {"door_id": door.id}
            ),
        }.items():
            with self.subTest(what=what):
                with self.assertRaises(AccessError):
                    write()
        self.assertEqual(theirs.door_ids, self.other_module.barcode_door_id)
        self.assertEqual(len(ours.door_ids), 1)

    def test_what_the_system_makes_for_a_user_takes_nothing_from_his_context(self):
        """A default is what a screen suggests; the user writes it himself. What
        is made with all rights because of him takes none of it."""
        ours, theirs = self._readers()
        tricks = {
            "default_barcode_webstack_id": self.other_module.id,
            "default_reader_ids": [(4, theirs.id)],
            "default_door_ids": [(4, theirs.door_ids.id)],
            "default_controller_id": one_door(self.env, "Plain", 7414, 5)[
                1
            ].controller_id.id,
            "default_company_id": self.other_company.id,
            "default_card_id": self.client_card.id,
        }
        reader = (
            self.env["hr.rfid.reader"]
            .with_user(self.manager)
            .with_context(**tricks)
            .sudo()
            .create({"name": "Camera", "number": 2, "reader_type": "1", "mode": "01"})
        )
        self.assertFalse(reader.barcode_webstack_id)
        ours.unlink()
        self.assertFalse(self.module.barcode_reader_ids)
        exchange = self._a_failed_request("LATER")

        exchange.with_user(self.manager).with_context(**tricks).action_reprocess()

        self.assertEqual(exchange.state, "done")
        made = self.module.barcode_reader_ids
        self.assertEqual(made.mapped("number"), [1])
        self.assertFalse(made.controller_id)
        self.assertEqual(made.door_ids, exchange.scan_ids.door_id)
        self.assertEqual(made.door_ids.reader_ids, made)
        self.assertFalse(made.door_ids.controller_id)
        self.assertFalse(exchange.scan_ids.card_id)
        self.assertFalse(exchange.scan_ids.system_event_id.controller_id)
        self.assertEqual(theirs.door_ids, self.other_module.barcode_door_id)

    def test_an_officer_works_with_readers_and_doors_as_before(self):
        """NEGATIVE: the readers of controllers have no new refusal, and a
        barcode reader can be renamed."""
        ours, _theirs = self._readers()
        door, plain, out = one_door(self.env, "Plain", 7413, 5)

        plain.with_user(self.officer).write({"name": "Entry", "door_ids": [(5,)]})
        plain.with_user(self.officer).write({"door_ids": [(4, door.id)]})
        door.with_user(self.officer).write({"reader_ids": [(6, 0, (plain | out).ids)]})
        ours.with_user(self.officer).write({"name": "Entry of the club"})
        ours.door_ids.with_user(self.officer).write({"name": "Club"})

        self.assertEqual(door.reader_ids, plain | out)
        self.assertEqual((ours.name, ours.door_ids.name), ("Entry of the club", "Club"))

    def test_the_guard_of_a_department_sees_the_scans_of_its_people(self):
        self._open_the_door_to_everybody()
        other_department = self.env["hr.department"].create(
            {"name": "Barcode other department", "company_id": self.company.id}
        )
        colleague = self.env["hr.employee"].create(
            {
                "name": "Of the other department",
                "department_id": other_department.id,
                "company_id": self.company.id,
            }
        )
        theirs = self._a_barcode_card("1111144444", employee_id=colleague.id)
        guards = {
            name: new_test_user(
                self.env,
                login="barcode_guard_%s" % name,
                groups="hr_rfid.hr_rfid_group_viewer,hr_rfid.hr_rfid_view_own_department",
                company_id=self.company.id,
                company_ids=[(6, 0, self.company.ids)],
            )
            for name in ("ours", "nobody")
        }
        self.env["hr.employee"].create(
            {
                "name": "The guard",
                "user_id": guards["ours"].id,
                "department_id": self.test_employee_id.department_id.id,
                "company_id": self.company.id,
            }
        )
        own, other, client, unknown = (
            self._scan_of(self._ask(code))
            for code in (
                self.employee_card.barcode_number,
                theirs.barcode_number,
                self.client_card.barcode_number,
                "CODE-OF-NOBODY",
            )
        )
        self.assertEqual(own.employee_id, self.test_employee_id)
        self.assertEqual(other.employee_id, colleague)

        everything = own | other | client | unknown
        self.assertEqual(self._sees(guards["ours"], everything), own)
        self.assertFalse(self._sees(guards["nobody"], everything), "no department")
        self.assertEqual(self._sees(self.viewer, everything), everything)

    def test_the_text_of_a_request_is_for_the_administrator(self):
        """The module is shared: the request carries the codes of the guests."""
        exchange = self._a_failed_request("CODE-OF-A-GUEST")
        administrator = self._an_administrator(
            "barcode_system", "base.group_system,hr_rfid.hr_rfid_group_manager"
        )
        seen = exchange.with_user(self.manager)
        with self.assertRaises(AccessError):
            seen.read(["body"])
        with self.assertRaises(AccessError):
            self.Exchange.with_user(self.manager).search(
                [("body", "like", "CODE-OF-A-GUEST")]
            )
        shown = seen.get_view(view_type="form")
        self.assertNotIn('name="body"', shown["arch"])
        self.assertIn('name="error"', shown["arch"])
        self.assertIn('name="action_reprocess"', shown["arch"])
        read = seen.read()[0]
        self.assertNotIn("CODE-OF-A-GUEST", str(read))
        self.assertEqual(read["state"], "failed")

        self.assertIn(
            "CODE-OF-A-GUEST",
            exchange.with_user(administrator).read(["body"])[0]["body"],
        )
        self.assertIn(
            'name="body"',
            exchange.with_user(administrator).get_view(view_type="form")["arch"],
        )

        seen.action_reprocess()
        self.assertEqual(exchange.state, "done")
