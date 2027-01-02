# Copyright 2024 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import logging
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.hr_rfid.tests.common import RFIDAppCase
from odoo.addons.hr_rfid.tests.hardware import one_door

_logger = logging.getLogger(__name__)


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_access_group')
class TestAccessGroupBasic(RFIDAppCase):
    """Test basic access group CRUD operations."""

    def test_create_access_group(self):
        """Test creating a basic access group."""
        ag = self.env['hr.rfid.access.group'].create({
            'name': 'New Test AG',
            'company_id': self.test_company_id,
        })
        self.assertTrue(ag.id, 'Access group should be created')
        self.assertEqual(ag.name, 'New Test AG')

    def test_a_long_name_is_kept_whole(self):
        """Two groups that differ at the end must not read the same."""
        names = ['Office building, main entrance, floor %s' % floor for floor in (1, 2)]
        groups = self.env['hr.rfid.access.group'].create([
            {'name': name, 'company_id': self.test_company_id} for name in names])
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(groups.mapped('name'), names)

    def test_access_group_company_isolation(self):
        """Test access groups belong to specific company."""
        self.assertEqual(self.test_ag_employee_1.company_id.id,
                         self.test_company_id,
                         'AG should belong to test company')

    def test_access_group_delay_default(self):
        """Test delay_between_events defaults to 0."""
        self.assertEqual(self.test_ag_employee_1.delay_between_events, 0,
                         'Default delay should be 0')

    def test_access_group_set_delay(self):
        """Test setting delay_between_events."""
        self.test_ag_employee_1.delay_between_events = 60
        self.assertEqual(self.test_ag_employee_1.delay_between_events, 60,
                         'Delay should be set to 60')

    def test_access_group_unlink(self):
        """Test deleting an access group."""
        ag = self.env['hr.rfid.access.group'].create({
            'name': 'Temp AG',
            'company_id': self.test_company_id,
        })
        ag_id = ag.id
        ag.unlink()
        self.assertFalse(
            self.env['hr.rfid.access.group'].search([('id', '=', ag_id)]),
            'AG should be deleted')

    def test_delay_zero_means_disabled(self):
        """delay_between_events=0 must disable the anti-passback window.

        The field's help promises 'Set to 0 to disable this feature'.
        Regression guard: a granted event in the same second used to match
        (event_time >= now() - 0) and deny legitimate rapid swipes.
        """
        ctrl = self.env['hr.rfid.ctrl'].create({
            'name': 'Delay Probe Ctrl',
            'ctrl_id': 97,
            'webstack_id': self.test_webstack_10_3_id.id,
        })
        door = self.env['hr.rfid.door'].create({
            'name': 'Delay Probe Door',
            'number': 9701,
            'controller_id': ctrl.id,
            'company_id': self.test_company_id,
        })
        reader = self.env['hr.rfid.reader'].create({
            'name': 'R1',
            'number': 1,
            'reader_type': '0',
            'controller_id': ctrl.id,
            'door_id': door.id,
        })
        ag = self.test_ag_employee_1
        ag.add_doors(door)
        # Granted event "right now" - the worst case for the 0-delay window.
        self.env['hr.rfid.event.user'].create({
            'employee_id': self.test_employee_id.id,
            'door_id': door.id,
            'reader_id': reader.id,
            'event_action': '1',
            'event_time': fields.Datetime.now(),
            'ctrl_addr': ctrl.ctrl_id,
        })

        ag.delay_between_events = 0
        self.assertFalse(
            ag._calc_last_user_event_in_ag(employee_id=self.test_employee_id),
            'With delay 0 the feature is disabled - nothing may block access')

        ag.delay_between_events = 60
        self.assertTrue(
            ag._calc_last_user_event_in_ag(employee_id=self.test_employee_id),
            'With delay 60 the same-second granted event must be found')


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_access_group')
class TestAccessGroupInheritance(RFIDAppCase):
    """Test access group inheritance and circular reference detection."""

    def test_simple_inheritance(self):
        """Test basic parent→child inheritance."""
        parent_ag = self.env['hr.rfid.access.group'].create({
            'name': 'Parent AG',
            'company_id': self.test_company_id,
        })
        child_ag = self.env['hr.rfid.access.group'].create({
            'name': 'Child AG',
            'company_id': self.test_company_id,
            'inherited_ids': [(4, parent_ag.id)],
        })
        self.assertIn(parent_ag, child_ag.inherited_ids,
                      'Parent should be in inherited_ids')

    def test_circular_reference_raises(self):
        """Test circular inheritance raises ValidationError."""
        ag1 = self.env['hr.rfid.access.group'].create({
            'name': 'AG Circular 1',
            'company_id': self.test_company_id,
        })
        ag2 = self.env['hr.rfid.access.group'].create({
            'name': 'AG Circular 2',
            'company_id': self.test_company_id,
            'inherited_ids': [(4, ag1.id)],
        })
        with self.assertRaises(ValidationError):
            ag1.write({'inherited_ids': [(4, ag2.id)]})

    def test_deep_circular_reference_raises(self):
        """Test deep circular inheritance (A→B→C→A) raises ValidationError."""
        ag_a = self.env['hr.rfid.access.group'].create({
            'name': 'AG A',
            'company_id': self.test_company_id,
        })
        ag_b = self.env['hr.rfid.access.group'].create({
            'name': 'AG B',
            'company_id': self.test_company_id,
            'inherited_ids': [(4, ag_a.id)],
        })
        ag_c = self.env['hr.rfid.access.group'].create({
            'name': 'AG C',
            'company_id': self.test_company_id,
            'inherited_ids': [(4, ag_b.id)],
        })
        with self.assertRaises(ValidationError):
            ag_a.write({'inherited_ids': [(4, ag_c.id)]})


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_access_group')
class TestAccessGroupEmployeeRel(RFIDAppCase):
    """Test access group ↔ employee relationships."""

    def test_create_employee_rel(self):
        """Test creating employee ↔ AG relationship."""
        rel = self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.test_ag_employee_1.id,
            'employee_id': self.test_employee_id.id,
        })
        self.assertTrue(rel.id, 'Employee AG rel should be created')

    def test_employee_rel_future_activation(self):
        """Test employee rel with future activation date."""
        rel = self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.test_ag_employee_1.id,
            'employee_id': self.test_employee_id.id,
            'activate_on': fields.Datetime.now() + relativedelta(hours=1),
        })
        self.assertTrue(rel.activate_on > fields.Datetime.now(),
                        'Activation should be in the future')

    def test_employee_rel_expired(self):
        """Test employee rel with past expiration."""
        rel = self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.test_ag_employee_1.id,
            'employee_id': self.test_employee_id.id,
            'activate_on': fields.Datetime.now() - relativedelta(hours=2),
            'expiration': fields.Datetime.now() - relativedelta(hours=1),
        })
        self.assertTrue(rel.expiration < fields.Datetime.now(),
                        'Expiration should be in the past')

    def test_employee_rel_visits_counting(self):
        """Test visits counting on employee AG relationship."""
        rel = self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.test_ag_employee_1.id,
            'employee_id': self.test_employee_id.id,
            'visits_counting': True,
            'permitted_visits': 5,
        })
        self.assertTrue(rel.visits_counting, 'Visits counting should be enabled')
        self.assertEqual(rel.permitted_visits, 5, 'Permitted visits should be 5')
        self.assertEqual(rel.visits_counter, 0, 'Visits counter should start at 0')

    def test_employee_ag_must_be_in_department_allowed(self):
        """Test AG must be in department's allowed access groups."""
        # Create AG not in department's allowed list
        other_ag = self.env['hr.rfid.access.group'].create({
            'name': 'Not Allowed AG',
            'company_id': self.test_company_id,
        })
        with self.assertRaises(ValidationError):
            self.env['hr.rfid.access.group.employee.rel'].create({
                'access_group_id': other_ag.id,
                'employee_id': self.test_employee_id.id,
            })


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_access_group')
class TestAccessGroupContactRel(RFIDAppCase):
    """Test access group ↔ contact relationships."""

    def test_create_contact_rel(self):
        """Test creating contact ↔ AG relationship."""
        # test_partner_ag_rel already exists from setUpClass
        self.assertEqual(self.test_partner_ag_rel.contact_id.id,
                         self.test_partner.id)
        self.assertEqual(self.test_partner_ag_rel.access_group_id.id,
                         self.test_ag_partner_1.id)

    def test_contact_rel_with_different_ag(self):
        """Test creating contact rel with a different access group."""
        new_ag = self.env['hr.rfid.access.group'].create({
            'name': 'Different AG for Contact',
            'company_id': self.test_company_id,
        })
        rel = self.env['hr.rfid.access.group.contact.rel'].create({
            'access_group_id': new_ag.id,
            'contact_id': self.test_partner.id,
        })
        self.assertTrue(rel.id, 'Contact rel with different AG should be created')

    def test_contact_rel_visits_counting(self):
        """Test visits counting on contact AG relationship."""
        new_ag = self.env['hr.rfid.access.group'].create({
            'name': 'Visits AG',
            'company_id': self.test_company_id,
        })
        rel = self.env['hr.rfid.access.group.contact.rel'].create({
            'access_group_id': new_ag.id,
            'contact_id': self.test_partner.id,
            'visits_counting': True,
            'permitted_visits': 3,
        })
        self.assertTrue(rel.visits_counting)
        self.assertEqual(rel.permitted_visits, 3)


