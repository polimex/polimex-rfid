"""A kind of leave of the other system is one of the time types of this one.

Odoo 20 keeps the kinds of leave together with the other kinds of time. What a
person who moves to it expects:

- two kinds of leave with one name stay two, and both can be chosen;
- the kinds that came and the ones of Odoo itself are offered together, as they
  were before;
- a kind of leave of a country that has kinds of its own here is offered in that
  country only, and one whose country is not known here does not come as a kind
  for everybody;
- a business trip is time worked, an absence is an absence, an unpaid leave
  pays nothing;
- a balance in hours stays in hours;
- the kinds that come with Odoo on both sides are one and the same kind, also
  where the new system calls them differently;
- half a day stays that half, and the hours of an absence stay those hours.
"""

from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from ..models.importers.leave_importer import LeaveImporter
from .test_company_scope import _FakeSource

PERSON = 71


@tagged(
    "post_install",
    "-at_install",
    "rfid_odoo_import",
    "rfid_import_leaves",
    "rfid_import_time_types",
)
class TestLeaveTypesBecomeTimeTypes(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "hr.leave" not in cls.env:
            raise cls.skipTest(cls, "hr_holidays is not installed")
        cls.company = cls.env.company
        cls.employee = cls.env["hr.employee"].create(
            {
                "name": "Time Type Person",
                "company_id": cls.company.id,
                "tz": "Europe/Sofia",
            }
        )

        cls.company_map_of_a_run = {901: cls.company.id}

    def _run(self, types, leaves=(), shipped=(), allocations=()):
        self.source = _FakeSource(
            self.env,
            dict(self.company_map_of_a_run),
            {"import_leaves": True, "import_people": True},
            {
                "hr.leave.type": [
                    {"active": True, "requires_allocation": "no", **kind}
                    for kind in types
                ],
                "hr.leave.allocation": list(allocations),
                "hr.leave": list(leaves),
                "ir.model.data": list(shipped),
            },
        )
        self.source._set_target_id("hr.employee", PERSON, self.employee.id)
        self.results = LeaveImporter(self.source).run(None)
        return self.results

    def _type(self, source_id):
        return self.env["hr.work.entry.type"].browse(
            self.source._get_target_id("hr.leave.type", source_id) or []
        )

    def _absence(self, source_id=31, **values):
        return {
            "id": source_id,
            "employee_id": PERSON,
            "holiday_status_id": 11,
            "state": "validate",
            "date_from": "2026-07-01 06:00:00",
            "date_to": "2026-07-01 15:00:00",
            "request_date_from": "2026-07-01",
            "request_date_to": "2026-07-01",
            "number_of_days": 1.0,
            "name": "Absence",
            **values,
        }

    def _arrived(self):
        leave = self.env["hr.leave"].search([("employee_id", "=", self.employee.id)])
        self.assertEqual(len(leave), 1, self.results)
        self.env.flush_all()
        self.env.invalidate_all()
        return leave

    # -- the kind of leave ---------------------------------------------------

    def test_two_kinds_with_one_name_stay_two(self):
        self._run([{"id": 11, "name": "Same Name"}, {"id": 12, "name": "Same Name"}])

        self.assertEqual(len(self._type(11) | self._type(12)), 2, self.results)
        self.assertNotEqual(self._type(11).code, self._type(12).code)

    def _a_kind_of(self, country):
        """What a catalog of the country brings."""
        return self.env["hr.work.entry.type"].create(
            {"name": "Of the catalog", "code": "CATALOG-KIND", "country_id": country.id}
        )

    def test_the_kinds_that_came_are_offered_next_to_the_ones_of_odoo(self):
        """Somebody of a company with leave of its own still finds the paid time off."""
        country = self.env["res.country"].create({"name": "No Catalog", "code": "X7"})
        self.company.country_id = country
        paid = self.env.ref("hr_work_entry.generic_work_entry_type_legal_leave")
        self._run(
            [
                {"id": 1, "name": "Paid Time Off"},
                {"id": 11, "name": "Of our company", "company_id": [901, "Ours"]},
            ],
            shipped=[
                {
                    "id": 901,
                    "module": "hr_holidays",
                    "name": "leave_type_paid_time_off",
                    "model": "hr.leave.type",
                    "res_id": 1,
                }
            ],
        )

        offered = (
            self.env["hr.leave"]
            .new({"employee_id": self.employee.id})
            .allowed_work_entry_type_ids._origin
        )
        self.assertEqual(self._type(1), paid)
        self.assertIn(paid, offered)
        self.assertIn(self._type(11), offered)
        self.assertNotIn("Duplicate", self._line()["error"] or "")

    def test_a_company_with_no_country_is_offered_what_came(self):
        self.company.country_id = False
        self._run([{"id": 11, "name": "Ours", "company_id": [901, "Ours"]}])

        offered = self.env["hr.leave"].new({"employee_id": self.employee.id})
        self.assertIn(self._type(11), offered.allowed_work_entry_type_ids._origin)

    def test_a_kind_of_one_country_stays_in_that_country(self):
        bulgaria = self.env.ref("base.bg")
        self._a_kind_of(bulgaria)
        self._run(
            [
                {"id": 11, "name": "Of a country", "country_id": [3, "Bulgaria"]},
                {"id": 12, "name": "For everybody", "country_id": False},
            ],
            shipped=[
                {
                    "id": 900,
                    "module": "base",
                    "name": "bg",
                    "model": "res.country",
                    "res_id": 3,
                }
            ],
        )

        self.assertEqual(self._type(11).country_id, bulgaria)
        self.assertTrue(self._type(12))
        self.assertFalse(self._type(12).country_id)

    def _line(self):
        return next(r for r in self.results if r["model"] == "hr.leave.type")

    def test_a_kind_of_a_country_nobody_here_is_in_keeps_that_country(self):
        """It was never offered to the people who are here."""
        for company in self.env["res.company"].search([]):
            company.country_id = company.country_id or self.env.ref("base.pt")
        country = self.env["res.country"].create({"name": "Far Away", "code": "X8"})
        self._run(
            [{"id": 11, "name": "Theirs", "country_id": [3, "Far Away"]}],
            shipped=self._shipped_country(country),
        )

        self.assertEqual(self._type(11).country_id, country)
        self.assertFalse(self._line()["error"])

    def test_a_company_without_a_country_does_not_open_a_foreign_kind_to_all(self):
        """Nobody here is known to be of that country; the operator is told."""
        self.company.country_id = False
        country = self.env["res.country"].create({"name": "Far Away", "code": "X8"})
        self._run(
            [{"id": 11, "name": "Theirs", "country_id": [3, "Far Away"]}],
            shipped=self._shipped_country(country),
        )

        self.assertEqual(self._type(11).country_id, country)
        self.assertIn("Theirs", self._line()["error"])
        self.assertIn(self.company.name, self._line()["error"])
        self.assertNotIn("Duplicate", self._line()["error"])

    def test_a_kind_of_a_company_that_came_earlier_is_not_reported_lost(self):
        """The companies come one by one, the kinds are read for all of them."""
        kind = {"id": 11, "name": "Of The First", "company_id": [901, "First"]}
        self._run([kind])
        with patch.dict(self.company_map_of_a_run, {901: 0}):
            self._run([kind])

        line = self._line()
        self.assertEqual((line["linked_count"], line["skipped_count"]), (1, 0))
        self.assertFalse(line["error"])

    def _shipped_country(self, country):
        """The other system has the same country, under its number 3."""
        self.env["ir.model.data"].create(
            {
                "module": "base",
                "name": "country_of_the_test",
                "model": "res.country",
                "res_id": country.id,
            }
        )
        return [
            {
                "id": 900,
                "module": "base",
                "name": "country_of_the_test",
                "model": "res.country",
                "res_id": 3,
            }
        ]

    def test_it_is_said_who_cannot_choose_a_kind_any_more(self):
        """For everybody over there; a country with kinds of its own has only those."""
        self.company.country_id = self.env["res.country"].create(
            {"name": "With Kinds", "code": "X9"}
        )
        self._a_kind_of(self.company.country_id)

        self._run([{"id": 11, "name": "For Everybody There"}])

        line = self._line()
        self.assertIn("For Everybody There", line["error"])
        self.assertIn(self.company.name, line["error"])

    def test_it_is_said_of_a_kind_an_earlier_transfer_brought_too(self):
        """The company is of a country with kinds only since then."""
        kind = {"id": 11, "name": "For Everybody There"}
        kept = {"id": 12, "name": "Not Used Any More", "active": False}
        self._run([kind, kept])
        self.company.country_id = self.env["res.country"].create(
            {"name": "With Kinds", "code": "X9"}
        )
        self._a_kind_of(self.company.country_id)

        self._run([kind, kept])

        line = self._line()
        self.assertEqual(line["linked_count"], 2)
        self.assertIn("For Everybody There", line["error"])
        self.assertNotIn("Not Used Any More", line["error"])

    def test_it_is_said_which_kinds_more_people_can_choose_now(self):
        """Of one company over there, of every company without a country's kinds here."""
        self.company.country_id = False
        self.env["res.company"].create({"name": "Next Door"})

        self._run([{"id": 11, "name": "Ours Only", "company_id": [901, "Ours"]}])

        line = self._line()
        self.assertEqual(line["status"], "done")
        self.assertIn("Ours Only", line["error"])
        # Nobody lost it, and it is of no country somebody has to fill in.
        self.assertNotIn("Duplicate", line["error"])
        self.assertNotIn("no country filled in", line["error"])

    def test_an_older_system_is_asked_only_for_what_it_has(self):
        """A server refuses the whole table for one field it does not know."""
        asked = {}
        search_read = _FakeSource._search_read

        def remember(source, model, domain, fields, **options):
            asked.setdefault(model, set()).update(fields)
            return search_read(source, model, domain, fields, **options)

        with patch.object(_FakeSource, "_search_read", remember):
            self._run([{"id": 11, "name": "Old Kind"}], [self._absence()])

        self.assertEqual(len(self._arrived()), 1)
        for model in ("hr.leave.type", "hr.leave"):
            unknown = asked[model] - set(self.source._get_source_fields(model))
            self.assertFalse(unknown, model)

    def test_a_kind_of_a_country_unknown_here_does_not_come_for_everybody(self):
        """NEGATIVE: and the protocol counts it as left out."""
        self._run([{"id": 11, "name": "Of nowhere", "country_id": [3, "Nowhere"]}])

        self.assertFalse(self._type(11))
        line = next(r for r in self.results if r["model"] == "hr.leave.type")
        self.assertEqual((line["imported_count"], line["skipped_count"]), (0, 1))

    def test_a_kind_of_a_company_goes_to_the_country_of_that_company(self):
        self.company.country_id = self.env.ref("base.pt")
        self._a_kind_of(self.company.country_id)
        self._run(
            [
                {
                    "id": 11,
                    "name": "Of our company",
                    "company_id": [901, "Ours"],
                    "country_id": [3, "Another"],
                },
                {"id": 12, "name": "Of another", "company_id": [902, "Theirs"]},
            ]
        )

        self.assertEqual(self._type(11).country_id, self.env.ref("base.pt"))
        self.assertFalse(self._type(12))

    def test_a_business_trip_is_time_worked_and_a_leave_is_an_absence(self):
        self._run(
            [
                {"id": 11, "name": "Business trip", "time_type": "other"},
                {"id": 12, "name": "Day off", "time_type": "leave"},
            ]
        )

        self.assertEqual(self._type(11).count_as, "working_time")
        self.assertEqual(self._type(12).count_as, "absence")

    def test_an_unpaid_leave_pays_nothing(self):
        self._run(
            [
                {"id": 11, "name": "Unpaid one", "unpaid": True},
                {"id": 12, "name": "Paid one", "unpaid": False},
            ]
        )

        self.assertEqual(self._type(11).amount_rate, 0.0)
        self.assertEqual(self._type(12).amount_rate, 1.0)

    def test_a_balance_in_hours_stays_in_hours(self):
        self._run(
            [
                {"id": 11, "name": "By the hour", "request_unit": "hour"},
                {"id": 12, "name": "By half a day", "request_unit": "half_day"},
                {"id": 13, "name": "By the day", "request_unit": "day"},
            ]
        )

        self.assertEqual(
            [self._type(n).unit_of_measure for n in (11, 12, 13)],
            ["hour", "day", "day"],
        )
        self.assertEqual(
            [self._type(n).request_unit for n in (11, 12, 13)],
            ["hour", "half_day", "day"],
        )

    def test_the_kinds_of_odoo_itself_are_recognised_under_their_new_names(self):
        shipped = {
            1: ("leave_type_paid_time_off", "legal_leave"),
            2: ("leave_type_sick_time_off", "sick_leave"),
            3: ("leave_type_compensatory_days", "compensatory"),
            4: ("leave_type_unpaid", "unpaid_leave"),
        }
        before = self.env["hr.work.entry.type"].search_count([])
        self._run(
            [{"id": n, "name": "Renamed over there %s" % n} for n in shipped],
            shipped=[
                {
                    "id": 900 + n,
                    "module": "hr_holidays",
                    "name": there,
                    "model": "hr.leave.type",
                    "res_id": n,
                }
                for n, (there, _here) in shipped.items()
            ],
        )

        self.assertEqual(self.env["hr.work.entry.type"].search_count([]), before)
        for n, (_there, here) in shipped.items():
            with self.subTest(kind=here):
                self.assertEqual(
                    self._type(n),
                    self.env.ref("hr_work_entry.generic_work_entry_type_%s" % here),
                )

    def test_an_absence_of_a_kind_of_odoo_itself_arrives(self):
        """Most people's leave is of the kind Odoo ships."""
        kind = self.env.ref("hr_work_entry.generic_work_entry_type_unpaid_leave")
        self._run(
            [{"id": 4, "name": "Unpaid"}],
            leaves=[self._absence(holiday_status_id=[4, "Unpaid"])],
            shipped=[
                {
                    "id": 904,
                    "module": "hr_holidays",
                    "name": "leave_type_unpaid",
                    "model": "hr.leave.type",
                    "res_id": 4,
                }
            ],
        )

        leave = self.env["hr.leave"].search([("employee_id", "=", self.employee.id)])
        self.assertEqual(leave.work_entry_type_id, kind)

    def test_a_shipped_record_of_another_sort_is_no_kind_of_leave(self):
        """NEGATIVE: the name exists here, and belongs to something else."""
        self._run(
            [{"id": 11, "name": "Parental"}],
            shipped=[
                {
                    "id": 911,
                    "module": "base",
                    "name": "main_company",
                    "model": "hr.leave.type",
                    "res_id": 11,
                }
            ],
        )

        self.assertEqual(self._type(11).name, "Parental")

    def test_what_a_link_pointed_at_is_called_as_it_is_here(self):
        """A time type - and the bare name for what this system has no word for."""
        self._run([])
        self.source.note_lost_link("hr.leave.type", 5)
        self.source.note_lost_link("gone.in.twenty", 6)
        _failed, _outside, links = self.source._drain_lost_links()
        self.source.note_skip("hr.leave.type", 7)
        self.source.note_skip("gone.in.twenty", 8)
        skips = self.source._drain_skip_summary()

        kind = self.env["hr.work.entry.type"]._description
        for said, type_id, other_id in ((links, 5, 6), (skips, 7, 8)):
            self.assertIn("%s №%s" % (kind, type_id), said)
            self.assertIn("gone.in.twenty №%s" % other_id, said)

    # -- how much of the day -------------------------------------------------

    def _half(self, **values):
        self._run(
            [{"id": 11, "name": "Halves", "request_unit": "half_day"}],
            [self._absence(number_of_days=0.5, **values)],
        )
        return self._arrived()

    def test_an_afternoon_stays_an_afternoon(self):
        leave = self._half(
            request_unit_half=True,
            request_date_from_period="pm",
            date_from="2026-07-01 10:00:00",
            date_to="2026-07-01 14:00:00",
        )

        self.assertEqual(leave.request_duration, "pm")
        self.assertEqual(leave.request_date_from_period, "pm")
        self.assertEqual(leave.number_of_days, 0.5)
        self.assertEqual(str(leave.date_from), "2026-07-01 10:00:00")

    def test_a_morning_stays_a_morning(self):
        leave = self._half(
            request_unit_half=True,
            request_date_from_period="am",
            date_to="2026-07-01 09:00:00",
        )

        self.assertEqual(leave.request_duration, "am")
        self.assertEqual(leave.number_of_days, 0.5)

    def test_from_one_afternoon_to_the_next_morning_keeps_both_halves(self):
        leave = self._half(
            request_unit_half=True,
            request_date_from_period="pm",
            request_date_to_period="am",
            request_date_to="2026-07-02",
            date_to="2026-07-02 09:00:00",
        )

        self.assertEqual(
            (leave.request_date_from_period, leave.request_date_to_period),
            ("pm", "am"),
        )
        self.assertEqual(leave.request_duration, "full")

    def test_a_whole_day_of_a_kind_that_allows_halves_is_a_whole_day(self):
        """NEGATIVE: nothing over there said half."""
        leave = self._half(request_unit_half=False, request_date_from_period="am")

        self.assertEqual(leave.request_duration, "full")

    def test_a_kind_asked_by_the_day_takes_no_halves(self):
        """NEGATIVE: the box "half a day" left ticked means nothing there."""
        self._run(
            [{"id": 11, "name": "Days", "request_unit": "day"}],
            [self._absence(request_unit_half=True, request_date_from_period="pm")],
        )

        self.assertEqual(self._arrived().request_duration, "full")

    def test_two_hours_stay_those_two_hours(self):
        """10:00 to 12:00 in Sofia, and not the working day of the schedule."""
        self._run(
            [{"id": 11, "name": "Hours", "request_unit": "hour"}],
            [
                self._absence(
                    date_from="2026-07-01 07:00:00",
                    date_to="2026-07-01 09:00:00",
                    number_of_days=0.25,
                )
            ],
        )

        leave = self._arrived()
        self.assertEqual(leave.request_duration, "specific")
        self.assertEqual((leave.request_hour_from, leave.request_hour_to), (10.0, 12.0))
        self.assertEqual(str(leave.date_from), "2026-07-01 07:00:00")
        self.assertEqual(str(leave.date_to), "2026-07-01 09:00:00")
        self.assertEqual(leave.number_of_days, 0.25)

    def test_the_half_of_the_day_is_asked_for_by_name(self):
        """Or the other system never says it; what it has not is not asked."""
        reader = _FakeSource
        with patch.object(
            reader, "_read_all", autospec=True, side_effect=reader._read_all
        ) as read:
            self._half(request_unit_half=True, request_date_from_period="pm")

        asked = [
            call.args[3] for call in read.call_args_list if call.args[1] == "hr.leave"
        ][0]
        self.assertIn("request_unit_half", asked)
        self.assertIn("request_date_from_period", asked)
        self.assertNotIn("request_date_to_period", asked)

    def test_hours_without_the_days_asked_for_are_left_to_this_system(self):
        """NEGATIVE: no day to count the hours from."""
        self._run([{"id": 11, "name": "Hours", "request_unit": "hour"}])

        asked = LeaveImporter(self.source)._asked_as_here(
            self._absence(request_date_from=False, request_date_to=False),
            self._type(11),
            self.employee,
        )

        self.assertNotIn("request_hour_from", asked)
        self.assertNotIn("request_hour_to", asked)

    def test_hours_until_midnight_stay_on_that_day(self):
        """22:00 to midnight in Sofia ends at 24:00 of the day, not at 0:00."""
        self._run(
            [{"id": 11, "name": "Hours", "request_unit": "hour"}],
            [
                self._absence(
                    date_from="2026-07-01 19:00:00",
                    date_to="2026-07-01 21:00:00",
                    number_of_days=0.25,
                )
            ],
        )

        leave = self._arrived()
        self.assertEqual((leave.request_hour_from, leave.request_hour_to), (22.0, 24.0))

    def test_approved_hours_longer_than_the_schedule_here_come_across(self):
        """A twelve-hour shift off and a Sunday off are history as well."""
        for day, start, stop in (
            ("2026-07-01", "04:00:00", "16:00:00"),
            ("2026-07-05", "06:00:00", "14:00:00"),
        ):
            with self.subTest(day=day):
                self._run(
                    [{"id": 11, "name": "Hours", "request_unit": "hour"}],
                    [
                        self._absence(
                            source_id=int(day[-2:]),
                            request_date_from=day,
                            request_date_to=day,
                            date_from="%s %s" % (day, start),
                            date_to="%s %s" % (day, stop),
                        )
                    ],
                )
                leave = self.env["hr.leave"].browse(
                    self.source._get_target_id("hr.leave", int(day[-2:])) or []
                )
                self.assertTrue(leave, self.results)
                self.assertEqual(str(leave.date_from), "%s %s" % (day, start))
                self.assertEqual(leave.number_of_days, 1.0)

    def test_an_approved_absence_is_not_cut_by_the_time_rules(self):
        """The rules of this system cut a stay in pieces; history stays whole."""
        self._run(
            [{"id": 11, "name": "Trip", "request_unit": "hour", "time_type": "other"}],
            allocations=(),
        )
        self.env["hr.time.rule"].search([]).write({"active": False})
        self.env["hr.time.rule"].create(
            {
                "name": "Over the scheduled day",
                "calendar_source": "employee",
                "quantity_period": "day",
                "work_entry_type_id": self.env.ref(
                    "hr_work_entry.generic_work_entry_type_overtime"
                ).id,
                "condition_work_entry_type_ids": [(4, self._type(11).id)],
            }
        )
        self._run(
            [{"id": 11, "name": "Trip", "request_unit": "hour", "time_type": "other"}],
            [self._absence(date_from="2026-07-01 04:00:00")],
        )

        self.assertEqual(str(self._arrived().date_from), "2026-07-01 04:00:00")
        self.assertEqual(str(self._arrived().date_to), "2026-07-01 15:00:00")
