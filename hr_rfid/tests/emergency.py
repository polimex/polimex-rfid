# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""An emergency group of a building, for the tests of the emergency."""

from odoo.tests.common import TransactionCase

RELAY_HW = "31"
NOTHING_MORE = "00" * 12
HARDWARE_INPUT = 1 << 4
SOFTWARE_INPUT = 1 << 13
# Data of event 19: four bytes as three digits each, a digit in a byte. The
# second one is what the emergency input wrote.
STARTED = "000000" + "000003" + "000000" * 2
ENDED = "000000" * 4
STARTED_FROM_ODOO = "000000" + "000607" + "000000" * 2
ENDED_FROM_ODOO = "000000" + "000604" + "000000" * 2


class EmergencySite(TransactionCase):
    """A module that only calls in, a group and a relay controller in it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.Command = cls.env["hr.rfid.command"]
        cls.module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Relay WS",
                "serial": "234811",
                "key": "A1B2",
                "tz": "Europe/Sofia",
            }
        )
        cls.group = cls.env["hr.rfid.ctrl.emergency.group"].create({"name": "Tower"})
        cls.relay = cls._ctrl(41, RELAY_HW, "752", mode=2)

    @classmethod
    def _ctrl(cls, number, hw_version, sw_version="740", mode=1, **values):
        return cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Controller %s" % number,
                "ctrl_id": number,
                "webstack_id": cls.module.id,
                "hw_version": hw_version,
                "sw_version": sw_version,
                "mode": mode,
                "inputs": 5,
                "emergency_group_id": cls.group.id,
                **values,
            }
        )

    def _asked(self, ctrl=None, cmd="DB"):
        return self.Command.search(
            [("controller_id", "=", (ctrl or self.relay).id), ("cmd", "=", cmd)],
            order="id",
        )

    def _log(self, ctrl=None):
        return self.env["hr.rfid.event.system"].search(
            [("controller_id", "=", (ctrl or self.relay).id)], order="id"
        )

    def _reports(self, dt, ctrl=None, reader=3, second=0):
        ctrl = ctrl or self.relay
        now = self.module._local_now()
        self.module._hw_parse_event(
            {
                "convertor": self.module.serial,
                "event": {
                    "bos": 1,
                    "tos": 1,
                    "card": "0000000000",
                    "cmd": "FA",
                    "err": 0,
                    "date": now.strftime("%d.%m.%y"),
                    "day": 1,
                    "time": now.strftime("%H:%M:") + "%02d" % second,
                    "dt": dt,
                    "event_n": 19,
                    "id": ctrl.ctrl_id,
                    "reader": reader,
                },
                "key": self.module.key,
            }
        )
        self.env.invalidate_all()  # every report is a request of its own

    def _answers(self, cmd, data, ctrl=None, command=None, error=0):
        self.module.parse_response(
            {
                "response": {
                    "id": (ctrl or self.relay).ctrl_id,
                    "c": cmd,
                    "d": data,
                    "e": error,
                }
            },
            direct_cmd=True,
            command=command,
        )

    def _says_its_state(self, inputs, command=None, ctrl=None):
        """The answer to the reading of the status that is out, or the given one."""
        if command is None:
            command = self._asked(ctrl, cmd="B3").filtered(
                lambda c: c.status in ("Wait", "Process")
            )[-1:]
            self.assertTrue(command, "the controller is asked")
        command.status = "Process"
        self._answers(
            "B3",
            "%02X%02X" % (inputs & 0x7F, inputs >> 7) + "0" * 44,
            ctrl=ctrl,
            command=command,
        )
