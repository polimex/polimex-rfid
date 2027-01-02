# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The start page of the portal counts what the pages behind it list.

The cards and passages of an employee are kept with the employee, those of a
visitor with the contact. The pages knew that, the tiles counted by the contact
only: 0 for every employee, and a tile with 0 is not shown at all.

And a badge carries the logo and the telephone of the company that issued it,
not of the one whose site it is opened from.
"""

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid_portal")
class TestTheTilesCountWhatThePagesShow(HttpCase):
    _registry_readonly_enabled = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("en_US")
        cls.worker = new_test_user(
            cls.env, "tiles_worker", "base.group_user", lang="en_US", tz="UTC"
        )
        cls.visitor = new_test_user(
            cls.env, "tiles_visitor", "base.group_portal", lang="en_US", tz="UTC"
        )
        cls.employee = cls.env["hr.employee"].create(
            {"name": "Tiles Worker", "user_id": cls.worker.id}
        )
        cls.door, cls.reader, _out = one_door(cls.env, "Tiles", 8481, 8)
        cls.barcode = cls.env.ref("hr_rfid.hr_rfid_card_type_barcode")
        cls._card("7788990031", cls.barcode, employee_id=cls.employee.id)
        cls._card("7788990032", cls.barcode, contact_id=cls.visitor.partner_id.id)
        cls._card(
            "7788990033",
            cls.env.ref("hr_rfid.hr_rfid_card_type_def"),
            employee_id=cls.employee.id,
        )
        cls._passes(2, employee_id=cls.employee.id)
        cls._passes(3, contact_id=cls.visitor.partner_id.id)

    @classmethod
    def _card(cls, number, card_type, **owner):
        return cls.env["hr.rfid.card"].create(
            {
                "number": number,
                "card_reference": "Tiles Badge",
                "card_type": card_type.id,
                "company_id": cls.env.company.id,
                **owner,
            }
        )

    @classmethod
    def _passes(cls, times, **person):
        now = fields.Datetime.now()
        for minutes in range(times):
            cls.env["hr.rfid.event.user"].create(
                {
                    "ctrl_addr": 8,
                    "door_id": cls.door.id,
                    "reader_id": cls.reader.id,
                    "event_time": fields.Datetime.subtract(now, minutes=minutes),
                    "event_action": "1",
                    **person,
                }
            )

    def _counts(self, login):
        """Each in full: of an ordinary tile Odoo only asks whether there is any."""
        self.authenticate(login, login)
        counters = ("barcode_count", "card_count", "event_count")
        return self.make_jsonrpc_request(
            "/my/counters", {"counters": dict.fromkeys(counters, "alert")}
        )

    def _counted(self, counters):
        return tuple(
            counters[name] for name in ("barcode_count", "card_count", "event_count")
        )

    def test_an_employee_sees_and_opens_what_is_theirs(self):
        self.start_tour(
            "/my", "hr_rfid_portal_employee_tiles_tour", login="tiles_worker"
        )

    def test_the_counters_of_an_employee(self):
        self.assertEqual(self._counted(self._counts("tiles_worker")), (1, 1, 2))

    def test_the_counters_of_a_visitor_stay_as_they_were(self):
        self.assertEqual(self._counted(self._counts("tiles_visitor")), (1, 0, 3))

    def test_a_tile_of_another_module_does_not_count_passages(self):
        self.authenticate("tiles_visitor", "tiles_visitor")
        counted = self.make_jsonrpc_request(
            "/my/counters", {"counters": {"tiles_of_others_count": "alert"}}
        )
        self.assertEqual(counted, {"tiles_of_others_count": 0})

    def test_a_badge_shows_the_company_that_issued_it(self):
        issuer = self.env["res.company"].create(
            {"name": "Tiles Issuer", "phone": "+000 111 222"}
        )
        holder = self.env["res.partner"].create(
            {"name": "Tiles Guest", "company_id": issuer.id}
        )
        card = self.env["hr.rfid.card"].create(
            {
                "number": "7788990034",
                "card_type": self.barcode.id,
                "contact_id": holder.id,
                "company_id": issuer.id,
            }
        )
        self.authenticate(None, None)
        page = self.url_open(card.get_portal_url())
        self.assertEqual(page.status_code, 200)
        self.assertIn(f"/web/binary/company_logo?company={issuer.id}", page.text)
        self.assertIn("+000 111 222", page.text)
