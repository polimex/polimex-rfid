# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""The public voting screen has a bundle of its own. A file core moved left it
without a line of style, and the screen still opened - bare."""

from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install", "rfid", "rfid_voting_display")
class TestTheVotingScreenHasItsLook(TransactionCase):
    def test_its_styles_compile(self):
        bundle = self.env["ir.qweb"]._get_asset_bundle(
            "hr_rfid_vertical_elections.assets_display", js=False
        )

        style = bundle.preprocess_css()

        self.assertFalse(bundle.css_errors)
        self.assertIn(".o_display_frontend", style)
        self.assertIn("--root-font-size", style)


@tagged("post_install", "-at_install", "rfid", "rfid_voting_display")
class TestTheVotingScreenIsTold(TransactionCase):
    def setUp(self):
        super().setUp()
        self.display = self.env["voting.display"].create({"name": "Main hall"})
        self.sent = []
        self.patch(
            type(self.env["bus.bus"]),
            "_sendone",
            lambda bus, channel, name, message: self.sent.append((name, message)),
        )

    def test_it_reads_again_what_was_changed_for_it(self):
        self.display.description = "<p>We start at ten</p>"
        self.assertEqual(self.sent, [("reload", self.display.display_url)])

    def test_a_screen_a_voting_is_taken_from_is_told(self):
        session = self.env["voting.session"].create(
            {
                "name": "Budget",
                "display_id": self.display.id,
                "participant_group_id": self.env["voting.participants"]
                .create({"name": "Board"})
                .id,
            }
        )
        other = self.env["voting.display"].create({"name": "Small hall"})
        self.sent.clear()
        session.display_id = other
        told = {message for name, message in self.sent if name == "reload"}
        self.assertEqual(told, {self.display.display_url, other.display_url})

        self.sent.clear()
        session.unlink()
        self.assertIn(("reload", other.display_url), self.sent)

    def test_it_is_told_of_the_opening_and_of_each_vote(self):
        item = self.env["voting.item"].create({"name": "Budget"})
        session = self.env["voting.session"].create(
            {
                "name": "Budget",
                "display_id": self.display.id,
                "item_ids": [(6, 0, item.ids)],
                "participant_group_id": self.env["voting.participants"]
                .create({"name": "Board"})
                .id,
            }
        )
        self.sent.clear()
        session.button_open_voting_session()
        opened = [
            message for name, message in self.sent if name == "session/change_state"
        ]
        self.assertEqual(opened[-1][0]["state"], "open")
        self.assertEqual(opened[-1][0]["name"], "Budget")
        self.assertTrue(opened[-1][0]["start_datetime"])

        self.sent.clear()
        self.env["voting.vote"].create(
            {
                "voting_item_id": item.id,
                "voting_session_id": session.id,
                "voter_id": self.env["res.partner"].create({"name": "Member"}).id,
                "vote": "yes",
            }
        )
        self.env.flush_all()
        votes = [message for name, message in self.sent if name == "session/voting"]
        self.assertEqual(votes[-1][0]["vote_yes"], 1)
        self.assertEqual(votes[-1][0]["vote_total"], 1)


@tagged("post_install", "-at_install", "rfid", "rfid_voting_display")
class TestTheVotingScreenOpens(HttpCase):
    def test_it_opens_in_the_language_of_who_made_it(self):
        """Nobody is logged in at the screen, and it is opened there for the
        first time: any error of the page fails this."""
        self.env["res.lang"]._activate_lang("bg_BG")
        display = self.env["voting.display"].create({"name": "Main hall"})
        display.create_uid.lang = "bg_BG"

        self._open(
            display,
            """
            const text = document.querySelector(".o_display_main").textContent;
            if (text.includes("Дискусии")) {
                console.log("test successful");
            } else {
                console.error(text);
            }
            """,
            "h1",
        )

    def test_the_announcements_are_on_it_while_nobody_votes(self):
        display = self.env["voting.display"].create(
            {"name": "Main hall", "description": "<p>We start at <b>ten</b></p>"}
        )
        self._open(
            display,
            """
            const text = document.querySelector(".o_display_announcements b").textContent;
            console[text === "ten" ? "log" : "error"]("test successful");
            """,
            ".o_display_announcements",
        )

    def test_they_are_in_the_language_of_who_made_the_screen(self):
        self.env["res.lang"]._activate_lang("bg_BG")
        display = self.env["voting.display"].create(
            {"name": "Main hall", "description": "<p>We start at ten</p>"}
        )
        display.create_uid.lang = "bg_BG"
        display.update_field_translations(
            "description", {"bg_BG": {"We start at ten": "Започваме в десет"}}
        )
        self._open(
            display,
            """
            const text = document.querySelector(".o_display_announcements").textContent;
            console[text.includes("Започваме") ? "log" : "error"]("test successful");
            """,
            ".o_display_announcements",
        )

    def test_an_emptied_text_leaves_the_usual_screen(self):
        display = self.env["voting.display"].create(
            {"name": "Main hall", "description": "<p><br></p>"}
        )
        self._open(display, 'console.log("test successful");', "h1")

    def test_an_open_voting_is_on_it_whatever_day_it_was_planned_for(self):
        display = self.env["voting.display"].create({"name": "Main hall"})
        self.env["voting.session"].create(
            {
                "name": "Budget",
                "display_id": display.id,
                "planned_date": "2026-01-05",
                "participant_group_id": self.env["voting.participants"]
                .create({"name": "Board"})
                .id,
            }
        ).button_open_voting_session()
        self._open(
            display,
            """
            const text = document.querySelector(".o_display_main").textContent;
            console[text.includes("Budget") ? "log" : "error"]("test successful");
            """,
            ".o_display_remaining_time",
        )

    def _open(self, display, code, ready):
        self.browser_js(
            "/voting_display/%s/voting" % display.short_code,
            code,
            "!!document.querySelector('.o_display_main %s')" % ready,
        )
