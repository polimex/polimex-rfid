# Copyright 2024 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import logging
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

from dateutil.relativedelta import relativedelta
from freezegun import freeze_time
from lxml import etree
from psycopg2.errors import SerializationFailure

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.sql_db import db_connect
from odoo.tests import Form, TransactionCase, tagged

from odoo.addons.hr_rfid.models.each_by_itself import each_by_itself
from odoo.addons.hr_rfid.tests.common import RFIDAppCase, read_english
from odoo.addons.hr_rfid.tests.hardware import one_door, run_post_migration

_logger = logging.getLogger(__name__)


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_card')
class TestCardCreation(RFIDAppCase):
    """Test card creation with various formats and ownership rules."""

    def test_create_card_w34_format(self):
        """Test creating a card with Wiegand 34 bit format."""
        card = self.env['hr.rfid.card'].create({
            'number': '9999988888',
            'card_input_type': 'w34',
            'employee_id': self.test_employee_id.id,
            'company_id': self.test_company_id,
        })
        self.assertEqual(card.internal_number, '9999988888',
                         'W34 card internal number should match input')
        self.assertTrue(card.id, 'Card should be created successfully')

    def test_create_card_w34s_format(self):
        """Test creating a card with Wiegand 34 swapped format."""
        card = self.env['hr.rfid.card'].create({
            'number': '2760500060',
            'card_input_type': 'w34s',
            'employee_id': self.test_employee_id.id,
            'company_id': self.test_company_id,
        })
        self.assertEqual(card.internal_number, '4212158204',
                         'W34s internal_number should be swapped')

    def test_card_name_from_reference(self):
        """Test card name defaults to card_reference when set."""
        self.assertEqual(self.test_card_employee.name, 'Badge 77',
                         'Card name should use card_reference')

    def test_card_name_from_number(self):
        """Test card name falls back to number when no reference."""
        card = self.env['hr.rfid.card'].create({
            'number': '5555566666',
            'card_input_type': 'w34',
            'employee_id': self.test_employee_2_id.id,
            'company_id': self.test_company_id,
        })
        self.assertEqual(card.name, '5555566666',
                         'Card name should fall back to number')

    def test_duplicate_card_number_same_company_raises(self):
        """Test that duplicate card number in same company raises error."""
        with self.assertRaises(Exception):
            self.env['hr.rfid.card'].create({
                'number': '7734512345',  # Same as test_card_employee
                'card_input_type': 'w34',
                'employee_id': self.test_employee_2_id.id,
                'company_id': self.test_company_id,
            })

    def test_card_number_padding(self):
        """Test that short card numbers are padded with leading zeros."""
        card = self.env['hr.rfid.card'].create({
            'number': '12345',  # 5 digits
            'card_input_type': 'w34',
            'employee_id': self.test_employee_2_id.id,
            'company_id': self.test_company_id,
        })
        self.assertEqual(len(card.number), 10,
                         'Card number should be padded to 10 digits')
        self.assertEqual(card.number, '0000012345',
                         'Card number should be left-padded with zeros')

    def test_card_number_digits_only(self):
        """Test that non-numeric card number raises ValidationError."""
        with self.assertRaises(ValidationError):
            self.env['hr.rfid.card'].create({
                'number': '12345ABCDE',
                'card_input_type': 'w34',
                'employee_id': self.test_employee_2_id.id,
                'company_id': self.test_company_id,
            })

    def test_card_both_employee_and_contact_raises(self):
        """Test that setting both employee and contact raises error."""
        with self.assertRaises(Exception):
            self.env['hr.rfid.card'].create({
                'number': '7777788888',
                'card_input_type': 'w34',
                'employee_id': self.test_employee_id.id,
                'contact_id': self.test_partner.id,
                'company_id': self.test_company_id,
            })


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_card')
class TestCardActivation(RFIDAppCase):
    """Test card activation/deactivation with time windows."""

    def test_card_ready_no_dates(self):
        """Test card_ready() returns True when no activation dates set."""
        self.assertTrue(self.test_card_employee.card_ready(),
                        'Card without dates should be ready')

    def test_card_ready_active_window(self):
        """Test card_ready() within valid activation window."""
        self.test_card_employee.write({
            'activate_on': fields.Datetime.now() - relativedelta(hours=1),
            'deactivate_on': fields.Datetime.now() + relativedelta(hours=1),
        })
        self.assertTrue(self.test_card_employee.card_ready(),
                        'Card within active window should be ready')

    def test_card_not_ready_future_activation(self):
        """Test card_ready() returns False before activation date."""
        self.test_card_employee.write({
            'activate_on': fields.Datetime.now() + relativedelta(hours=1),
        })
        self.assertFalse(self.test_card_employee.card_ready(),
                         'Card with future activation should not be ready')

    def test_card_not_ready_past_deactivation(self):
        """Test card_ready() returns False after deactivation date."""
        self.test_card_employee.write({
            'activate_on': fields.Datetime.now() - relativedelta(hours=2),
            'deactivate_on': fields.Datetime.now() - relativedelta(hours=1),
        })
        self.assertFalse(self.test_card_employee.card_ready(),
                         'Card past deactivation should not be ready')

    def test_card_door_compatible(self):
        """Test card door compatibility check based on card type."""
        # test_card_employee uses default card type, should be compatible with default door type
        self.assertTrue(self.test_card_employee.card_type,
                        'Card should have a card type')


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_card')
class TestCardOwnerChange(RFIDAppCase):
    """Test card ownership changes and their effects."""

    def test_card_employee_assignment(self):
        """Test card is properly assigned to employee."""
        self.assertEqual(self.test_card_employee.employee_id.id,
                         self.test_employee_id.id,
                         'Card should be assigned to correct employee')

    def test_card_contact_assignment(self):
        """Test card is properly assigned to contact."""
        self.assertEqual(self.test_card_partner.contact_id.id,
                         self.test_partner.id,
                         'Card should be assigned to correct contact')

    def test_card_pin_code_from_owner(self):
        """Test card PIN code is computed from owner."""
        self.test_employee_id.hr_rfid_pin_code = '1234'
        self.test_card_employee.invalidate_recordset()
        self.assertEqual(self.test_card_employee.pin_code, '1234',
                         'Card PIN should match employee PIN')

    def test_card_internal_number_w34(self):
        """Test internal number calculation for w34 format."""
        self.assertEqual(self.test_card_partner.internal_number, '0077312345',
                         'W34 internal number should equal card number')


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_card')
class TestPlateNumberEntry(RFIDAppCase):
    """Номерът на табелата трябва да е равен на това, което камерата ще
    разпознае - иначе събитието никога не намира картата.

    Правилото на собственика (2026-08-16): "определено гръмко казваме че има
    непозволен символ който не може да конвертираме. ако можем да
    конвертираме просто го конвертираме и не казваме нищо."
    """

    def _plate(self, number):
        return self.env['hr.rfid.card'].create({
            'number': number,
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_8').id,
            'employee_id': self.test_employee_id.id,
            'company_id': self.test_company_id,
        })

    def test_convertible_input_is_fixed_without_a_word(self):
        """Кирилски двойници, малки букви и разделители се поправят тихо -
        операторът пише каквото вижда на табелата, системата пази каквото
        камерата ще прати."""
        card = self._plate('св 5803-см')
        self.assertEqual(card.number, 'CB5803CM')

    def test_junk_is_refused_out_loud_naming_the_character(self):
        """Символ без съответствие на табела не се изтрива тихо - до днес
        'CB5803§M' ставаше 'CB5803M' без думичка и записът пазеше номер,
        който не е номерът."""
        from odoo.exceptions import UserError
        with self.assertRaises(UserError) as caught:
            self._plate('CB5803§M')
        self.assertIn('§', str(caught.exception),
                      'отказът не назовава непозволения символ')

    def test_the_round_trip_is_the_point(self):
        """Въведеното с двойници се намира от събитието на камерата -
        търсенето, което обработката на разпознаване прави."""
        card = self._plate('рв4181кс')
        found = self.env['hr.rfid.card'].with_context(
            active_test=False).search([
                ('number', '=', 'PB4181KC'),
                ('company_id', '=', self.test_company_id),
            ])
        self.assertEqual(found, card,
                         'камерното събитие няма да намери тази табела')

    def test_ordinary_cards_keep_their_own_rules(self):
        card = self.env['hr.rfid.card'].create({
            'number': '12345',
            'employee_id': self.test_employee_id.id,
            'company_id': self.test_company_id,
        })
        self.assertEqual(card.number, '0000012345',
                         'обикновената карта губи водещите си нули')


