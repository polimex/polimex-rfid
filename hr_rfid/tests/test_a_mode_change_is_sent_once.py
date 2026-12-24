# Copyright 2026 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController


@tagged("standard", "at_install", "rfid", "rfid_mode_once")
class TestAModeChangeIsSentOnce(RFIDController, HttpCase):
    """The operator changes a controller's mode once; the controller is told
    once. Its reply carries the new mode, and that reply must not be taken for
    another change and sent back to it (a second mode change, then a second
    read, every time)."""

    readonly_enabled = False

    def test_the_controllers_reply_is_not_sent_back_as_a_new_change(self):
        self._add_iCon110()

        before = self.env["hr.rfid.command"].search([])
        old_mode = self.c_110.mode

        self._change_mode(self.c_110, 3 - old_mode)

        self.assertEqual(self.c_110.mode, 3 - old_mode)
        sent = (
            self.env["hr.rfid.command"]
            .search(
                [
                    ("controller_id", "=", self.c_110.id),
                    ("id", "not in", before.ids),
                ]
            )
            .mapped("cmd")
        )
        self.assertEqual(
            (sent.count("D5"), sent.count("F0")),
            (1, 1),
            "the mode the controller reported is not sent back to it: %s" % sent,
        )
