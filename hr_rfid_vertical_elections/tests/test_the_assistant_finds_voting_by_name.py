# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a voting session, item, participant list and display
by name.

A secretary asks the assistant "how did the Annual Meeting vote on the Budget
Approval?" or "who is on the Board Members list?": the AI connector finds each
of them by its name.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import assert_found_by_name, create_door


@tagged("post_install", "-at_install")
class TestTheAssistantFindsVotingByName(TransactionCase):
    def test_the_voting_setup_is_found_by_name(self):
        env = self.env
        terminal = create_door(env, "Hall Terminal", "VOTE00001", 96, 9601)
        item = env["voting.item"].create({"name": "Budget Approval"})
        display = env["voting.display"].create({"name": "Main Hall Kiosk"})
        participants = env["voting.participants"].create(
            {
                "name": "Board Members",
                "participant_ids": [
                    (6, 0, env["res.partner"].create({"name": "Board Member"}).ids)
                ],
                "terminal_ids": [(6, 0, terminal.ids)],
            }
        )
        session = env["voting.session"].create(
            {
                "name": "Annual Meeting",
                "participant_group_id": participants.id,
                "item_ids": [(6, 0, item.ids)],
                "display_id": display.id,
            }
        )
        assert_found_by_name(self, [session, item, participants, display])

    def test_the_sessions_of_a_display_open_under_a_translated_title(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        display = self.env["voting.display"].create({"name": "Main Hall Kiosk"})

        opened = display.with_context(lang="bg_BG").action_view_sessions()

        self.assertEqual(opened["name"], "Сесии за Main Hall Kiosk")
