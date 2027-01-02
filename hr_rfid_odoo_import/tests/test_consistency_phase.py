# -*- coding: utf-8 -*-
"""Финалният валидатор: целта гарантира за целостта си, поименно.

Бизнес твърдения (собственик, 2026-08-16, при живата загуба на събития):
1. "имаме ли накрая валидатор дали данните са консистентни?" - последната
   фаза проверява цялото, а не броя на парчетата.
2. Камера с празен списък четци губи всяко разпознаване - точно живият
   случай: четците бяха там, вързани по camera_id, а списъкът празен.
3. "контролерите също имат верига от модул през контролер, четец врати" -
   веригата на достъпа се проверява по всичките ѝ звена.
4. Нарушение се НАЗОВАВА (кой запис), не само се брои.
5. Пренесеният камерен парк получава списъците си от самия импорт - и
   повторен прогон ЛЕКУВА вече пренесена инсталация.
"""
from odoo.tests.common import TransactionCase, tagged

from ..models.importers.camera_importer import CameraImporter
from ..models.importers.consistency_importer import ConsistencyImporter
from ..models.importers.phase import registry
from .test_company_scope import _FakeSource


@tagged('post_install', '-at_install', 'rfid_odoo_import', 'rfid_import_consistency')
class TestConsistencyPhase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env['res.company'].create({'name': 'Consistency Tenant'})
        cls.company_map = {101: cls.company.id}

    def _rows(self, data=None):
        base = _FakeSource(self.env, dict(self.company_map), {}, data or {})
        importer = ConsistencyImporter(base)
        importer.run(None)
        return {r['model']: r for r in importer.results}

    def _camera(self, name='Вход'):
        if 'cctv.camera' not in self.env:
            self.skipTest('камерите не са част от тази инсталация')
        return self.env['cctv.camera'].create({
            'name': name, 'ip_address': '10.0.0.9', 'username': 'admin',
            'password': 'x', 'brand': 'hikvision', 'tz': 'Europe/Sofia',
            'company_id': self.company.id,
        })

    def test_the_checks_come_after_all_the_data(self):
        """Проверка преди данните не значи нищо - значи вървят последни.

        Накрая има ДВЕ проверки и редът им е смислов: първо тази, която гледа
        дали пренесеното се държи (вериги, собственици, фирми), после сверката
        с другата система, която пита нея за числата ѝ. Сверката е последна,
        защото сравнява с ВСИЧКО, което е дошло - включително онова, което
        предната проверка може да е оплакала.
        """
        order = [cls.NAME for cls in registry()]
        self.assertEqual(
            order[-2:],
            ['Consistency check', 'Reconciliation with the other system'],
            'Двете заключителни проверки не са последни или са разменени: %s'
            % order[-3:],
        )
        data_phases = order[:-2]
        self.assertNotIn(
            'Consistency check', data_phases,
            'Валидаторът върви преди фаза с данни - тогава той гледа половин '
            'цел и мълчи за другата половина',
        )

    def test_a_clean_target_reports_every_check_green(self):
        rows = self._rows()
        self.assertTrue(rows, 'валидаторът не отчете нито една проверка')
        bad = {name: r for name, r in rows.items() if r['status'] != 'done'}
        self.assertFalse(bad, 'чиста цел, а проверки се оплакват: %s' % bad)

    def test_a_camera_with_an_empty_reader_list_is_named(self):
        """Живият случай: четците вързани по camera_id, списъкът празен.

        Създаването на камера авто-провизира четците И списъка - затова
        празният списък тук се прави изрично, точно каквото завари живият
        обект след преноса."""
        camera = self._camera('ВХОД ХАН БОГРОВ')
        camera.reader_ids = [(5, 0, 0)]
        row = [r for name, r in self._rows().items() if 'drop their events' in name]
        self.assertTrue(row, 'липсва проверката за камерните списъци')
        self.assertEqual(row[0]['status'], 'error')
        self.assertIn('ВХОД ХАН БОГРОВ', row[0]['error'],
                      'нарушителят не е назован - операторът няма къде да търси')

    def test_a_controller_behind_an_archived_module_is_named(self):
        """Архивиран модул скрива всичко под себе си от фирмените обхвати."""
        webstack = self.env['hr.rfid.webstack'].create({
            'name': 'Скрит модул', 'serial': '445566', 'key': '0000',
            'company_id': self.company.id, 'available': 'a',
            'tz': 'Europe/Sofia', 'active': True,
        })
        self.env['hr.rfid.ctrl'].create({
            'name': 'Контролер зад завесата', 'ctrl_id': 5,
            'webstack_id': webstack.id,
        })
        webstack.active = False
        row = [r for name, r in self._rows().items() if 'archived module' in name]
        self.assertTrue(row)
        self.assertEqual(row[0]['status'], 'error')
        self.assertIn('Контролер зад завесата', row[0]['error'])

    def test_the_transfer_itself_fills_the_camera_reader_list(self):
        """Импортът пълни списъка; повторен прогон лекува заварена дупка."""
        camera = self._camera('ИЗХОД ХАН БОГРОВ')
        reader = self.env['hr.rfid.reader'].search(
            [('camera_id', '=', camera.id)], limit=1)
        self.assertTrue(reader, 'камерата не е авто-провизирала четците си')
        camera.reader_ids = [(5, 0, 0)]
        self.assertFalse(camera.reader_ids, 'списъкът не се изпразни')
        base = _FakeSource(self.env, dict(self.company_map), {},
                           {'cctv.camera': []})
        base.id_map['cctv.camera'] = {901: camera.id}
        CameraImporter(base)._link_camera_readers()
        self.assertIn(reader, camera.reader_ids,
                      'списъкът на камерата остана празен - събитията ѝ ще '
                      'се губят точно както на живия обект')

    def test_a_camera_of_an_earlier_pass_gets_its_reader_list_and_is_named(self):
        camera = self._camera('ИЗХОД')
        readers = self.env['hr.rfid.reader'].search([('camera_id', '=', camera.id)])
        camera.reader_ids = [(5, 0, 0)]
        base = _FakeSource(self.env, dict(self.company_map), {},
                           {'cctv.camera': [{'id': 902}]})
        base.link_existing('cctv.camera', 902, camera.id)
        base.id_map.clear()
        importer = CameraImporter(base)
        importer._cameras_without_password = 0

        importer._link_camera_readers()
        said_before = len(importer.results)
        importer._say_what_is_left_to_do()

        self.assertTrue(readers)
        self.assertEqual(camera.reader_ids, readers)
        self.assertEqual(len(importer.results), said_before + 1,
                         'операторът не разбира, че камерите чакат списъка си')

    def test_a_camera_duplicated_at_the_source_gets_only_its_own_readers(self):
        first, made = self._camera('ВХОД'), self._camera('ВХОД (копие)')
        lonely = self._camera('БЕЗ СВОИ ЧЕТЦИ')
        of_first, own = first.reader_ids, made.reader_ids
        loose = self.env['hr.rfid.reader'].create({
            'name': 'На вратата', 'reader_type': '0', 'number': 3})
        made.reader_ids = lonely.reader_ids = [(5, 0, 0)]
        self.env['hr.rfid.reader'].search([('camera_id', '=', lonely.id)]).camera_id = False
        listed = [911, 912, 913, 914, 915]
        base = _FakeSource(self.env, dict(self.company_map), {}, {'cctv.camera': [
            {'id': 903, 'reader_ids': listed}, {'id': 904, 'reader_ids': listed[:2]}]})
        base.id_map['cctv.camera'] = {903: made.id, 904: lonely.id}
        base.id_map['hr.rfid.reader'] = dict(zip(listed, (of_first + own + loose).ids, strict=True))
        (first | made).write({'serial_number': 'MODEL S1', 'sub_serial_number': 'S1'})
        importer = CameraImporter(base)
        importer._cameras_without_password = 0
        importer._link_camera_readers()
        importer._say_what_is_left_to_do()
        self.assertEqual(first.sub_serial_number, 'S1')
        self.assertFalse(made.serial_number)
        self.assertFalse(made.sub_serial_number)
        self.assertIn(': %s.' % made.name, importer.results[-1]['error'],
                      'операторът не разбира на коя камера да провери връзката')
        self.assertEqual(made.reader_ids, own | loose)
        # Следващото минаване вече не получава списъците от източника.
        base._data['cctv.camera'] = []
        made.reader_ids |= of_first
        importer = CameraImporter(base)
        importer._cameras_without_password = 0
        importer._link_camera_readers()
        importer._say_what_is_left_to_do()
        self.assertIn(': %s.' % made.name, importer.results[-1]['error'])
        self.assertEqual(made.reader_ids, own | loose)
        self.assertEqual(lonely.reader_ids, of_first,
                         'камера без свои четци остана без списъка от източника')

    def test_every_violation_report_names_and_counts_agree(self):
        """Редът казва и броя, и имената - никога само едното."""
        self._camera('Безчетцова').reader_ids = [(5, 0, 0)]
        rows = [r for name, r in self._rows().items() if 'drop their events' in name]
        self.assertEqual(rows[0]['source_count'], 1)
        self.assertTrue(rows[0]['error'])
