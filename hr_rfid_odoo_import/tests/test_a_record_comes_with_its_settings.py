"""What was left behind although the record itself arrived: the settings of a
service, the products of the vending machines, the department an attendance was
made in, why somebody left, and the rate a day is paid by.
"""

from unittest.mock import patch

from odoo import fields
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from ..models.importers.people_importer import EMPLOYEE_DEPARTURE
from ..models.importers.service_importer import SERVICE_SETTINGS
from ..models.importers.vending_importer import ROW_PRODUCTS
from .common import SOURCE_MODULES, TransferCase

PERSON, DEPARTMENT, OTHER_DEPARTMENT = 100, 10, 11
CARD_TYPE, WEBSTACK, CONTROLLER, DOOR, READER = 1, 30, 40, 50, 60
GROUP, SERVICE, PARTNER = 70, 80, 90
CAKE, JUICE, SOLD_OUT, ROW, SALE, HISTORY = 200, 201, 202, 300, 400, 500
FIRED, ADDED_REASON = 1, 9
LONG_NAME = "Members of the club, the hall and floor 1"


@tagged("post_install", "-at_install", "rfid_odoo_import", "rfid_import_settings")
class TestARecordComesWithItsSettings(TransferCase):
    source_modules = SOURCE_MODULES | {"rfid_service_base"}

    def _needs(self, model, field=None):
        if model not in self.env or (field and field not in self.env[model]._fields):
            self.skipTest(
                "%s %s is not part of this installation" % (model, field or "")
            )

    def _site(self):
        """One person in a department and one controller with a door."""
        return {
            "ir.model.data": [
                {
                    "id": 900,
                    "module": "hr_rfid",
                    "name": "hr_rfid_card_type_def",
                    "model": "hr.rfid.card.type",
                    "res_id": CARD_TYPE,
                },
                {
                    "id": 901,
                    "module": "hr",
                    "name": "departure_fired",
                    "model": "hr.departure.reason",
                    "res_id": FIRED,
                },
            ],
            "hr.rfid.card.type": [{"id": CARD_TYPE, "name": "Default"}],
            "hr.department": [
                self.department(DEPARTMENT, "Then"),
                self.department(OTHER_DEPARTMENT, "Now"),
            ],
            "hr.rfid.webstack": [
                {
                    "id": WEBSTACK,
                    "name": "Module",
                    "serial": "918273",
                    "key": "ABCD",
                    "company_id": self.there,
                }
            ],
            "hr.rfid.ctrl": [
                {
                    "id": CONTROLLER,
                    "name": "Machine",
                    "ctrl_id": 1,
                    "webstack_id": [WEBSTACK, "m"],
                }
            ],
            "hr.rfid.door": [
                {
                    "id": DOOR,
                    "name": "Door",
                    "number": 1,
                    "controller_id": [CONTROLLER, "c"],
                    "card_type": [CARD_TYPE, "t"],
                }
            ],
            "hr.rfid.reader": [
                {
                    "id": READER,
                    "name": "Reader",
                    "number": 1,
                    "controller_id": [CONTROLLER, "c"],
                    "reader_type": "0",
                    "door_ids": [DOOR],
                }
            ],
            "hr.employee": [
                self.person(PERSON, "Buyer", department_id=[OTHER_DEPARTMENT, "n"])
            ],
            "res.partner": [
                {
                    "id": PARTNER,
                    "name": "Club",
                    "company_id": self.there,
                    "active": True,
                }
            ],
        }

    def test_the_names_are_real(self):
        """A name that exists nowhere is left out without a word."""
        for model, names in (
            ("rfid.service", SERVICE_SETTINGS),
            ("hr.rfid.ctrl.vending.row", ROW_PRODUCTS),
            ("hr.employee", EMPLOYEE_DEPARTURE),
        ):
            if model in self.env:
                self.assertFalse(set(names) - set(self.env[model]._fields), model)

    # ── services ──────────────────────────────────────────────

    def _services(self, *services, tags=()):
        data = self._site()
        data["hr.rfid.access.group"] = [
            {"id": GROUP, "name": LONG_NAME, "company_id": self.there}
        ]
        data["rfid.service.tags"] = list(tags)
        data["rfid.service"] = [
            dict(
                {
                    "id": SERVICE + number,
                    "name": "Service %s" % number,
                    "company_id": self.there,
                    "access_group_id": [GROUP, "g"],
                    "tag_ids": [],
                    "mail_template_id": False,
                    "zone_id": False,
                    "card_type": [CARD_TYPE, "t"],
                    "active": True,
                    "color": 0,
                    "parent_id": False,
                    "service_type": "time",
                    "visits": 0,
                    "time_interval_number": 1,
                    "time_interval_type": "months",
                    "time_interval_start": 0.0,
                    "time_interval_end": 23.99,
                    "fixed_time": False,
                    "generate_barcode_card": False,
                },
                **service,
            )
            for number, service in enumerate(services)
        ]
        data["rfid.service.sale"] = []
        return self.transfer(data, import_access=True, import_service=True)

    def test_a_service_is_sold_here_as_it_is_there(self):
        self._needs("rfid.service")
        settings = {
            "service_type": "time_count",
            "visits": 30,
            "time_interval_number": 3,
            "time_interval_type": "months",
            "time_interval_start": 8.0,
            "time_interval_end": 20.5,
            "fixed_time": True,
            "generate_barcode_card": True,
            "color": 4,
        }
        self._services(dict(settings, parent_id=[PARTNER, "Club"]), {})

        service = self.here("rfid.service", SERVICE)
        self.assertEqual({name: service[name] for name in settings}, settings)
        self.assertEqual(service.parent_id.name, "Club")
        self.assertEqual(service.parent_id, self.here("res.partner", PARTNER))
        self.assertEqual(service.access_group_id.name, LONG_NAME)
        plain = self.here("rfid.service", SERVICE + 1)
        self.assertEqual(plain.service_type, "time")
        self.assertFalse(plain.fixed_time)
        self.assertFalse(plain.generate_barcode_card)
        self.assertFalse(plain.parent_id)

    def test_an_archived_service_stays_archived(self):
        self._needs("rfid.service")
        self._services({"active": False}, {})

        self.assertFalse(self.here("rfid.service", SERVICE).active)
        self.assertTrue(self.here("rfid.service", SERVICE + 1).active)

    def test_a_company_that_did_not_come_leaves_the_one_chosen_here(self):
        """NEGATIVE: the line says it, and a later transfer empties nothing."""
        self._needs("rfid.service")
        lines = self._services({"parent_id": [99, "Deleted"]})
        self.assertEqual(lines["rfid.service"]["status"], "partial")
        service = self.here("rfid.service", SERVICE)
        chosen = service.parent_id = self.env["res.partner"].create({"name": "Chosen"})

        self._services({"parent_id": [99, "Deleted"]})
        self.assertEqual(service.parent_id, chosen)

    def test_two_companies_have_a_tag_of_the_same_name(self):
        """All clouds come into one database, each with its own VIP."""
        self._needs("rfid.service.tags")
        theirs = self.env["rfid.service.tags"].create(
            {
                "name": "VIP",
                "company_id": self.env["res.company"].create({"name": "Other"}).id,
            }
        )
        self._services(
            {"tag_ids": [5]},
            tags=[{"id": 5, "name": "VIP", "color": 3, "company_id": self.there}],
        )

        tag = self.here("rfid.service.tags", 5)
        self.assertEqual((tag.name, tag.company_id), ("VIP", self.company))
        self.assertNotEqual(tag, theirs)
        self.assertEqual(self.here("rfid.service", SERVICE).tag_ids, tag)

    def test_a_tag_that_is_refused_does_not_stop_the_services(self):
        """NEGATIVE: somebody has made the same tag in the company already."""
        self._needs("rfid.service.tags")
        self.env["rfid.service.tags"].create(
            {"name": "VIP", "company_id": self.company.id}
        )
        with mute_logger("odoo.sql_db"):
            lines = self._services(
                {"tag_ids": [5]},
                tags=[{"id": 5, "name": "VIP", "color": 3, "company_id": self.there}],
            )

        self.assertNotEqual(lines["rfid.service.tags"]["status"], "done")
        self.assertTrue(self.here("rfid.service", SERVICE))

    def test_a_letter_somebody_made_there_is_said(self):
        """NEGATIVE: the customers get the standard letter instead of it."""
        self._needs("rfid.service")
        lines = self._services({"mail_template_id": [77, "Our own letter"]})

        self.assertTrue(self.here("rfid.service", SERVICE))
        self.assertEqual(lines["rfid.service"]["status"], "partial")
        self.assertIn("made there", lines["rfid.service"]["error"])

    def test_a_letter_that_could_not_be_looked_for_is_not_called_missing(self):
        """NEGATIVE: the account may not read what tells the letters apart."""
        self._needs("rfid.service")
        read = self.Source._search_read

        def closed(source, model, domain, *args, **kwargs):
            if model == "ir.model.data" and ("model", "=", "mail.template") in domain:
                raise ConnectionError("closed")
            return read(source, model, domain, *args, **kwargs)

        with patch.object(self.Source, "_search_read", closed):
            line = self._services({"mail_template_id": [77, "Letter"]})["rfid.service"]

        self.assertEqual(line["status"], "partial")
        self.assertIn("rights of the account", line["error"])
        self.assertNotIn("made there", line["error"])

    # ── vending ───────────────────────────────────────────────

    def _machine(self, **more):
        data = self._site()

        def product(source_id, name, **values):
            return dict(
                {
                    "id": source_id,
                    "name": name,
                    "default_code": False,
                    "list_price": 1.5,
                    "type": "consu",
                    "active": True,
                    "company_id": self.there,
                },
                **values,
            )

        data["product.template"] = [
            product(CAKE, "Cake"),
            product(JUICE, "Juice", type="product", company_id=False),
            product(SOLD_OUT, "Sold out", active=False),
            product(299, "Of no machine"),
        ]
        data["hr.rfid.ctrl.vending.row"] = [
            {
                "id": ROW,
                "row_num": 1,
                "controller_id": [CONTROLLER, "c"],
                "item1": [CAKE, "Cake"],
                "item2": False,
                "item3": [JUICE, "Juice"],
                "item4": False,
            }
        ]
        data["hr.rfid.vending.event"] = [
            {
                "id": SALE,
                "event_time": "2026-01-02 08:00:00",
                "event_action": "47",
                "reader_id": [READER, "r"],
                "controller_id": [CONTROLLER, "c"],
                "employee_id": [PERSON, "p"],
                "department_id": [DEPARTMENT, "Then"],
                "transaction_price": 1.5,
                "item_sold": 7,
                "item_sold_id": [SOLD_OUT, "Sold out"],
            }
        ]
        data["hr.rfid.vending.balance.history"] = [
            {
                "id": HISTORY,
                "employee_id": [PERSON, "p"],
                "department_id": [DEPARTMENT, "Then"],
                "item_id": [SOLD_OUT, "Sold out"],
                "vending_event_id": [SALE, "s"],
                "balance_change": -1.5,
                "balance_result": 3.0,
                "create_date": "2026-01-02 08:00:00",
            }
        ]
        data.update(more)
        return self.transfer(data, import_vending=True)

    def test_a_machine_keeps_what_it_sells(self):
        self._needs("hr.rfid.vending.event")
        lines = self._machine()

        cake, juice = (self.here("product.template", p) for p in (CAKE, JUICE))
        row = self.here("hr.rfid.ctrl.vending.row", ROW)
        self.assertEqual(
            [row[name] for name in ROW_PRODUCTS],
            [cake, cake.browse(), juice, cake.browse()],
        )
        self.assertEqual(
            (cake.name, cake.list_price, cake.company_id), ("Cake", 1.5, self.company)
        )
        self.assertEqual((juice.type, juice.company_id.id), ("consu", False))
        self.assertFalse(self.here("product.template", 299), "nobody sells it")
        self.assertEqual(lines["product.template"]["imported_count"], 3)

    def test_a_sale_says_what_was_bought_and_where_the_buyer_worked(self):
        self._needs("hr.rfid.vending.event")
        self._machine()

        sold_out = self.here("product.template", SOLD_OUT)
        self.assertFalse(sold_out.active)
        then = self.here("hr.department", DEPARTMENT)
        for model, source_id, product in (
            ("hr.rfid.vending.event", SALE, "item_sold_id"),
            ("hr.rfid.vending.balance.history", HISTORY, "item_id"),
        ):
            with self.subTest(model=model):
                record = self.here(model, source_id)
                self.assertEqual(record[product], sold_out)
                self.assertEqual(record.department_id, then)

    def test_a_machine_with_a_price_list_there_is_named(self):
        """Price lists do not come, and the machine would sell at the list
        prices without anybody knowing."""
        self._needs("hr.rfid.vending.event")
        plain = self._site()["hr.rfid.ctrl"][0]
        settings = "hr.rfid.ctrl.vending.settings"

        def said(machine):
            data = {"hr.rfid.ctrl": [machine], settings: []}
            return self._machine(**data)[settings]["error"]

        told = said(dict(plain, pricelist_id=[70, "Staff"]))
        self.assertIn("1 machine(s) sell by a price list", told)
        self.assertIn("in the other system: Machine.", told)
        self.assertIn("choose them in the Prices of each machine", told)

        self.assertEqual(said(dict(plain, pricelist_id=False)), "")
        self.assertEqual(said(plain), "", "an older system has no such field")

    def test_the_rows_a_machine_has_made_here_are_filled_in(self):
        """A machine that answered before its rows came has its own empty ones;
        with two rows of one number every purchase from it stops."""
        self._needs("hr.rfid.vending.event")
        self.transfer(self._site())
        controller = self.here("hr.rfid.ctrl", CONTROLLER)
        Row = self.env["hr.rfid.ctrl.vending.row"]
        made_here = Row.create(
            [{"controller_id": controller.id, "row_num": number} for number in (1, 2)]
        )

        self._machine()

        self.assertEqual(Row.search([("controller_id", "=", controller.id)]), made_here)
        self.assertEqual(self.here("hr.rfid.ctrl.vending.row", ROW), made_here[0])
        self.assertEqual(made_here[0].item1.name, "Cake")
        self.assertFalse(made_here[1].item1)

    def test_the_rows_of_a_machine_deleted_and_made_again_here(self):
        """The database deletes the rows with their controller and leaves
        their external IDs: the new rows are taken all the same."""
        self._needs("hr.rfid.vending.event")
        self._machine(
            **{"hr.rfid.vending.event": [], "hr.rfid.vending.balance.history": []}
        )
        old = self.here("hr.rfid.ctrl", CONTROLLER)
        values = {
            "name": old.name,
            "ctrl_id": old.ctrl_id,
            "webstack_id": old.webstack_id.id,
        }
        old.unlink()
        self.env.invalidate_all()
        controller = self.env["hr.rfid.ctrl"].create(values)
        Row = self.env["hr.rfid.ctrl.vending.row"]
        row = Row.create({"controller_id": controller.id, "row_num": 1})

        self._machine(
            **{"hr.rfid.vending.event": [], "hr.rfid.vending.balance.history": []}
        )

        self.assertEqual(self.here("hr.rfid.ctrl", CONTROLLER), controller)
        self.assertEqual(Row.search([("controller_id", "=", controller.id)]), row)
        self.assertEqual(row.item1.name, "Cake")

    def test_who_changed_a_balance_is_not_called_a_row_left_out(self):
        """The users were not asked for: the entry is here, and the line says
        what it came without."""
        self._needs("hr.rfid.vending.event")
        lines = self._machine(
            **{
                "hr.rfid.vending.balance.history": [
                    {
                        "id": HISTORY,
                        "employee_id": [PERSON, "p"],
                        "balance_change": 5.0,
                        "balance_result": 5.0,
                        "person_responsible": [44, "Admin"],
                        "create_date": "2026-01-02 08:00:00",
                    }
                ]
            }
        )

        line = lines["hr.rfid.vending.balance.history"]
        self.assertEqual((line["status"], line["imported_count"]), ("done", 1))
        self.assertIn("Create users", line["error"])
        self.assertNotIn("44", line["error"])

    def test_a_product_that_is_gone_is_said_on_the_sales(self):
        """NEGATIVE: the sale is here without it, so its line is not done."""
        self._needs("hr.rfid.vending.event")
        lines = self._machine(
            **{
                "hr.rfid.vending.balance.history": [
                    {
                        "id": HISTORY,
                        "employee_id": [PERSON, "p"],
                        "item_id": [777, "Gone"],
                        "balance_change": -1.0,
                        "balance_result": 5.0,
                        "create_date": "2026-01-02 08:00:00",
                    }
                ]
            }
        )

        self.assertEqual(lines["hr.rfid.vending.balance.history"]["status"], "partial")
        self.assertTrue(self.here("hr.rfid.vending.balance.history", HISTORY))

    def test_machines_without_products_are_said(self):
        """NEGATIVE: nothing to bring is a line of the protocol, not silence."""
        self._needs("hr.rfid.vending.event")
        lines = self._machine(
            **{
                "hr.rfid.ctrl.vending.row": [],
                "hr.rfid.vending.event": [],
                "hr.rfid.vending.balance.history": [],
            }
        )

        self.assertEqual(lines["product.template"]["source_count"], 0)

    # ── attendance ────────────────────────────────────────────

    def test_an_attendance_keeps_the_department_of_its_time(self):
        self._needs("hr.attendance", "in_zone_id")
        data = self._site()
        data["hr.attendance"] = [
            {
                "id": 160 + number,
                "employee_id": [PERSON, "p"],
                "check_in": "2026-01-0%d 08:00:00" % (number + 2),
                "check_out": "2026-01-0%d 16:00:00" % (number + 2),
                "department_id": department,
            }
            for number, department in enumerate(([DEPARTMENT, "Then"], False))
        ]
        self.transfer(data, import_attendance=True)

        self.assertEqual(
            self.here("hr.attendance", 160).department_id,
            self.here("hr.department", DEPARTMENT),
        )
        self.assertFalse(self.here("hr.attendance", 161).department_id)
        self.assertEqual(self.here("hr.employee", PERSON).department_id.name, "Now")

    def test_a_brought_day_has_the_rate_of_the_person(self):
        self._needs("hr.attendance.extra", "hourly_cost")
        data = self._site()

        def days(count):
            data["hr.attendance.extra"] = [
                {
                    "id": 170 + number,
                    "employee_id": [PERSON, "p"],
                    "department_id": [DEPARTMENT, "Then"],
                    "for_date": "2026-01-0%d" % (number + 2),
                    "actual_work_time": 8.0,
                }
                for number in range(count)
            ]
            self.transfer(data, import_attendance_extra=True)

        self.transfer(data)
        self.here("hr.employee", PERSON).hourly_cost = 12.0
        days(1)
        self.assertEqual(self.here("hr.attendance.extra", 170).hourly_cost, 12.0)
        self.assertEqual(
            self.here("hr.attendance.extra", 170).actual_work_time_cost, 96.0
        )

        # A raise of today is not the rate of the days before it, here or new.
        self.here("hr.employee", PERSON).hourly_cost = 15.0
        days(2)
        for source_id in (170, 171):
            day = self.here("hr.attendance.extra", source_id)
            self.assertEqual((day.hourly_cost, day.actual_work_time_cost), (12.0, 96.0))

    def test_the_days_of_who_has_no_cost_yet_get_the_first_one_entered(self):
        self._needs("hr.attendance.extra", "hourly_cost")
        data = self._site()
        data["hr.attendance.extra"] = [
            {
                "id": 170,
                "employee_id": [PERSON, "p"],
                "for_date": "2026-01-02",
                "department_id": [DEPARTMENT, "Then"],
                "actual_work_time": 8.0,
            }
        ]
        self.transfer(data, import_attendance_extra=True)
        day = self.here("hr.attendance.extra", 170)
        self.assertFalse(day.hourly_cost)

        self.here("hr.employee", PERSON).hourly_cost = 10.0
        self.assertEqual((day.hourly_cost, day.actual_work_time_cost), (10.0, 80.0))

    # ── people who left ───────────────────────────────────────

    def _left(self, **values):
        data = self._site()
        data["hr.departure.reason"] = [
            {"id": FIRED, "name": "Fired"},
            {"id": ADDED_REASON, "name": "Moved abroad"},
        ]
        nothing = dict.fromkeys(EMPLOYEE_DEPARTURE, False)
        data["hr.employee"] = [
            self.person(PERSON, "Left", **dict(nothing, active=False, **values)),
            self.person(PERSON + 1, "Works", **nothing),
        ]
        return self.transfer(data)["hr.employee (departure)"]

    def test_who_left_comes_with_the_day_and_the_reason(self):
        line = self._left(
            departure_date="2026-03-04",
            departure_reason_id=[FIRED, "Fired"],
            departure_description="<p>Agreed</p>",
        )

        left = self.here("hr.employee", PERSON)
        self.assertFalse(left.active)
        self.assertEqual(left.departure_date, fields.Date.to_date("2026-03-04"))
        self.assertEqual(left.departure_reason_id, self.env.ref("hr.departure_fired"))
        self.assertIn("Agreed", left.departure_description)
        self.assertFalse(self.here("hr.employee", PERSON + 1).departure_date)
        self.assertEqual((line["status"], line["imported_count"]), ("done", 1))

    def test_a_reason_somebody_added_comes_once(self):
        for _run in range(2):
            self._left(
                departure_date="2026-03-04",
                departure_reason_id=[ADDED_REASON, "Moved abroad"],
            )

        reason = self.here("hr.employee", PERSON).departure_reason_id
        self.assertEqual(reason.name, "Moved abroad")
        self.assertEqual(
            self.env["hr.departure.reason"].search_count(
                [("name", "=", "Moved abroad")]
            ),
            1,
        )

    def test_who_is_back_here_or_was_described_here_is_left_alone(self):
        """NEGATIVE: a later transfer completes, it does not overrule."""
        self._left()
        left = self.here("hr.employee", PERSON)
        left.version_ids.date_version = "2026-01-01"
        mine = self.env["hr.employee.departure"].create(
            {
                "employee_id": left.id,
                "dismissal_date": "2026-05-06",
                "departure_reason_id": self.env.ref("hr.departure_resigned").id,
            }
        )
        there = {
            "departure_date": "2026-03-04",
            "departure_reason_id": [FIRED, "Fired"],
        }

        line = self._left(**there)
        self.assertEqual(left.departure_date, fields.Date.to_date("2026-05-06"))
        self.assertEqual(
            left.departure_reason_id, self.env.ref("hr.departure_resigned")
        )
        self.assertEqual(line["imported_count"], 0)

        mine.unlink()
        left.active = True
        self._left(**there)
        self.assertFalse(left.departure_date)

    def test_who_came_without_it_gets_it_from_a_later_transfer(self):
        self._left()
        self._left(departure_date="2026-03-04", departure_reason_id=[FIRED, "Fired"])

        self.assertEqual(
            self.here("hr.employee", PERSON).departure_date,
            fields.Date.to_date("2026-03-04"),
        )

    def test_a_leaving_told_by_half_is_said_and_gets_no_invented_reason(self):
        """NEGATIVE: this system keeps the day and the reason together only."""
        for half in (
            {"departure_date": "2026-03-04"},
            {"departure_reason_id": [FIRED, "Fired"]},
        ):
            with self.subTest(half=list(half)):
                line = self._left(**half)

                left = self.here("hr.employee", PERSON)
                self.assertFalse(left.active)
                self.assertFalse(left.departure_id)
                self.assertFalse(left.departure_reason_id)
                self.assertEqual(line["imported_count"], 0)
                self.assertIn("both its day and its reason", line["error"])

    def test_the_daily_job_does_not_apply_an_old_leaving_again(self):
        """Somebody back at work here must not be archived by it, nor their user."""
        self._left(departure_date="2026-03-04", departure_reason_id=[FIRED, "Fired"])
        left = self.here("hr.employee", PERSON)
        left.active = True

        self.env["hr.employee.departure"]._cron_apply_departure()

        self.assertTrue(left.active)
        self.assertTrue(left.version_ids)
        self.assertEqual(
            left.departure_id.action_date, fields.Date.to_date("2026-03-05")
        )

    def test_the_leaving_of_who_worked_here_before_it_is_taken_as_it_is(self):
        self._left()
        left = self.here("hr.employee", PERSON)
        left.version_ids.write(
            {"date_version": "2026-01-01", "contract_date_start": "2026-01-01"}
        )

        self._left(departure_date="2026-03-04", departure_reason_id=[FIRED, "Fired"])

        day = fields.Date.to_date("2026-03-04")
        self.assertEqual(left.departure_date, day)
        self.assertEqual(left.version_id.contract_date_end, day)

    def test_a_contract_begun_here_after_the_leaving_is_not_ended(self):
        """NEGATIVE: the two disagree - a person decides, the protocol says so."""
        self._left()
        left = self.here("hr.employee", PERSON)
        left.version_ids.write(
            {"date_version": "2026-06-01", "contract_date_start": "2026-06-01"}
        )

        line = self._left(
            departure_date="2026-03-04", departure_reason_id=[FIRED, "Fired"]
        )

        self.assertFalse(left.departure_id)
        self.assertFalse(left.version_id.contract_date_end)
        self.assertEqual((line["imported_count"], line["skipped_count"]), (0, 1))

    def test_the_reason_of_an_odoo_14_comes_too(self):
        """There it is a choice of three, not a record.

        A leaving without its day, or with a reason not known here, cannot be
        kept by this system: the line names those people.
        """
        data = self._site()
        data["hr.employee"] = [
            self.person(
                PERSON + number,
                "Left %s" % number,
                active=False,
                departure_date=day,
                departure_reason=reason,
            )
            for number, (day, reason) in enumerate(
                (
                    ("2026-03-04", "resigned"),
                    (False, "retired"),
                    ("2026-03-05", "moved"),
                )
            )
        ]
        line = self.transfer(data)["hr.employee (departure)"]

        left, retired, moved = (self.here("hr.employee", PERSON + n) for n in range(3))
        self.assertEqual(
            left.departure_reason_id, self.env.ref("hr.departure_resigned")
        )
        self.assertFalse(retired.departure_id)
        self.assertFalse(moved.departure_id)
        self.assertEqual((line["imported_count"], line["skipped_count"]), (1, 2))
        self.assertIn("moved", line["error"])
        self.assertIn("Left 1", line["error"])

    def test_no_second_fired_is_made_when_the_other_system_does_not_answer(self):
        """NEGATIVE: the step gives up and says so; the next transfer does it."""
        there = {
            "departure_date": "2026-03-04",
            "departure_reason_id": [FIRED, "Fired"],
        }
        reasons = self.env["hr.departure.reason"].search_count([])
        with (
            patch.object(
                self.Source,
                "_shipped_on_both_sides",
                side_effect=ConnectionError("gone"),
            ),
            self.assertRaises(KeyError),
        ):
            self._left(**there)
        self.assertFalse(self.here("hr.employee", PERSON).departure_date)
        self.assertEqual(self.env["hr.departure.reason"].search_count([]), reasons)

        self._left(**there)
        self.assertEqual(
            self.here("hr.employee", PERSON).departure_reason_id,
            self.env.ref("hr.departure_fired"),
        )