class CardsAndTheClock(TransactionCase):
    """One door, one visitor with access to it, and the check of every minute."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        read_english(cls.env)
        # In another company's cards nothing is due while these tests run.
        cls.env['hr.rfid.card'].with_context(active_test=False).search([]).unlink()
        cls.now = fields.Datetime.now()
        cls.door = one_door(cls.env, 'Hall', 7171, 5)[0]
        cls.group = cls.env['hr.rfid.access.group'].create({'name': 'Hall'})
        cls.group.add_doors(cls.door)
        cls.visitor = cls.env['res.partner'].create({'name': 'Visitor'})
        cls.env['hr.rfid.access.group.contact.rel'].create({
            'access_group_id': cls.group.id,
            'contact_id': cls.visitor.id,
            'activate_on': cls.now - timedelta(days=30),
        })

    @classmethod
    def _card(cls, number, **values):
        return cls.env['hr.rfid.card'].create({
            'number': '07171%05d' % number,
            'contact_id': cls.visitor.id,
            **values,
        })

    def _waiting_card(self, number, start, **values):
        """Switched off until its start, as the form saves it."""
        return self._card(number, active=False, activate_on=start, **values)

    def _minute(self, moment=None):
        with freeze_time(moment or self.now):
            self.env['hr.rfid.card']._update_cards()
        self.env.invalidate_all()

    def _sent(self, card):
        """The rights the controller of the door is told for this card, in order."""
        return self.env['hr.rfid.command'].search([
            ('controller_id', '=', self.door.controller_id.id),
            ('cmd', '=', 'D1'),
            ('card_number', '=', card.internal_number),
        ], order='id').mapped('rights_data')

    def _works(self, card):
        self.assertTrue(card.active)
        self.assertEqual(card.door_rel_ids.door_id, self.door)
        self.assertEqual(self._sent(card)[-1:], ['3'], 'Both readers let it through')

    def _does_not_work(self, card):
        self.assertFalse(card.active)
        self.assertFalse(card.door_rel_ids)
        self.assertIn(self._sent(card)[-1:], ([], ['0']))


@tagged('post_install', '-at_install', 'rfid', 'rfid_card', 'rfid_card_form')
class TestACardOnItsForm(CardsAndTheClock):
    """What the person issuing a card does on the screen."""

    def _new_on_the_form(self, start, end=False):
        form = Form(self.env['hr.rfid.card'])
        form.number = '0717100001'
        form.contact_id = self.visitor
        form.activate_on = start
        form.deactivate_on = end
        return form

    def test_a_card_that_begins_later_works_from_its_start(self):
        start = self.now + timedelta(hours=1)
        card = self._new_on_the_form(start).save()
        self._does_not_work(card)
        self.assertFalse(card.stopped_by, 'It waits, nobody stopped it')

        self._minute(start)

        self._works(card)

    def test_a_start_that_passes_before_the_save_is_no_stop(self):
        """Chosen at two minutes to nine for nine o'clock, saved a minute after."""
        start = self.now + timedelta(minutes=2)
        for end in (False, start + timedelta(days=1)):
            with self.subTest(end=end):
                form = self._new_on_the_form(start, end)
                with freeze_time(start + timedelta(minutes=1)):
                    card = form.save()

                    self.assertFalse(card.stopped_by)
                    self._works(card)
                card.unlink()

    def test_a_new_start_of_a_working_card_that_passes_before_the_save(self):
        card = self._card(1, deactivate_on=self.now + timedelta(days=1))
        start = self.now + timedelta(minutes=2)
        with Form(card) as form:
            form.activate_on = start
            with freeze_time(start):
                form.save()
                self.assertFalse(card.stopped_by)
                self._works(card)

    def test_a_working_card_given_a_later_start_waits_for_it(self):
        card = self._card(1)
        start = self.now + timedelta(hours=1)
        with Form(card) as form:
            form.activate_on = start
        self._does_not_work(card)

        self._minute(start)

        self._works(card)

    def test_a_stopped_card_given_a_new_start_is_to_be_used_again(self):
        card = self._card(1)
        card.active = False
        start = self.now + timedelta(hours=1)
        with Form(card) as form:
            form.activate_on = start
        self.assertFalse(card.stopped_by)

        self._minute(start)

        self._works(card)

    def test_a_new_card_without_a_start_works_at_once(self):
        """As the hint of the field says: leave empty for immediate activation."""
        card = self._new_on_the_form(False).save()

        self.assertFalse(card.stopped_by)
        self._works(card)
        self._minute(self.now + timedelta(minutes=1))
        self._works(card)

    def test_the_start_taken_away_from_a_card(self):
        """Working goes on working, waiting begins at once; stopped by hand and
        over stay as they are."""
        works = self._card(1)
        waits = self._waiting_card(2, self.now + timedelta(days=1))
        lost = self._card(3)
        lost.active = False
        over = self._card(4, deactivate_on=self.now - timedelta(hours=1))
        self._minute()
        self.assertFalse(over.active)
        for card in works | waits | lost | over:
            with Form(card) as form:
                form.activate_on = False
            self.assertFalse(card.activate_on)

        self.assertFalse((works | waits | over).filtered('stopped_by'))
        self._works(works)
        self._works(waits)
        self.assertEqual(lost.stopped_by, 'hand')
        self._does_not_work(lost)
        self._does_not_work(over)

    def test_a_card_says_why_it_was_stopped(self):
        card = self._card(1)
        with Form(card) as form:
            self.assertTrue(form._get_modifier('stopped_by', 'invisible'))
        card.active = False
        with Form(card) as form:
            self.assertFalse(form._get_modifier('stopped_by', 'invisible'))
            self.assertTrue(form._get_modifier('stopped_by', 'readonly'))
            self.assertEqual(form.stopped_by, 'hand')

    def test_the_number_corrected_does_not_switch_a_card_on(self):
        lost = self._card(1)
        lost.active = False
        over = self._card(2, deactivate_on=self.now + timedelta(hours=1))
        self._minute(self.now + timedelta(hours=2))
        works = self._card(3)
        for number, card in enumerate(lost | over | works, 11):
            with Form(card) as form:
                form.number = '07171%05d' % number
            self.assertEqual(card.number, '07171%05d' % number)

        self._minute(self.now + timedelta(hours=2))

        self._does_not_work(lost)
        self.assertEqual(lost.stopped_by, 'hand')
        self._does_not_work(over)
        self._works(works)

    def _prolonged_on_the_form(self, card):
        with Form(card) as form:
            form.activate_on = self.now
            form.activate_on = card.activate_on
            form.deactivate_on = self.now + timedelta(days=5)

    def test_a_card_whose_time_was_over_is_prolonged(self):
        """Also when its start was changed first and put back."""
        card = self._card(1, activate_on=self.now - timedelta(days=9),
                          deactivate_on=self.now - timedelta(hours=1))
        self._minute()
        self._does_not_work(card)

        self._prolonged_on_the_form(card)
        self.assertFalse(card.stopped_by)
        self._minute()

        self._works(card)

    def test_a_card_without_a_start_is_prolonged_too(self):
        """An empty start has always come, as the hint of the field says."""
        end = self.now - timedelta(hours=1)
        over, over_too, lost = (
            self._card(number, activate_on=False, deactivate_on=end) for number in (1, 2, 3))
        lost.active = False
        self._minute()
        for card in over | over_too | lost:
            self._does_not_work(card)

        self._prolonged_on_the_form(over)
        over_too.deactivate_on = self.now + timedelta(days=5)
        self._minute()

        self._works(over)
        self._works(over_too)
        self._does_not_work(lost)

    def test_a_start_taken_away_does_not_hurry_a_card_that_must_wait(self):
        """Another module may know why it waits: its holder is on leave."""
        Card = type(self.env['hr.rfid.card'])
        for number, start in enumerate((False, self.now - timedelta(hours=1)), 1):
            with self.subTest(start=start):
                card = self._waiting_card(number, self.now + timedelta(days=1))
                with patch.object(Card, '_that_may_begin', lambda cards: cards.browse()):
                    with Form(card) as form:
                        form.activate_on = start
                    self.assertFalse(card.stopped_by)
                    self._does_not_work(card)
                    self._minute()
                    self._does_not_work(card)

                self._minute()

                self._works(card)

    def test_a_card_whose_time_is_over_does_not_begin_by_emptied_dates(self):
        """Whichever of the two is emptied first."""
        for number, order in enumerate(
                (('activate_on', 'deactivate_on'), ('deactivate_on', 'activate_on')), 1):
            with self.subTest(order=order):
                card = self._card(
                    number, activate_on=self.now - timedelta(days=5),
                    deactivate_on=self.now - timedelta(hours=1))
                self._minute()
                self._does_not_work(card)
                with Form(card) as form:
                    for name in order:
                        form[name] = False
                self._minute()
                self._does_not_work(card)

    def test_a_card_switched_off_stays_off_when_its_start_is_emptied_too(self):
        """In the list of cards of the visitor, where both can be changed."""
        card = self._card(1, activate_on=self.now - timedelta(days=5))
        self._minute()
        self._works(card)
        with Form(card.contact_id) as form, form.hr_rfid_card_ids.edit(0) as line:
            line.active = False
            line.activate_on = False
        self._minute()
        self._does_not_work(card)
        self.assertEqual(card.stopped_by, 'hand')

    def test_a_card_switched_off_stays_off_whatever_past_start_it_gets(self):
        """Also with the start put back, and on a new row of the list."""
        start = self.now - timedelta(days=5)
        for number, starts in enumerate((
                [self.now - timedelta(days=1)], [self.now - timedelta(days=1), start]), 1):
            with self.subTest(starts=starts):
                guest = self.env['res.partner'].create({'name': 'Guest %d' % number})
                card = self._card(number, contact_id=guest.id, activate_on=start)
                self._minute()
                self.assertTrue(card.active)
                with Form(guest) as form, form.hr_rfid_card_ids.edit(0) as line:
                    line.active = False
                    for new_start in starts:
                        line.activate_on = new_start
                self._minute()
                self._does_not_work(card)
                self.assertEqual(card.stopped_by, 'hand')

        contact = card.contact_id
        with Form(contact) as form, form.hr_rfid_card_ids.new() as line:
            line.number = '5589000009'
            line.active = False
            line.activate_on = False
        lost = contact.with_context(active_test=False).hr_rfid_card_ids.filtered(
            lambda card: card.number == '5589000009')
        self._minute()
        self._does_not_work(lost)
        self.assertEqual(lost.stopped_by, 'hand')

    def test_the_card_of_who_has_left_is_given_to_another_with_a_new_start(self):
        for number, start_first in enumerate((False, True), 1):
            with self.subTest(start_first=start_first):
                gone = self.env['res.partner'].create({'name': 'Has left'})
                card = self._card(number, contact_id=gone.id, activate_on=self.now - timedelta(days=5))
                gone.active = False
                self.assertEqual(card.stopped_by, 'owner')
                other = self.visitor
                with Form(card) as form:
                    if start_first:
                        form.activate_on = self.now - timedelta(minutes=5)
                    form.contact_id = other
                    if not start_first:
                        form.activate_on = self.now - timedelta(minutes=5)
                self.assertFalse(card.stopped_by)
                self._minute()
                self._works(card)

    def _of_who_has_left(self, number):
        gone = self.env['res.partner'].create({'name': 'Has left'})
        card = self._card(number, contact_id=gone.id, activate_on=self.now - timedelta(days=5))
        gone.active = False
        self.assertEqual(card.stopped_by, 'owner')
        return card

    def test_the_card_of_who_has_left_waits_for_the_start_of_the_next(self):
        card = self._of_who_has_left(1)
        with Form(card) as form:
            form.contact_id = self.visitor
            form.activate_on = self.now + timedelta(days=2)
        self.assertFalse(card.stopped_by)
        self.assertTrue(card._is_needed_by_its_contact(False, self.env['hr.rfid.access.group.contact.rel']))
        self._minute()
        self._does_not_work(card)
        self._minute(self.now + timedelta(days=3))
        self._works(card)

    def test_a_card_written_off_and_given_to_another_stays_off(self):
        """An import of the whole list of cards writes both."""
        card = self._of_who_has_left(1)
        card.write({'active': False, 'contact_id': self.visitor.id})
        self.assertEqual(card.stopped_by, 'hand')
        self._minute()
        self._does_not_work(card)
        # The same person written again is no other person.
        theirs = self._of_who_has_left(2)
        theirs.write({'contact_id': theirs.contact_id.id})
        self.assertEqual(theirs.stopped_by, 'owner')

    def test_a_card_given_to_another_begins_when_the_next_may(self):
        """The one who has it next is on leave, the one before was not and is
        still here. Whichever is chosen first, the person or the start."""
        Card = type(self.env['hr.rfid.card'])
        start = self.now - timedelta(minutes=5)
        for number, choices in enumerate((
                [('contact_id', self.visitor), ('activate_on', start)],
                [('activate_on', start), ('contact_id', self.visitor)],
                [('contact_id', False), ('activate_on', start), ('contact_id', self.visitor)],
                [('activate_on', start), ('contact_id', self.visitor),
                 ('activate_on', start - timedelta(hours=1))]), 1):
            with self.subTest(choices=[name for name, _value in choices]):
                before = self.env['res.partner'].create({'name': 'Before %d' % number})
                card = self._card(number, contact_id=before.id, activate_on=self.now - timedelta(days=5))
                card.active = False
                with patch.object(Card, '_that_may_begin', lambda cards: cards.filtered(
                        lambda one: one.contact_id != self.visitor)):
                    with Form(card) as form:
                        for name, value in choices:
                            form[name] = value or self.env['res.partner']
                    self.assertEqual(card.contact_id, self.visitor)
                    self._does_not_work(card)
                    self._minute()
                    self._does_not_work(card)
                self._minute()
                self._works(card)

    def test_a_waiting_card_given_to_another_without_a_start_begins(self):
        before = self.env['res.partner'].create({'name': 'Before'})
        card = self._waiting_card(1, self.now + timedelta(days=1), contact_id=before.id)
        with Form(card) as form:
            form.activate_on = self.now - timedelta(minutes=5)
            form.contact_id = self.visitor
            form.activate_on = False
        self.assertFalse(card.stopped_by)
        self._minute()
        self._works(card)

    def test_a_card_switched_off_stays_off_after_a_start_ahead_put_back(self):
        start = self.now - timedelta(days=5)
        for number, back in enumerate((start, self.now - timedelta(days=1)), 1):
            with self.subTest(back=back):
                guest = self.env['res.partner'].create({'name': 'Guest %d' % number})
                card = self._card(number, contact_id=guest.id, activate_on=start)
                self._minute()
                with Form(guest) as form, form.hr_rfid_card_ids.edit(0) as line:
                    line.active = False
                    line.activate_on = self.now + timedelta(days=1)
                    line.activate_on = back
                self._minute()
                self._does_not_work(card)
                self.assertEqual(card.stopped_by, 'hand')

    def test_the_card_of_an_archived_person_waits_for_them(self):
        for number, start in enumerate((False, self.now - timedelta(hours=1)), 1):
            with self.subTest(start=start):
                card = self._waiting_card(number, self.now + timedelta(days=1))
                owner = card.get_owner()
                owner.active = False
                with Form(card) as form:
                    form.activate_on = start
                self._minute()
                self._does_not_work(card)
                owner.active = True
                self._minute()
                self._works(card)

    def test_a_stopped_card_written_as_off_stays_off_whatever_its_end(self):
        """The list of all cards is imported again, with the column for on and off."""
        lost = self._card(1)
        lost.active = False

        lost.write({'active': False, 'deactivate_on': self.now + timedelta(days=5)})
        self._minute()

        self._does_not_work(lost)
        self.assertEqual(lost.stopped_by, 'hand')

    def test_a_card_added_in_the_form_of_its_holder(self):
        """The start passes before the person is saved."""
        start = self.now + timedelta(minutes=2)
        with freeze_time(self.now) as clock:
            with Form(self.visitor) as form:
                with form.hr_rfid_card_ids.new() as line:
                    line.number = '0717100091'
                    line.activate_on = start
                clock.move_to(start + timedelta(minutes=1))
            card = self.visitor.with_context(active_test=False).hr_rfid_card_ids
            self.assertFalse(card.stopped_by)
            self._works(card)

    def test_every_list_of_cards_that_takes_a_start_tells_who_waits(self):
        for model in ('hr.employee', 'res.partner'):
            with self.subTest(model=model):
                arch = etree.fromstring(self.env[model].get_view(view_type='form')['arch'])
                cards = arch.xpath("//field[@name='hr_rfid_card_ids']/list")
                self.assertTrue(cards)
                for tree in cards:
                    self.assertTrue(tree.xpath("field[@name='activate_on']"))
                    self.assertTrue(tree.xpath("field[@name='waits_for_start']"))

    def test_a_start_changed_and_put_back_changes_nothing(self):
        lost = self._card(1)
        lost.active = False
        with Form(lost) as form:
            form.activate_on = self.now + timedelta(hours=1)
            form.activate_on = lost.activate_on
            form.card_reference = 'Badge 7'

        self._does_not_work(lost)
        self.assertEqual(lost.stopped_by, 'hand')


