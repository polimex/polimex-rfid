# Copyright 2024 Polimex Holding Ltd..
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import logging

from odoo import Command, fields
from odoo.tests.common import HttpCase, TransactionCase, new_test_user, tagged

from odoo.addons.hr_rfid.tests.controller import RFIDController
from odoo.addons.hr_rfid.tests.hardware import one_door

_logger = logging.getLogger(__name__)


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_apb')
class TestZoneCreation(RFIDController, HttpCase):
    """Test zone CRUD operations."""
    _registry_readonly_enabled = False

    def test_create_zone(self):
        """Test creating a basic zone."""
        zone = self.env['hr.rfid.zone'].create({
            'name': 'Test Zone',
            'company_id': self.test_company_id,
        })
        self.assertTrue(zone.id, 'Zone should be created')
        self.assertEqual(zone.name, 'Test Zone')

    def test_duplicate_zone(self):
        """Duplicate opens the copy, one zone, not the copy together with the original."""
        zone = self.env['hr.rfid.zone'].create({
            'name': 'Test Zone',
            'company_id': self.test_company_id,
        })
        copied = zone.copy()
        self.assertEqual(len(copied), 1)
        self.assertNotEqual(copied, zone)

    def test_create_apb_zone(self):
        """Test creating anti-passback zone."""
        zone = self.env['hr.rfid.zone'].create({
            'name': 'APB Zone',
            'company_id': self.test_company_id,
            'anti_pass_back': True,
        })
        self.assertTrue(zone.anti_pass_back, 'Zone should have APB enabled')

    def test_zone_add_doors(self):
        """Test adding doors to a zone."""
        self._add_iCon110()
        zone = self.env['hr.rfid.zone'].create({
            'name': 'Zone With Doors',
            'company_id': self.test_company_id,
            'door_ids': [(4, d.id) for d in self.c_110.door_ids],
        })
        self.assertEqual(len(zone.door_ids), len(self.c_110.door_ids),
                         'Zone should contain controller doors')

    def test_zone_department_filter(self):
        """Test zone with department filter."""
        zone = self.env['hr.rfid.zone'].create({
            'name': 'Department Zone',
            'company_id': self.test_company_id,
            'permitted_department_ids': [(4, self.test_department_id.id)],
        })
        self.assertIn(self.test_department_id, zone.permitted_department_ids)

    def test_zone_tag_filter(self):
        """Test zone with employee tag filter."""
        zone = self.env['hr.rfid.zone'].create({
            'name': 'Tag Zone',
            'company_id': self.test_company_id,
            'permitted_employee_category_ids': [(4, self.test_employee_tag1_id.id)],
        })
        self.assertIn(self.test_employee_tag1_id,
                      zone.permitted_employee_category_ids)


