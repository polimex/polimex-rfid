# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""An AI assistant finds a camera by its name.

A person asks the assistant "which plates did the Gate Camera read today?":
the AI connector finds the camera by its name.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import assert_found_by_name


@tagged("post_install", "-at_install")
class TestTheAssistantFindsCamerasByName(TransactionCase):
    def test_a_camera_is_found_by_its_name(self):
        camera = self.env["cctv.camera"].create(
            {"name": "Gate Camera", "ip_address": "192.0.2.10"}
        )
        assert_found_by_name(self, [camera])

    def test_a_new_camera_shows_its_name_and_brand_only(self):
        """Before Odoo has read the camera's model, the camera is shown by
        its name and brand, not with "False" where the model would be."""
        camera = self.env["cctv.camera"].create(
            {"name": "Gate Camera", "ip_address": "192.0.2.10"}
        )
        self.assertNotIn("False", camera.display_name)
        self.assertTrue(camera.display_name.startswith("Gate Camera ("))
        camera.model = "DS-2CD2143G2"
        self.assertIn("/ DS-2CD2143G2)", camera.display_name)
