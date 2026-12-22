# -*- coding: utf-8 -*-

from odoo.tools import convert_file

from . import controllers
from . import models


def uninstall_hook(env):
    """Give the company rules of hr_rfid back as hr_rfid defines them: the ones
    of this module ask for the camera, a field that goes with the module."""
    convert_file(env, 'hr_rfid', 'security/hr_rfid_multi_company.xml', {}, mode='update')