@tagged('standard', 'post_install', '-at_install', 'rfid', 'rfid_apb')
class TestAntiPassback(RFIDController, HttpCase):
    """Test anti-passback zone functionality."""
    _registry_readonly_enabled = False

    def _setup_apb_environment(self):
        """Set up controllers and access groups for APB testing."""
        self._add_iCon110()
        self._add_iCon115()
        self._add_iCon130()
        self._add_Turnstile()

        # Change modes for APB support
        self._change_mode(self.c_110, 1)
        self.assertTrue(self.c_110.mode == 1)
        self._change_mode(self.c_115, 1)
        self.assertTrue(self.c_115.mode == 1)
        self._change_mode(self.c_130, 2)
        self.assertTrue(self.c_130.mode == 2)

        # Add doors to partner AG
        add_door_wiz = self.env['hr.rfid.access.group.wizard'].with_context(
            {'active_ids': [self.test_ag_partner_1.id]}).create([{
            'door_ids': [
                (4, self.c_110.door_ids[0].id, 0),
                (4, self.c_115.door_ids[0].id, 0),
                (4, self.c_turnstile.door_ids[0].id, 0),
                (4, self.c_130.door_ids[0].id, 0),
                (4, self.c_130.door_ids[1].id, 0),
            ]
        }])
        add_door_wiz.add_doors()
        add_door_wiz.unlink()
        # Clear partner card add commands (1 partner card per controller)
        self._check_cmd_add_card_and_remove(self.c_110, 1, 3)
        self._check_cmd_add_card_and_remove(self.c_115, 1, 3)
        self._check_cmd_add_card_and_remove(self.c_130, 1, 15)
        self._check_cmd_add_card_and_remove(self.c_turnstile, 1, 3)

        # Add doors to employee AG (needed for card_door_rel and APB flag updates)
        add_door_wiz2 = self.env['hr.rfid.access.group.wizard'].with_context(
            {'active_ids': [self.test_ag_employee_1.id]}).create([{
            'door_ids': [
                (4, self.c_110.door_ids[0].id, 0),
                (4, self.c_115.door_ids[0].id, 0),
                (4, self.c_turnstile.door_ids[0].id, 0),
                (4, self.c_130.door_ids[0].id, 0),
                (4, self.c_130.door_ids[1].id, 0),
            ]
        }])
        add_door_wiz2.add_doors()
        add_door_wiz2.unlink()
        # Clear employee card add commands (2 employee cards per controller)
        self._check_cmd_add_card_and_remove(self.c_110, 2, 3)
        self._check_cmd_add_card_and_remove(self.c_115, 2, 3)
        self._check_cmd_add_card_and_remove(self.c_130, 2, 15)
        self._check_cmd_add_card_and_remove(self.c_turnstile, 2, 3)

    # Fixed: hr_rfid_command.py:1046 now uses from_controller context
    def test_apb_zone_creation_generates_commands(self):
        """Test that creating APB zone generates APB flag commands."""
        self._setup_apb_environment()

        test_apb_zone = self.env['hr.rfid.zone'].create({
            'name': 'Test APB Zone',
            'company_id': self.test_company_id,
            'anti_pass_back': True,
            'door_ids': [
                (4, self.c_110.door_ids[0].id, 0),
                (4, self.c_115.door_ids[0].id, 0),
                (4, self.c_130.door_ids[0].id, 0),
                (4, self.c_130.door_ids[1].id, 0),
                (4, self.c_turnstile.door_ids[0].id, 0),
            ]
        })

        # Process APB mode commands
        response = self._hearbeat(self.test_webstack_10_3_id)
        while response['cmd']['c'] == 'DE':
            # One for each controller, with the last word on its doors.
            response = self._send_cmd_response(response)

        # APB flag update commands should be generated (3 cards: 2 employee + 1 partner)
        self._check_cmd_add_card_and_remove(self.c_110, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_115, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_130, count=3, rights=0, mask=96)
        self._check_cmd_add_card_and_remove(self.c_turnstile, count=3, rights=0, mask=64)

    # Fixed: hr_rfid_command.py:1046 now uses from_controller context
    def test_apb_entry_event_updates_flags(self):
        """Test APB entry event generates flag update commands."""
        self._setup_apb_environment()

        test_apb_zone = self.env['hr.rfid.zone'].create({
            'name': 'Test APB Zone',
            'company_id': self.test_company_id,
            'anti_pass_back': True,
            'door_ids': [
                (4, self.c_110.door_ids[0].id, 0),
                (4, self.c_115.door_ids[0].id, 0),
                (4, self.c_130.door_ids[0].id, 0),
                (4, self.c_130.door_ids[1].id, 0),
                (4, self.c_turnstile.door_ids[0].id, 0),
            ]
        })

        # Process APB mode commands
        response = self._hearbeat(self.test_webstack_10_3_id)
        while response['cmd']['c'] == 'DE':
            # One for each controller, with the last word on its doors.
            response = self._send_cmd_response(response)

        # Clear initial APB flag commands (3 cards: 2 employee + 1 partner)
        self._check_cmd_add_card_and_remove(self.c_110, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_115, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_130, count=3, rights=0, mask=96)
        self._check_cmd_add_card_and_remove(self.c_turnstile, count=3, rights=0, mask=64)

        # Make Granted entry event on turnstile (event_code=3 → event_action='1' Granted)
        self._make_event(self.c_turnstile, reader=1, event_code=3)

        # Check APB flag update commands for other doors
        self._check_cmd_add_card_and_remove(self.c_110, count=1, rights=64, mask=64)
        self._check_cmd_add_card_and_remove(self.c_115, count=1, rights=64, mask=64)
        self._check_cmd_add_card_and_remove(self.c_130, count=1, rights=96, mask=96)

    # Fixed: hr_rfid_command.py:1046 now uses from_controller context
    def test_apb_zone_tracks_employees(self):
        """Test APB zone tracks employees inside."""
        self._setup_apb_environment()

        test_apb_zone = self.env['hr.rfid.zone'].create({
            'name': 'Test APB Zone',
            'company_id': self.test_company_id,
            'anti_pass_back': True,
            'door_ids': [
                (4, self.c_110.door_ids[0].id, 0),
                (4, self.c_115.door_ids[0].id, 0),
                (4, self.c_130.door_ids[0].id, 0),
                (4, self.c_130.door_ids[1].id, 0),
                (4, self.c_turnstile.door_ids[0].id, 0),
            ]
        })

        # Process APB mode commands
        response = self._hearbeat(self.test_webstack_10_3_id)
        while response['cmd']['c'] == 'DE':
            # One for each controller, with the last word on its doors.
            response = self._send_cmd_response(response)

        # Clear initial APB flag commands (3 cards: 2 employee + 1 partner)
        self._check_cmd_add_card_and_remove(self.c_110, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_115, count=3, rights=0, mask=64)
        self._check_cmd_add_card_and_remove(self.c_130, count=3, rights=0, mask=96)
        self._check_cmd_add_card_and_remove(self.c_turnstile, count=3, rights=0, mask=64)

        # Make Granted entry event on turnstile (event_code=3 → event_action='1' Granted)
        self._make_event(self.c_turnstile, reader=1, event_code=3)

        # Check employee is tracked in zone
        self.assertTrue(test_apb_zone.employee_ids.ids == self.test_employee_id.ids,
                        'Employee should be tracked inside APB zone')

        # Clear remaining commands
        self._check_cmd_add_card_and_remove(self.c_110, count=1, rights=64, mask=64)
        self._check_cmd_add_card_and_remove(self.c_115, count=1, rights=64, mask=64)
        self._check_cmd_add_card_and_remove(self.c_130, count=1, rights=96, mask=96)

        self._check_no_cmd(self.c_110)
        self._check_no_cmd(self.c_115)
        self._check_no_cmd(self.c_130)
        self._check_no_cmd(self.c_turnstile)


