# -*- coding: utf-8 -*-
"""Отпуските пътуват с хората - тихо, в реалното си състояние.

Собственикът (2026-08-14): правим HR система - клиентите често имат и
модулите за служители и отпуски, затова прехвърлянето ги носи.

Одобреният отпуск от старата система е ИСТОРИЯ: влиза одобрен, без никой
да получи имейл за преодобряване и без картовият snapshot на
hr_rfid_leave_block да пипне желязото (той реагира на ДЕЙСТВИЕТО одобри,
което историята не изпълнява повторно).
"""
from datetime import date, datetime

from odoo.tests.common import TransactionCase, tagged

from .test_company_scope import _FakeSource


@tagged('post_install', '-at_install', 'rfid_odoo_import', 'rfid_import_leaves')
class TestLeavesComeAcrossQuietly(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if 'hr.leave' not in cls.env:
            raise cls.skipTest(cls, 'hr_holidays не е инсталиран')
        cls.company = cls.env.company
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Leaves Person', 'company_id': cls.company.id})

    def _importer(self, data):
        imp = _FakeSource(self.env, {901: self.company.id},
                          {'import_leaves': True, 'import_people': True}, data)
        imp._set_target_id('hr.employee', 71, self.employee.id)
        return imp

    def _leave_data(self):
        return {
            'hr.leave.type': [
                {'id': 11, 'name': 'Migrated PTO', 'active': True},
            ],
            'hr.leave.allocation': [
                {'id': 21, 'employee_id': 71, 'holiday_status_id': 11,
                 'state': 'validate', 'name': 'Yearly', 'number_of_days': 20.0,
                 'date_from': '2026-01-01'},
            ],
            'hr.leave': [
                {'id': 31, 'employee_id': 71, 'holiday_status_id': 11,
                 'state': 'validate',
                 'date_from': '2026-07-01 06:00:00',
                 'date_to': '2026-07-03 15:00:00',
                 'request_date_from': '2026-07-01',
                 'request_date_to': '2026-07-03',
                 'number_of_days': 3.0, 'name': 'Summer'},
            ],
        }

    def test_an_approved_leave_arrives_approved_and_silent(self):
        """Служителят си вижда старите отпуски одобрени; никой не получава
        писмо за преодобряване; желязото не получава нито една команда."""
        from ..models.importers.leave_importer import LeaveImporter
        imp = self._importer(self._leave_data())
        commands_before = self.env['hr.rfid.command'].search_count([])
        mails_before = self.env['mail.mail'].sudo().search_count([])

        results = LeaveImporter(imp).run(None)

        leave = self.env['hr.leave'].search(
            [('employee_id', '=', self.employee.id)])
        self.assertEqual(len(leave), 1, str(results))
        self.assertEqual(leave.state, 'validate',
                         "Одобреното пристига одобрено, не чака наново")
        self.assertEqual(leave.holiday_status_id.name, 'Migrated PTO')
        self.assertEqual(
            self.env['hr.rfid.command'].search_count([]), commands_before,
            "Нула команди към желязото - историята не пипа контролери")
        self.assertEqual(
            self.env['mail.mail'].sudo().search_count([]), mails_before,
            "Никой не получава писмо за чужд стар отпуск")

    def test_a_second_run_brings_nothing_twice(self):
        """Критерият на собственика важи и тук: безкрайно пускане, нула дубли."""
        from ..models.importers.leave_importer import LeaveImporter
        imp = self._importer(self._leave_data())
        LeaveImporter(imp).run(None)
        first = self.env['hr.leave'].search(
            [('employee_id', '=', self.employee.id)]).ids

        again = self._importer(self._leave_data())
        LeaveImporter(again).run(None)

        self.assertEqual(
            self.env['hr.leave'].search(
                [('employee_id', '=', self.employee.id)]).ids, first,
            "Същите отпуски, същите записи - нищо второ")

    def test_a_refused_leave_is_left_behind_by_design(self):
        """Отказаното и черновите са шум на другата система - НЕ пътуват."""
        from ..models.importers.leave_importer import LeaveImporter
        data = self._leave_data()
        data['hr.leave'].append({
            'id': 32, 'employee_id': 71, 'holiday_status_id': 11,
            'state': 'refuse',
            'date_from': '2026-08-01 06:00:00', 'date_to': '2026-08-02 15:00:00',
            'request_date_from': '2026-08-01', 'request_date_to': '2026-08-02',
            'number_of_days': 2.0, 'name': 'Refused one'})
        imp = self._importer(data)

        LeaveImporter(imp).run(None)

        self.assertEqual(
            self.env['hr.leave'].search_count(
                [('employee_id', '=', self.employee.id)]), 1,
            "Отказаният отпуск не бива да се появява тук")

    def test_shipped_leave_types_are_recognised_not_recreated(self):
        """Стандартният тип от модула не става втори 'Paid Time Off' -
        урокът от видовете карти."""
        from ..models.importers.leave_importer import LeaveImporter
        shipped = self.env['hr.leave.type'].search([], limit=1)
        if not shipped:
            self.skipTest('няма доставени типове')
        data = {'hr.leave.type': [{'id': 12, 'name': shipped.name,
                                   'active': True}],
                'hr.leave.allocation': [], 'hr.leave': []}
        imp = self._importer(data)
        # Източникът "доставя" типа със същия external id като целта.
        src_imd = self.env['ir.model.data'].search(
            [('model', '=', 'hr.leave.type'), ('res_id', '=', shipped.id)],
            limit=1)
        if not src_imd:
            self.skipTest('доставените типове нямат external id тук')
        imp._data['ir.model.data'] = [{
            'id': 900, 'module': src_imd.module, 'name': src_imd.name,
            'model': 'hr.leave.type', 'res_id': 12}]
        before = self.env['hr.leave.type'].search_count([])

        LeaveImporter(imp).run(None)

        self.assertEqual(self.env['hr.leave.type'].search_count([]), before,
                         "Доставеният тип се разпознава, не се създава втори")

    def test_an_absence_of_a_shipped_type_arrives_with_its_balance(self):
        """The usual leave is of a type Odoo itself ships.

        Such a type was counted as linked and not remembered, so every
        absence and every balance of it was left out of the transfer.
        """
        from ..models.importers.leave_importer import LeaveImporter
        kind = self.env.ref('hr_holidays.leave_type_paid_time_off')
        kind.write({'name': 'Renamed here', 'active': True})
        data = self._data_of_a_shipped_type()

        LeaveImporter(self._importer(data)).run(None)
        # Again, with nothing in memory: nothing comes twice.
        again = self._importer(data)
        LeaveImporter(again).run(None)

        ours = [('employee_id', '=', self.employee.id)]
        leave = self.env['hr.leave'].search(ours)
        allocation = self.env['hr.leave.allocation'].search(ours)
        self.assertEqual(len(leave), 1)
        self.assertEqual(len(allocation), 1)
        self.assertEqual(leave.holiday_status_id, kind)
        self.assertEqual(leave.state, 'validate')
        self.assertEqual(allocation.holiday_status_id, kind)
        self.assertEqual(allocation.number_of_days, 20.0)
        self.assertEqual(kind.name, 'Renamed here', "Odoo's own type is not touched")
        self.assertEqual(
            self._importer({})._resolve_from_imd('hr.leave.type', 12), kind.id,
            'The next pass does not know which type it was')

    def test_a_type_brought_as_a_copy_stays_the_one_used(self):
        """The first transfer could not read the external ids of the other
        system and made a copy of the type. A later one can read them: the
        new absences still go where the balances already are."""
        from ..models.importers.leave_importer import LeaveImporter
        data = self._data_of_a_shipped_type()
        absence = data['hr.leave'].pop()
        readable = data.pop('ir.model.data')
        LeaveImporter(self._importer(data)).run(None)
        ours = [('employee_id', '=', self.employee.id)]
        copy = self.env['hr.leave.allocation'].search(ours).holiday_status_id
        self.assertTrue(copy)
        self.assertNotEqual(
            copy, self.env.ref('hr_holidays.leave_type_paid_time_off'))

        data.update({'ir.model.data': readable, 'hr.leave': [absence]})
        LeaveImporter(self._importer(data)).run(None)

        self.assertEqual(self.env['hr.leave'].search(ours).holiday_status_id, copy)

    def _data_of_a_shipped_type(self):
        data = self._leave_data()
        data['hr.leave.type'] = [{'id': 12, 'name': 'Paid Time Off', 'active': True}]
        data['hr.leave.allocation'][0]['holiday_status_id'] = 12
        data['hr.leave'][0]['holiday_status_id'] = 12
        data['ir.model.data'] = [{
            'id': 900, 'module': 'hr_holidays',
            'name': 'leave_type_paid_time_off',
            'model': 'hr.leave.type', 'res_id': 12}]
        return data

    # ── одобрен отпуск над баланса ────────────────────────────

    def _over_the_balance(self, state):
        """Вид отпуск, който иска баланс; балансът е 1 ден, отпускът - 3."""
        data = self._leave_data()
        data['hr.leave.type'][0]['requires_allocation'] = 'yes'
        data['hr.leave.allocation'][0]['number_of_days'] = 1.0
        data['hr.leave'][0]['state'] = state
        return data

    def _run_leaves(self, data):
        from ..models.importers.leave_importer import LeaveImporter
        results = LeaveImporter(self._importer(data)).run(None)
        leaves = self.env['hr.leave'].search(
            [('employee_id', '=', self.employee.id)])
        row = [r for r in results if r['model'] == 'hr.leave'][0]
        return leaves, row

    def test_an_approved_leave_over_the_balance_comes_as_it_was_approved(self):
        """Одобреният отпуск е история: дните са взети.

        Решение на собственика (01.12.2026): пренася се както е, балансът
        на човека излиза отрицателен, видът отпуск на клиента не се пипа.
        Преди това такъв отпуск се отказваше и изчезваше от досието.
        """
        leaves, row = self._run_leaves(self._over_the_balance('validate'))

        self.assertEqual(len(leaves), 1, row)
        self.assertEqual(leaves.state, 'validate')
        self.assertTrue(
            leaves.holiday_status_id.requires_allocation,
            'Видът отпуск е сменен, за да мине отпускът')
        self.assertEqual(row['imported_count'], 1, row)
        self.assertIn('1 absence(s) approved on the other system', row['error'],
                      'Протоколът не казва, че отпускът е над баланса')

    def test_an_approved_leave_within_the_balance_is_not_called_over_it(self):
        """ОТРИЦАТЕЛЕН: обикновеният одобрен отпуск не получава бележката."""
        leaves, row = self._run_leaves(self._leave_data())

        self.assertEqual(len(leaves), 1, row)
        self.assertNotIn('would not be accepted here', row['error'] or '')

    def test_an_approved_leave_over_days_already_taken_here_is_not_forced_in(self):
        """ОТРИЦАТЕЛЕН: балансът не е ключ за всяка врата.

        Одобрен отпуск върху дни, за които тук вече има отпуск, остава
        отказан: два отпуска за едни и същи дни биха броили дните двойно.
        """
        data = self._over_the_balance('validate')
        self._run_leaves(data)
        data['hr.leave'].append(dict(data['hr.leave'][0], id=32, name='Same days'))

        leaves, row = self._run_leaves(data)

        self.assertEqual(len(leaves), 1, 'Втори отпуск върху същите дни е влязъл')
        self.assertEqual(row['skipped_count'], 1, row)

    def test_a_leave_with_only_its_first_approval_is_not_forced_in(self):
        """ОТРИЦАТЕЛЕН: първото одобрение още не е решение."""
        leaves, _row = self._run_leaves(self._over_the_balance('validate1'))

        self.assertFalse(leaves, 'Отпуск само с първо одобрение е влязъл над баланса')

    def test_a_leave_still_waiting_over_the_balance_is_not_forced_in(self):
        """ОТРИЦАТЕЛЕН: неодобрената заявка не е история.

        Тя тепърва ще се одобрява тук, по правилата на тази система;
        ако влезе над баланса, изключението е станало сито.
        """
        leaves, row = self._run_leaves(self._over_the_balance('confirm'))

        self.assertFalse(leaves, 'Неодобрена заявка над баланса е влязла')
        self.assertIn('were not accepted', row['error'])

    def test_outside_the_transfer_the_balance_is_checked_as_before(self):
        """ОТРИЦАТЕЛЕН: никой друг не получава отпуск над баланса."""
        from odoo.exceptions import ValidationError
        self._run_leaves(self._over_the_balance('validate'))
        leave_type = self.env['hr.leave.type'].search(
            [('name', '=', 'Migrated PTO')], limit=1)

        with self.assertRaises(ValidationError):
            self.env['hr.leave'].with_context(
                leave_fast_create=True, leave_skip_state_check=True,
                leave_skip_date_check=True,
            ).create({
                'employee_id': self.employee.id,
                'holiday_status_id': leave_type.id,
                'request_date_from': '2026-08-03',
                'request_date_to': '2026-08-05',
            })
