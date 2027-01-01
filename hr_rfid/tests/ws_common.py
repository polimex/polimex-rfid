# Copyright 2027 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A module on the real-time connection, for the tests of access control."""

from odoo.addons.polimex_ws.models.ws_mixin import HELLO_ACK
from odoo.addons.polimex_ws.tests.common import Module, approve

__all__ = ["RealTimeModule", "approve"]

# The type, the number and the signature that go with every message.
SIGNED_WITH = ("t", "m", "sig")


def unsigned(payload):
    """What a message says, without what signs it."""
    return {name: part for name, part in payload.items() if name not in SIGNED_WITH}


class RealTimeModule(Module):
    """The module's side of the connection. What another app tells the same device
    and what goes to the screens of people is left out."""

    @classmethod
    def live(cls, webstack):
        """The module of ``webstack`` with real time turned on, its key approved and
        a live connection."""
        webstack.action_ws_enable()
        return cls.connected(webstack)

    def serve_raw(self, data):
        return [
            message
            for message in super().serve_raw(data)
            if isinstance(message[0], str) and message[0].startswith("hr_rfid#")
        ]

    def say(self, kind, **said):
        """A message of any type; what Odoo answers, as ``(type, content)``. In a
        hello the module does not say its firmware unless the test does: from it
        Odoo knows how the module writes the dates of its events."""
        if kind == "hello":
            self.hello(**{"fw": None, **said})
        else:
            self.serve(self.frame(kind, **said))
        return [(heard, unsigned(payload)) for heard, payload in self.heard]

    def arrive(self, enroll=False, **said):
        """Introduce itself; the answer and the commands that follow it."""
        self.hello(enroll, **said)
        return self.answer_to_hello(), self.told("hr_rfid.cmd")

    def told(self, kind):
        """What came of this type after the last message, without its signature."""
        return [unsigned(payload) for heard, payload in self.heard if heard == kind]

    def commands(self):
        """The numbers of the commands that came after the last message."""
        return [command["cid"] for command in self.told("hr_rfid.cmd")]

    def answer_to_hello(self):
        (answer,) = self.told(HELLO_ACK)
        return answer
