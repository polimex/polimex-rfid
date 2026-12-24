import unittest

from odoo.tests import HttpCase, new_test_user, tagged

OTHER_CHANNEL = "refresh_mixin_test_channel"


@tagged("post_install", "-at_install", "refresh_mixin")
class TestWhoHearsTheNotices(HttpCase):
    """The name of a refresh channel can be guessed and a visitor of the
    website has a websocket too. Only an internal user who may read the model
    is told that its records changed.

    Each case asks over HTTP, the way a browser whose websocket cannot open
    does; both ways take their channels from the same place. Everybody also
    asks for an ordinary channel: what arrives on it proves that the answer
    works, and that channels of others are left alone.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        mixin = type(cls.env["refresh.mixin"])
        cls.consumer = next(
            (
                name
                for name in cls.env.registry
                if name != "refresh.mixin"
                and issubclass(cls.env.registry[name], mixin)
                and not cls.env[name]._abstract
            ),
            None,
        )
        if cls.consumer is None:
            raise unittest.SkipTest("no model announces its changes in this database")
        cls.channel = f"polimex.{cls.consumer}"
        # Who may read the model is decided here, not by the installed modules.
        cls.env["ir.model.access"].search(
            [("model_id.model", "=", cls.consumer)]
        ).unlink()

    def _may_read(self, group):
        self.env["ir.model.access"].create(
            {
                "name": f"{self.consumer} read by {group}",
                "model_id": self.env["ir.model"]._get(self.consumer).id,
                "group_id": self.env.ref(group).id,
                "perm_read": True,
            }
        )

    def _heard_by(self, login):
        """The kinds of notices that reach a person (``None``: a visitor)."""
        self.authenticate(login, login)
        bus = self.env["bus.bus"]
        last = bus._bus_last_id()
        bus._sendone(
            self.channel, f"{self.channel}.record_changed", {"record_ids": [1]}
        )
        bus._sendone(OTHER_CHANNEL, "other", {})
        answer = self.make_jsonrpc_request(
            "/websocket/peek_notifications",
            {
                "channels": [self.channel, OTHER_CHANNEL],
                "last": last,
                "is_first_poll": True,
            },
        )
        return [notice["message"]["type"] for notice in answer["notifications"]]

    def test_an_employee_who_may_read_the_records_hears_them(self):
        new_test_user(self.env, "refresh_reader", groups="base.group_user")
        self._may_read("base.group_user")
        self.assertEqual(
            self._heard_by("refresh_reader"),
            [f"{self.channel}.record_changed", "other"],
        )

    def test_an_employee_without_the_right_does_not(self):
        new_test_user(self.env, "refresh_no_right", groups="base.group_user")
        self.assertEqual(self._heard_by("refresh_no_right"), ["other"])

    def test_a_portal_user_does_not_even_with_the_right(self):
        """The portal user may read their own records; a notice names all."""
        new_test_user(self.env, "refresh_portal", groups="base.group_portal")
        self._may_read("base.group_portal")
        self.assertEqual(self._heard_by("refresh_portal"), ["other"])

    def test_a_visitor_of_the_website_does_not(self):
        self._may_read("base.group_public")
        self.assertEqual(self._heard_by(None), ["other"])
