from . import controllers
from . import models

#: The company rules of hr_rfid that security/multi_company_related.xml
#: switches off and replaces.
REPLACED_RULES = (
    "hr_rfid.ir_rule_hr_rfid_reader_multi_company",
    "hr_rfid.ir_rule_hr_rfid_reader_multi_company_write",
    "hr_rfid.ir_rule_hr_rfid_event_system_multi_company",
    "hr_rfid.ir_rule_hr_rfid_event_system_multi_company_write",
    "hr_rfid.ir_rule_hr_rfid_event_user_multi_company",
    "hr_rfid.ir_rule_hr_rfid_event_user_multi_company_write",
)


def uninstall_hook(env):
    """Give the company rules of hr_rfid back: the ones of this module ask for
    the camera, a field that goes with the module."""
    for name in REPLACED_RULES:
        rule = env.ref(name, raise_if_not_found=False)
        if rule:
            rule.active = True
