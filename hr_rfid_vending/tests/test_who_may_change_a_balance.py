# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A customer of the vending machines reads the balances and changes none.

A line in the history appears when the machine sells, when an operator tops up,
corrects or gives back, and when the monthly refill runs. A customer writes,
adds and deletes no line: neither their own nor another's. The balances, limits
and refills on the employee are the same money: only an operator changes them.
"""

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import Form, HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.common import read_english

MONEY = {
    "hr_rfid_vending_balance": 500,
    "hr_rfid_vending_recharge_balance": 500,
    "hr_rfid_vending_negative_balance": True,
    "hr_rfid_vending_limit": 500,
    "hr_rfid_vending_daily_limit": 500,
    "daily_limit_type": "last_24",
    "hr_rfid_vending_auto_refill": True,
    "hr_rfid_vending_refill_amount": 500,
    "hr_rfid_vending_refill_type": "up_to",
    "hr_rfid_vending_refill_max": 500,
}
REFUSED = "Only an operator of the vending machines"


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_rights")
class TestWhoMayChangeABalance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = new_test_user(
            cls.env,
            login="vend_customer",
            groups="base.group_user,hr_rfid_vending.group_customer",
        )
        # Works with the employees and is a customer of the machines.
        cls.hr_customer = new_test_user(
            cls.env,
            login="vend_hr",
            groups="hr.group_hr_user,hr_rfid_vending.group_customer",
        )
        cls.operator = new_test_user(
            cls.env,
            login="vend_operator",
            groups="hr.group_hr_user,hr_rfid_vending.group_operator",
        )
        cls.own = cls.env["hr.employee"].create(
            {
                "name": "Vend Own",
                "user_id": cls.customer.id,
                "hr_rfid_vending_daily_limit": 100,
            }
        )
        cls.other = cls.env["hr.employee"].create({"name": "Vend Other"})
        for employee in (cls.own, cls.other):
            employee.hr_rfid_vending_add_to_balance(20)
        module = cls.env["hr.rfid.webstack"].create(
            {
                "name": "Vend Module",
                "serial": "911021",
                "tz": "Europe/Sofia",
                "company_id": cls.env.company.id,
            }
        )
        machine = cls.env["hr.rfid.ctrl"].create(
            {
                "name": "Vend Machine",
                "ctrl_id": 21,
                "hw_version": "16",
                "webstack_id": module.id,
            }
        )
        reader = cls.env["hr.rfid.reader"].create(
            {
                "name": "Vend Reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": machine.id,
            }
        )
        cls.sale = cls.env["hr.rfid.vending.event"].create(
            {
                "event_action": "47",
                "controller_id": machine.id,
                "ctrl_addr": machine.ctrl_id,
                "reader_id": reader.id,
                "event_time": fields.Datetime.now(),
                "employee_id": cls.own.id,
                "transaction_price": 5,
            }
        )
        cls.own.hr_rfid_vending_purchase(5, cls.sale.id)

    def test_the_head_of_two_departments_reads_the_lines_of_both(self):
        """One user with a job in two companies: "Expected singleton" before."""
        second = self.env["res.company"].create({"name": "Vend Second"})
        companies = self.env.company | second
        head = new_test_user(
            self.env,
            login="vend_head",
            groups="base.group_user,hr_rfid_vending.group_customer,"
            "hr_rfid.hr_rfid_view_own_department",
            company_ids=[(6, 0, companies.ids)],
        )
        departments = self.env["hr.department"].create(
            [{"name": "Dep of %s" % c.name, "company_id": c.id} for c in companies]
        )
        self.env["hr.employee"].create(
            [
                {
                    "name": "Vend Head",
                    "user_id": head.id,
                    "company_id": department.company_id.id,
                    "department_id": department.id,
                }
                for department in departments
            ]
        )
        self.own.department_id = departments[0]
        lines = self._line(self.own) | self._line(self.other)

        for records, shown in ((lines, self._line(self.own)), (self.sale, self.sale)):
            as_head = records.with_user(head).with_context(
                allowed_company_ids=companies.ids
            )
            # Read for the page before the list, as the screen does.
            self.assertEqual(len(as_head.env.user.employee_ids), 2)
            seen = as_head.search([("id", "in", records.ids)])
            self.assertEqual(seen.with_user(self.env.user), shown, records._name)

    def test_who_sees_only_their_department_sees_no_more_with_a_wider_right(self):
        """Being a customer or an operator as well opens no other department.

        An operator sees every sale, as the machines are theirs, and still only
        the balances of their own department.
        """
        own, far = self.env["hr.department"].create(
            [{"name": "Vend Near"}, {"name": "Vend Far"}]
        )
        self.own.department_id = own
        self.other.department_id = far
        far_sale = self.sale.copy({"employee_id": self.other.id})
        lines = self._line(self.own) | self._line(self.other)
        sales = self.sale | far_sale
        for group, sales_seen in (("customer", self.sale), ("operator", sales)):
            keeper = new_test_user(
                self.env,
                login=f"vend_keeper_{group}",
                groups=f"base.group_user,hr_rfid_vending.group_{group},"
                "hr_rfid.hr_rfid_view_own_department",
            )
            self.env["hr.employee"].create(
                {"name": "Keeper", "user_id": keeper.id, "department_id": own.id}
            )
            for records, seen in ((lines, self._line(self.own)), (sales, sales_seen)):
                with self.subTest(group=group, model=records._name):
                    found = records.with_user(keeper).search(
                        [("id", "in", records.ids)]
                    )
                    self.assertEqual(set(found.ids), set(seen.ids))
            far_line = self._line(self.other).with_user(keeper)
            self.assertFalse(far_line.has_access("read"))
            self.assertFalse(far_line.has_access("unlink"))
            self.assertEqual(
                self._line(self.own).with_user(keeper).has_access("unlink"),
                group == "operator",
            )

    def test_who_has_no_department_sees_nothing_and_no_error(self):
        """Somebody of the office without an employee card of their own."""
        keeper = new_test_user(
            self.env,
            login="vend_nowhere",
            groups="base.group_user,hr_rfid_vending.group_customer,"
            "hr_rfid.hr_rfid_view_own_department",
        )
        for records in (self._line(self.own), self.sale):
            with self.subTest(model=records._name):
                self.assertFalse(
                    records.with_user(keeper).search([("id", "in", records.ids)])
                )

    def _line(self, employee):
        return self.env["hr.rfid.vending.balance.history"].search(
            [("employee_id", "=", employee.id)], limit=1
        )

    def test_a_customer_writes_adds_and_deletes_no_line(self):
        for user in (self.customer, self.hr_customer):
            for record in (self._line(self.own), self._line(self.other), self.sale):
                with self.subTest(
                    user=user.login,
                    record=record._name,
                    employee=record.employee_id.name,
                ):
                    as_user = record.with_user(user)
                    self.assertTrue(as_user.has_access("read"))
                    with self.assertRaises(AccessError):
                        as_user.write({"employee_id": self.other.id})
                    with self.assertRaises(AccessError):
                        as_user.unlink()
        for user in (self.customer, self.hr_customer):
            for model, values in (
                (
                    "hr.rfid.vending.balance.history",
                    {
                        "employee_id": self.own.id,
                        "balance_change": 50,
                        "balance_result": 70,
                    },
                ),
                (
                    "hr.rfid.vending.event",
                    {"employee_id": self.own.id, "event_action": "47"},
                ),
            ):
                with (
                    self.subTest(user=user.login, model=model),
                    self.assertRaises(AccessError),
                ):
                    self.env[model].with_user(user).create(values)

    def test_a_customer_changes_no_balance(self):
        """Also one who may otherwise change the employees."""
        for user in (self.customer, self.hr_customer):
            for change in ("add_to_balance", "set_balance", "purchase"):
                with self.subTest(user=user.login, change=change):
                    with self.assertRaises(AccessError):
                        getattr(self.own.with_user(user), f"hr_rfid_vending_{change}")(
                            50
                        )

    def _refused(self, call):
        with self.assertRaises(AccessError) as caught:
            call()
        self.assertIn(REFUSED, str(caught.exception))

    def test_a_customer_writes_no_money_on_an_employee(self):
        """Neither to themselves nor to a colleague, whatever the field."""
        me = self.env["hr.employee"].create(
            {"name": "Vend Hr", "user_id": self.hr_customer.id}
        )
        for employee in (me, self.other):
            for name, value in MONEY.items():
                with self.subTest(employee=employee.name, field=name):
                    before = employee[name]
                    self._refused(
                        lambda e=employee, n=name, v=value: e.with_user(
                            self.hr_customer
                        ).write({n: v})
                    )
                    self.assertEqual(employee[name], before)

    def test_one_changed_balance_among_many_is_refused(self):
        self.other.hr_rfid_vending_balance = 15
        both = self.other | self.own
        self.assertEqual(set(both.mapped("hr_rfid_vending_balance")), {15})
        both.with_user(self.hr_customer).write({"hr_rfid_vending_balance": 15})
        self.own.hr_rfid_vending_balance = 16
        self._refused(
            lambda: both.with_user(self.hr_customer).write(
                {"hr_rfid_vending_balance": 15}
            )
        )

    def test_a_customer_creates_no_employee_with_money(self):
        """Typed, or brought in by a default of theirs."""
        employees = self.env["hr.employee"].with_user(self.hr_customer)
        for name, value in MONEY.items():
            with self.subTest(field=name, way="typed"):
                self._refused(
                    lambda n=name, v=value: employees.create({"name": "New", n: v})
                )
            with self.subTest(field=name, way="default"):
                self._refused(
                    lambda n=name, v=value: employees.with_context(
                        **{f"default_{n}": v}
                    ).create([{"name": "New"}, {"name": "Second"}])
                )
        self.env["ir.default"].with_user(self.hr_customer).set(
            "hr.employee", "hr_rfid_vending_balance", 70, user_id=True
        )
        self._refused(lambda: employees.create({"name": "New"}))

    def test_who_has_no_vending_right_slips_in_no_money(self):
        hr_only = new_test_user(self.env, login="vend_none", groups="hr.group_hr_user")
        employees = self.env["hr.employee"].with_user(hr_only)
        with self.assertRaises(AccessError) as caught:
            employees.with_context(default_hr_rfid_vending_balance=70).create(
                {"name": "New"}
            )
        self.assertIn("hr_rfid_vending_balance", str(caught.exception))
        made = employees.create({"name": "New"})
        made.write({"job_title": "Baker"})
        self.assertEqual(made.sudo().hr_rfid_vending_balance, 0)

    def test_a_customer_goes_on_working_with_the_employees(self):
        """What is sent back unchanged is no change."""
        employees = self.env["hr.employee"].with_user(self.hr_customer)
        unchanged = {name: self.own[name] for name in MONEY}
        own = self.own.with_user(self.hr_customer)
        own.write(dict(unchanged, job_title="Baker"))
        self.assertEqual(self.own.job_title, "Baker")
        with Form(employees) as form:
            form.name = "Vend New"
        made = form.save()
        self.assertEqual(made.name, "Vend New")
        defaults = employees.default_get(list(MONEY))
        self.assertTrue(employees.create(dict(defaults, name="Vend Third")))

    def test_a_copy_of_an_employee_starts_without_their_money(self):
        """The copy is a new person: whoever may not give money copies none."""
        # A copy is made only by who reads every field of the employee: the
        # wage, the attendance and the PIN code of the card readers as well.
        for group in (
            "hr.group_hr_manager",
            "hr_attendance.group_hr_attendance_officer",
            "hr_rfid.hr_rfid_group_officer",
        ):
            for user in (self.hr_customer, self.operator):
                user.group_ids += self.env.ref(group)
        self.other.hr_rfid_vending_daily_limit = 100
        # Core has no button for it and lets a program copy an employee only
        # with another start date (the index of hr.version).
        new = {"name": "Vend Copy", "date_version": "2020-01-01"}
        made = self.other.with_user(self.hr_customer).copy(new)
        self.assertEqual(made.name, "Vend Copy")
        self.assertEqual(
            (made.hr_rfid_vending_balance, made.hr_rfid_vending_daily_limit), (0, 0)
        )
        self._refused(
            lambda: self.other.with_user(self.hr_customer).copy(
                dict(new, hr_rfid_vending_balance=70)
            )
        )
        made = self.other.with_user(self.operator).copy(new)
        self.assertEqual(made.hr_rfid_vending_daily_limit, 100)

    def test_a_copy_is_made_without_any_right_over_the_machines(self):
        """Who keeps the staff and the attendances, and sees no money."""
        keeper = new_test_user(
            self.env,
            login="vend_copies_people",
            groups="base.group_user,hr.group_hr_manager,hr_attendance.group_hr_attendance_officer",
        )
        self.other.write(dict(MONEY, hr_rfid_vending_in_attendance=True))
        self.env.flush_all()
        self.env.invalidate_all()
        made = self.other.with_user(keeper).copy(
            {"name": "Vend Copy", "date_version": "2020-01-01"}
        )
        new = self.env["hr.employee"].create({"name": "Vend New"})
        for name in [*MONEY, "hr_rfid_vending_in_attendance"]:
            self.assertEqual(made.sudo()[name], new[name], name)

    def test_the_default_of_the_company_is_nobodys_change(self):
        self.env["ir.default"].set(
            "hr.employee",
            "hr_rfid_vending_daily_limit",
            9,
            company_id=self.env.company.id,
        )
        made = (
            self.env["hr.employee"]
            .with_user(self.hr_customer)
            .create({"name": "Vend New"})
        )
        self.assertEqual(made.hr_rfid_vending_daily_limit, 9)

    def test_an_operator_sets_the_limits_and_the_refill(self):
        other = self.other.with_user(self.operator)
        other.write(MONEY)
        for name, value in MONEY.items():
            self.assertEqual(other[name], value, name)
        made = self.env["hr.employee"].with_user(self.operator)
        self.assertEqual(
            made.create(dict(MONEY, name="Vend New")).hr_rfid_vending_limit, 500
        )

    def test_the_form_lets_only_an_operator_type_the_money(self):
        employees = self.env["hr.employee"]
        for user, readonly in ((self.hr_customer, True), (self.operator, False)):
            described = employees.with_user(user).fields_get(list(MONEY))
            for name in MONEY:
                with self.subTest(user=user.login, field=name):
                    self.assertEqual(described[name]["readonly"], readonly)
        self.assertNotIn(
            "readonly",
            employees.with_user(self.hr_customer).fields_get(
                ["hr_rfid_vending_limit"], ["string"]
            )["hr_rfid_vending_limit"],
        )

    def test_a_machine_sells_whoever_is_logged_in(self):
        """The system books the sale, not the person at the screen."""
        self.own.with_user(self.hr_customer).sudo().hr_rfid_vending_add_to_balance(-3)
        self.assertEqual(self.own.hr_rfid_vending_balance, 12)

    def test_an_operator_tops_up_takes_and_sets(self):
        people = self.own | self.other
        window = (
            self.env["hr.employee.vending.balance.wiz"]
            .with_user(self.operator)
            .with_context(active_ids=people.ids)
        )
        window.create({"value": 10}).add_value()
        self.assertEqual(people.mapped("hr_rfid_vending_balance"), [25, 30])
        window.create({"value": 4}).subtract_value()
        self.assertEqual(people.mapped("hr_rfid_vending_balance"), [21, 26])
        window.with_context(setting_balance=2).create({"value": 7}).set_value()
        self.assertEqual(people.mapped("hr_rfid_vending_balance"), [7, 7])
        line = self._line(self.other)
        self.assertEqual((line.balance_change, line.balance_result), (-19, 7))
        self.assertEqual(line.person_responsible, self.operator)

    def test_an_operator_gives_a_sale_back(self):
        self.assertEqual(self.own.hr_rfid_vending_spent_today, 5)
        window = self.env["hr.rfid.vending.event.reverse"].with_user(self.operator)
        window.create(
            {"event_id": self.sale.id, "reason": "Nothing fell out"}
        ).action_reverse()
        self.assertEqual(self.own.hr_rfid_vending_balance, 20)
        self.assertEqual(self._line(self.own).vending_event_id, self.sale)
        self.env.invalidate_all()
        self.assertEqual(self.own.hr_rfid_vending_spent_today, 0)
        said = self.sale.message_ids[:1]
        self.assertIn("Nothing fell out", said.body)
        self.assertEqual(said.author_id, self.operator.partner_id)

    def test_the_monthly_refill_writes_its_lines(self):
        self.env["hr.employee"].search([]).hr_rfid_vending_auto_refill = False
        self.other.write(
            {"hr_rfid_vending_auto_refill": True, "hr_rfid_vending_refill_amount": 33}
        )
        run = (
            self.env["hr.rfid.vending.auto.refill"]
            .with_user(self.operator)
            ._auto_refill()
        )
        self.assertEqual(self.other.hr_rfid_vending_balance, 33)
        self.assertEqual(run.balance_history_ids.employee_id, self.other)


@tagged("post_install", "-at_install", "rfid_vending", "rfid_vending_rights")
class TestABalanceIsChangedFromTheFormTour(HttpCase):
    _registry_readonly_enabled = False

    def setUp(self):
        super().setUp()
        read_english(self.env)
        self.employee = self.env["hr.employee"].create(
            {"name": "VendTour Person", "hr_rfid_vending_negative_balance": True}
        )

    def _open_form(self, group, tour):
        new_test_user(
            self.env,
            login=tour,
            lang="en_US",
            groups=f"hr.group_hr_user,hr_rfid_vending.{group}",
        )
        self.start_tour(
            f"/odoo/action-hr.open_view_employee_list_my/{self.employee.id}",
            tour,
            login=tour,
        )

    def test_an_operator_adds_and_sets_a_balance_tour(self):
        """Process: open the employee, add 20, set 7, set 4 of their own."""
        self._open_form("group_operator", "hr_rfid_vending_operator_balance_tour")
        self.env.invalidate_all()
        self.assertEqual(self.employee.hr_rfid_vending_balance, 7)
        self.assertEqual(self.employee.hr_rfid_vending_recharge_balance, 4)
        self.assertEqual(
            self.employee.hr_rfid_vending_balance_history.sorted("id").mapped(
                "balance_change"
            ),
            [20, -13],
        )

    def test_a_customer_only_reads_the_balance_tour(self):
        self._open_form("group_customer", "hr_rfid_vending_customer_balance_tour")
