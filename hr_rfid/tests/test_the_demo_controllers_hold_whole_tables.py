# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Who looks at the demo sees locks that open for as long as they are set to.

The demo tables were kept with the line breaks around them, so every row was
read 17 characters early: a lock of 3 seconds was shown as 48, or as none.
"""

from odoo.tests.common import TransactionCase, tagged

from .hardware import demo_tables, one_door, run_post_migration

ROW = 16


@tagged("post_install", "-at_install", "rfid_hardware")
class TestTheDemoControllersHoldWholeTables(TransactionCase):
    def test_each_table_has_the_rows_its_controller_says(self):
        tables = list(demo_tables("hr_rfid", "demo/hr_rfid_demo.xml"))

        self.assertEqual(len(tables), 2)
        for name, rows, table in tables:
            with self.subTest(controller=name):
                self.assertRegex(table, r"\A[0-9A-Fa-f]+\Z")
                self.assertEqual(len(table), rows * ROW)

    def test_the_locks_of_a_demo_already_there_are_shown_as_set(self):
        """The lock of the entry reader is 3 seconds, on a table kept with blanks."""
        tables = {
            name: (rows, table)
            for name, rows, table in demo_tables("hr_rfid", "demo/hr_rfid_demo.xml")
        }
        rows, table = tables["demo_ctrl_icon110"]
        door = one_door(self.env, "Demo", "7711", 1)[0]
        door.controller_id.with_context(from_controller=True).write(
            {
                "hw_version": "6",
                "io_table_lines": rows,
                "io_table": f"\n                {table}\n            ",
            }
        )
        door.invalidate_recordset(["lock_time"])
        self.assertEqual(door.lock_time, 0, "as the demo showed it")

        run_post_migration(self.env, "19.0.2.38.17", "19.0.2.38.16")

        self.assertEqual(door.controller_id.io_table, table)
        self.assertEqual(door.lock_time, 3)
