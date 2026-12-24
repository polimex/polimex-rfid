# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A change of access reaches its controller, however long the module was away.

A site loses its internet for three weeks. Meanwhile somebody leaves the
company and their card is taken away. When the site is back, the controller
must be told - otherwise the card goes on opening the door, and nothing in the
system says so. The nightly clean-up of old commands used to delete what was
still waiting to be delivered.

What is over (carried out, given up) and what belongs to a moment long gone
(a door opened from the screen, the clock, a status reading, the erasing of
events) is still removed.
"""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests.common import HttpCase, tagged

from odoo.addons.hr_rfid.tests.common import RFIDAppCase


@tagged("standard", "at_install", "rfid", "rfid_commands", "rfid_clean_up")
class TestAChangeWaitsForItsModuleHoweverLong(RFIDAppCase, HttpCase):
    def setUp(self):
        super().setUp()
        self.module = self.test_webstack_10_3_id
        self.ctrl = self.env["hr.rfid.ctrl"].create(
            {"name": "A door", "ctrl_id": 33, "webstack_id": self.module.id}
        )
        self.env["hr.rfid.command"].search(
            [("webstack_id", "=", self.module.id)]
        ).unlink()

    def _a_command(self, cmd, **values):
        return self.env["hr.rfid.command"].create(
            [
                dict(
                    values,
                    webstack_id=self.module.id,
                    controller_id=self.ctrl.id,
                    cmd=cmd,
                )
            ]
        )

    def _a_card_taken_away(self):
        """No rights at either reader: what a removed card queues."""
        return self.env["hr.rfid.command"].create_d1_cmd(
            self.module.id,
            self.ctrl.id,
            "0012340001",
            "0000",
            "00000000",
            0,
            3,
            False,
        )

    def _days_ago(self, commands, days):
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_rfid_command SET create_date = %s WHERE id IN %s",
            [fields.Datetime.now() - timedelta(days=days), tuple(commands.ids)],
        )
        self.env.invalidate_all()

    def _the_nightly_clean_up(self):
        # The clean-up commits after every batch; a test may not.
        with patch.object(self.env.cr, "commit", lambda: None):
            self.env["hr.rfid.command"]._gc_clean_old_commands()

    def test_a_card_taken_away_while_the_site_was_offline_is_still_removed(self):
        """Three weeks without a connection: the first report brings the removal."""
        removal = self._a_card_taken_away()
        self._days_ago(removal, 21)

        self._the_nightly_clean_up()
        response = self._hearbeat(self.module)

        self.assertEqual((response["cmd"]["id"], response["cmd"]["c"]), (33, "D1"))

    def test_a_change_handed_over_as_the_connection_dropped_is_sent_again(self):
        """It went out, no answer came for three weeks: it is not lost either."""
        removal = self._a_card_taken_away()
        self.assertEqual(self._hearbeat(self.module)["cmd"]["c"], "D1")
        self._days_ago(removal, 21)

        self._the_nightly_clean_up()

        self.assertEqual(self._hearbeat(self.module)["cmd"]["c"], "D1")

    def test_a_door_from_the_screen_goes_before_the_waiting_cards(self):
        """Hundreds of cards on the way: the person at the door waits for none."""
        self._a_card_taken_away()
        opened = self._a_command("DB", cmd_data="010103")
        closed = self._a_command("DB", cmd_data="010000")

        first = self._hearbeat(self.module)["cmd"]
        self.assertEqual((first["c"], first["d"]), ("DB", "010103"))
        opened.status = "Success"
        second = self._hearbeat(self.module)["cmd"]
        self.assertEqual((second["c"], second["d"]), ("DB", "010000"))
        closed.status = "Success"
        self.assertEqual(self._hearbeat(self.module)["cmd"]["c"], "D1")

    def test_what_is_over_is_cleaned(self):
        """Carried out or given up: removed after two weeks, not before."""
        done, failed, recent = (self._a_card_taken_away() for _i in range(3))
        (done | recent).write({"status": "Success"})
        failed.write({"status": "Failure"})
        self._days_ago(done | failed, 15)
        self._days_ago(recent, 13)

        self._the_nightly_clean_up()

        self.assertFalse((done | failed).exists())
        self.assertTrue(recent.exists())

    def test_a_door_does_not_open_weeks_later(self):
        """NEGATIVE: an opening from the screen, the clock and a status reading."""
        gone = self._a_command("DB", cmd_data="010103")
        gone |= self._a_command("D7") | self._a_command("B3")
        # Erasing the events, held for weeks, would lose the passages meanwhile.
        gone |= self._a_command("DC", cmd_data="0404")
        self._days_ago(gone, 15)

        self._the_nightly_clean_up()

        self.assertFalse(gone.exists())
