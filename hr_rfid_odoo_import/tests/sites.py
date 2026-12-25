"""An invented other system with sites, for the tests that transfer it whole.

What it holds is said the way a person would say it (a site, a door on it, an
access group with its doors and its people), and what is checked is what a
person cares about: which doors everybody opens with their card.
"""

from odoo.addons.hr_rfid.tests.hardware import one_door

from .common import SOURCE_MODULES, TransferCase

CARD_TYPE, SCHEDULE, MODULE = 1, 1, 30
SITE = "hr.rfid.site"
GROUP = "hr.rfid.access.group"
DOOR = "hr.rfid.door"
DOOR_REL = "hr.rfid.access.group.door.rel"
EMPLOYEE_REL = "hr.rfid.access.group.employee.rel"
CONTACT_REL = "hr.rfid.access.group.contact.rel"
CAMERA = "cctv.camera"
READER = "hr.rfid.reader"

OWN_GROUP_LINE = "hr.rfid.site (own group)"
EQUIPMENT_LINE = "hr.rfid.site (equipment)"
DOORS_LINE = "hr.rfid.site (doors)"

EVERYTHING = {
    "import_all_partners": True,
    "import_access": True,
    "import_cards": True,
    "import_sites": True,
    "import_cameras": True,
}


class SiteTransferCase(TransferCase):
    source_modules = SOURCE_MODULES | {"hr_rfid_site_manager", "polimex_ip_cam"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if SITE not in cls.env:
            cls.skipTest(cls, "sites are not part of this installation")

    def setUp(self):
        super().setUp()
        self.data = {
            "ir.model.data": [
                {
                    "id": 900,
                    "module": "hr_rfid",
                    "name": "hr_rfid_card_type_def",
                    "model": "hr.rfid.card.type",
                    "res_id": CARD_TYPE,
                }
            ],
            "hr.rfid.card.type": [{"id": CARD_TYPE, "name": "Standard card"}],
            "hr.rfid.time.schedule": [
                {
                    "id": SCHEDULE,
                    "name": "Round the clock",
                    "number": 1,
                    "company_id": self.there,
                    "ts_data": False,
                    "use_holidays": True,
                }
            ],
            "hr.rfid.webstack": [
                {
                    "id": MODULE,
                    "name": "Module",
                    "serial": "990030",
                    "key": "0000",
                    "company_id": self.there,
                    "active": True,
                    "behind_nat": True,
                    "available": "u",
                    "site_id": False,
                }
            ],
            "hr.rfid.ctrl": [],
            DOOR: [],
            READER: [],
            CAMERA: [],
            SITE: [],
            GROUP: [],
            DOOR_REL: [],
            EMPLOYEE_REL: [],
            CONTACT_REL: [],
            "hr.employee": [],
            "res.partner": [],
            "hr.rfid.card": [],
        }

    # ── what the other system holds ───────────────────────────

    def there_is(self, model, source_id):
        """The record of the other system with that number."""
        (record,) = [rec for rec in self.data[model] if rec["id"] == source_id]
        return record

    def site(self, source_id, name, parent=False, option=True):
        self.data[SITE].append(
            {
                "id": source_id,
                "name": name,
                "company_id": self.there,
                "parent_id": parent,
                "active": True,
                "color": 0,
                "make_access_group": option,
            }
        )

    def door(self, source_id, name, site=False):
        """A door on a controller of its own."""
        self.data["hr.rfid.ctrl"].append(
            {
                "id": source_id,
                "name": f"{name} controller",
                "ctrl_id": source_id % 250,
                "webstack_id": MODULE,
                "site_id": site,
            }
        )
        self.data[READER].append(
            {
                "id": source_id,
                "name": f"{name} reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": source_id,
                "camera_id": False,
                "door_ids": [source_id],
            }
        )
        self.data[DOOR].append(
            {
                "id": source_id,
                "name": name,
                "number": 1,
                "controller_id": source_id,
                "camera_id": False,
                "card_type": CARD_TYPE,
                "reader_ids": [source_id],
                "site_id": site,
            }
        )

    def camera_door(self, source_id, name, site=False):
        """A barrier with a camera: camera, reader and door of one number."""
        self.data[CAMERA].append(
            {
                "id": source_id,
                "name": f"{name} camera",
                "company_id": self.there,
                "active": True,
                "ip_address": "192.0.2.10",
                "port": 80,
                "username": "viewer",
                "password": "invented",
                "serial_number": f"INVENTED-{source_id}",
            }
        )
        self.data[READER].append(
            {
                "id": source_id,
                "name": f"{name} reader",
                "number": 1,
                "reader_type": "0",
                "controller_id": False,
                "camera_id": source_id,
                "door_ids": [],
            }
        )
        self.data[DOOR].append(
            {
                "id": source_id,
                "name": name,
                "number": 1,
                "controller_id": False,
                "camera_id": source_id,
                "card_type": CARD_TYPE,
                "reader_ids": [source_id],
                "site_id": site,
            }
        )

    def group(self, source_id, name, site=False, doors=(), people=(), own=None):
        """An access group; one linked to a site is the site's own, unless said."""
        self.data[GROUP].append(
            {
                "id": source_id,
                "name": name,
                "company_id": self.there,
                "inherited_ids": [],
                "department_ids": [],
                "site_id": site,
                "made_by_site_id": site if own is None else own,
            }
        )
        for door in doors:
            self.opens(source_id, door)
        for person in people:
            self.holds(person, source_id)

    def opens(self, group, door):
        self.data[DOOR_REL].append(
            {
                "id": group * 1000 + door,
                "access_group_id": group,
                "door_id": door,
                "time_schedule_id": SCHEDULE,
                "alarm_rights": False,
            }
        )

    def holds(self, person, group):
        """The person, with a card, is in the group."""
        self._holds(person, group, "hr.employee", "employee_id", EMPLOYEE_REL)

    def visits(self, contact, group):
        """The same for a contact."""
        self._holds(contact, group, "res.partner", "contact_id", CONTACT_REL)

    def _holds(self, holder, group, model, link, relation):
        if holder not in [rec["id"] for rec in self.data[model]]:
            self.data[model].append(self.person(holder, f"Person {holder}"))
            self.data["hr.rfid.card"].append(
                {
                    "id": holder,
                    "number": f"{holder:010d}",
                    "company_id": self.there,
                    "active": True,
                    "card_type": CARD_TYPE,
                    "employee_id": False,
                    "contact_id": False,
                    link: holder,
                }
            )
        self.data[relation].append(
            {
                "id": group * 1000 + holder,
                "access_group_id": group,
                link: holder,
                "state": True,
                "internal_state": True,
            }
        )

    # ── the transfer and what is here after it ────────────────

    def bring(self, **options):
        return self.transfer(self.data, **dict(EVERYTHING, **options))

    def doors_there(self):
        """{person: the doors their card opens in the other system}."""
        doors = {}
        for rel in self.data[EMPLOYEE_REL] + self.data[CONTACT_REL]:
            person = rel.get("employee_id") or rel.get("contact_id")
            doors.setdefault(person, set()).update(
                row["door_id"]
                for row in self.data[DOOR_REL]
                if row["access_group_id"] == rel["access_group_id"]
            )
        return doors

    def doors_here(self):
        """{person: the doors their card opens here}, by the numbers there."""
        number = {self.here(DOOR, rec["id"]): rec["id"] for rec in self.data[DOOR]}
        CardDoor = self.env["hr.rfid.card.door.rel"].sudo()
        return {
            rec["id"]: {
                number[door]
                for door in CardDoor.search(
                    [("card_id", "=", self.here("hr.rfid.card", rec["id"]).id)]
                ).door_id
            }
            for rec in self.data["hr.rfid.card"]
        }

    def doors_of(self, group):
        """The doors of a group of the other system, or of one here."""
        if isinstance(group, int):
            group = self.here(GROUP, group)
        return set(group.door_ids.door_id.mapped("name"))

    def site_here(self, source_id):
        return self.here(SITE, source_id)

    def own_group(self, source_id):
        """The group the site here has as its own."""
        return self.site_here(source_id)._own_access_groups()

    def needs_cameras(self):
        if CAMERA not in self.env:
            self.skipTest("cameras are not part of this installation")

    def new_door(self, site):
        """A door put here, by a person, on that site."""
        env = self.env[SITE].with_company(self.company).env
        door = one_door(env, "New", 7390 + site, 21)[0]
        door.write({"name": "New", "site_id": self.site_here(site).id})
        return door

    def forget(self):
        """As if the transfers so far were made by the version before the one
        that remembers, each step at its own time: the people and the equipment
        first, then the sites, then the groups and the cameras."""
        runs = self.env["hr.rfid.odoo.import.run"].search(
            [("source_url", "=", "http://localhost:1")]
        )
        runs.brought_json = False
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE ir_model_data SET create_date = create_date + "
            "CASE WHEN model = 'hr.rfid.access.group' THEN interval '2 minutes' "
            "ELSE interval '0' END "
            "WHERE module = '__import__' AND name LIKE 'rfid\\_import\\_%'"
        )
        self.env.cr.execute(
            "UPDATE hr_rfid_odoo_import_log SET create_date = create_date + "
            "CASE WHEN model = %s THEN interval '1 minute' "
            "ELSE interval '3 minutes' END WHERE run_id = ANY(%s)",
            [EQUIPMENT_LINE, runs.ids],
        )
        self.env.invalidate_all()
