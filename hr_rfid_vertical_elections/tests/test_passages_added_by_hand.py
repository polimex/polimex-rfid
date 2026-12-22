# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""A passage at a voting terminal is a vote, when the controller reports it.

The RFID manager adds passages by hand as well and has nothing to do with the
voting: the passage stays, and nobody votes with it for others.
"""

from odoo import fields
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install", "rfid_voting")
class TestPassagesAddedByHand(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.voter = cls.env["res.partner"].create({"name": "Board Member"})
        module = cls.env["hr.rfid.webstack"].create(
            {"name": "771301", "serial": "771301"}
        )
        ctrl = cls.env["hr.rfid.ctrl"].create(
            {"name": "Voting Terminal", "ctrl_id": 1, "webstack_id": module.id}
        )
        cls.door = cls.env["hr.rfid.door"].create(
            {"name": "Terminal", "number": 1, "controller_id": ctrl.id}
        )
        cls.reader = cls.env["hr.rfid.reader"].create(
            {
                "name": "Terminal",
                "number": 1,
                "reader_type": "0",
                "controller_id": ctrl.id,
                "door_ids": [(6, 0, cls.door.ids)],
            }
        )
        cls.yes = cls.env["hr.rfid.workcode"].create(
            {"name": "In Favour", "workcode": "7713", "user_action": "yes"}
        )
        group = cls.env["voting.participants"].create(
            {
                "name": "Board",
                "participant_ids": [(6, 0, cls.voter.ids)],
                "terminal_ids": [(6, 0, cls.door.ids)],
            }
        )
        cls.session = cls.env["voting.session"].create(
            {
                "name": "Budget",
                "state": "open",
                "start_datetime": fields.Datetime.subtract(
                    fields.Datetime.now(), minutes=5
                ),
                "participant_group_id": group.id,
                "display_id": cls.env["voting.display"].create({"name": "Hall"}).id,
                "item_ids": [(0, 0, {"name": "Budget"})],
            }
        )

    def _passage(self, env):
        return env["hr.rfid.event.user"].create(
            {
                "event_time": fields.Datetime.now(),
                "event_action": "1",
                "ctrl_addr": 1,
                "door_id": self.door.id,
                "reader_id": self.reader.id,
                "contact_id": self.voter.id,
                "workcode_id": self.yes.id,
            }
        )

    def test_what_the_controller_reports_is_a_vote(self):
        self._passage(self.env)
        self.assertEqual(self.session.vote_ids.mapped("vote"), ["yes"])
        self.assertEqual(self.session.vote_ids.voter_id, self.voter)

    def test_the_rfid_manager_adds_a_passage_and_no_vote(self):
        manager = new_test_user(
            self.env,
            login="adds_passages",
            groups="base.group_user,hr_rfid.hr_rfid_group_manager",
        )
        passage = self._passage(self.env(user=manager))
        self.assertTrue(passage.exists())
        self.assertFalse(self.session.vote_ids)