@tagged('post_install', '-at_install', 'rfid', 'rfid_card', 'rfid_card_start')
class TestACardWorksFromItsStart(CardsAndTheClock):
    """At its start a card is on AND the controllers let it through."""

    def test_a_card_with_no_end_works_from_its_start(self):
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start)
        self.assertFalse(card.stopped_by, 'It waits, nobody stopped it')

        self._minute(start - timedelta(seconds=1))
        self._does_not_work(card)

        self._minute(start)
        self._works(card)

    def test_a_card_is_not_switched_on_before_the_controllers_may_have_it(self):
        """Half a minute early it was on, but without doors - and stayed so."""
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start, deactivate_on=start + timedelta(days=1))

        self._minute(start - timedelta(seconds=20))
        self._does_not_work(card)

        self._minute(start + timedelta(seconds=40))
        self._works(card)

    def test_a_card_whose_end_has_come_is_not_switched_on(self):
        start = self.now + timedelta(hours=1)
        end = start + timedelta(hours=1)
        card = self._waiting_card(1, start, deactivate_on=end)

        self._minute(end)
        self._does_not_work(card)

        self._minute(end - timedelta(seconds=1))
        self._works(card)

    def test_a_card_that_was_on_before_its_start_gets_its_doors_at_the_start(self):
        """So a hotel makes the card of a guest who arrives later."""
        start = self.now + timedelta(hours=1)
        card = self._card(1, activate_on=start, deactivate_on=start + timedelta(days=3))
        self.assertTrue(card.active)
        self.assertFalse(card.door_rel_ids)

        self._minute(start - timedelta(seconds=1))
        self.assertFalse(card.door_rel_ids)

        self._minute(start)
        self._works(card)

    def test_a_card_without_a_start_that_lost_its_doors_gets_them(self):
        card = self._card(1, activate_on=False)
        card.door_rel_ids.unlink()
        self._minute()
        self._works(card)

    def test_the_doors_are_given_however_long_the_server_was_away(self):
        start = self.now + timedelta(hours=1)
        card = self._card(1, activate_on=start)

        self._minute(start + timedelta(days=4))

        self._works(card)

    def test_a_card_with_no_door_to_get_is_not_tried_every_minute(self):
        """A card of another type than the door reads stays without doors."""
        card = self._card(1, card_type=self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id)
        self.assertFalse(card.door_rel_ids)

        with patch.object(type(card.door_rel_ids), 'update_card_rels') as tried:
            self._minute(self.now + timedelta(minutes=1))

        tried.assert_not_called()

    def test_a_card_made_for_an_archived_person_gets_no_doors(self):
        start = self.now + timedelta(hours=1)
        self.visitor.active = False
        card = self._card(1, activate_on=start)

        self._minute(start)

        self.assertFalse(card.door_rel_ids)
        self.assertFalse(self._sent(card))

    def test_a_card_whose_holder_has_no_access_now_gets_no_doors(self):
        self.visitor.hr_rfid_access_group_ids.expiration = self.now - timedelta(days=1)
        card = self._card(1, activate_on=self.now + timedelta(hours=1))

        self._minute(self.now + timedelta(hours=1))

        self.assertFalse(card.door_rel_ids)
        self.assertFalse(self._sent(card))

    def test_the_card_of_an_employee_gets_its_doors_at_the_start(self):
        department = self.env['hr.department'].create({
            'name': 'Office',
            'hr_rfid_allowed_access_groups': [Command.set(self.group.ids)],
            'hr_rfid_default_access_group': self.group.id,
        })
        employee = self.env['hr.employee'].create({
            'name': 'Newcomer', 'department_id': department.id})
        start = self.now + timedelta(hours=1)
        on, off = self.env['hr.rfid.card'].create([
            {'number': '0717100011', 'employee_id': employee.id, 'activate_on': start},
            {'number': '0717100012', 'employee_id': employee.id, 'activate_on': start,
             'active': False},
        ])

        self._minute(start)

        self._works(on)
        self._works(off)


