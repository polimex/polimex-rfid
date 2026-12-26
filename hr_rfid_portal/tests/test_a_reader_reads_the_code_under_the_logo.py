# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A person holds the badge in front of a QR reader and the reader reads it.

The logo lies over the middle of the code, and what it covers is restored by
the error correction of the code. On the printed badge it covered more than the
code could restore: every second badge was not read at all.
"""

import html
import io
import re
from urllib.parse import parse_qsl, urlsplit

from PIL import Image
from reportlab.graphics.barcode.qrencoder import (
    QR8bitByte,
    QRCode,
    QRErrorCorrectLevel,
)

from odoo.tests import HttpCase, tagged

# How many of its 26 codewords a QR code of 21 x 21 modules restores, by its
# level (ISO/IEC 18004, table 9).
RESTORES = {"L": 2, "M": 4, "Q": 6, "H": 8}
SIDE = 21


@tagged("post_install", "-at_install", "rfid_portal", "rfid_barcode")
class TestAReaderReadsTheCodeUnderTheLogo(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.visitor = cls.env["res.partner"].create({"name": "Badge Visitor"})
        cls.visitor.generate_random_barcode_card()
        cls.worker = cls.env["hr.employee"].create({"name": "Badge Worker"})
        cls.worker.generate_random_barcode_card()
        cls.card = cls.visitor.hr_rfid_card_ids

    def _the_code_on(self, page):
        """What the page asks the barcode image for."""
        sources = re.findall(r'src="(/report/barcode/\?[^"]+)"', page)
        self.assertEqual(len(sources), 1, "one code on the page")
        return dict(parse_qsl(urlsplit(html.unescape(sources[0])).query))

    def _modules(self, asked, value):
        """The code as a reader sees it: the middle of each module, dark or not."""
        asked = {**asked, "value": value}
        border = 0 if asked.get("quiet") == "0" else 4
        image = Image.open(
            io.BytesIO(
                self.env["ir.actions.report"].barcode(
                    asked.pop("barcode_type"), asked.pop("value"), **asked
                )
            )
        ).convert("L")
        step = image.width / (SIDE + 2 * border)
        return [
            [
                image.getpixel(
                    (int((border + x + 0.5) * step), int((border + y + 0.5) * step))
                )
                < 128
                for x in range(SIDE)
            ]
            for y in range(SIDE)
        ]

    def _codeword_of_each_module(self):
        """Module (row, column) -> number of the codeword it belongs to."""
        code = QRCode(1, QRErrorCorrectLevel.M)
        code.addData(QR8bitByte("x"))
        code.make()
        order, up, column = {}, True, SIDE - 1
        while column > 0:
            if column == 6:  # the timing pattern
                column -= 1
            for row in range(SIDE - 1, -1, -1) if up else range(SIDE):
                for x in (column, column - 1):
                    in_a_corner = (row < 9 and (x < 9 or x > 12)) or (
                        row > 12 and x < 9
                    )
                    if not in_a_corner and row != 6 and x != 6:
                        order[row, x] = len(order) // 8
            up, column = not up, column - 2
        self.assertEqual(len(order), 26 * 8)
        self.assertEqual(code.getModuleCount(), SIDE)
        return order

    def _assert_a_reader_reads(self, page):
        asked = self._the_code_on(page)
        self.assertRegex(asked["value"], r"^[0-9A-F]{8}$")
        self.assertEqual(asked["mask"], "polimex_logo")
        codeword = self._codeword_of_each_module()
        plain = {name: value for name, value in asked.items() if name != "mask"}
        worst = 0
        for number in range(40):
            value = f"{(number + 1) * 0x5D1745D1 % 2**32:08X}"
            clean, covered = self._modules(plain, value), self._modules(asked, value)
            lost = {
                codeword.get((y, x))
                for y in range(SIDE)
                for x in range(SIDE)
                if clean[y][x] != covered[y][x]
            }
            worst = max(worst, len(lost - {None}))
        self.assertTrue(worst, "the logo is on the code")
        # A spare one: a print and a camera spoil something too.
        self.assertLess(
            worst,
            RESTORES[asked["barLevel"]],
            "the logo covers more than the code restores",
        )

    def _printed(self, report, record):
        return (
            self.env["ir.actions.report"]
            ._render_qweb_html(report, record.ids)[0]
            .decode()
        )

    def test_the_badge_printed_for_a_contact(self):
        self._assert_a_reader_reads(
            self._printed(
                "hr_rfid.action_report_res_partner_foldable_badge", self.visitor
            )
        )

    def test_the_badge_printed_for_an_employee(self):
        self._assert_a_reader_reads(
            self._printed(
                "hr_rfid.action_report_hr_employee_foldable_badge", self.worker
            )
        )

    def test_the_badge_printed_from_the_card(self):
        self._assert_a_reader_reads(
            self._printed(
                "hr_rfid.action_report_hr_rfid_card_foldable_badge", self.card
            )
        )

    def test_the_page_the_visitor_opens_on_the_phone(self):
        # This code has no white border, so the logo covers less of it: here the
        # level is a reserve, the page was read before too.
        page = self.url_open(self.card.get_portal_url())
        self.assertEqual(page.status_code, 200)
        self._assert_a_reader_reads(page.text)
