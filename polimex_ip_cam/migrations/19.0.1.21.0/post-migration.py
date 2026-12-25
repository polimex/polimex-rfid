from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Commands were sent once until now. What failed is not sent as it was
    ordered: each camera gets what it has to hold today."""
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["cctv.camera.command"]._settle_old_plate_commands()
