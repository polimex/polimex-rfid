# Copyright 2022 Polimex Holding Ltd..
# License APL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import timedelta, datetime, time
from unittest.mock import patch, MagicMock
import uuid

from odoo import fields
from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.addons.rfid_service_base.tests.test_services import AtNoon
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import HttpCase, tagged, Form
from odoo.tools.safe_eval import pytz

import json
import logging

_logger = logging.getLogger(__name__)


@tagged('rfid_service')
class RFIDServicesComplete(AtNoon, RFIDController, HttpCase):
    """Complete test coverage for rfid_service_base module"""

    def setUp(self):
        super().setUp()
        # Generate unique suffix to avoid conflicts
        self.unique_suffix = str(uuid.uuid4())[:8]
        
        # Create additional test data
        self.test_company_2 = self.env['res.company'].create({
            'name': f'Test Company 2 {self.unique_suffix}',
            'vat': 'BG123456789',
        })
        
        # Create test partners
        self.test_partner_2 = self.env['res.partner'].create({
            'name': f'Test Partner 2 {self.unique_suffix}',
            'email': f'partner2_{self.unique_suffix}@test.com',
            'mobile': '+359888222333',
            'is_company': False,
            'company_id': self.test_company_id,
        })
        
        self.test_partner_parent = self.env['res.partner'].create({
            'name': f'Parent Partner {self.unique_suffix}',
            'is_company': True,
            'company_id': self.test_company_id,
        })
        
        self.test_partner_child = self.env['res.partner'].create({
            'name': f'Child Partner {self.unique_suffix}',
            'parent_id': self.test_partner_parent.id,
            'is_company': False,
            'company_id': self.test_company_id,
        })

    # ===== CORE RFID SERVICE TESTS =====
    
    def test_rfid_service_complete_flow(self):
        """Test complete RFID service flow with all features"""
        # Create service with all options
        service = self.env['rfid.service'].create({
            'name': f'Complete Service {self.unique_suffix}',
            'company_id': self.test_company_id,
            'service_type': 'time_count',
            'visits': '5',
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
            'time_interval_number': 1,
            'time_interval_type': 'days',
            'time_interval_start': 8,
            'time_interval_end': 18,
            'access_group_id': self.test_ag_partner_1.id,
            'generate_barcode_card': True,
        })
        
        # Test onchange barcode
        service._onchange_barcode()
        self.assertEqual(service.card_type.id, 
                        self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id)
        
        # Create door for access
        door = self._create_test_door()
        self.test_ag_partner_1.add_doors(door)
        
        # Test action_new_sale
        action = service.action_new_sale()
        self.assertEqual(action['res_model'], 'rfid.service.sale.wiz')
        self.assertEqual(action['context']['default_service_id'], service.id)
        
        # Create sale through wizard
        card_number = '1234567890'
        wizard = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
            default_card_number=card_number,
            default_partner_id=self.test_partner_2.id
        ).create({})
        
        # Test wizard computations
        self.assertNotEqual(wizard.start_date, False)
        self.assertNotEqual(wizard.end_date, False)
        
        # Test wizard onchange handlers
        wizard._onchange_service_id()
        wizard._onchange_start_date()
        
        # Write card
        wizard.write_card()
        
        # Verify sale was created
        sale = self.env['rfid.service.sale'].search([
            ('service_id', '=', service.id),
            ('partner_id', '=', self.test_partner_2.id)
        ])
        self.assertTrue(sale)
        self.assertEqual(sale.state, 'progress')
        self.assertEqual(sale.visits, 0)  # No visits yet
        
        # Simulate visits
        agr = self.test_partner_2.hr_rfid_access_group_ids.filtered(lambda r: r.state)
        agr.visits_counter = 3
        self.assertEqual(sale.visits, 3)
        
        # Test that after 5 visits, access is consumed
        agr.visits_counter = 5
        self.assertEqual(sale.state, 'finished')
        
        # Test action_view_sales
        action = service.action_view_sales()
        self.assertEqual(action['domain'], [('service_id', '=', service.id)])
        
    def test_rfid_service_sale_complete_lifecycle(self):
        """Test complete lifecycle of service sale"""
        service = self._create_test_service()
        
        # Test all states
        # 1. Registered state (future)
        sale_future = self._create_service_sale(
            self.test_partner_2, service,
            start_offset_days=5, end_offset_days=10
        )
        self.assertEqual(sale_future.state, 'registered')
        
        # 2. Progress state (current)
        sale_current = self._create_service_sale(
            self.test_partner_2, service,
            start_offset_days=0, end_offset_days=4
        )
        self.assertEqual(sale_current.state, 'progress')
        
        # 3. A period that is over is not sold
        with self.assertRaises(UserError) as cm:
            self._create_service_sale(
                self.test_partner_2, service,
                start_offset_days=-10, end_offset_days=-5
            )
        self.assertIn('finish in the past', str(cm.exception))

        # Finished state (a sale whose dates have passed)
        sale_past = self._create_service_sale(
            self.test_partner_2, service,
            start_offset_days=12, end_offset_days=15
        )
        sale_past.write({
            'start_date': fields.Datetime.now() - timedelta(days=10),
            'end_date': fields.Datetime.now() - timedelta(days=5),
        })
        self.assertEqual(sale_past.state, 'finished')
        
        # 4. Test extend service
        action = sale_current.extend_service()
        self.assertEqual(action['context']['default_extend_sale_id'], sale_current.id)
        
        # 5. Test partner sales action
        action = sale_current.partner_sales()
        self.assertEqual(action['domain'], [('partner_id', '=', self.test_partner_2.id)])
        
        # 6. Test email card (no email)
        self.test_partner_2.email = False
        with self.assertRaises(UserError) as cm:
            sale_current.email_card()
        self.assertIn('Please fill the Customer e-mail', str(cm.exception))
            
        # 7. Test email card (with email)
        self.test_partner_2.email = 'test@example.com'
        with patch.object(type(self.test_partner_2), 'action_send_badge_email') as mock:
            mock.return_value = {'type': 'ir.actions.act_window'}
            result = sale_current.email_card()
            mock.assert_called_once()
            
        # 8. Test print card
        with patch.object(type(self.env.ref('hr_rfid.action_report_res_partner_foldable_badge')), 
                         'report_action') as mock:
            mock.return_value = {'type': 'ir.actions.report'}
            result = sale_current.print_card()
            mock.assert_called_once_with(self.test_partner_2)
            
        # 9. Test cancel sale
        sale_cancel = self._create_service_sale(
            self.test_partner_2, service,
            start_offset_days=20, end_offset_days=25
        )
        sale_cancel.cancel_sale()
        self.assertEqual(sale_cancel.state, 'canceled')
        
        # 10. Test unlink cascade
        agr_count = len(self.test_partner_2.hr_rfid_access_group_ids)
        sale_delete = self._create_service_sale(
            self.test_partner_2, service,
            start_offset_days=30, end_offset_days=35
        )
        sale_delete.unlink()
        self.assertEqual(len(self.test_partner_2.hr_rfid_access_group_ids), agr_count)
        
    def test_rfid_service_sale_wizard_complete(self):
        """Test all wizard functionality"""
        service = self._create_test_service()
        
        # Test 1: Create new partner with wizard
        wizard = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
            default_card_number='9876543210',
        ).create({
            'email': f'new_{self.unique_suffix}@test.com',
            'mobile': '+359888111222',
        })
        
        # Write card to generate partner
        wizard.write_card()
        
        # Verify partner was created
        sale = self.env['rfid.service.sale'].search([
            ('card_id.number', '=', '9876543210')
        ], limit=1)
        self.assertTrue(sale)
        self.assertTrue(sale.partner_id)
        self.assertTrue(wizard.partner_id)
        
        # Test 2: Reuse existing card
        existing_card = self.env['hr.rfid.card'].create({
            'number': '1111222233',
            'company_id': self.test_company_id,
            'card_type': service.card_type.id,
            'contact_id': self.test_partner.id,
        })
        
        wizard2 = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
            default_card_number=existing_card.number,
            default_partner_id=self.test_partner_2.id,
        ).create({})
        
        # A card its holder still enters with is not taken from them
        with self.assertRaises(UserError) as cm:
            wizard2._gen_partner(wizard2.partner_id)
        self.assertIn('is already used by partner', str(cm.exception))
        self.assertEqual(existing_card.contact_id, self.test_partner)

        # Card stopped by hand should be reassigned
        existing_card.active = False
        wizard2._gen_partner(wizard2.partner_id)
        self.assertEqual(existing_card.contact_id, self.test_partner_2)
        
        # Test 3: Validation errors
        wizard3 = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
        ).create({'card_number': ''})
        
        # No card number
        with self.assertRaises(UserError) as cm:
            wizard3.write_card()
        self.assertIn('Please scan a card', str(cm.exception))
        
        # Past end date
        wizard3.card_number = '4444555566'
        wizard3.end_date = fields.Datetime.now() - timedelta(days=1)
        with self.assertRaises(UserError) as cm:
            wizard3.write_card()
        self.assertIn('finish in the past', str(cm.exception))
        
        # No doors in access group
        service_no_doors = self._create_test_service()
        service_no_doors.access_group_id.all_door_ids.unlink()
        wizard4 = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service_no_doors.id,
            default_card_number='7777888899',
            default_partner_id=self.test_partner.id,
        ).create({})
        
        with self.assertRaises(UserError) as cm:
            wizard4.write_card()
        self.assertIn('no any doors', str(cm.exception))
        
    def test_rfid_service_sale_fix_partner(self):
        """Test fix_partner method scenarios"""
        service = self._create_test_service()
        
        # Scenario 1: Sale without partner but with card
        card = self.env['hr.rfid.card'].create({
            'number': '5551112223',
            'card_type': service.card_type.id,
            'contact_id': self.test_partner_2.id,
        })
        
        sale = self.env['rfid.service.sale'].create({
            'service_id': service.id,
            'start_date': fields.Datetime.now(),
            'end_date': fields.Datetime.now() + timedelta(days=1),
            'card_id': card.id,
        })
        
        sale.fix_partner()
        self.assertEqual(sale.partner_id, self.test_partner_2)
        
        # Scenario 2: Sale with partner but without card, and the card has no
        # reference, so its name is its number
        card2 = self.env['hr.rfid.card'].create({
            'number': '5552223334',
            'card_type': service.card_type.id,
            'contact_id': self.test_partner_child.id,
        })
        self.assertEqual(card2.name, card2.number)
        
        sale2 = self.env['rfid.service.sale'].create({
            'name': 'SALE/001',
            'service_id': service.id,
            'start_date': fields.Datetime.now(),
            'end_date': fields.Datetime.now() + timedelta(days=1),
            'partner_id': self.test_partner_child.id,
        })
        
        sale2.fix_partner()
        self.assertEqual(sale2.card_id, card2)
        self.assertEqual(card2.card_reference, 'SALE/001')
        
    def test_rfid_service_overlap_validation_complete(self):
        """Test comprehensive overlap validation"""
        self._end_the_standing_access()
        service = self._create_test_service()
        
        # Create base sale, far enough ahead for the periods before it to be sold too
        sale1 = self._create_service_sale(
            self.test_partner, service,
            start_offset_days=20, end_offset_days=30
        )
        base_start = sale1.start_date
        self.assertEqual(sale1.end_date, base_start + timedelta(days=10))
        
        # Test all overlap scenarios
        test_cases = [
            # (start_offset, end_offset, should_fail, description)
            (2, 5, True, "Completely within existing"),
            (5, 15, True, "Starts within existing"),
            (-5, 5, True, "Ends within existing"),
            (-2, 12, True, "Completely covers existing"),
            (10, 15, False, "Starts exactly at end"),
            (-5, 0, False, "Ends exactly at start"),
            (15, 20, False, "Completely after"),
            (-10, -5, False, "Completely before"),
        ]
        
        for number, (start_offset, end_offset, should_fail, description) in enumerate(test_cases):
            card_number = f'99{number:08d}'
            wizard = self.env['rfid.service.sale.wiz'].with_context(
                default_service_id=service.id,
                default_card_number=card_number,
                default_partner_id=self.test_partner.id
            ).create({})
            
            wizard.start_date = base_start + timedelta(days=start_offset)
            wizard.end_date = base_start + timedelta(days=end_offset)
            
            if should_fail:
                with self.assertRaises(UserError, msg=f"Should fail: {description}") as cm:
                    wizard.write_card()
                self.assertIn('already has a service for this period', str(cm.exception), description)
            else:
                wizard.write_card()  # Should succeed
                # Clean up for next test
                sale = self.env['rfid.service.sale'].search([
                    ('card_id.number', '=', card_number)
                ])
                self.assertEqual(len(sale), 1, description)
                sale.unlink()
                
    # ===== RES.PARTNER TESTS =====
    
    def test_res_partner_complete_functionality(self):
        """Test all res.partner RFID functionality"""
        # Test compute sales count
        service = self._create_test_service()
        self._create_service_sale(self.test_partner_2, service)
        self._create_service_sale(self.test_partner_2, service, 
                                  start_offset_days=20, end_offset_days=25)
        
        self.test_partner_2._compute_partner_rfid_sales_count()
        self.assertEqual(int(self.test_partner_2.partner_rfid_sales_count), 2)
        
        # Test action_rfid_sales
        action = self.test_partner_2.action_rfid_sales()
        self.assertEqual(action['res_model'], 'rfid.service.sale')
        self.assertEqual(action['domain'], [('partner_id', '=', self.test_partner_2.id)])
        
        # Test button_doors_list
        door = self._create_test_door()
        self.test_ag_partner_1.add_doors(door)
        action = self.test_partner.button_doors_list()
        self.assertEqual(action['res_model'], 'hr.rfid.door')
        
        # Test add/remove access groups
        ag = self.env['hr.rfid.access.group'].create({
            'name': f'Test AG {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        
        expiration = fields.Datetime.now() + timedelta(days=30)
        self.test_partner_2.add_acc_gr(ag, expiration)
        
        ag_rel = self.test_partner_2.hr_rfid_access_group_ids.filtered(
            lambda r: r.access_group_id == ag
        )
        self.assertTrue(ag_rel)
        self.assertEqual(ag_rel.expiration, expiration)
        
        self.test_partner_2.remove_acc_gr(ag)
        ag_rel = self.test_partner_2.hr_rfid_access_group_ids.filtered(
            lambda r: r.access_group_id == ag
        )
        self.assertFalse(ag_rel)
        
        # Test get_doors with different parameters
        door1 = self._create_test_door('Door 1')
        door2 = self._create_test_door('Door 2')
        self.test_ag_partner_1.add_doors([door1, door2])
        
        doors = self.test_partner.get_doors()
        self.assertIn(door1, doors)
        self.assertIn(door2, doors)
        
        doors = self.test_partner.get_doors(excluding_acc_grs=self.test_ag_partner_1)
        self.assertFalse(doors)
        
        ag2 = self.env['hr.rfid.access.group'].create({
            'name': f'Test AG 2 {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        ag2.add_doors(door1)
        
        # In the place of the access group of the partner, one they do not have
        doors = self.test_partner.get_doors(
            excluding_acc_grs=self.test_ag_partner_1, including_acc_grs=ag2)
        self.assertIn(door1, doors)
        self.assertNotIn(door2, doors)
        
    def test_res_partner_pin_and_card_management(self):
        """Test PIN code and card management"""
        # Test PIN validation
        self.test_partner_2.hr_rfid_pin_code = '1234'
        
        with self.assertRaises(ValidationError):
            self.test_partner_2.hr_rfid_pin_code = 'abcd'
            
        with self.assertRaises(ValidationError):
            self.test_partner_2.hr_rfid_pin_code = '123'
            
        # Four zeroes mean that the contact has no PIN, an empty one is refused
        with self.assertRaises(ValidationError):
            self.test_partner_2.hr_rfid_pin_code = ''
        self.test_partner_2.hr_rfid_pin_code = '0000'
        
        # Test PIN change tracking
        card = self.env['hr.rfid.card'].create({
            'number': '9999888877',
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
            'contact_id': self.test_partner_2.id,
        })
        
        self.test_partner_2.hr_rfid_pin_code = '1234'
        self.test_partner_2.hr_rfid_pin_code = '5678'
        self.assertEqual(self.test_partner_2.hr_rfid_pin_code, '5678')
        
        # Test generate random barcode
        card_count_before = len(self.test_partner_2.hr_rfid_card_ids)
        self.test_partner_2.generate_random_barcode_card()
        
        self.assertEqual(len(self.test_partner_2.hr_rfid_card_ids), card_count_before + 1)
        new_card = self.test_partner_2.hr_rfid_card_ids[-1]
        self.assertEqual(len(new_card.number), 10)
        self.assertTrue(new_card.number.isdigit())
        
        # Test add_card_number
        card_number = '3333444455'
        self.test_partner_2.add_card_number(card_number)
        
        card = self.test_partner_2.hr_rfid_card_ids.filtered(
            lambda c: c.number == card_number
        )
        self.assertTrue(card)
        
    def test_res_partner_access_group_with_visits(self):
        """An access group is given with the number of visits it allows"""
        ag = self.env['hr.rfid.access.group'].create({
            'name': f'Visit AG {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        
        self.test_partner_2.add_access_group(ag.id, visits=5)
        
        ag_rel = self.test_partner_2.hr_rfid_access_group_ids.filtered(
            lambda r: r.access_group_id == ag
        )
        self.assertTrue(ag_rel.visits_counting)
        self.assertEqual(ag_rel.permitted_visits, 5)
        self.assertEqual(ag_rel.visits_counter, 0)
        
    def test_res_partner_generate_and_cascade(self):
        """Test partner generation and cascade operations"""
        # Test generate_partner with new partner
        card_number = '1122334455'
        until = fields.Datetime.now() + timedelta(days=1)
        
        partner = self.env['res.partner'].with_context(deactivate_on=until).generate_partner(
            'Generated Partner',
            card_number=card_number,
            access_group_id=self.test_ag_partner_1,
        )
        
        self.assertEqual(partner.name, 'Generated Partner')
        self.assertEqual(len(partner.hr_rfid_card_ids), 1)
        self.assertEqual(partner.hr_rfid_card_ids[0].number, card_number)
        self.assertEqual(partner.hr_rfid_card_ids[0].deactivate_on, until)
        self.assertEqual(len(partner.hr_rfid_access_group_ids), 1)
        self.assertEqual(partner.hr_rfid_access_group_ids.expiration, until)
        
        # Test with a card another partner has: it is kept, and changes hands
        card = self.env['hr.rfid.card'].create({
            'number': '5566778899',
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
            'contact_id': self.test_partner_2.id,
        })

        partner = self.env['res.partner'].with_context(deactivate_on=until).generate_partner(
            'Next Partner',
            card_number=card.number,
            unlink_card_if_exsist=False,
        )
        
        self.assertEqual(partner.hr_rfid_card_ids, card)
        self.assertFalse(self.test_partner_2.hr_rfid_card_ids)
        
        # Test cascade deletion
        test_partner = self.env['res.partner'].create({
            'name': f'Delete Test {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        
        card = self.env['hr.rfid.card'].create({
            'number': '5555666677',
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
            'contact_id': test_partner.id,
        })
        
        card_id = card.id
        test_partner.unlink()
        
        # Check card is deleted
        card = self.env['hr.rfid.card'].search([('id', '=', card_id)])
        self.assertFalse(card)
        
    def test_res_partner_mrz_decoding(self):
        """Test MRZ decoding functionality"""
        # Test valid passport MRZ
        # A passport has two lines of 44 characters
        mrz_data = "\n".join([
            "P<BGRBULGARIAN<<IVAN<PETROV".ljust(44, "<"),
            "1234567897BGR8001014M3501017".ljust(44, "<"),
        ])
        
        result = self.env['res.partner'].decode_mrz(mrz_data)
        self.assertEqual(result['document_type'], 'P')
        self.assertEqual(result['first_name'].strip(), 'IVAN PETROV')
        self.assertEqual(result['last_name'].strip(), 'BULGARIAN')
        self.assertEqual(result['country_code'], 'BGR')
        
        # Test invalid MRZ
        with self.assertRaises(ValueError):
            self.env['res.partner'].decode_mrz("INVALID")
            
        # Test ID card MRZ (3 lines of 30)
        id_mrz = "\n".join([
            "IDBGR1234567897".ljust(30, "<"),
            "8001014M3501017BGR".ljust(30, "<"),
            "BULGARIAN<<IVAN<PETROV".ljust(30, "<"),
        ])
        
        result = self.env['res.partner'].decode_mrz(id_mrz)
        self.assertEqual(result['document_type'], 'I')
        
    def test_res_partner_check_inconsistencies(self):
        """Test timestamp inconsistency checks"""
        # This tests the fixed bug in check_for_ts_inconsistencies
        ag1 = self.env['hr.rfid.access.group'].create({
            'name': f'AG Check 1 {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        ag2 = self.env['hr.rfid.access.group'].create({
            'name': f'AG Check 2 {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        
        door = self._create_test_door('Check Door')
        ag1.add_doors(door)
        ag2.add_doors(door)
        
        self.test_partner_2.add_acc_gr(ag1)
        self.test_partner_2.add_acc_gr(ag2)
        
        # This should call check_for_ts_inconsistencies
        self.test_partner_2.check_for_ts_inconsistencies()
        
    def test_res_partner_relay_controller_validation(self):
        """Test relay controller concurrent access validation"""
        # Create relay controller
        controller = self.env['hr.rfid.ctrl'].create({
            'name': f'Relay Controller {self.unique_suffix}',
            'ctrl_id': 888,
            'webstack_id': self.test_webstack_10_3_id.id,
            'hw_version': '31',
            'mode': 3,  # One relay for a card
        })
        
        door, door2 = self.env['hr.rfid.door'].create([{
            'name': f'Relay Door {number}',
            'number': number,
            'controller_id': controller.id,
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
        } for number in (1, 2)])
        
        # Create two access groups, each with one of its doors
        ag1 = self.env['hr.rfid.access.group'].create({
            'name': f'AG Relay 1 {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        ag1.add_doors(door)
        
        ag2 = self.env['hr.rfid.access.group'].create({
            'name': f'AG Relay 2 {self.unique_suffix}',
            'company_id': self.test_company_id,
        })
        ag2.add_doors(door2)
        
        # Add first access group
        self.test_partner_2.write({'hr_rfid_access_group_ids': [(0, 0, {'access_group_id': ag1.id})]})
        
        # Try to add second, as on the form of the contact - should fail
        with self.assertRaises(ValidationError) as cm:
            self.test_partner_2.write({'hr_rfid_access_group_ids': [(0, 0, {'access_group_id': ag2.id})]})
        self.assertIn('cannot give access to multiple doors', str(cm.exception))
        
    # ===== RES.COMPANY TESTS =====
    
    def test_res_company_sequence_creation(self):
        """Test sequence creation for new company"""
        company_name = f'Test Company Seq {self.unique_suffix}'
        company = self.env['res.company'].create({
            'name': company_name,
        })
        
        # Check sequence was created
        sequence = self.env['ir.sequence'].search([
            ('code', '=', 'base.rfid.service'),
            ('company_id', '=', company.id)
        ])
        self.assertTrue(sequence, 'Sequence should be created for new company')
        self.assertEqual(sequence.code, 'base.rfid.service')
        
    # ===== MULTI-COMPANY TESTS =====
    
    def test_multi_company_support(self):
        """Test complete multi-company functionality"""
        # Create service in company 2
        ag_c2 = self.env['hr.rfid.access.group'].create({
            'name': f'AG Company 2 {self.unique_suffix}',
            'company_id': self.test_company_2.id,
        })
        
        service_c2 = self.env['rfid.service'].with_company(self.test_company_2).create({
            'name': f'Service Company 2 {self.unique_suffix}',
            'company_id': self.test_company_2.id,
            'service_type': 'time',
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
            'time_interval_number': 1,
            'time_interval_type': 'days',
            'access_group_id': ag_c2.id,
        })
        
        # Verify isolation
        services_c1 = self.env['rfid.service'].search([
            ('company_id', '=', self.test_company_id)
        ])
        self.assertNotIn(service_c2, services_c1)
        
        # Test sequence creation for company 2
        sequence_c2 = self.env['ir.sequence'].search([
            ('code', '=', 'base.rfid.service'),
            ('company_id', '=', self.test_company_2.id)
        ])
        self.assertTrue(sequence_c2)
        
    # ===== TIMEZONE AND CALCULATION TESTS =====
    
    def test_timezone_conversions(self):
        """Test timezone handling in calculations"""
        # Set user timezone
        self.env.user.tz = 'Europe/Sofia'  # UTC+2/+3
        
        service = self._create_test_service()
        service.time_interval_type = 'hours'
        service.time_interval_start = 14  # 2 PM local
        
        wizard = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
            default_card_number='0000000001',
        ).create({})
        
        start = wizard._calc_start()
        # 14:00 Sofia = 12:00 UTC (winter) or 11:00 UTC (summer)
        self.assertIn(start.hour, [11, 12])
        
    def test_service_time_calculations(self):
        """Test all time interval calculations"""
        self.env.user.tz = 'Europe/Sofia'
        test_cases = [
            ('hours', 10, 14, 4),
            ('days', 0, 0, 1),
            ('weeks', 0, 0, 1),
            ('months', 0, 0, 1),
        ]
        
        for interval_type, start_hour, end_hour, number in test_cases:
            service = self._create_test_service()
            service.time_interval_type = interval_type
            service.time_interval_start = start_hour
            service.time_interval_end = end_hour
            service.time_interval_number = number
            
            wizard = self.env['rfid.service.sale.wiz'].with_context(
                default_service_id=service.id,
                default_card_number=f'7777{interval_type[:2]}{start_hour:02d}{end_hour:02d}',
            ).create({})
            
            # The hours of a service are those of the customer's clock
            start = self._in_sofia(wizard._calc_start())
            end = self._in_sofia(wizard._calc_end())
            
            if interval_type == 'hours':
                self.assertEqual(start.hour, start_hour)
                # For hours, end should be on same day
                # (a service whose hours are over for today starts tomorrow)
                self.assertEqual(self._in_sofia(wizard.start_date).date(), end.date())
                self.assertEqual(end.hour, end_hour)
            else:
                # For other intervals, should start at midnight
                self.assertEqual(start.hour, 0)
                
    # ===== HELPER METHODS =====
    
    def _create_test_service(self, **kwargs):
        """Create test service with defaults"""
        # Ensure access group has doors
        ag = kwargs.get('access_group_id', self.test_ag_partner_1)
        if isinstance(ag, int):
            ag = self.env['hr.rfid.access.group'].browse(ag)
        if not ag.all_door_ids:
            door = self._create_test_door(f'Service Door {self.unique_suffix}')
            ag.add_doors(door)
            
        vals = {
            'name': kwargs.get('name', f'Test Service {self.unique_suffix}'),
            'company_id': kwargs.get('company_id', self.test_company_id),
            'service_type': kwargs.get('service_type', 'time_count'),
            'visits': kwargs.get('visits', '1'),
            'card_type': kwargs.get('card_type', self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id),
            'time_interval_number': kwargs.get('time_interval_number', 4),
            'time_interval_type': kwargs.get('time_interval_type', 'hours'),
            'time_interval_start': kwargs.get('time_interval_start', 10),
            'time_interval_end': kwargs.get('time_interval_end', 14),
            'access_group_id': kwargs.get('access_group_id', ag.id if hasattr(ag, 'id') else ag),
        }
        vals.update(kwargs)
        return self.env['rfid.service'].create(vals)
        
    def _create_test_door(self, name='Test Door'):
        """Create test door with controller"""
        controller = self.env['hr.rfid.ctrl'].create({
            'name': f'Controller for {name}',
            'ctrl_id': self.env['hr.rfid.ctrl'].search([], order='ctrl_id desc', limit=1).ctrl_id + 1,
            'webstack_id': self.test_webstack_10_3_id.id,
        })
        
        return self.env['hr.rfid.door'].create({
            'name': name,
            'number': 1,
            'controller_id': controller.id,
            'card_type': self.env.ref('hr_rfid.hr_rfid_card_type_barcode').id,
        })
        
    def _end_the_standing_access(self):
        """The customer of the base class may enter for ever: nothing can be sold to them."""
        self.test_partner_ag_rel.write({
            'activate_on': fields.Datetime.now() - timedelta(days=2),
            'expiration': fields.Datetime.now() - timedelta(days=1),
        })

    def _in_sofia(self, moment):
        return pytz.UTC.localize(moment).astimezone(pytz.timezone('Europe/Sofia'))

    def _create_service_sale(self, partner, service, **kwargs):
        """Create service sale via wizard"""
        start_offset = kwargs.get('start_offset_days', 0)
        end_offset = kwargs.get('end_offset_days', 1)
        
        wizard = self.env['rfid.service.sale.wiz'].with_context(
            default_service_id=service.id,
            default_partner_id=partner.id,
            default_card_number=kwargs.get('card_number', f'44{partner.id:08d}{start_offset:02d}{end_offset:02d}'),
        ).create({})
        
        if start_offset != 0 or end_offset != 1:
            wizard.start_date = fields.Datetime.now() + timedelta(days=start_offset)
            wizard.end_date = fields.Datetime.now() + timedelta(days=end_offset)
            
        wizard.write_card()
        
        return self.env['rfid.service.sale'].search([
            ('partner_id', '=', partner.id),
            ('service_id', '=', service.id),
        ], order='id desc', limit=1)  # all are created at one moment here
