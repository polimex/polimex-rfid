# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""What a module in reach of the system answered is told as it was.

Whoever asks a module for its controllers, or looks for the reason a command
did not go through, reads the address of the module and the code it answered
with. Both messages used to break on the way: a server error came instead.
"""

from types import SimpleNamespace
from unittest.mock import patch

import requests

from odoo.exceptions import ValidationError
from odoo.tests.common import tagged

from odoo.addons.hr_rfid.tests.common import RFIDAppCase


@tagged("standard", "at_install", "rfid", "rfid_webstack")
class TestARefusalOfAModuleIsTold(RFIDAppCase):
    def setUp(self):
        super().setUp()
        self.module = self.test_webstack_10_3_id
        self.module.write({"last_ip": "192.0.2.10", "behind_nat": False})

    def test_the_message_names_the_module_whose_answer_cannot_be_read(self):
        """Whoever reads the controllers of a module is told at which address the
        answer was not a module's."""
        answer = SimpleNamespace(status_code=200, json=lambda: {"sdk": {}})
        with patch.object(requests, "get", return_value=answer):
            with self.assertRaisesRegex(
                ValidationError, r"webstack at 192\.0\.2\.10 is"
            ):
                self.module.get_controllers()

    def test_the_log_says_with_what_code_a_module_refused_a_command(self):
        """Half the lines about a refused command were about the message itself
        ("not all arguments converted"), not about the refusal."""
        refused = SimpleNamespace(status_code=503, content=b"busy")
        with patch.object(requests, "post", return_value=refused):
            with self.assertLogs(level="ERROR") as log:
                answer = self.module._execute_direct_cmd(
                    {"cmd": {"id": 5, "c": "D7", "d": ""}}
                )
        self.assertFalse(answer, "a refusal is not an answer")
        about_something_else = [
            line
            for line in (record.getMessage() for record in log.records)
            if "it returned code 503 with body:\nbusy" not in line
        ]
        self.assertEqual(about_something_else, [])
