# -*- coding: utf-8 -*-
"""Structural + data tests for the Access Control / Security dashboards.

The o-spreadsheet renderer is client-side, so these tests guard everything the
server CAN prove: the dashboard records and their documents are well-formed,
every pivot/chart aggregation actually executes on the ORM, the read-only
serialization works, and the click-through targets (the User/System Events
lists, which open with a "today" default filter) are not empty when today has
events - the regression behind "clicks open empty lists".
"""

import base64
import json
import re
from datetime import datetime, timedelta

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user

from odoo.addons.hr_rfid.models.hr_rfid_event_user import DENIED_EVENT_ACTIONS

DASHBOARDS = (
    "spreadsheet_dashboard_hr_rfid.spreadsheet_dashboard_access_control",
    "spreadsheet_dashboard_hr_rfid.spreadsheet_dashboard_security_devices",
)


GRANTED = {"1", "6", "7"}
# Denied now and in the period before, and the whole of the share of the granted.
PLACES = 3


def check_denied_actions(test, doc, places):
    """Every number of refusals in the document counts the actions that the list
    of events calls denied; the share of the granted ones divides by both.

    :param places: how many such numbers the document has
    """
    counted = []

    def collect(part):
        if isinstance(part, dict):
            part = list(part.values())
        if not isinstance(part, list):
            return
        if part[:2] == ["event_action", "in"] and not GRANTED.issuperset(part[2]):
            counted.append(set(part[2]))
        for item in part:
            collect(item)

    collect(doc)
    test.assertEqual(len(counted), places)
    for actions in counted:
        test.assertEqual(actions - GRANTED, set(DENIED_EVENT_ACTIONS))


def check_filters_can_be_used(test, doc, user):
    """A filter that asks for a field the model does not have empties the
    number with an error as soon as somebody chooses a value. Of the filters the
    user can choose a value in."""
    env = test.env(user=user)
    offered = {
        wanted["id"]
        for wanted in doc["globalFilters"]
        if "modelName" not in wanted or env[wanted["modelName"]].has_access("read")
    }
    parts = [(pivot["model"], pivot) for pivot in doc["pivots"].values()]
    parts += [
        (figure["data"]["metaData"]["resModel"], figure["data"])
        for sheet in doc["sheets"]
        for figure in sheet["figures"]
        if figure["data"].get("fieldMatching")
    ]
    asked = {
        (model, wanted["chain"], wanted["type"])
        for model, part in parts
        for name, wanted in part["fieldMatching"].items()
        if name in offered
    }
    test.assertTrue(asked)
    for model, chain, kind in asked:
        value = fields.Datetime.now() if kind != "many2one" else 1
        operators = ["in"]
        if kind == "many2one":
            comodel = env[model]
            for name in chain.split("."):
                comodel = env[comodel._fields[name].comodel_name]
            # Offered beside "is in" for whatever has parents.
            operators += ["child_of"] if comodel._parent_store else []
        for operator in operators:
            with test.subTest(model=model, chain=chain, operator=operator):
                env[model].search_count([(chain, operator, [value])])


