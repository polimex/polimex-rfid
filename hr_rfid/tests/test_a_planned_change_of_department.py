# Copyright 2026 Polimex Holding Ltd.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""A change of department entered ahead takes the access with it on its day.

HR enters on the 10th that somebody moves to another department on the 1st.
On the 1st the employee stood in the new department on the screen and went on
opening the doors of the old one: the access followed only a change saved by
hand.
"""

from datetime import timedelta
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged
from odoo.tools.mail import html2plaintext
from odoo.tools.translate import code_translations


@tagged(
    "post_install",
    "-at_install",
    "rfid",
    "rfid_access_group",
    "rfid_planned_department",
)
class TestAPlannedChangeOfDepartment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.office_doors, cls.store_doors, cls.canteen, cls.archive = cls.env[
            "hr.rfid.access.group"
        ].create(
            [
                {"name": "Office doors"},
                {"name": "Store doors"},
                {"name": "Canteen"},
                {"name": "Archive"},
            ]
        )
        cls.office, cls.store = cls.env["hr.department"].create(
            [
                {
                    "name": "Office",
                    "hr_rfid_allowed_access_groups": [
                        Command.set((cls.office_doors | cls.canteen | cls.archive).ids)
                    ],
                    "hr_rfid_default_access_group": cls.office_doors.id,
                },
                {
                    "name": "Store",
                    "hr_rfid_allowed_access_groups": [
                        Command.set((cls.store_doors | cls.canteen).ids)
                    ],
                    "hr_rfid_default_access_group": cls.store_doors.id,
                },
            ]
        )
        cls.the_day = fields.Datetime.now() + timedelta(days=20)

    def _person(self, name="Moving Person", **values):
        return self.env["hr.employee"].create(
            {"name": name, "department_id": self.office.id, **values}
        )

    def _planned(self, person, **values):
        return person.create_version({"date_version": self.the_day.date(), **values})

    def _groups(self, person):
        return person.hr_rfid_access_group_ids.access_group_id

    def _minute(self):
        self.env["hr.rfid.card"].do_cron_jobs()
        self.env.flush_all()
        self.env.invalidate_all()

    def _the_day_comes(self):
        """Core switches the version, then our check of every minute runs."""
        with freeze_time(self.the_day):
            self.env["hr.employee"]._cron_update_current_version_id()
            self._minute()

    def test_on_the_day_the_access_is_the_one_of_the_new_department(self):
        elsewhere = self.env["res.company"].create({"name": "Another Company"})
        people = self._person() | self._person("Colleague", company_id=elsewhere.id)
        for person in people:
            self._planned(person, department_id=self.store.id)
        self._minute()
        for person in people:
            self.assertEqual(
                self._groups(person), self.office_doors, "not before the day"
            )

        self._the_day_comes()

        for person in people:
            self.assertEqual(person.department_id, self.store)
            self.assertEqual(self._groups(person), self.store_doors)

    def test_it_ends_as_a_change_made_by_hand(self):
        """What was given personally stays where the new department allows it."""
        planned, by_hand = self._person("Planned"), self._person("By Hand")
        until = self.the_day.replace(microsecond=0) + relativedelta(months=1)
        for person in planned | by_hand:
            person.add_acc_gr(self.canteen, until)
            person.add_acc_gr(self.archive)
        self._planned(planned, department_id=self.store.id)

        by_hand.department_id = self.store
        self._the_day_comes()

        def access(person):
            return {
                (rel.access_group_id, rel.expiration)
                for rel in person.hr_rfid_access_group_ids
            }

        self.assertEqual(
            access(by_hand), {(self.store_doors, False), (self.canteen, until)}
        )
        self.assertEqual(access(planned), access(by_hand))

    def test_leaving_every_department_takes_its_access(self):
        person = self._person()
        self._planned(person, department_id=False)

        self._the_day_comes()

        self.assertFalse(person.department_id)
        self.assertFalse(self._groups(person))

    def test_the_first_department_gives_its_access(self):
        person = self._person(department_id=False)
        self._planned(person, department_id=self.store.id)

        self._the_day_comes()

        self.assertEqual(self._groups(person), self.store_doors)

    def test_a_version_touched_before_the_nightly_run_of_core(self):
        """On the day HR adds the next version before core has switched this one.

        Then the versions are recomputed with the new one in force, and the
        run of core finds nothing left to switch.
        """
        person = self._person()
        self._planned(person, department_id=self.store.id)

        with freeze_time(self.the_day):
            person.create_version(
                {"date_version": self.the_day.date() + timedelta(days=30)}
            )
            self.env.flush_all()
        self.assertEqual(person.department_id, self.store)
        self._the_day_comes()

        self.assertEqual(self._groups(person), self.store_doors)

    def test_a_change_in_the_history_of_the_person_counts_too(self):
        """The department is put right on the version, not on the employee."""
        person = self._person()

        person.current_version_id.department_id = self.store
        self._minute()

        self.assertEqual(self._groups(person), self.store_doors)

    def test_another_change_of_the_day_touches_no_access(self):
        """NEGATIVE: a new job title from the 1st, the same department."""
        person = self._person()
        person.remove_acc_gr(self.office_doors)
        person.add_acc_gr(self.canteen)
        self._planned(person, job_title="Senior")

        self._the_day_comes()

        self.assertEqual(person.job_title, "Senior")
        self.assertEqual(self._groups(person), self.canteen)

    def test_a_change_by_hand_is_not_repeated(self):
        """NEGATIVE: what an officer decided after it stands."""
        person = self._person()
        person.write({"department_id": self.store.id})
        self.assertEqual(self._groups(person), self.store_doors)
        person.remove_acc_gr(self.store_doors)

        self._minute()

        self.assertFalse(self._groups(person))

    def test_what_hr_may_not_give_is_not_given_a_minute_later(self):
        """NEGATIVE: the default group is of a company the user does not work in."""
        self.store_doors.company_id = self.env["res.company"].create(
            {"name": "Doors Of Another"}
        )
        self.store.company_id = False
        officer = new_test_user(
            self.env,
            login="hr_only_planner",
            groups="base.group_user,hr.group_hr_user,base.group_partner_manager",
        )
        person = self._person()
        self.env.flush_all()
        self.env.invalidate_all()
        person.with_user(officer).write({"department_id": self.store.id})
        self.assertFalse(self._groups(person))

        self._minute()

        self.assertFalse(self._groups(person))

    def test_a_person_brought_in_without_access_is_left_without(self):
        """NEGATIVE: an import that gives the access itself is not corrected."""
        person = (
            self.env["hr.employee"]
            .with_context(no_hardware_commands=True)
            .create({"name": "Imported", "department_id": self.office.id})
        )
        self.assertFalse(self._groups(person))

        self._minute()

        self.assertFalse(self._groups(person))

    def _refused(self, person):
        """The doors of this one refuse every new access group."""
        Employee = type(self.env["hr.employee"])
        original = Employee.add_acc_gr

        def add_acc_gr(people, groups, *args):
            if person in people:
                # pylint: disable=translation-required
                raise ValidationError("The schedules of the doors differ")
            return original(people, groups, *args)

        return patch.object(Employee, "add_acc_gr", add_acc_gr)

    def _minute_that_refuses(self, person, moment=None):
        """:param moment: when it runs; now, when not given"""
        with (
            self._refused(person),
            patch.object(self.env.cr, "_now", moment or self.env.cr.now()),
            self.assertLogs("odoo.addons.hr_rfid.models.each_by_itself", "WARNING"),
        ):
            self._minute()

    def _refusals(self, person):
        return person.message_ids.filtered(
            lambda note: "The schedules of the doors differ" in (note.body or "")
        )

    def test_one_refused_person_does_not_hold_the_others(self):
        """The refused one keeps what they had, says why once, and is tried again."""
        first, refused, last = (
            self._person(name) for name in ("First", "Refused", "Last")
        )
        for person in first | refused | last:
            self._planned(person, department_id=self.store.id)

        with (
            self._refused(refused),
            self.assertLogs("odoo.addons.hr_rfid.models.each_by_itself", "WARNING"),
        ):
            self._the_day_comes()
            self._minute()

        self.assertEqual(self._groups(first), self.store_doors)
        self.assertEqual(self._groups(last), self.store_doors)
        self.assertEqual(self._groups(refused), self.office_doors)
        self.assertEqual(len(self._refusals(refused)), 1)

        self._minute()

        self.assertEqual(self._groups(refused), self.store_doors)

    def test_a_refusal_is_not_repeated_when_the_person_is_saved(self):
        """The employee is saved at every entry and exit; the change waits on.

        It is told again when somebody changes what is waiting.
        """
        person = self._person()
        person.current_version_id.department_id = self.store
        self._minute_that_refuses(person)
        self.assertEqual(len(self._refusals(person)), 1)

        def save(record, minutes, **values):
            moment = self.env.cr.now() + timedelta(minutes=minutes)
            with patch.object(self.env.cr, "_now", moment):
                record.write(values)
                self.env.flush_all()
            self.assertEqual(record.write_date, moment)
            return moment + timedelta(minutes=1)

        later = save(person, 10, barcode="9203001")
        self._minute_that_refuses(person, later)
        self.assertEqual(len(self._refusals(person)), 1)

        later = save(person.current_version_id, 20, job_title="Senior")
        self._minute_that_refuses(person, later)
        self.assertEqual(len(self._refusals(person)), 2)

    def test_the_refusal_is_whole_in_the_language_of_the_company(self):
        """It speaks of a move to a department, not of a start and an end."""

        class Translated(dict):
            def get(self, source, default=None):
                return "[bg] %s" % source

        self.env["res.lang"]._activate_lang("bg_BG")
        self.env.company.partner_id.lang = "bg_BG"
        self.store.with_context(lang="bg_BG").name = "Sklad"
        moved, left = self._person("Moved"), self._person("Left")
        moved.current_version_id.department_id = self.store
        left.current_version_id.department_id = False
        refuse = patch.object(
            type(self.env["hr.rfid.access.group.employee.rel"]),
            "unlink",
            # pylint: disable=translation-required
            side_effect=ValidationError("The schedules of the doors differ"),
        )

        with (
            refuse,
            patch.dict(
                code_translations.python_translations,
                {("hr_rfid", "bg_BG"): Translated()},
            ),
            self.assertLogs("odoo.addons.hr_rfid.models.each_by_itself", "WARNING"),
        ):
            self._minute()

        self.assertEqual(
            html2plaintext(self._refusals(moved).body),
            '[bg] The access groups were not changed for the department "Sklad": '
            "The schedules of the doors differ\n"
            "The old ones stay; it is tried again every minute.",
        )
        self.assertEqual(
            html2plaintext(self._refusals(left).body),
            "[bg] The access groups were not taken away with the department: "
            "The schedules of the doors differ\n"
            "The old ones stay; it is tried again every minute.",
        )

    def _upgrade(self, people):
        """The column is new: core fills it for everybody (_auto_init)."""
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_employee SET hr_rfid_access_department_id = NULL WHERE id IN %s",
            [tuple(people.ids)],
        )
        self.env.invalidate_all()
        field = people._fields["hr_rfid_access_department_id"]
        self.env.add_to_compute(field, self.env["hr.employee"].browse(people.ids))
        self.env.flush_all()
        self.env.invalidate_all()

    def test_an_upgrade_changes_nobodys_access(self):
        """What was arranged by hand stands, for the archived ones too.

        Also where a planned change came before the upgrade and the access
        never followed it: that one is checked by hand.
        """
        by_hand, archived, moved_before, nowhere = (
            self._person(name) for name in ("By Hand", "Archived", "Before", "Nowhere")
        )
        for person in by_hand | archived:
            person.remove_acc_gr(self.office_doors)
            # Not one of the groups the department allows.
            self.env["hr.rfid.access.group.employee.rel"].create(
                {"access_group_id": self.canteen.id, "employee_id": person.id}
            )
        self.office.with_context(
            no_hardware_commands=True
        ).hr_rfid_allowed_access_groups = self.office_doors
        archived.active = False
        moved_before.current_version_id.department_id = self.store
        nowhere.current_version_id.department_id = False
        people = by_hand | archived | moved_before | nowhere

        self._upgrade(people)
        self._minute()

        self.assertFalse(archived.active)
        self.assertEqual(self._groups(by_hand), self.canteen)
        self.assertEqual(self._groups(archived), self.canteen)
        self.assertEqual(self._groups(moved_before), self.office_doors)
        self.assertEqual(self._groups(nowhere), self.office_doors)

    def test_a_change_planned_before_the_upgrade_is_followed_after_it(self):
        person = self._person()
        self._planned(person, department_id=self.store.id)

        self._upgrade(person)
        self._the_day_comes()

        self.assertEqual(self._groups(person), self.store_doors)

    def test_an_archived_person_moves_when_they_are_back(self):
        """Core switches nobody who is archived; the day passes them by. Once
        they are back they are switched at once, not at its next daily job."""
        person = self._person()
        self._planned(person, department_id=self.store.id)
        person.active = False

        self._the_day_comes()
        self.assertEqual(self._groups(person), self.office_doors)

        with freeze_time(self.the_day):
            person.active = True
        self.assertEqual(person.department_id, self.store)
        self.assertEqual(self._groups(person), self.store_doors)

    def test_with_no_version_in_force_nothing_is_taken(self):
        """NEGATIVE: whose department is not known did not leave it."""
        person = self._person()
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE hr_employee SET current_version_id = NULL WHERE id = %s",
            [person.id],
        )
        self.env.invalidate_all()

        self._minute()

        self.assertEqual(self._groups(person), self.office_doors)
