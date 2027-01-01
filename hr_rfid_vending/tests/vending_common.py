# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""What a vending machine sends and how a test reads the answer.

`VendingFlowMixin` is mixed into an `RFIDController` + `HttpCase` test with
`self.c_vending` set. `VendingMoneyCase` is a machine, a buyer and an operator
of a company of their own, for the tests that count money.
"""

from datetime import timedelta

from odoo.sql_db import db_connect
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import float_compare

from odoo.addons.hr_rfid.tests.common import create_controller, read_english


def fc(a, b):
    """Shorthand float_compare with 2 decimal precision."""
    return float_compare(a, b, precision_digits=2) == 0


def units_hex(units):
    """An amount in machine units the way the machine writes it: two hex
    digits, one per byte ('0A' -> '000A')."""
    digits = f"{units:02x}"
    return "0%s0%s" % (digits[0], digits[1])


def a_report(machine, event_n, data, card, place):
    """One report of the machine from this place in its memory, ten seconds after
    the one before: the core takes two of one card within five for one."""
    module = machine.webstack_id
    # The clock of the module, not of the user who runs the test.
    now = module._local_now() + timedelta(seconds=10 * place)
    return {
        "convertor": module.serial,
        "key": module.key,
        "event": {
            "bos": place,
            "tos": place,
            "card": card,
            "cmd": "FA",
            "date": now.strftime(module.time_format.split()[0]),
            "time": now.strftime("%H:%M:%S"),
            "day": now.weekday(),
            "dt": data,
            "err": 0,
            "event_n": event_n,
            "id": machine.ctrl_id,
            "reader": 1,
        },
    }


def take_everyone_off_auto_refill(env):
    """A database with the module's demo has employees on auto refill. The
    refill job tops them up too, so every count a refill test makes would
    include them; a refill test starts with nobody on auto refill."""
    env["hr.employee"].sudo().with_context(active_test=False).search(
        [("hr_rfid_vending_auto_refill", "=", True)]
    ).write({"hr_rfid_vending_auto_refill": False})


# A known good price table of a machine, with the scale factor (5) at
# position (8*2)*(0x14-1)+6*2 = 316.
IO_TABLE_SCALE_FACTOR_5 = "000400030002000100080007000600050F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F0F000000000000000F0000000000000005"


class VendingFlowMixin:
    """Products in the price table, machine events and balance checks."""

    def _setup_products(self):
        """Create products and configure vending machine slots."""
        self.products = []
        for i in range(8):
            self.products.append(
                self.env["product.template"].create(
                    {
                        "name": "Vending Product #%d" % (i + 1),
                        "list_price": (i + 1) * 0.05,
                    }
                )
            )
        # Configure vending rows via settings wizard
        wiz = (
            self.env["hr.rfid.ctrl.vending.settings"]
            .with_context(
                ids=[self.c_vending.id],
            )
            .create({"controller_id": self.c_vending.id})
        )
        rows = self.c_vending.create_vending_rows()
        rows[0].write(
            {
                "row_num": 1,
                "controller_id": self.c_vending.id,
                "item1": self.products[0].id,
                "item2": self.products[1].id,
                "item3": self.products[2].id,
                "item4": self.products[3].id,
            }
        )
        rows[1].write(
            {
                "row_num": 2,
                "controller_id": self.c_vending.id,
                "item1": self.products[4].id,
                "item2": self.products[5].id,
                "item3": self.products[6].id,
                "item4": self.products[7].id,
            }
        )
        wiz.vending_row_ids = [(6, 0, rows.mapped("id"))]
        wiz.show_price_timeout = 15
        wiz.scale_factor = 5
        wiz.save_settings()
        # Process D9 IO table commands from heartbeat
        response = self._hearbeat(self.c_vending.webstack_id)
        while "cmd" in response and response["cmd"]["c"] == "D9":
            response = self._send_cmd_response(response)
        self._check_no_commands()
        # The clock of the test stood still meanwhile: a sale at its time would
        # be one from before the machine had these prices.
        now = self.c_vending.webstack_id._local_now()
        self.test_date_10_3 = now.strftime("%d.%m.%y")
        self.test_time_10_3 = now.strftime("%H:%M:%S")

    # ------------------------------------------------------------------
    # What the machine sends
    # ------------------------------------------------------------------

    def _machine_counts_in_fives(self):
        """Give the machine a price table whose unit is 0.05 (scale factor 5)."""
        self.c_vending.with_context(from_controller=True).write(
            {"io_table": IO_TABLE_SCALE_FACTOR_5}
        )
        self.c_vending.invalidate_recordset()

    def _machine_report(
        self, event_n, dt="00000000000000", card_number=None, ctrl_id=None, bos=1, tos=1
    ):
        """One machine event (FA) as the controller reports it, whichever way it travels."""
        ctrl_id = ctrl_id or self.c_vending
        return {
            "bos": bos,
            "tos": tos,
            "card": card_number or self.test_card_employee.number,
            "cmd": "FA",
            "date": self.test_date_10_3,
            "day": self.test_dow_10_3,
            "dt": dt,
            "time": self.test_time_10_3,
            "err": 0,
            "event_n": event_n,
            "id": ctrl_id.ctrl_id,
            "reader": 1,
        }

    @staticmethod
    def _sale_dt(product_slot, price_units, change_units=0):
        """The data of a completed sale: slot, price and change (or credit left) in units."""
        return "0000%02x%s%s" % (
            product_slot,
            units_hex(price_units),
            units_hex(change_units),
        )

    def _vending_event(
        self,
        event_n,
        dt="00000000000000",
        card_number=None,
        ctrl_id=None,
        bos=None,
        tos=None,
        key=None,
        system_event=False,
    ):
        """Send one machine event (FA) the way the controller posts it.

        A controller gives every event its own place in its memory (``bos``),
        and a report is told from its repeat by the place and the time. So
        each event sent here takes the next place, unless the test names one.
        """
        ctrl_id = ctrl_id or self.c_vending
        if bos is None:
            self._place_in_memory = getattr(self, "_place_in_memory", 0) + 1
            bos = self._place_in_memory
        if tos is None:
            tos = bos
        return self._send_cmd(
            {
                "convertor": ctrl_id.webstack_id.serial,
                "event": self._machine_report(
                    event_n,
                    dt,
                    card_number=card_number,
                    ctrl_id=ctrl_id,
                    bos=bos,
                    tos=tos,
                ),
                "key": ctrl_id.webstack_id.key if key is None else key,
            },
            system_event=system_event,
        )

    def _ev64(self, card_number=None, ctrl_id=None, bos=1, tos=1, key=None):
        """Balance request."""
        return self._vending_event(
            64, card_number=card_number, ctrl_id=ctrl_id, bos=bos, tos=tos, key=key
        )

    def _ev47(
        self, product_slot, price_units, change_units=0, card_number=None, ctrl_id=None
    ):
        """Purchase complete: slot, price and change (or credit left) in units."""
        return self._vending_event(
            47,
            self._sale_dt(product_slot, price_units, change_units),
            card_number=card_number,
            ctrl_id=ctrl_id,
        )

    def _ev49(self, card_number=None, ctrl_id=None):
        """Vend failed."""
        return self._vending_event(
            49, card_number=card_number, ctrl_id=ctrl_id, system_event=True
        )

    def _ev50(self, price_units, change_units=0, card_number=None, ctrl_id=None):
        """Cash collected onto the card (self recharge, item 99)."""
        dt = "000063%s%s" % (units_hex(price_units), units_hex(change_units))
        return self._vending_event(50, dt, card_number=card_number, ctrl_id=ctrl_id)

    # ------------------------------------------------------------------
    # How a test reads the answer
    # ------------------------------------------------------------------

    def _assert_balance_response(self, response, expected_units):
        """The machine is given exactly `expected_units` of credit (DB2)."""
        self.assertIn("cmd", response, "Should return DB2 command")
        self.assertEqual(response["cmd"]["c"], "DB")
        data = response["cmd"]["d"]
        self.assertTrue(data.startswith("4000"))
        sent = int(data[-4:-2], 16) * 0x10 + int(data[-2:], 16)
        self.assertEqual(sent, expected_units, "credit sent to the machine")
        # Complete the DB2 handshake
        self._send_cmd_response(response, "0000")

    def _assert_deny(self, response):
        """Assert that ev64 response is a deny (empty)."""
        self.assertEqual(response, {}, "Expected deny (empty response)")

    def _vending_event_count(self, ctrl_id=None):
        return (
            self.env["hr.rfid.vending.event"]
            .sudo()
            .search_count([("controller_id", "=", (ctrl_id or self.c_vending).id)])
        )

    def _system_events(self, event_action=None, ctrl_id=None):
        domain = [("controller_id", "=", (ctrl_id or self.c_vending).id)]
        if event_action:
            domain.append(("event_action", "=", event_action))
        return self.env["hr.rfid.event.system"].sudo().search(domain)

    def _history_count(self, employee=None):
        employee = employee or self.test_employee_id
        return self.env["hr.rfid.vending.balance.history"].search_count(
            [("employee_id", "=", employee.id)]
        )

    def _last_history(self, employee=None):
        employee = employee or self.test_employee_id
        return self.env["hr.rfid.vending.balance.history"].search(
            [("employee_id", "=", employee.id)], order="id desc", limit=1
        )

    def _emp(self):
        """Shortcut to reload employee."""
        self.test_employee_id.invalidate_recordset()
        return self.test_employee_id

    def _reset_employee(self, employee=None):
        """Reset employee vending state to zero for test isolation."""
        employee = employee or self.test_employee_id
        employee.write(
            {
                "hr_rfid_vending_balance": 0,
                "hr_rfid_vending_recharge_balance": 0,
                "hr_rfid_vending_negative_balance": False,
                "hr_rfid_vending_limit": 0,
                "hr_rfid_vending_daily_limit": 0,
                "hr_rfid_vending_in_attendance": False,
                "hr_rfid_vending_auto_refill": False,
                "hr_rfid_vending_refill_amount": 0,
                "hr_rfid_vending_refill_max": 0,
            }
        )


class TwoTransactions:
    """Two real transactions, as two workers have them: what one has not seen of
    the other cannot be tested inside one transaction."""

    def _a_transaction(self):
        cursor = db_connect(self.env.cr.dbname).cursor()
        self.addCleanup(cursor.close)
        return self.env(cr=cursor, context=dict(self.env.context, lang="en_US"))

    def _forget_the_person(self, buyer):
        # Core makes a contact for every employee and leaves it behind.
        contact = buyer.work_contact_id
        self.assertTrue(contact)
        buyer.unlink()
        contact.unlink()
        self.assertFalse(contact.exists())


class VendingMoneyCase(TransactionCase):
    """A machine that counts in 0.05, a buyer with a card and an operator.

    All of a company of their own that keeps its money in euro, so a count of
    lines or an amount in a message never depends on the database.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        take_everyone_off_auto_refill(cls.env)
        cls.euro = cls.env.ref("base.EUR")
        cls.euro.active = True
        cls.company = cls.env["res.company"].create(
            {"name": "Vending Money", "currency_id": cls.euro.id}
        )
        cls.company.partner_id.lang = "en_US"
        cls.env.user.company_ids += cls.company
        cls.env = cls.env(
            context=dict(
                cls.env.context, allowed_company_ids=cls.company.ids, lang="en_US"
            )
        )
        cls.machine = cls._a_machine("558801")
        cls.module = cls.machine.webstack_id
        cls.buyer = cls._a_buyer("Money Buyer", "5588000001")
        # The person who works with the money has no more rights than that.
        cls.operator = new_test_user(
            cls.env,
            login="vending_money_operator",
            lang="en_US",
            groups="base.group_user,hr.group_hr_user,"
            "hr_rfid.hr_rfid_group_officer,hr_rfid_vending.group_operator",
            company_id=cls.company.id,
            company_ids=[(6, 0, cls.company.ids)],
        )

    @classmethod
    def _a_machine(cls, serial):
        machine = create_controller(cls.env, serial, 1, name="Machine %s" % serial)
        machine.hw_version = "16"
        machine.io_table_lines = 20
        machine.with_context(from_controller=True).io_table = IO_TABLE_SCALE_FACTOR_5
        cls.env["hr.rfid.reader"].create(
            {
                "name": serial,
                "number": 1,
                "reader_type": "0",
                "controller_id": machine.id,
            }
        )
        return machine

    @classmethod
    def _a_buyer(cls, name, card_number, **values):
        buyer = cls.env["hr.employee"].create(
            {"name": name, "company_id": cls.company.id, "tz": "Europe/Sofia", **values}
        )
        cls.env["hr.rfid.card"].create(
            {
                "number": card_number,
                "card_input_type": "w34",
                "employee_id": buyer.id,
                "company_id": cls.company.id,
            }
        )
        return buyer

    @classmethod
    def _a_product(cls, name, price):
        return cls.env["product.template"].create(
            {"name": name, "list_price": price, "company_id": cls.company.id}
        )

    def _slots(self, *products, machine=None):
        """Put these products in the first slots of the machine."""
        rows = (
            self.env["hr.rfid.ctrl.vending.row"]
            .search([("controller_id", "=", (machine or self.machine).id)])
            .sorted("row_num")
        )
        for number, product in enumerate(products):
            rows[number // 4]["item%d" % (number % 4 + 1)] = product
        return rows

    def _on_sale(self, *products, machine=None):
        """The products are in the slots and their prices are in the machine."""
        self._slots(*products, machine=machine)
        self._settings(machine=machine).save_settings()
        self._machine_answers(machine=machine)

    def _machine_answers(self, machine=None, error=0, table=None, only=None):
        """The machine answers what waits for it about its price table.

        :param error: it refuses with this code
        :param table: what it says when its table is read
        :param only: answer about this row alone and leave the others waiting
        """
        machine = machine or self.machine
        waiting = (
            self.env["hr.rfid.command"]
            .sudo()
            .search(
                [
                    ("controller_id", "=", machine.id),
                    ("cmd", "in", ("D9", "F9")),
                    # A report of the machine is answered with the next command.
                    ("status", "in", ("Wait", "Process")),
                ],
                order="id",
            )
        )
        if only:
            waiting = waiting.filtered(lambda c: int(c.cmd_data[:2], 16) == only)
        self.assertTrue(waiting, "nothing was sent to the machine")
        for command in waiting:
            command.send_command(200)
            data = ""
            if command.cmd == "F9":
                row = int(command.cmd_data[:2], 16)
                data = table[(row - 1) * 16 : row * 16] if row else table
            machine.webstack_id.sudo().parse_response(
                {
                    "response": {
                        "id": machine.ctrl_id,
                        "c": command.cmd,
                        "e": error,
                        "d": data,
                    }
                },
                direct_cmd=True,
                command=command,
            )

    def _settings(self, machine=None, user=None, **values):
        """The Prices window of the machine, opened by this person."""
        return (
            self.env["hr.rfid.ctrl.vending.settings"]
            .with_user(user or self.operator)
            .with_context(active_ids=(machine or self.machine).ids)
            .create(values)
        )

    def _report(self, event_n, data, card=None, machine=None):
        """What the machine reports, each time from the next place in its memory."""
        machine = machine or self.machine
        self._place = getattr(self, "_place", 0) + 1
        return machine.webstack_id.sudo()._hw_parse_event(
            a_report(
                machine,
                event_n,
                data,
                card or self.buyer.hr_rfid_card_ids.number,
                self._place,
            )
        )

    def _buy(self, slot, units, **report):
        """A finished sale, and its event."""
        self._report(47, VendingFlowMixin._sale_dt(slot, units), **report)
        return self.env["hr.rfid.vending.event"].search(
            [
                ("controller_id", "=", (report.get("machine") or self.machine).id),
                ("event_action", "=", "47"),
            ],
            order="id desc",
            limit=1,
        )

    def _give_back(self, sale, user=None):
        """Reverse on the sale's form, pressed by the operator."""
        return (
            self.env["hr.rfid.vending.event.reverse"]
            .with_user(user or self.operator)
            .with_context(active_id=sale.id)
            .create({"reason": "The item stayed in the machine"})
            .action_reverse()
        )

    def _balances(self, company, personal, buyer=None, **settings):
        """What the buyer starts with."""
        (buyer or self.buyer).write(
            {
                "hr_rfid_vending_balance": company,
                "hr_rfid_vending_recharge_balance": personal,
                **settings,
            }
        )

    def _assert_balances(self, company, personal, buyer=None):
        buyer = buyer or self.buyer
        buyer.invalidate_recordset()
        self.assertAlmostEqual(
            buyer.hr_rfid_vending_balance, company, 2, "company balance"
        )
        self.assertAlmostEqual(
            buyer.hr_rfid_vending_recharge_balance, personal, 2, "personal balance"
        )

    def _lines(self, buyer=None):
        """The history of the buyer, the oldest first."""
        return self.env["hr.rfid.vending.balance.history"].search(
            [("employee_id", "=", (buyer or self.buyer).id)], order="id"
        )

    def _assert_line(self, line, change, personal, result):
        """One line: the whole change, its personal part, the company balance after it."""
        self.assertAlmostEqual(line.balance_change, change, 2, "change")
        self.assertAlmostEqual(line.recharge_balance_change, personal, 2, "personal")
        self.assertAlmostEqual(line.balance_result, result, 2, "company balance after")
        self.assertTrue(line.balance_parts_known)
