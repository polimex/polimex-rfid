# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import datetime
from urllib.parse import unquote

from lxml import html

from odoo.tests.common import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.hr_rfid.tests.common import read_english


@tagged("post_install", "-at_install", "rfid_zpl_labels")
class TestThePreviewSendsNoCustomer(HttpCase):
    """The picture of the wristband comes from an outside service, which gets
    what it has to draw. The name and the card of a visitor do not leave Odoo
    because the cashier looked at the label."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        group = cls.env["hr.rfid.access.group"].create({"name": "Label Group"})
        cls.service = cls.env["rfid.service"].create(
            {
                "name": "Label Day Pass",
                "service_type": "time_count",
                "visits": "1",
                "card_type": cls.env.ref("hr_rfid.hr_rfid_card_type_barcode").id,
                "time_interval_number": 1,
                "time_interval_type": "days",
                "access_group_id": group.id,
            }
        )
        cls.visitor = cls.env["res.partner"].create({"name": "Visitor Privately"})
        cls.card = cls.env["hr.rfid.card"].create(
            {"number": "4321054321", "contact_id": cls.visitor.id}
        )
        start, end = datetime(2031, 5, 4, 9), datetime(2031, 5, 5, 9)
        access = cls.env["hr.rfid.access.group.contact.rel"].create(
            {
                "access_group_id": group.id,
                "contact_id": cls.visitor.id,
                "activate_on": start,
                "expiration": end,
            }
        )
        cls.sale = cls.env["rfid.service.sale"].create(
            {
                "service_id": cls.service.id,
                "partner_id": cls.visitor.id,
                "card_id": cls.card.id,
                "start_date": start,
                "end_date": end,
                "access_group_contact_rel": access.id,
            }
        )

    def _preview(self, url, login="admin"):
        self.authenticate(login, login)
        answer = self.url_open(url)
        self.assertEqual(answer.status_code, 200)
        page = html.fromstring(answer.content)
        pictures = page.xpath("//img[@id='preview-image']/@src")
        return answer.text, unquote(pictures[0]) if pictures else False

    def _own_template(self, *lines):
        """A label the client made: a copy of the report with other fields in it."""
        body = "".join(f"<t t-foreach='docs' t-as='sale'>{line}</t>" for line in lines)
        view = self.env["ir.ui.view"].create(
            {
                "name": "own_label",
                "key": "rfid_service_zpl_labels.own_label",
                "type": "qweb",
                "arch": f"<t t-name='rfid_service_zpl_labels.own_label'>^XA{body}^XZ</t>",
            }
        )
        self.service.label_template_id = self.env["ir.actions.report"].create(
            {
                "name": "Own Label",
                "model": "rfid.service.sale",
                "report_type": "qweb-text",
                "report_name": view.key,
            }
        )

    def test_the_picture_is_of_a_sample(self):
        for template in (
            "action_report_rfid_wristband",
            "action_report_rfid_wristband_barcode",
        ):
            with self.subTest(template=template):
                self.service.label_template_id = self.env.ref(
                    "rfid_service_zpl_labels." + template
                )

                page, sent = self._preview(f"/rfid/label/preview/{self.sale.id}")

                self.assertIn("^XA", sent)
                self.assertIn("Label Day Pass", sent)
                self.assertIn("Sample Customer", sent)
                for private in ("Visitor", self.card.barcode_number, "MAY-31"):
                    self.assertNotIn(private, sent)
                    # The cashier still sees what will be printed.
                    self.assertIn(private, page)

    def test_the_days_are_those_of_the_cashier(self):
        """Sold from half past midnight in Sofia: the tenth, as on the label,
        not the ninth the server keeps."""
        self.sale.write(
            {
                "start_date": datetime(2031, 5, 9, 21, 30),
                "end_date": datetime(2031, 5, 19, 21, 30),
            }
        )
        self.env.ref("base.user_admin").tz = "Europe/Sofia"

        page, _sent = self._preview(f"/rfid/label/preview/{self.sale.id}")

        for shown in ("10.05.2031", "20.05.2031"):
            self.assertIn(shown, page)
        for servers in ("09.05.2031", "19.05.2031"):
            self.assertNotIn(servers, page)

    def test_the_label_of_a_service_looks_the_same(self):
        _page, sent = self._preview(f"/rfid/label/preview/service/{self.service.id}")

        self.assertIn("Label Day Pass", sent)
        self.assertIn("Sample Customer", sent)

    def test_what_is_printed_is_the_customers(self):
        zpl, _format = self.sale._generate_zpl_content()

        self.assertIn("Visitor Privately", zpl)
        self.assertIn(self.card.barcode_number, zpl)

    def test_a_service_without_a_card_type_has_a_picture(self):
        self.service.card_type = False

        for url in (f"service/{self.service.id}", self.sale.id):
            _page, sent = self._preview(f"/rfid/label/preview/{url}")
            self.assertIn("Sample Customer", sent)

    def test_the_clients_own_template_finds_the_fields_of_a_sale(self):
        self._own_template(
            "<t t-out='context_timestamp(sale.create_date)'/>",
            "<t t-out='context_timestamp(sale.access_group_contact_rel.expiration)'/>",
            "<t t-out='sale.card_id.contact_id.name'/>",
        )

        _page, sent = self._preview(f"/rfid/label/preview/{self.sale.id}")

        self.assertIn("Sample Customer", sent)
        self.assertNotIn("Visitor", sent)

    def test_a_template_without_a_sample_shows_the_text_and_no_picture(self):
        self._own_template(
            "<t t-out=\"'%06d' % sale.id\"/>", "<t t-out='sale.partner_id.name'/>"
        )

        with mute_logger("odoo.addons.rfid_service_zpl_labels.controllers.main"):
            page, sent = self._preview(f"/rfid/label/preview/{self.sale.id}")

        self.assertFalse(sent)
        self.assertIn("%06d" % self.sale.id, page)
        self.assertIn("cannot be shown with sample data", page)

    def test_the_cashier_sees_the_label(self):
        new_test_user(
            self.env,
            login="label_cashier",
            password="label_cashier",
            lang="en_US",
            groups="base.group_user,rfid_service_base.group_card_user",
        )

        page, sent = self._preview(
            f"/rfid/label/preview/{self.sale.id}", "label_cashier"
        )

        self.assertIn("Sample Customer", sent)
        self.assertIn("Visitor Privately", page)