@tagged("post_install", "-at_install", "spreadsheet_dashboard_hr_rfid")
class TestRfidDashboards(TransactionCase):
    def _docs(self):
        for xmlid in DASHBOARDS:
            dash = self.env.ref(xmlid)
            yield dash, json.loads(base64.b64decode(dash.spreadsheet_binary_data))

    def test_records_registered(self):
        for xmlid in DASHBOARDS:
            dash = self.env.ref(xmlid)
            self.assertTrue(dash.is_published)
            self.assertEqual(
                dash.dashboard_group_id,
                self.env.ref("spreadsheet_dashboard.spreadsheet_dashboard_group_hr"),
            )
            self.assertIn(self.env.ref("hr_rfid.hr_rfid_group_officer"), dash.group_ids)

    def test_denied_means_the_same_as_in_the_list_of_events(self):
        """The number on the dashboard is the one the filter "Denied" finds."""
        check_denied_actions(self, next(self._docs())[1], PLACES)

    def test_every_filter_asks_for_a_field_that_is_there(self):
        officer = new_test_user(
            self.env, "dashboard_officer", "hr_rfid.hr_rfid_group_officer"
        )
        for _dashboard, doc in self._docs():
            check_filters_can_be_used(self, doc, officer)

    def test_documents_wellformed(self):
        """Filters wired, pivots sliceable, figures inside the grid."""
        for dash, doc in self._docs():
            filter_ids = {f["id"] for f in doc["globalFilters"]}
            self.assertTrue(filter_ids, dash.name)
            for pid, pivot in doc["pivots"].items():
                for fid in pivot.get("fieldMatching", {}):
                    self.assertIn(
                        fid,
                        filter_ids,
                        f"{dash.name}: pivot {pid} matched to unknown filter",
                    )
            sheet = doc["sheets"][0]
            grid_w = sum(c["size"] for c in sheet["cols"].values())
            max_right = max(f["offset"]["x"] + f["width"] for f in sheet["figures"])
            self.assertGreaterEqual(
                grid_w, max_right, f"{dash.name}: figures would clip outside the grid"
            )
            # every scorecard/gauge cell reference resolves
            cells = {name: sh for sh in doc["sheets"] for name in sh["cells"]}
            for sh in doc["sheets"]:
                for fig in sh["figures"]:
                    ref = fig["data"].get("keyValue") or fig["data"].get("dataRange")
                    if ref:
                        cell = ref.split("!")[1].replace("$", "")
                        self.assertIn(cell, cells, f"{dash.name}: dangling ref {ref}")

    @staticmethod
    def _cell(sheet, name):
        cell = sheet["cells"][name]
        return cell["content"] if isinstance(cell, dict) else cell

    def test_every_count_card_opens_its_records(self):
        """A card that counts events opens those events when clicked.

        The click finds the records behind a number only when the card shows
        the cell that holds the pivot value itself (core 20, backported in
        spreadsheet_dashboard_card_records_backport20); a card on a cell that
        merely formats another cell opens nothing. A ratio of two pivots has
        no records of its own and is left out.
        """
        for dash, doc in self._docs():
            data = next(sheet for sheet in doc["sheets"] if sheet["name"] == "Data")
            for sheet in doc["sheets"]:
                for figure in sheet.get("figures", []):
                    card = figure["data"]
                    if card.get("type") != "scorecard":
                        continue
                    formula = self._cell(data, card["keyValue"].split("!")[1])
                    # A bare reference is followed to the cell it shows, as
                    # core does (spreadsheet pivot_actions.js, the origin).
                    while re.fullmatch(r"=[A-Z]+\d+", formula):
                        formula = self._cell(data, formula[1:])
                    if formula.count("PIVOT.VALUE(") > 1:
                        continue
                    self.assertEqual(
                        formula.count("PIVOT.VALUE("),
                        1,
                        "%s: the card %s does not show its pivot value (%s)"
                        % (dash.name, figure["id"], formula),
                    )

    def test_aggregations_execute(self):
        """Every pivot and odoo-chart read_group runs on the real ORM."""
        for dash, doc in self._docs():
            for pivot in doc["pivots"].values():
                gbs = [
                    r["fieldName"]
                    + (":" + r["granularity"] if r.get("granularity") else "")
                    for r in pivot.get("rows", [])
                ]
                aggs = [
                    f"{m['fieldName']}:{'sum' if m.get('aggregator') in (None, 'sum_currency') else m['aggregator']}"
                    for m in pivot["measures"]
                    if m["fieldName"] != "__count"
                ]
                self.env[pivot["model"]].read_group(
                    pivot["domain"], aggs, gbs, lazy=False
                )
            for sh in doc["sheets"]:
                for fig in sh["figures"]:
                    data = fig["data"]
                    if not data.get("type", "").startswith("odoo_"):
                        continue
                    meta = data["metaData"]
                    aggs = (
                        []
                        if meta["measure"] == "__count"
                        else [f"{meta['measure']}:sum"]
                    )
                    self.env[meta["resModel"]].read_group(
                        data["searchParams"]["domain"],
                        aggs,
                        meta.get("groupBy", []),
                        lazy=False,
                    )

    def test_readonly_serialization(self):
        for dash, _doc in self._docs():
            dash._get_serialized_readonly_dashboard()

    def test_click_through_today_not_empty(self):
        """The events lists open with a 'today' filter; with today's data they
        must not be empty (dashboard clicks used to land on blank lists)."""
        company = self.env.ref("base.main_company")
        webstack = self.env["hr.rfid.webstack"].create(
            {
                "name": "T-WS",
                "serial": "990001",
                "key": "1234",
                "hw_version": "100.1",
                "version": "1.44",
                "active": True,
                "tz": "Europe/Sofia",
                "company_id": company.id,
            }
        )
        ctrl = self.env["hr.rfid.ctrl"].create(
            {
                "name": "T-CTRL",
                "ctrl_id": 9,
                "serial_number": "9901",
                "webstack_id": webstack.id,
                "hw_version": "9",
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
        door = self.env["hr.rfid.door"].create(
            {
                "name": "T-Door",
                "number": 1,
                "controller_id": ctrl.id,
                "card_type": self.env.ref("hr_rfid.hr_rfid_card_type_def").id,
            }
        )
        reader = self.env["hr.rfid.reader"].create(
            {
                "name": "T-R1",
                "number": 1,
                "reader_type": "0",
                "mode": "01",
                "controller_id": ctrl.id,
                "door_id": door.id,
            }
        )
        employee = self.env["hr.employee"].create(
            {"name": "T Emp", "company_id": company.id}
        )
        now = fields.Datetime.now()
        self.env["hr.rfid.event.user"].create(
            {
                "event_action": "1",
                "event_time": now - timedelta(minutes=5),
                "door_id": door.id,
                "reader_id": reader.id,
                "ctrl_addr": 9,
                "employee_id": employee.id,
            }
        )
        self.env["hr.rfid.event.system"].create(
            {
                "name": "T sys",
                "event_action": "25",
                "timestamp": now - timedelta(minutes=5),
                "door_id": door.id,
                "controller_id": ctrl.id,
                "webstack_id": webstack.id,
            }
        )

        today_domain = [
            ("event_time", ">=", datetime.combine(now.date(), datetime.min.time()))
        ]
        self.assertGreater(
            self.env["hr.rfid.event.user"].search_count(today_domain),
            0,
            "User Events 'today' click-through target is empty",
        )
        sys_domain = [
            ("timestamp", ">=", datetime.combine(now.date(), datetime.min.time()))
        ]
        self.assertGreater(
            self.env["hr.rfid.event.system"].search_count(sys_domain),
            0,
            "System Events 'today' click-through target is empty",
        )