@tagged('post_install', '-at_install', 'rfid', 'rfid_card', 'rfid_card_stopped')
class TestAStoppedCardIsNotStartedByTheClock(CardsAndTheClock):
    """A card stopped by hand has no end date either: the clock must not open doors for it."""

    def test_a_card_stopped_by_hand_stays_stopped(self):
        card = self._card(1)
        card.active = False

        self._minute(self.now + timedelta(minutes=1))

        self._does_not_work(card)

    def test_a_card_stopped_while_it_waits_for_its_start_stays_stopped(self):
        """Issued on Friday for Monday, stopped on Saturday."""
        start = self.now + timedelta(days=2)
        archived, written, on, waits = (
            self._waiting_card(1, start),
            self._waiting_card(2, start, deactivate_on=start + timedelta(days=30)),
            self._card(3, activate_on=start),
            self._waiting_card(4, start),
        )
        (archived | on).action_archive()
        written.active = False

        self._minute(start)

        for card in archived | written | on:
            self.assertEqual(card.stopped_by, 'hand')
            self._does_not_work(card)
        self._works(waits)

    def test_archiving_leaves_the_card_of_an_archived_person_to_the_person(self):
        card = self._card(1)
        self.visitor.active = False

        card.action_archive()
        self.assertEqual(card.stopped_by, 'owner')

        self.visitor.active = True
        self._works(card)

    def test_the_same_dates_written_again_do_not_start_a_stopped_card(self):
        """An import of the whole list brings every card its own dates."""
        start, end = self.now - timedelta(days=1), self.now + timedelta(days=30)
        lost = self._card(1, activate_on=start, deactivate_on=end)
        lost.active = False

        lost.write({'activate_on': fields.Datetime.to_string(start),
                    'deactivate_on': fields.Datetime.to_string(end)})
        self._minute(self.now + timedelta(minutes=1))
        self._does_not_work(lost)

        lost.write({'activate_on': start, 'deactivate_on': end + timedelta(days=1)})
        self._minute(self.now + timedelta(minutes=1))
        self._works(lost)

    def test_only_the_cards_whose_date_changes_are_used_again(self):
        start = self.now - timedelta(days=1)
        same, other = self._card(1, activate_on=start), self._card(2)
        (same | other).active = False

        (same | other).write({'activate_on': start})
        self._minute(self.now + timedelta(minutes=1))

        self._does_not_work(same)
        self._works(other)

    def test_an_end_date_taken_away_does_not_start_a_card(self):
        end = self.now + timedelta(hours=1)
        lost, over = self._card(1, deactivate_on=end), self._card(2, deactivate_on=end)
        lost.active = False
        waits = self._waiting_card(3, self.now + timedelta(days=1), deactivate_on=end)
        later = end + timedelta(hours=1)
        self._minute(later)
        self._does_not_work(over)

        with freeze_time(later):
            (lost | over | waits).deactivate_on = False
        self._minute(later)

        self._does_not_work(lost)
        self._does_not_work(over)
        self._minute(self.now + timedelta(days=1))
        self._works(waits)

    def test_a_card_that_waits_goes_on_waiting_when_its_start_is_put_back(self):
        """On the form: another start is tried and the first one put back."""
        start = self.now + timedelta(days=1)
        card = self._waiting_card(1, start)

        with Form(card) as form:
            form.activate_on = self.now - timedelta(days=1)
            form.activate_on = start

        self.assertFalse(card.stopped_by)
        self._minute(start)
        self._works(card)

    def test_a_start_taken_away_does_not_start_a_stopped_card(self):
        lost = self._card(1)
        lost.active = False

        lost.activate_on = False

        self.assertEqual(lost.stopped_by, 'hand')

    def test_a_card_brought_over_stopped_stays_stopped(self):
        """An import creates the stopped cards of the other system stopped."""
        past = self.now - timedelta(days=90)
        cards = self.env['hr.rfid.card'].union(
            self._card(1, active=False),
            self._card(2, active=False, activate_on=past),
            self._card(3, active=False, activate_on=False),
            self._card(4, active=False, activate_on=past,
                       deactivate_on=self.now + timedelta(days=30)))
        for card in cards:
            self.assertEqual(card.stopped_by, 'hand')

        self._minute(self.now + timedelta(minutes=1))

        for card in cards:
            self._does_not_work(card)

    def test_a_card_that_works_is_not_noted_as_stopped(self):
        self.assertFalse(self._card(1).stopped_by)

    def test_the_card_of_an_archived_person_waits_for_the_person(self):
        start = self.now + timedelta(hours=1)
        waiting = self._waiting_card(1, start)
        working = self._card(2)
        self.visitor.active = False

        self._minute(start)
        self._does_not_work(waiting)
        self._does_not_work(working)

        self.visitor.active = True
        self._minute(start)
        self._works(waiting)
        self._works(working)

    def test_the_update_starts_no_card_without_a_start(self):
        """The clock looks at them from now on. One stopped long ago, with an
        end still ahead, may be stopped by hand: it stays off until its dates
        change or somebody switches it on."""
        ahead = self.now + timedelta(days=30)
        lost = self._card(1, activate_on=False, deactivate_on=ahead)
        over = self._card(2, activate_on=False, deactivate_on=self.now - timedelta(hours=1))
        waits = self._card(3, activate_on=self.now + timedelta(days=1), deactivate_on=ahead)
        works = self._card(4, activate_on=False, deactivate_on=ahead)
        self._as_before(lost | over | waits)

        with self.assertLogs('hr_rfid_post_migration', 'INFO') as log:
            run_post_migration(self.env, '19.0.2.38.13', '19.0.2.38.12')
        self._minute()

        self.assertIn(str(lost.ids), log.output[0])
        self.assertEqual(lost.stopped_by, 'hand')
        self._does_not_work(lost)
        self.assertFalse((over | waits | works).filtered('stopped_by'))
        self._works(works)
        (lost | over).deactivate_on = ahead + timedelta(days=1)
        self._minute()
        self._works(lost)
        self._works(over)

    def _as_before(self, cards):
        """Stopped before the system noted who stopped a card."""
        cards.active = False
        self.env.flush_all()
        self.env.cr.execute(
            'UPDATE hr_rfid_card SET stopped_by = NULL WHERE id IN %s',
            [tuple(cards.ids)])
        self.env.invalidate_all()

    def test_the_update_starts_no_card_that_was_stopped_long_ago(self):
        yesterday = self.now - timedelta(days=1)
        tomorrow = self.now + timedelta(days=1)
        lost = self._card(1, activate_on=yesterday)
        lost_no_start = self._card(2, activate_on=False)
        waits = self._card(3, activate_on=tomorrow)
        over = self._card(4, activate_on=yesterday, deactivate_on=self.now - timedelta(hours=1))
        works = self._card(5, activate_on=yesterday)
        leaver = self.visitor.copy({'name': 'Leaver'})
        of_leaver = self._card(6, contact_id=leaver.id)
        leaver.active = False
        self._as_before(lost | lost_no_start | waits | over)
        # Made the day before yesterday to begin yesterday.
        never_began = self._card(7, activate_on=yesterday)
        self._as_before(never_began)
        self.env.cr.execute(
            'UPDATE hr_rfid_card SET create_date = %s WHERE id = %s',
            [yesterday - timedelta(days=1), never_began.id])

        with self.assertLogs('hr_rfid_post_migration', 'INFO') as log:
            run_post_migration(self.env, '19.0.2.38.5', '19.0.2.38.4')
        self._minute(self.now + timedelta(minutes=1))

        self.assertIn(str((lost | lost_no_start | never_began).ids), log.output[0],
                      'The administrator can look which cards they are')
        self.assertIn(': %s' % never_began.ids, log.output[1],
                      'Somebody may be waiting for this one')
        self.assertEqual(lost.stopped_by, 'hand')
        self.assertEqual(lost_no_start.stopped_by, 'hand')
        self._does_not_work(lost)
        self._does_not_work(lost_no_start)
        self.assertFalse(waits.stopped_by)
        self._does_not_work(waits)
        self.assertFalse(over.stopped_by)
        self.assertTrue(works.active)
        self.assertFalse(works.stopped_by)
        self.assertEqual(of_leaver.stopped_by, 'owner')

        self._minute(tomorrow)
        self._works(waits)
        self._does_not_work(lost)

        over.deactivate_on = tomorrow + timedelta(days=1)
        self._minute(tomorrow)
        self._works(over)


