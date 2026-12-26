"""The smallest hardware a test needs, made in the database and not by a handshake.

A module, one controller on it, one door, a reader in and a reader out. The
tests that are about what the hardware SAYS (the handshake, the set-up
sequence) build theirs through the endpoint (tests/controller.py); every other
test only needs it to exist. Shared with the modules built on this one.
"""

from lxml import etree

from odoo import Command
from odoo.modules.module import load_script
from odoo.tools import file_path


def run_post_migration(env, version, from_version, module="hr_rfid"):
    """The update of the module to ``version``, on the data as they are now."""
    migration = load_script(
        f"{module}/migrations/{version}/post-migrate.py", f"{module}_post_migration"
    )
    env.flush_all()
    migration.migrate(env.cr, from_version)
    env.invalidate_all()


def demo_tables(module, path):
    """(record, its number of rows, its table) of the controllers in a demo file."""
    root = etree.parse(file_path(f"{module}/{path}")).getroot()
    for record in root.iter("record"):
        values = {field.get("name"): field.text for field in record.iter("field")}
        if record.get("model") == "hr.rfid.ctrl" and "io_table" in values:
            rows = int(values.get("io_table_lines") or 0)
            yield record.get("id"), rows, values["io_table"]


def one_door(
    env,
    label,
    number,
    ctrl_id,
    tz="Europe/Sofia",
    *,
    serial=None,
    hw_version="100.1",
    version="1.44",
    key="1234",
):
    """One door with an entry and an exit reader, on a controller of its own.

    :param number: four digits, the controller's serial
    :param serial: the module's serial; by default made from ``number``. A
                   serial starting with '4' is an iCON1XX 100.1, anything else
                   an older module (hr.rfid.webstack._serial_is_100_1) - which
                   decides the shape of every reply the module gets.
    :return: (door, reader_in, reader_out)
    """
    company = env.company
    webstack = env["hr.rfid.webstack"].create(
        {
            "name": f"{label} WS",
            "serial": serial or f"{number}01",
            "key": key,
            "hw_version": hw_version,
            "version": version,
            "active": True,
            "tz": tz,
            "company_id": company.id,
        }
    )
    ctrl = env["hr.rfid.ctrl"].create(
        {
            "name": f"{label} CTRL",
            "ctrl_id": ctrl_id,
            "serial_number": str(number),
            "webstack_id": webstack.id,
            "hw_version": "11",
            "sw_version": "740",
            "max_cards_count": 100,
            "max_events_count": 100,
            "readers": 2,
            "mode": 2,
            "inputs": 0,
            "outputs": 0,
            "input_states": 0,
            "output_states": 0,
            "alarm_lines": 0,
            "io_table_lines": 0,
            "io_table": "",
        }
    )
    quiet = env["hr.rfid.door"].with_context(no_hardware_commands=True)
    door = quiet.create(
        {
            "name": f"{label} Door",
            "number": 1,
            "controller_id": ctrl.id,
            "card_type": env.ref("hr_rfid.hr_rfid_card_type_def").id,
        }
    )
    readers = env["hr.rfid.reader"].with_context(no_hardware_commands=True)
    reader_in = readers.create(
        {
            "name": f"{label} In",
            "number": 1,
            "reader_type": "0",
            "controller_id": ctrl.id,
            "door_ids": [Command.link(door.id)],
        }
    )
    reader_out = readers.create(
        {
            "name": f"{label} Out",
            "number": 2,
            "reader_type": "1",
            "controller_id": ctrl.id,
            "door_ids": [Command.link(door.id)],
        }
    )
    return door, reader_in, reader_out
