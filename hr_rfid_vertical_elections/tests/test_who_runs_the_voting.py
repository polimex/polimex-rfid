# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An operator holds the votings that a manager has set up."""

from odoo.exceptions import AccessError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.hardware import one_door


@tagged("post_install", "-at_install", "rfid_voting")
class TestWhoRunsTheVoting(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.operator = new_test_user(
            cls.env,
            login="voting_operator",
            groups="base.group_user,hr_rfid_vertical_elections.group_operator",
        )
        cls.display = cls.env["voting.display"].create({"name": "Hall"})
        cls.door = one_door(cls.env, "Hall", 8475, 7)[0]
        cls.group = cls.env["voting.participants"].create(
            {
                "name": "Board",
                "participant_ids": [(6, 0, cls.operator.partner_id.ids)],
                "terminal_ids": [(6, 0, cls.door.ids)],
            }
        )
        cls.item = cls.env["voting.item"].create({"name": "Budget"})

    def _session(self):
        return (
            self.env["voting.session"]
            .with_user(self.operator)
            .create(
                {
                    "name": "Budget",
                    "display_id": self.display.id,
                    "participant_group_id": self.group.id,
                    "item_ids": [(6, 0, self.item.ids)],
                }
            )
        )

    def test_an_operator_holds_a_voting_from_start_to_end(self):
        session = self._session()
        session.button_open_voting_session()
        self.assertEqual(session.state, "open")
        self.env["voting.vote"].create(
            {
                "voting_item_id": self.item.id,
                "voting_session_id": session.id,
                "voter_id": self.operator.partner_id.id,
                "vote": "yes",
            }
        )
        session.button_close_voting_session()

        self.assertEqual(session.state, "closed")
        self.assertEqual(session.final_vote, "yes")
        self.assertEqual(session.vote_ids.mapped("vote"), ["yes"])
        again = session.button_re_voting_session()
        self.assertEqual(session.new_session_id.id, again["res_id"])

    def test_an_operator_opens_every_form_of_the_voting(self):
        session = self._session()
        vote = self.env["voting.vote"].create(
            {
                "voting_item_id": self.item.id,
                "voting_session_id": session.id,
                "voter_id": self.operator.partner_id.id,
                "vote": "yes",
            }
        )
        for record in (session, vote, self.display, self.group, self.item):
            with self.subTest(record._name):
                form = Form(record.with_user(self.operator))
                self.assertEqual(form.record.id, record.id)
        self.assertEqual(
            self.group.with_user(self.operator).terminal_ids.mapped("display_name"),
            self.door.mapped("display_name"),
        )

    def test_a_manager_of_the_voting_alone_chooses_the_terminals(self):
        manager = new_test_user(
            self.env,
            login="voting_manager",
            groups="base.group_user,hr_rfid_vertical_elections.group_manager",
        )
        with Form(self.env["voting.participants"].with_user(manager)) as form:
            form.name = "Owners"
            form.terminal_ids.add(self.door.with_user(manager))
        self.assertEqual(form.record.terminal_ids, self.door)

    def test_an_operator_votes_for_nobody_and_changes_no_setup(self):
        session = self._session()
        for what, change in {
            "a vote": lambda: self.env["voting.vote"]
            .with_user(self.operator)
            .create(
                {
                    "voting_item_id": self.item.id,
                    "voting_session_id": session.id,
                    "voter_id": self.operator.partner_id.id,
                    "vote": "yes",
                }
            ),
            "the display": lambda: self.display.with_user(self.operator).write(
                {"name": "Mine"}
            ),
            "the group": lambda: self.group.with_user(self.operator).write(
                {"name": "Mine"}
            ),
            "the item": lambda: self.item.with_user(self.operator).unlink(),
            "the session": session.unlink,
        }.items():
            with self.subTest(what), self.assertRaises(AccessError):
                change()