@tagged('post_install', '-at_install', 'rfid', 'rfid_card', 'rfid_card_one_fails')
class TestOneCardDoesNotHoldTheOthers(CardsAndTheClock):
    """A card that cannot be switched costs that card alone, this minute alone."""

    LOGGER = 'odoo.addons.hr_rfid.models.each_by_itself'

    def _failing(self, bad, error=None):
        """The change of this one card fails, by default in the database."""
        original = type(bad).write

        def write(cards, vals):
            if 'active' in vals and bad in cards:
                if error:
                    raise error
                cards.env.cr.execute('SELECT 1/0', log_exceptions=False)
            return original(cards, vals)

        return patch.object(type(bad), 'write', write)

    def test_the_others_start_and_the_failing_one_is_tried_again(self):
        start = self.now + timedelta(hours=1)
        cards = first, bad, last = self.env['hr.rfid.card'].union(
            *(self._waiting_card(number, start) for number in (1, 2, 3)))

        with self._failing(bad), self.assertLogs(self.LOGGER, 'ERROR') as log:
            self._minute(start)

        self._works(first)
        self._works(last)
        self._does_not_work(bad)
        self.assertEqual(len(log.records), 1)
        self.assertIn(str(bad.id), log.output[0])
        self.assertIn('division by zero', log.output[0])

        self._minute(start + timedelta(minutes=1))
        for card in cards:
            self._works(card)

    def test_the_others_expire(self):
        end = self.now + timedelta(hours=1)
        first, bad, last = (
            self._card(number, deactivate_on=end) for number in (1, 2, 3))

        with self._failing(bad), self.assertLogs(self.LOGGER, 'ERROR') as log:
            self._minute(end + timedelta(minutes=1))

        self._does_not_work(first)
        self._does_not_work(last)
        self.assertTrue(bad.active)
        self.assertIn(str(bad.id), log.output[0])

        self._minute(end + timedelta(minutes=2))
        self._does_not_work(bad)
        self.assertFalse(bad.stopped_by, 'Its time is over, nobody stopped it')

    def test_a_card_that_fails_to_start_does_not_keep_another_working_past_its_end(self):
        moment = self.now + timedelta(hours=1)
        bad = self._waiting_card(1, moment)
        over = self._card(2, deactivate_on=moment - timedelta(minutes=1))

        with self._failing(bad), self.assertLogs(self.LOGGER, 'ERROR'):
            self._minute(moment)

        self._does_not_work(over)

    def test_in_the_scheduled_run_each_card_done_is_saved_by_itself(self):
        """Also with a failing one between them; what is saved is a finished card."""
        start = self.now + timedelta(hours=1)
        first, bad, last = (self._waiting_card(number, start) for number in (1, 2, 3))
        saved = []

        def commit_progress(cron, processed=0, **_kwargs):
            # A real commit here would end every savepoint still open.
            self.assertFalse(open_savepoints, 'The card is not finished yet')
            saved.append((processed, [
                bool(card.active and card.door_rel_ids) for card in (first, bad, last)]))

        open_savepoints = []
        original = self.env.cr.savepoint

        @contextmanager
        def savepoint(*args, **kwargs):
            open_savepoints.append(True)
            try:
                with original(*args, **kwargs) as opened:
                    yield opened
            finally:
                open_savepoints.pop()

        with (
            freeze_time(start), self._failing(bad),
            patch.object(self.env.cr, 'savepoint', savepoint),
            patch.object(type(self.env['ir.cron']), '_commit_progress', commit_progress),
            self.assertLogs(self.LOGGER, 'ERROR'),
        ):
            self.env['hr.rfid.card'].with_context(cron_id=1)._update_cards()

        self.assertEqual(saved, [(1, [True, False, False]), (1, [True, False, True])])
        self._does_not_work(bad)

    def test_a_card_stopped_meanwhile_is_left_alone(self):
        """Somebody stops it while the run is at the card before it."""
        start = self.now + timedelta(hours=1)
        first, lost = (self._waiting_card(number, start) for number in (1, 2))
        original = type(first).write

        def write(cards, vals):
            if vals == {'active': True} and cards == first:
                lost.action_archive()
            return original(cards, vals)

        with patch.object(type(first), 'write', write):
            self._minute(start)

        self._works(first)
        self._does_not_work(lost)

    def _notes(self, record, text):
        return record.message_ids.filtered(lambda note: text in (note.body or ''))

    def test_a_refused_card_says_why_in_its_history_once(self):
        """On a module two companies share the number is already in use."""
        neighbours = self.env['res.company'].create({'name': 'Neighbours'})
        self.door.controller_id.webstack_id.shared_company_ids = neighbours
        guest = self.env['res.partner'].create({'name': 'Guest of the neighbours'})
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start)
        other = self._waiting_card(2, start)
        twin = self._card(1, contact_id=guest.id, company_id=neighbours.id)
        self.env['hr.rfid.card.door.rel'].create({
            'card_id': twin.id,
            'door_id': self.door.id,
            'time_schedule_id': self.env['hr.rfid.time.schedule'].search([], limit=1).id,
        })

        for minute in range(3):
            with self.assertLogs(self.LOGGER, 'WARNING') as log:
                self._minute(start + timedelta(minutes=minute))
            self.assertIn(str(card.id), log.output[0])
            self.assertEqual(log.records[0].levelname, 'WARNING')

        self.assertFalse(card.active)
        self.assertEqual(len(self._notes(card, 'already in use')), 1)
        self._works(other)
        self.assertFalse(self._notes(other, 'already in use'))

        twin.unlink()
        self._minute(start + timedelta(minutes=4))
        self.assertTrue(card.active)
        self.assertEqual(card.door_rel_ids.door_id, self.door)

    def test_every_step_speaks_the_language_of_the_company(self):
        """The scheduled run has none of its own."""
        start = self.now + timedelta(hours=1)
        self._card(1, activate_on=start)
        # Another one than the user's, or the two cannot be told apart.
        self.env['res.lang']._activate_lang('bg_BG')
        self.env.company.partner_id.lang = 'bg_BG'
        Rel = type(self.env['hr.rfid.card.door.rel'])
        spoken = []

        def update_card_rels(rels, card):
            spoken.append(rels.env.lang)

        with patch.object(Rel, 'update_card_rels', update_card_rels), freeze_time(start):
            self.env['hr.rfid.card'].with_context(lang=None)._update_cards()

        self.assertEqual(spoken, ['bg_BG'])

    def test_a_refusal_that_cannot_be_written_down_does_not_stop_the_others(self):
        start = self.now + timedelta(hours=1)
        refused, other = (self._waiting_card(number, start) for number in (1, 2))
        original = type(refused)._message_log

        def message_log(card, **values):
            if card == refused and 'refused' in values.get('body', ''):
                card.env.cr.execute('SELECT 1/0', log_exceptions=False)
            return original(card, **values)

        with (
            self._failing(refused, UserError('This one is refused')),
            patch.object(type(refused), '_message_log', message_log),
            self.assertLogs(self.LOGGER, 'WARNING') as log,
        ):
            self._minute(start)

        self._works(other)
        self._does_not_work(refused)
        self.assertEqual([record.levelname for record in log.records], ['WARNING', 'ERROR'])

    def test_a_refusal_before_the_card_is_known_does_not_stop_the_others(self):
        cards = self._card(1) | self._card(2)
        done = []

        def told_on(card):
            if card == cards[0]:
                raise UserError('Not for you')  # pylint: disable=translation-required
            return card, card.name

        with self.assertLogs(self.LOGGER, 'WARNING') as log:
            each_by_itself(cards, lambda some: some, done.append, told_on)

        self.assertEqual(done, [cards[1]])
        self.assertEqual(len(log.records), 1)

    def test_another_refusal_of_the_same_card_is_told_too(self):
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start)
        for refusal in ('First reason', 'Second <reason>', 'First reason'):
            with self._failing(card, UserError(refusal)), self.assertLogs(self.LOGGER, 'WARNING'):
                self._minute(start)

        self.assertEqual(len(self._notes(card, 'First reason')), 1)
        self.assertEqual(len(self._notes(card, 'Second &lt;reason&gt;')), 1)

    def test_a_card_somebody_else_holds_at_the_moment_is_no_refusal(self):
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start)
        before = card.message_ids

        with (
            self._failing(card, SerializationFailure('could not serialize access')),
            self.assertLogs(self.LOGGER, 'WARNING') as log,
        ):
            self._minute(start)

        self.assertEqual([record.levelname for record in log.records], ['WARNING'])
        self.assertIsNone(log.records[0].exc_info, 'Nobody has to look at it')
        self.assertEqual(card.message_ids, before)
        self._minute(start + timedelta(minutes=1))
        self._works(card)

    def test_a_card_left_for_the_next_minute_is_not_counted_as_done(self):
        start = self.now + timedelta(hours=1)
        card = self._waiting_card(1, start)

        with (
            freeze_time(start),
            self._failing(card, SerializationFailure('could not serialize access')),
            patch.object(type(self.env['ir.cron']), '_commit_progress') as commit_progress,
            self.assertLogs(self.LOGGER, 'WARNING'),
        ):
            self.env['hr.rfid.card'].with_context(cron_id=1)._update_cards()

        commit_progress.assert_not_called()