@tagged('post_install', '-at_install', 'rfid', 'rfid_apb', 'rfid_apb_doors')
class TestTheDoorsFollowTheirZone(TransactionCase):
    """A zone with anti-passback refuses a second entry at every door it has.

    The zone is what a person sets; its doors and their controllers follow,
    whichever part of the zone was changed.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.hall = one_door(cls.env, 'Hall', 7191, 5)[0]
        cls.gym, cls.gym_in, cls.gym_out = one_door(cls.env, 'Gym', 7192, 6)
        cls.yard = one_door(cls.env, 'Yard', 7193, 7)[0]
        cls.group = cls.env['hr.rfid.access.group'].create({'name': 'All doors'})
        cls.group.add_doors(cls.hall | cls.gym | cls.yard)
        cls.guest = cls.env['res.partner'].create({'name': 'Guest'})
        cls.env['hr.rfid.access.group.contact.rel'].create({
            'access_group_id': cls.group.id,
            'contact_id': cls.guest.id,
        })
        cls.card = cls.env['hr.rfid.card'].create({
            'number': '0719100001',
            'contact_id': cls.guest.id,
        })
        cls.zone = cls._zone('Sports centre', cls.hall | cls.gym)

    @classmethod
    def _zone(cls, name, doors, anti_pass_back=True):
        return cls.env['hr.rfid.zone'].create({
            'name': name,
            'anti_pass_back': anti_pass_back,
            'door_ids': [Command.set(doors.ids)],
        })

    def _delivered(self):
        """The controllers got all that was asked of them until now."""
        self.env['hr.rfid.command'].search([('status', '=', 'Wait')]).status = 'Success'

    def _told(self, door):
        """What the controller of this door is told about its anti-passback."""
        return self.env['hr.rfid.command'].search([
            ('controller_id', '=', door.controller_id.id),
            ('cmd', '=', 'DE'),
            ('status', '=', 'Wait'),
        ]).mapped('cmd_data')

    def _next_way(self, door):
        """Which way the card may pass next, as the controller is told."""
        flags = self.env['hr.rfid.command'].search([
            ('controller_id', '=', door.controller_id.id),
            ('cmd', '=', 'D1'),
            ('status', '=', 'Wait'),
            ('card_number', '=', self.card.internal_number),
        ])
        return [
            'out' if int(flag.rights_data) & 0x40 else 'in'
            for flag in flags if int(flag.rights_mask) & 0x40
        ]

    def _passes(self, reader):
        return self.env['hr.rfid.event.user'].create({
            'contact_id': self.guest.id,
            'card_id': self.card.id,
            'door_id': reader.door_id.id,
            'reader_id': reader.id,
            'event_action': '1',
            'event_time': fields.Datetime.now(),
        })

    def test_a_door_added_to_the_zone_refuses_a_second_entry_as_the_others_do(self):
        self._delivered()

        self.env['hr.rfid.zone.doors.wiz'].with_context(
            active_ids=self.zone.ids).create({
                'door_ids': [Command.set(self.yard.ids)],
            }).add_doors()

        self.assertTrue(self.zone.anti_pass_back)
        for door in self.hall | self.gym | self.yard:
            self.assertTrue(door.apb_mode, door.name)
        self.assertEqual(self._told(self.yard), ['01'])
        self.assertEqual(self._next_way(self.yard), ['in'])
        # NEGATIVE: the doors already in the zone are told nothing new.
        self.assertFalse(self._told(self.hall) + self._told(self.gym))

    def test_a_door_taken_out_of_the_zone_lets_in_twice_and_the_rest_do_not(self):
        self._delivered()

        self.env['hr.rfid.zone.doors.wiz'].with_context(
            active_ids=self.zone.ids).create({
                'door_ids': [Command.set(self.gym.ids)],
            }).remove_doors()

        self.assertFalse(self.gym.apb_mode)
        self.assertEqual(self._told(self.gym), ['00'])
        self.assertTrue(self.hall.apb_mode)
        self.assertFalse(self._told(self.hall))

    def test_a_door_another_such_zone_still_holds_keeps_refusing(self):
        other = self._zone('Gym only', self.gym)
        self._delivered()

        self.zone.door_ids = self.hall
        self.assertTrue(self.gym.apb_mode, 'Taken out, the other zone holds it')

        self.zone.door_ids = self.hall | self.gym
        self.zone.anti_pass_back = False
        self.assertTrue(self.gym.apb_mode, 'Switched off, the other zone holds it')
        self.assertFalse(self._told(self.gym))
        self.assertFalse(self.hall.apb_mode)

        other.anti_pass_back = False
        self.assertFalse(self.gym.apb_mode, 'Nobody holds it any more')

    def test_a_zone_the_user_does_not_see_holds_its_door_too(self):
        """The zone of another company on the same door."""
        self._zone('Neighbours', self.gym).company_id = self.env['res.company'].create(
            {'name': 'Neighbours'})
        manager = new_test_user(
            self.env, login='zones_manager',
            groups='base.group_user,hr_rfid.hr_rfid_group_manager')

        self.zone.with_user(manager).door_ids = self.hall

        self.assertTrue(self.gym.apb_mode)

    def test_who_is_inside_is_worked_out_for_those_the_user_does_not_see_too(self):
        """A person of another company was inside before the doors changed."""
        stranger = self.env['hr.employee'].create({
            'name': 'Neighbour',
            'company_id': self.env['res.company'].create({'name': 'Neighbours'}).id})
        self.zone.employee_ids = stranger
        manager = new_test_user(
            self.env, login='zones_manager',
            groups='base.group_user,hr.group_hr_user,hr_rfid.hr_rfid_group_manager')
        self.assertFalse(self.zone.with_user(manager).employee_ids, 'The manager does not see them')

        self.zone.with_user(manager).door_ids = self.hall

        self.zone.invalidate_recordset()
        self.assertFalse(self.zone.employee_ids)

    def test_who_is_inside_stays_inside_also_when_the_user_does_not_see_them(self):
        """Somebody of another company badged in: the list for an evacuation."""
        neighbours = self.env['res.company'].create({'name': 'Neighbours'})
        stranger = self.env['hr.employee'].create({
            'name': 'Neighbour',
            'company_id': neighbours.id,
            'department_id': self.env['hr.department'].create({
                'name': 'Neighbours',
                'company_id': neighbours.id,
                'hr_rfid_allowed_access_groups': [Command.set(self.group.ids)],
            }).id,
        })
        self.env['hr.rfid.access.group.employee.rel'].create({
            'access_group_id': self.group.id,
            'employee_id': stranger.id,
        })
        card = self.env['hr.rfid.card'].create({
            'number': '0719100002',
            'employee_id': stranger.id,
        })
        self.env['hr.rfid.event.user'].create({
            'employee_id': stranger.id,
            'card_id': card.id,
            'door_id': self.gym.id,
            'reader_id': self.gym_in.id,
            'event_action': '1',
            'event_time': fields.Datetime.now(),
        })
        self.assertEqual(self.zone.employee_ids, stranger, 'The starting point')
        manager = new_test_user(
            self.env, login='zones_manager',
            groups='base.group_user,hr.group_hr_user,hr_rfid.hr_rfid_group_manager')
        self.assertFalse(self.zone.with_user(manager).employee_ids, 'The manager does not see them')

        self.zone.with_user(manager).door_ids = self.hall | self.gym | self.yard

        self.zone.invalidate_recordset()
        self.assertEqual(self.zone.employee_ids, stranger)

    def test_a_manager_changes_the_doors_and_deletes_the_zone(self):
        manager = new_test_user(
            self.env, login='zones_manager',
            groups='base.group_user,hr_rfid.hr_rfid_group_manager')
        zone = self.zone.with_user(manager)

        zone.door_ids = self.hall | self.yard
        self.assertFalse(self.gym.apb_mode)
        self.assertTrue(self.yard.apb_mode)

        zone.unlink()
        self.assertFalse(self.hall.apb_mode)
        self.assertFalse(self.yard.apb_mode)

    def test_a_zone_without_anti_passback_does_not_hold_the_door(self):
        self._zone('Gym, only counted', self.gym, anti_pass_back=False)

        self.zone.door_ids = self.hall

        self.assertFalse(self.gym.apb_mode)

    def test_a_deleted_zone_lets_go_of_its_doors(self):
        """Nothing is left to say which way a person may pass next."""
        self._delivered()

        self.zone.unlink()

        for door in self.hall | self.gym:
            self.assertFalse(door.apb_mode, door.name)
            self.assertEqual(self._told(door), ['00'], door.name)

    def test_a_deleted_zone_leaves_the_door_another_such_zone_holds(self):
        self._zone('Gym only', self.gym)

        self.zone.unlink()

        self.assertTrue(self.gym.apb_mode)
        self.assertFalse(self.hall.apb_mode)

    def test_a_deleted_zone_that_only_counts_does_not_touch_its_doors(self):
        """The mode of a door may also be set on the door itself."""
        plain = self._zone('Yard', self.yard, anti_pass_back=False)
        self.yard.apb_mode = True

        plain.unlink()

        self.assertTrue(self.yard.apb_mode)

    def test_two_zones_switched_off_together_let_go_of_the_door_they_share(self):
        both = self.zone | self._zone('Gym only', self.gym)

        both.write({'anti_pass_back': False})

        self.assertFalse(self.gym.apb_mode)

    def test_switched_on_all_its_doors_refuse(self):
        plain = self._zone('Yard', self.yard, anti_pass_back=False)
        self.assertFalse(self.yard.apb_mode)

        plain.anti_pass_back = True

        self.assertTrue(self.yard.apb_mode)

    def test_a_zone_that_only_counts_does_not_touch_its_doors(self):
        """The mode of a door may also be set on the door itself."""
        plain = self._zone('Yard', self.yard, anti_pass_back=False)
        self.yard.apb_mode = True

        plain.door_ids = self.yard | self.hall
        plain.door_ids = self.hall

        self.assertTrue(self.yard.apb_mode)
        self.assertTrue(self.hall.apb_mode)

    def test_who_is_inside_stays_inside_when_a_door_is_added(self):
        self._passes(self.gym_in)
        self.zone.contact_ids = self.guest
        self._delivered()

        self.zone.door_ids = self.hall | self.gym | self.yard

        self.assertEqual(self.zone.contact_ids, self.guest)
        self.assertEqual(self._next_way(self.yard), ['out'])

    def test_a_change_of_two_zones_empties_only_the_one_with_anti_passback(self):
        """The list of people in one zone does not leak into the next."""
        counted = self._zone('Yard', self.yard, anti_pass_back=False)
        counted.contact_ids = self.guest
        self.zone.contact_ids = self.guest
        asked = {'door_ids': [Command.link(self.yard.id)]}

        (self.zone | counted).write(asked)

        self.assertFalse(self.zone.contact_ids, 'No passage says the guest is inside')
        self.assertEqual(counted.contact_ids, self.guest)
        self.assertEqual(asked, {'door_ids': [Command.link(self.yard.id)]})
