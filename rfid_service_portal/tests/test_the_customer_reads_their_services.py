# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What a customer reads under "RFID Services" in the portal.

The page is the customer's: the hours are the ones on their own clock and the
state of a service is a word they understand. Until 16.11.2026 the page
printed the hours as the server keeps them and the state as the system's own
code for it.
"""

import re
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from odoo import fields
from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import create_door, read_english

CUSTOMERS_TIMEZONE = "Europe/Sofia"


@tagged("post_install", "-at_install", "rfid_service_portal")
class TestTheCustomerReadsTheirServices(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        company = cls.env.company
        access_group = cls.env["hr.rfid.access.group"].create(
            {"name": "Pool visitors", "company_id": company.id}
        )
        cls.service = cls.env["rfid.service"].create(
            {
                "name": "Monthly Pool Pass",
                "company_id": company.id,
                "service_type": "time",
                "time_interval_number": 1,
                "time_interval_type": "months",
                "access_group_id": access_group.id,
            }
        )
        cls.visit_card = cls.env["rfid.service"].create(
            {
                "name": "10-Visit Gym Card",
                "company_id": company.id,
                "service_type": "time_count",
                "visits": 10,
                "time_interval_number": 1,
                "time_interval_type": "months",
                "access_group_id": cls.env["hr.rfid.access.group"]
                .create({"name": "Gym visitors", "company_id": company.id})
                .id,
            }
        )
        cls.customer = new_test_user(
            cls.env,
            login="pool_customer",
            password="pool_customer",
            groups="base.group_portal",
            tz=CUSTOMERS_TIMEZONE,
            lang="en_US",
        )
        # Seven minutes past a whole hour, two to three hours ago: an hour the
        # customer's clock and the server's can never show alike.
        cls.started = (fields.Datetime.now() - timedelta(hours=2)).replace(
            minute=7, second=0, microsecond=0
        )
        cls.theirs = cls._sell(cls.customer.partner_id, "POOL-0001")
        somebody = cls.env["res.partner"].create({"name": "Somebody Else"})
        cls._sell(somebody, "POOL-0002")

    @classmethod
    def _sell(cls, partner, reference, visits=0, used=0, service=None):
        service = service or cls.service
        period = {
            "start": cls.started,
            "end": cls.started + timedelta(days=30),
        }
        access = cls.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": service.access_group_id.id,
                "contact_id": partner.id,
                "activate_on": period["start"],
                "expiration": period["end"],
                "visits_counting": visits > 0,
                "permitted_visits": visits,
                "visits_counter": used,
            }
        )
        return cls.env["rfid.service.sale"].create(
            {
                "name": reference,
                "service_id": service.id,
                "company_id": service.company_id.id,
                "partner_id": partner.id,
                "start_date": period["start"],
                "end_date": period["end"],
                "access_group_contact_rel": access.id,
            }
        )

    def test_the_services_are_reached_from_the_first_page(self):
        """The customer clicks the card on My Account and reads what they bought."""
        self.start_tour("/my", "rfid_service_portal_my_services", login="pool_customer")

    def test_the_card_is_shared_under_a_title_in_the_cashiers_language(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        self.env["hr.rfid.access.group.door.rel"].create(
            {
                "access_group_id": self.service.access_group_id.id,
                "door_id": create_door(self.env, "Pool", "POOL00001", 97, 9701).id,
            }
        )
        wizard = self.env["rfid.service.sale.wiz"].create(
            {
                "service_id": self.service.id,
                "card_number": "5544332211",
                "partner_id": self.customer.partner_id.id,
                "email": "pool_customer@example.com",
            }
        )

        # The sale opens from the service, and the browser says so.
        from_the_service = {
            "active_id": self.service.id,
            "active_model": "rfid.service",
            "lang": "bg_BG",
        }
        title = wizard.with_context(**from_the_service).share_card()["name"]

        self.assertIn(self.customer.name, title)
        self.assertNotIn("Share", title)

    def test_who_bought_nothing_has_no_card_on_the_first_page(self):
        """NEGATIVE: somebody else's services do not count as the visitor's."""
        new_test_user(
            self.env,
            login="no_customer",
            password="no_customer",
            groups="base.group_portal",
            lang="en_US",
        )

        self.start_tour("/my", "rfid_service_portal_no_services", login="no_customer")

    def test_only_the_card_of_the_services_counts_the_services(self):
        """The other cards of the first page are not shown because of a service."""
        self.authenticate("pool_customer", "pool_customer")

        counted = self.make_jsonrpc_request(
            "/my/counters",
            {
                "counters": {
                    "service_count": "service_category",
                    "another_count": "service_category",
                }
            },
        )

        self.assertEqual(counted, {"service_count": 1, "another_count": 0})

    def _the_page(self):
        self.authenticate("pool_customer", "pool_customer")
        page = self.url_open("/my/rfid_services")
        self.assertEqual(page.status_code, 200)
        return page.text

    def test_the_hours_are_the_customers_own(self):
        """The service starts and ends at the hours the customer's clock shows, not the server's.

        Read off the row itself, whichever way the customer's language writes
        an hour (14:07 or 02:07 PM): the hour next to the seven minutes.
        """
        their_zone = ZoneInfo(CUSTOMERS_TIMEZONE)
        on_their_clock = {
            moment.replace(tzinfo=timezone.utc).astimezone(their_zone).hour % 12
            for moment in (self.theirs.start_date, self.theirs.end_date)
        }

        page = self._the_page()

        row = re.search(r"POOL-0001.*?</tr>", page, re.DOTALL)
        self.assertTrue(row, "the customer's service is not listed")
        shown = {int(hour) % 12 for hour in re.findall(r"(\d{1,2}):07", row.group(0))}
        self.assertEqual(shown, on_their_clock)
        self.assertNotIn(self.started.hour % 12, shown, "the server's hour")
        self.assertNotIn(":07:00", row.group(0), "seconds nobody needs")

    def test_the_state_is_a_word_not_a_code(self):
        """A running service reads "Active"; the system's code for it is not shown."""
        self.assertEqual(self.theirs.state, "progress", "the starting point")

        page = self._the_page()

        self.assertTrue(re.search(r">\s*Active\s*<", page), "the name of the state")
        self.assertFalse(re.search(r">\s*progress\s*<", page), "the code is shown")

    def test_a_service_cancelled_before_it_began_reads_canceled(self):
        """The customer does not wait for a service that will not come."""
        waiting = self._sell(
            self.customer.partner_id, "GYM-0002", service=self.visit_card
        )
        later = {
            "start": self.started + timedelta(days=40),
            "end": self.started + timedelta(days=70),
        }
        waiting.access_group_contact_rel.write(
            {"activate_on": later["start"], "expiration": later["end"]}
        )
        waiting.write({"start_date": later["start"], "end_date": later["end"]})
        self.assertEqual(waiting.state, "registered", "the starting point")

        waiting.cancel_sale()

        row = re.search(r"GYM-0002.*?</tr>", self._the_page(), re.DOTALL)
        self.assertTrue(row, "the customer's service is not listed")
        self.assertRegex(row.group(0), r">\s*Canceled\s*<")

    def _visits_cell(self, page, reference):
        """The cell before the state, in the row of that service."""
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.DOTALL)
        row = [row for row in rows if reference in row]
        self.assertEqual(len(row), 1, "%s is not listed once" % reference)
        cells = [
            re.sub(r"<[^>]+>|\s+", " ", cell).strip()
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", row[0], re.DOTALL)
        ]
        self.assertEqual(len(cells), 6, cells)
        return cells[4]

    def test_the_customer_sees_how_many_visits_are_left(self):
        """A card for 10 visits, 3 of them used: the customer reads 7."""
        self._sell(
            self.customer.partner_id,
            "GYM-0001",
            visits=10,
            used=3,
            service=self.visit_card,
        )

        self.assertEqual(self._visits_cell(self._the_page(), "GYM-0001"), "7")

    def test_a_service_with_no_limit_on_visits_shows_no_count(self):
        """NEGATIVE: a pass for a period only has no visits to count - the cell is empty, not 0."""
        self.assertEqual(self._visits_cell(self._the_page(), "POOL-0001"), "")

    def test_somebody_elses_service_is_not_listed(self):
        """NEGATIVE: the page lists the customer's own services and nobody else's."""
        page = self._the_page()

        self.assertIn("POOL-0001", page)
        self.assertNotIn("POOL-0002", page)