@tagged('post_install', '-at_install', 'rfid', 'rfid_card', 'rfid_card_one_fails')
class TestWhatIsDoneStaysDone(TransactionCase):
    """Real transactions, as the scheduled run has them."""

    def _a_transaction(self):
        cursor = db_connect(self.env.cr.dbname).cursor()
        self.addCleanup(cursor.close)
        return self.env(cr=cursor)

    def _forget(self, guest_id):
        env = self._a_transaction()
        guest = env['res.partner'].browse(guest_id)
        guest.with_context(active_test=False).hr_rfid_card_ids.unlink()
        guest.unlink()
        env.cr.commit()

    LOGGER = 'odoo.addons.hr_rfid.models.each_by_itself'

    def _three_cards(self):
        run = self._a_transaction()
        guest = run['res.partner'].create({'name': 'Real guest'})
        cards = run['hr.rfid.card'].create([
            {'number': '071719990%d' % number, 'contact_id': guest.id, 'active': False,
             'activate_on': fields.Datetime.now() + timedelta(days=1)}
            for number in (1, 2, 3)])
        run.cr.commit()
        self.addCleanup(self._forget, guest.id)
        self.addCleanup(run.cr.rollback)
        return run, cards

    def _run(self, cards, refused=()):
        def change(card):
            card.card_reference = 'Done'
            if card in refused:
                raise UserError('This one is refused')  # pylint: disable=translation-required

        each_by_itself(
            cards.with_context(cron_id=1), lambda some: some, change,
            lambda card: (card, card.name))

    def test_a_card_somebody_is_changing_waits_for_the_next_check(self):
        run, cards = self._three_cards()
        somebody = self._a_transaction()
        somebody.cr.execute(
            'SELECT id FROM hr_rfid_card WHERE id = %s FOR UPDATE', [cards[1].id])

        with patch.object(
            type(run['ir.cron']), '_commit_progress',
            lambda cron, processed=0, **_kwargs: counted.append(processed),
        ):
            counted = []
            self._run(cards)
            self.assertEqual(counted, [1, 1], 'The one in use is not done')
            self.assertEqual(cards.mapped('card_reference'), ['Done', False, 'Done'])

            somebody.cr.rollback()
            self._run(cards)
        self.assertEqual(cards.mapped('card_reference'), ['Done'] * 3)

    def test_a_card_deleted_meanwhile_does_not_stop_the_others(self):
        run, cards = self._three_cards()
        somebody = self._a_transaction()
        somebody['hr.rfid.card'].browse(cards[1].id).unlink()
        somebody.cr.commit()
        run.invalidate_all()

        self._run(cards)

        self.assertEqual((cards[0] | cards[2]).mapped('card_reference'), ['Done', 'Done'])

    def test_the_same_refusal_is_told_again_after_the_card_was_changed(self):
        run, cards = self._three_cards()
        card = cards[0]

        def told():
            run.cr.commit()
            with self.assertLogs(self.LOGGER, 'WARNING'):
                self._run(card, refused=card)
            return len(card.message_ids.filtered(lambda note: 'is refused' in (note.body or '')))

        self.assertEqual(told(), 1)
        self.assertEqual(told(), 1, 'Nobody did anything about it')
        run.cr.commit()
        card.card_reference = 'Put right, they think'
        self.assertEqual(told(), 2)

    def test_the_cards_before_and_after_a_failing_one_are_saved(self):
        run, cards = self._three_cards()

        with self.assertLogs(self.LOGGER, 'WARNING'):
            self._run(cards, refused=cards[1])
        # The server goes down here.
        run.cr.rollback()

        kept = self._a_transaction()['hr.rfid.card'].browse(cards.ids)
        self.assertEqual(kept.mapped('card_reference'), ['Done', False, 'Done'])
        self.assertIn('This one is refused', kept[1].message_ids[0].body)
