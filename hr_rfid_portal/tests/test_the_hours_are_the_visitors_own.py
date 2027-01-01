# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The portal shows days and hours as the visitor's own clock does.

A web card valid from half past midnight on the tenth read "2026-11-09
22:30:00" in the list and the ninth on the badge itself: the hours the server
keeps, and a day the holder never agreed with.
"""

import re
from datetime import datetime

from odoo.tests import HttpCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import read_english
from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid_portal")
class TestTheHoursAreTheVisitorsOwn(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        cls.visitor = new_test_user(
            cls.env,
            login="badge_visitor",
            password="badge_visitor",
            groups="base.group_portal",
            tz="Europe/Sofia",
            lang="en_US",
        )
        # Half past midnight on the tenth and on the twentieth, in Sofia.
        cls.card = cls.env["hr.rfid.card"].create(
            {
                "contact_id": cls.visitor.partner_id.id,
                "card_type": cls.env.ref("hr_rfid.hr_rfid_card_type_barcode").id,
                "number": "7788990022",
                "card_reference": "Night Visit",
                "company_id": cls.env.company.id,
                "activate_on": datetime(2026, 11, 9, 22, 30),
                "deactivate_on": datetime(2036, 11, 19, 22, 30),
            }
        )

    def _page(self, url):
        self.authenticate("badge_visitor", "badge_visitor")
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        return page.text

    def _row(self, page, words):
        row = re.search(rf"<tr>(?:(?!</tr>).)*{words}.*?</tr>", page, re.DOTALL)
        self.assertTrue(row, f"{words} is not listed")
        return row.group(0)

    def _assert_days(self, text):
        self.assertIn("11/10/2026", text)
        self.assertIn("11/20/2036", text)
        for servers in ("2026-11-09", "11/09/2026", "2036-11-19", "11/19/2036"):
            self.assertNotIn(servers, text, "the server's day")

    def test_the_list_of_web_cards(self):
        row = self._row(self._page("/my/webcards"), "Night Visit")

        self._assert_days(row)
        self.assertEqual(len(re.findall(r"\b12:30\s*AM", row)), 2, row)
        self.assertNotIn("30:00", row, "seconds nobody needs")

    def test_the_badge(self):
        self._assert_days(self._page(self.card.get_portal_url()))

    def test_a_badge_with_no_end_says_so(self):
        self.card.deactivate_on = False
        page = self._page(self.card.get_portal_url())
        self.assertIn("11/10/2026", page)
        self.assertIn("Not defined", page)

    def _as_a_guest(self, url):
        self.authenticate(None, None)
        page = self.url_open(url)
        self.assertEqual(page.status_code, 200)
        return page.text

    def test_a_guest_reads_the_badge_by_the_clock_of_its_holder(self):
        """The link sent to somebody with no account of their own."""
        self.env.company.partner_id.tz = "Asia/Tokyo"
        self._assert_days(self._as_a_guest(self.card.get_portal_url()))

        paper = self._as_a_guest(self.card.get_portal_url(report_type="pdf"))
        self._assert_days(paper)
        self.assertEqual(len(re.findall(r"\b12:30\s*AM", paper)), 2)

    def test_a_guest_reads_the_badge_by_the_clock_of_the_working_hours(self):
        """The holder has no time zone either; the company works in Sofia,
        whatever its address in the contacts says."""
        self.visitor.partner_id.tz = False
        company = self.env.company
        company.resource_calendar_id = self.env["resource.calendar"].create(
            {"name": "Sofia", "company_id": company.id, "tz": "Europe/Sofia"}
        )
        for contact_tz in (False, "Asia/Tokyo"):
            company.partner_id.tz = contact_tz
            self._assert_days(self._as_a_guest(self.card.get_portal_url()))

    def test_a_guest_reads_the_badge_by_the_clock_of_the_company(self):
        """No working hours are set for the company."""
        self.env.company.resource_calendar_id = False
        self.env.company.partner_id.tz = "Europe/Sofia"
        self._assert_days(self._as_a_guest(self.card.get_portal_url()))

    def test_whoever_signs_in_reads_it_by_their_own_clock(self):
        """NEGATIVE: the holder's clock is for who has none."""
        self.card.contact_id = self.env["res.partner"].create(
            {"name": "Holder", "tz": "UTC"}
        )
        self._assert_days(self._page(self.card.get_portal_url()))

    def test_signed_in_with_no_time_zone_it_is_the_holders(self):
        self.visitor.tz = False
        self.card.contact_id = self.env["res.partner"].create(
            {"name": "Holder", "tz": "Europe/Sofia"}
        )
        self._assert_days(self._page(self.card.get_portal_url()))

    def test_the_paper_badge_from_the_portal(self):
        paper = self._page(self.card.get_portal_url(report_type="pdf"))
        self._assert_days(paper)
        self.assertEqual(len(re.findall(r"\b12:30\s*AM", paper)), 2)

    def test_the_paper_badge(self):
        """The day and the hour on it are of one clock."""
        page = (
            self.env["ir.qweb"]
            .with_user(self.visitor)
            .sudo()
            ._render(
                "hr_rfid.hr_rfid_card_report_template_foldable_badge",
                {
                    "docs": self.card,
                    "doc_ids": self.card.ids,
                    "doc_model": "hr.rfid.card",
                },
            )
        )
        self._assert_days(str(page))
        self.assertEqual(len(re.findall(r"\b12:30\s*AM", str(page))), 2)

    def test_the_passes(self):
        door, reader_in, _reader_out = one_door(self.env, "Portal", 5587, 7)
        self.env["hr.rfid.event.user"].create(
            {
                "contact_id": self.visitor.partner_id.id,
                "card_id": self.card.id,
                "ctrl_addr": 7,
                "door_id": door.id,
                "reader_id": reader_in.id,
                "event_action": "1",
                "event_time": datetime(2026, 11, 9, 22, 30),
            }
        )

        row = self._row(self._page("/my/events"), re.escape(door.name))

        self.assertIn("11/10/2026", row)
        self.assertRegex(row, r"\b12:30\s*AM")