@tagged('post_install', '-at_install', 'rfid', 'rfid_access_group', 'rfid_access_expiration')
class TestATemporaryAccessStaysTemporary(TransactionCase):
    """An access given until a date ends on that date, unless somebody who
    chooses the date says otherwise."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.until = fields.Datetime.now() + relativedelta(days=7)
        cls.later = cls.until + relativedelta(days=7)
        cls.group = cls.env['hr.rfid.access.group'].create({'name': 'Office doors'})
        cls.office, cls.store = cls.env['hr.department'].create([{
            'name': name,
            'hr_rfid_allowed_access_groups': [Command.set(cls.group.ids)],
            'hr_rfid_default_access_group': cls.group.id,
        } for name in ('Office', 'Store')])
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Season Worker',
            'department_id': cls.office.id,
            'hr_rfid_access_group_ids': [Command.create({
                'access_group_id': cls.group.id,
                'expiration': cls.until,
            })],
        })
        cls.contact = cls.env['res.partner'].create({
            'name': 'Visitor',
            'hr_rfid_access_group_ids': [Command.create({
                'access_group_id': cls.group.id,
                'expiration': cls.until,
            })],
        })

    def _ends(self, person):
        self.assertEqual(len(person.hr_rfid_access_group_ids), 1)
        return person.hr_rfid_access_group_ids.expiration

    def test_a_person_created_with_an_end_date_keeps_it(self):
        """The default group of the department is the one already given."""
        self.assertEqual(self._ends(self.employee), self.until)

    def test_a_person_who_changes_department_keeps_the_end_date(self):
        self.employee.department_id = self.store

        self.assertEqual(self._ends(self.employee), self.until)

    def test_a_change_of_department_says_that_the_access_has_expired(self):
        """The past date stays, so the new department lets them in nowhere."""
        def notes():
            return self.employee.message_ids.filtered(
                lambda note: 'has expired' in (note.body or ''))

        self.employee.department_id = self.store
        self.assertFalse(notes(), 'The access is still valid')

        self.employee.hr_rfid_access_group_ids.expiration = (
            fields.Datetime.now() - relativedelta(days=1))
        self.employee.department_id = self.office
        self.assertEqual(len(notes()), 1)
        self.assertIn(self.group.name, notes().body)

        self.employee.name = 'Another name'
        self.assertEqual(len(notes()), 1, 'Told at the change of department only')

    def _applied_to_everyone(self):
        return self.env['hr.department.def.acc.gr'].create({
            'dep_id': self.office.id,
            'def_acc_gr': self.group.id,
        }).change_and_apply_def_acc_gr()

    def test_the_default_group_applied_to_all_makes_nobody_permanent(self):
        self._applied_to_everyone()

        self.assertEqual(self._ends(self.employee), self.until)

    def test_an_access_changed_to_a_group_with_the_same_door_is_refused(self):
        door = one_door(self.env, 'In both', 7179, 11)[0]
        both = self.env['hr.rfid.access.group'].create([{'name': 'One'}, {'name': 'Two'}])
        for group in both:
            group.add_doors(door)
        self.office.hr_rfid_allowed_access_groups |= both
        self.env['ir.config_parameter'].set_bool('hr_rfid.raise_if_duplicate_doors', True)
        for person in (self.employee, self.contact):
            person.add_acc_gr(both[0])
            with self.assertRaises(ValidationError):
                person.hr_rfid_access_group_ids.filtered(
                    lambda rel: rel.access_group_id == self.group).access_group_id = both[1]

    def test_an_access_ends_also_when_it_could_not_be_given_any_more(self):
        """Two other groups of the person hold one door, from the time that was
        allowed: no reason to let them in through this one for ever."""
        door = one_door(self.env, 'Ends anyway', 7177, 9)[0]
        twice = one_door(self.env, 'Held twice', 7178, 10)[0]
        self.group.add_doors(door)
        others = self.env['hr.rfid.access.group'].create([{'name': 'One'}, {'name': 'Two'}])
        self.office.hr_rfid_allowed_access_groups |= others
        settings = self.env['ir.config_parameter']
        settings.set_bool('hr_rfid.raise_if_duplicate_doors', False)
        for other in others:
            other.add_doors(twice)
        self.employee.add_acc_gr(others)
        self.contact.add_acc_gr(others)
        settings.set_bool('hr_rfid.raise_if_duplicate_doors', True)
        cards = self.env['hr.rfid.card'].create([
            {'number': '0717700001', 'employee_id': self.employee.id},
            {'number': '0717700002', 'contact_id': self.contact.id}])
        for card in cards:
            self.assertEqual(card.door_ids, door | twice)

        with freeze_time(self.until + relativedelta(minutes=1)):
            self.env['hr.rfid.access.group.employee.rel']._check_expirations()
            self.env['hr.rfid.access.group.contact.rel']._check_expirations()

        for card in cards:
            self.assertEqual(card.door_ids, twice)

    def test_the_default_group_applied_to_all_names_those_still_without_access(self):
        """Their past date stays, so the button lets them in no more than before."""
        self.assertFalse(self._applied_to_everyone(), 'Everybody has access')
        past = fields.Datetime.now() - relativedelta(days=1)
        self.employee.hr_rfid_access_group_ids.expiration = past
        colleague = self.env['hr.employee'].create({
            'name': 'Colleague', 'department_id': self.office.id})
        self.assertFalse(self._ends(colleague))

        told = self._applied_to_everyone()

        self.assertEqual(self._ends(self.employee), past)
        self.assertEqual(told['tag'], 'display_notification')
        self.assertIn('Season Worker', told['params']['message'])
        self.assertIn('Mass Add/Remove', told['params']['message'])
        self.assertNotIn('Colleague', told['params']['message'])
        self.assertEqual(told['params']['next'], {'type': 'ir.actions.act_window_close'})

    def test_a_person_with_a_newer_access_to_the_group_is_not_named(self):
        now = fields.Datetime.now()
        self.employee.hr_rfid_access_group_ids.write({
            'activate_on': now - relativedelta(days=9),
            'expiration': now - relativedelta(days=8),
        })
        self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.group.id,
            'employee_id': self.employee.id,
        })

        self.assertFalse(self._applied_to_everyone())

    def test_the_group_added_with_no_date_keeps_the_date(self):
        for person in (self.employee, self.contact):
            with self.subTest(person=person.name):
                person.add_acc_gr(self.group)

                self.assertEqual(self._ends(person), self.until)

    def _bulk(self, person, expiration):
        """The bulk change on the screen; an empty date there means for good."""
        if person == self.employee:
            wizard = self.env['hr.department.mass.wiz'].create({
                'dep_id': self.office.id,
                'acc_gr_ids': [Command.set(self.group.ids)],
                'expiration': expiration,
            })
        else:
            wizard = self.env['res.partner.mass.wiz'].create({
                'partner_ids': [Command.set(person.ids)],
                'acc_gr_ids': [Command.set(self.group.ids)],
                'expiration': expiration,
            })
        wizard.add_acc_grs()

    def test_the_bulk_change_sets_the_date_chosen_there(self):
        for person in (self.employee, self.contact):
            with self.subTest(person=person.name):
                self._bulk(person, self.later)
                self.assertEqual(self._ends(person), self.later)

                self._bulk(person, False)
                self.assertFalse(self._ends(person), 'Left empty: permanent')

    def test_a_group_given_for_the_first_time(self):
        for person in (self.employee, self.contact):
            with self.subTest(person=person.name):
                for given, expected in ((None, False), (False, False), (self.later, self.later)):
                    person.hr_rfid_access_group_ids.unlink()
                    person.add_acc_gr(self.group, given)
                    self.assertEqual(self._ends(person), expected)


@tagged('post_install', '-at_install', 'rfid', 'rfid_access_group', 'rfid_access_one_by_one')
class TestOneAccessDoesNotHoldTheOthers(TransactionCase):
    """An access that has ended is taken away, whatever happens to another one."""

    LOGGER = 'odoo.addons.hr_rfid.models.each_by_itself'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.now = fields.Datetime.now()
        cls.moment = cls.now + relativedelta(hours=1)
        cls.door = one_door(cls.env, 'Hall', 7172, 5)[0]
        cls.group = cls.env['hr.rfid.access.group'].create({'name': 'Hall'})
        cls.group.add_doors(cls.door)
        cls.office = cls.env['hr.department'].create({
            'name': 'Office',
            'hr_rfid_allowed_access_groups': [Command.set(cls.group.ids)],
        })

    def _person(self, model, number, **access):
        """A person with a card and an access that begins or ends in an hour."""
        person = self.env[model].create({
            'name': 'Person %d' % number,
            **({'department_id': self.office.id} if model == 'hr.employee' else {}),
            'hr_rfid_access_group_ids': [Command.create({
                'access_group_id': self.group.id,
                'activate_on': self.now - relativedelta(days=1),
                **access,
            })],
            'hr_rfid_card_ids': [Command.create({'number': '07172%05d' % number})],
        })
        return person

    def _check(self, moment=None, **context):
        with freeze_time(moment or self.moment + relativedelta(minutes=1)):
            self.env['hr.rfid.card'].with_context(**context).do_cron_jobs()
        self.env.invalidate_all()

    def _opens(self, person):
        self.assertTrue(person.hr_rfid_access_group_ids.state)
        self.assertEqual(person.hr_rfid_card_ids.door_rel_ids.door_id, self.door)

    def _opens_nothing(self, person):
        self.assertFalse(person.hr_rfid_access_group_ids.state)
        self.assertFalse(person.hr_rfid_card_ids.door_rel_ids)

    def _refusing(self, bad, error):
        """No door can be given to the card of this person."""
        rels = type(self.env['hr.rfid.card.door.rel'])
        original = rels.update_card_rels

        def update_card_rels(rel, card, *args):
            if card in bad.hr_rfid_card_ids:
                raise error
            return original(rel, card, *args)

        return patch.object(rels, 'update_card_rels', update_card_rels)

    def test_one_refused_beginning_stops_no_end_and_no_other_beginning(self):
        for model in ('res.partner', 'hr.employee'):
            with self.subTest(model=model):
                bad = self._person(model, 1, activate_on=self.moment)
                over = self._person(model, 2, expiration=self.moment)
                begins = self._person(model, 3, activate_on=self.moment)
                goes_on = self._person(model, 4)
                self._opens(over)
                self._opens_nothing(begins)

                for _minute in range(2):
                    with (
                        self._refusing(bad, ValidationError('The number is in use')),
                        self.assertLogs(self.LOGGER, 'WARNING') as log,
                    ):
                        self._check()

                self._opens_nothing(over)
                self._opens(begins)
                self._opens(goes_on)
                self._opens_nothing(bad)
                self.assertIn(str(bad.hr_rfid_access_group_ids.id), log.output[0])
                notes = bad.message_ids.filtered(lambda note: 'in use' in (note.body or ''))
                self.assertEqual(len(notes), 1, 'Told on the person, once')
                self.assertIn('Hall', notes.body)

                self._check()
                self._opens(bad)
                (bad | over | begins | goes_on).hr_rfid_card_ids.unlink()

    def test_what_ends_goes_before_what_begins(self):
        """The visitor who begins takes over what the one who ends leaves."""
        begins = self._person('res.partner', 1, activate_on=self.moment)
        over = self._person('res.partner', 2, expiration=self.moment)
        done = []
        rels = type(over.hr_rfid_access_group_ids)
        original = rels._compute_state

        def _compute_state(rel):
            done.append(rel.contact_id.name)
            return original(rel)

        with patch.object(rels, '_compute_state', _compute_state):
            self._check()

        self.assertEqual(done, [over.name, begins.name])

    def test_an_access_with_its_visits_used_up_is_not_tried_every_minute(self):
        used = self._person('res.partner', 1, visits_counting=True, permitted_visits=1)
        used.hr_rfid_access_group_ids.visits_counter = 1
        self._opens_nothing(used)

        with patch.object(type(used.hr_rfid_access_group_ids), '_compute_state') as tried:
            self._check()

        tried.assert_not_called()

    def test_a_step_that_breaks_does_not_stop_the_next_ones(self):
        over = self._person('hr.employee', 1, expiration=self.moment)
        cards, webstacks = type(self.env['hr.rfid.card']), type(self.env['hr.rfid.webstack'])

        def breaks(model):
            model.env.cr.execute('SELECT 1/0', log_exceptions=False)

        with (
            patch.object(cards, '_update_cards', breaks),
            patch.object(webstacks, '_notify_inactive') as notified,
            self.assertLogs('odoo.addons.hr_rfid.models.hr_rfid_card', 'ERROR') as log,
        ):
            self._check()

        self.assertIn('division by zero', log.output[0])
        self._opens_nothing(over)
        notified.assert_called_once()

    def test_in_the_scheduled_run_only_the_step_that_breaks_is_undone(self):
        person = self._person('hr.employee', 1, expiration=self.moment)
        order = []
        cards = type(self.env['hr.rfid.card'])

        def breaks(model):
            order.append('cards')
            raise RuntimeError('broken')

        with (
            patch.object(cards, '_update_cards', breaks),
            patch.object(self.env.cr, 'rollback', lambda: order.append('undone')),
            patch.object(
                type(self.env['ir.cron']), '_commit_progress',
                lambda cron, processed=0, **kwargs: order.append('saved')),
            self.assertLogs('odoo.addons.hr_rfid.models.hr_rfid_card', 'ERROR'),
        ):
            self._check(cron_id=1)

        # The access of the employee, then each of the four steps that went well.
        self.assertEqual(order, ['cards', 'undone'] + ['saved'] * 5)
        self._opens_nothing(person)
