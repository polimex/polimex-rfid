import logging
from datetime import datetime, time, timedelta

from pytz import UTC, timezone

from odoo import _, api, exceptions, fields, models
from odoo.exceptions import ValidationError

from ..controllers import polimex

_logger = logging.getLogger(__name__)

DEFAULT_TS_LINE = '''01
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00 
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00
                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00 00
                '''.replace(' ', '').replace('\n', '')


class HrRfidTimeSchedule(models.Model):
    _name = 'hr.rfid.time.schedule'
    _inherit = ['mail.thread']
    _description = 'Time Schedule'
    # The AI connector may find time schedules by their name.
    _mcp_search_by_name = True

    name = fields.Char(
        string='Name',
        help='Give this time schedule a descriptive name that helps identify when it\'s used. '
             'For example: "Regular Working Hours", "Night Shift", "Weekend Access", etc.',
        required=True,
        tracking=True,
    )

    number = fields.Integer(
        string='TS Number',
        help='System-assigned time schedule number (0-15). TS 0 is reserved for "Not using TS" '
             'which means no time restrictions. Each controller can store up to 16 time schedules.',
        required=True,
        readonly=True,
    )

    company_id = fields.Many2one('res.company',
                                 string='Company',
                                 help='The company this time schedule belongs to. Time schedules are '
                                      'company-specific and cannot be shared between companies.',
                                 default=lambda self: self.env.company)

    use_holidays = fields.Boolean(
        string='Own Hours on Public Holidays',
        tracking=True,
        help='On a public holiday of the company the hours of the Holiday row apply instead of those of the '
             'weekday; a Holiday row without hours lets nobody in on these days. When it is off, a public '
             'holiday is a day like any other.'
    )

    holiday_row_is_empty = fields.Boolean(
        compute='_compute_is_empty',
        help='The Holiday row of this schedule has no hours.'
    )

    public_holidays_count = fields.Integer(
        string='Public Holidays',
        compute='_compute_public_holidays_count',
        help='Number of public holidays the company has in the coming year, counted from its list of public '
             'holidays. The nearest 32 are kept in the controllers.'
    )

    controllers_without_holidays = fields.Char(
        compute='_compute_controllers_without_holidays',
        help='The controllers of this schedule that do not keep the public holidays (iCON50): its hours on '
             'these days do not apply there.'
    )

    controllers_that_did_not_take_it = fields.Char(
        compute='_compute_controllers_that_did_not_take_it',
        help='Computed from the controllers of this schedule: those that did not get the public holidays or '
             'one of their time schedules. Everything is sent to them again once a day.'
    )

    is_empty = fields.Boolean(
        compute='_compute_is_empty',
        help='Indicates whether this time schedule has any active time periods defined. '
             'Empty time schedules block all access when assigned to doors.'
    )

    ts_data = fields.Char(
        default=DEFAULT_TS_LINE,
        help='Internal representation of the time schedule data in hexadecimal format. '
             'Contains a 7x24 grid plus holiday settings. Do not modify directly - use the '
             'Details button to edit time periods through the wizard.'
    )

    access_group_door_ids = fields.One2many(
        'hr.rfid.access.group.door.rel',
        'time_schedule_id',
        string='Access Group/Door Combinations',
        help='Shows all doors and access groups that use this time schedule. This helps you '
             'understand which areas and employee groups are affected by changes to this schedule.',
    )

    controller_ids = fields.Many2many(
        comodel_name='hr.rfid.ctrl',
        help='RFID controllers that have this time schedule programmed. The schedule is '
             'automatically synchronized to controllers when doors using this schedule are configured.',
        # compute='_compute_controllers_ids'
    )

    @api.depends('ts_data')
    def _compute_is_empty(self):
        for ts in self:
            hours = ts._get_day()[:polimex.TS_HOURS_LENGTH]
            ts.is_empty = not hours.strip('0')
            ts.holiday_row_is_empty = not ts._get_day(polimex.TS_HOLIDAY_ROW).strip('0')

    @api.depends('company_id')
    def _compute_public_holidays_count(self):
        for ts in self:
            ts.public_holidays_count = len(ts._public_holidays(ts.company_id or self.env.company))

    @api.depends('use_holidays', 'controller_ids.hw_version', 'access_group_door_ids.door_id')
    def _compute_controllers_without_holidays(self):
        for ts in self:
            ts.controllers_without_holidays = ts.use_holidays and ', '.join(
                ts._controllers_that_go_by_it().filtered(lambda c: not c._keeps_holidays()).mapped('name'))

    @api.depends('controller_ids.holidays_written')
    def _compute_controllers_that_did_not_take_it(self):
        for ts in self:
            ts.controllers_that_did_not_take_it = ', '.join(
                ts.sudo().controller_ids.filtered(lambda c: c.holidays_written == '?').mapped('name'))

    @api.model
    def _public_holidays(self, company, day=None):
        """The public holidays of a company: from yesterday to a year ahead,
        or only whether ``day`` is one.

        They are the time off of the whole company the calendars of Odoo keep
        (resource.calendar.leaves without a resource): for every calendar, or
        for the one the company works by. A day is a holiday when its noon is
        in it, so one typed in another time zone or with working hours only is
        still that day. Yesterday: the controller may be in a zone where it is
        not over yet.

        :return: sorted dates
        """
        noons = self._noons_to_look_at(company, day)
        leaves = self.env['resource.calendar.leaves'].sudo().search(self._public_holidays_domain(company, noons))
        return [
            date for date, noon in noons.items()
            if any(leave.date_from <= noon <= leave.date_to for leave in leaves)
        ]

    @api.model
    def _noons_to_look_at(self, company, day=None):
        """:return: the noon (UTC) of every day from yesterday to a year ahead, or only of ``day``"""
        calendar = company.resource_calendar_id
        tz = timezone(calendar.tz or 'UTC')
        yesterday = datetime.now(tz).date() - timedelta(days=1)
        # The controller keeps a day and a month: a year holds each one once.
        days = [day] if day else [yesterday + timedelta(days=ahead) for ahead in range(365)]
        return {
            date: tz.localize(datetime.combine(date, time(12))).astimezone(UTC).replace(tzinfo=None)
            for date in days
        }

    @api.model
    def _public_holidays_domain(self, company, noons):
        return [
            ('resource_id', '=', False),
            ('time_type', '=', 'leave'),
            ('company_id', 'in', [company.id, False]),
            ('calendar_id', 'in', [company.resource_calendar_id.id, False]),
            ('date_to', '>=', fields.Datetime.to_string(min(noons.values()))),
            ('date_from', '<=', fields.Datetime.to_string(max(noons.values()))),
        ]

    def _for_the_controller(self, controller):
        """The schedule as D3 takes it: number, eight rows of hours, and the
        list of holidays its Holiday row goes by (0: none).

        One brought in from a controller set up with other software may go by
        a list that is in the controller: it stays with it until somebody
        turns the switch. Ours is only for the switch: read back from a
        controller Odoo wrote before, it is not kept up to date any more.
        """
        self.ensure_one()
        data = self._get_day()
        hours, list_there = data[:polimex.TS_HOURS_LENGTH], data[polimex.TS_HOURS_LENGTH:][:2]
        ours = '%02X' % polimex.HOLIDAY_LIST_NUMBER
        if self.use_holidays:
            holidays = ours if controller._keeps_holidays() else '00'
        else:
            holidays = list_there.replace(ours, '') or '00'
        return '%02X' % self.number + hours + holidays

    def _controllers_that_go_by_it(self):
        """Those it was written in, and those a door or an output of which has
        it: chosen while it had no hours, or brought in from another Odoo."""
        schedules = self.sudo()
        return schedules.controller_ids | schedules.access_group_door_ids.door_id.controller_id | self.env[
            'hr.rfid.ctrl.output.ts'].sudo().search([('time_schedule_id', 'in', self.ids)]).controller_id

    def _send_to_controllers(self):
        """Write the schedule in every controller that goes by it."""
        if self.env.context.get('no_hardware_commands'):
            return
        for ts in self.sudo().filtered('number'):
            controllers = ts._controllers_that_go_by_it()
            ts.controller_ids |= controllers
            controllers._write_schedule(ts)

    def action_public_holidays(self):
        """The public holidays the button counts, in the list the company keeps them in."""
        self.ensure_one()
        company = self.company_id or self.env.company
        action = self.env.ref('hr_holidays.open_view_public_holiday', raise_if_not_found=False)
        xmlid = 'hr_holidays.open_view_public_holiday' if action else 'resource.action_resource_calendar_leave_tree'
        return {
            **self.env['ir.actions.act_window']._for_xml_id(xmlid),
            'name': self.env._('Public Holidays'),
            'domain': self._public_holidays_domain(company, self._noons_to_look_at(company)),
            # The action of Time Off opens on this year alone: in December the
            # days of January would not be seen.
            'context': {},
        }

    def _get_day(self, day=None):
        self.ensure_one()
        if day and day > 7:
            raise exceptions.ValidationError(_('The requested day is not in the range!'))
        data = self.ts_data.replace(' ', '').replace('\n', '')[2:]
        # A day is 32 digits: four intervals of HHMMHHMM.
        return data if day is None else data[day * 32:(day + 1) * 32]

    def _get_interval_from_day_str(self, day: int, number: int):
        self.ensure_one()
        return self._get_day(day)[number * 8: number * 8 + 8]

    def _get_interval_from_day_tuple(self, day: int, number: int):
        self.ensure_one()
        interval = self._get_interval_from_day_str(day, number)
        return (int(interval[:2]) + int(interval[2:4]) / 60, int(interval[4:6]) + int(interval[6:8]) / 60)

    def _lets_in_at(self, local_dt):
        """Whether this schedule lets a card in at ``local_dt``, the
        controller's own local time, the way the controller decides it.

        Schedule 0 is "Not using TS": a card bound to it passes at any time.
        Otherwise the weekday row applies (Monday first, as written to the
        controller) and the card passes when the minute falls inside one of
        its four intervals, the last minute included: the controller
        compares hour and minute with "start <= now <= stop"
        (iCON180 firmware, ``set_ts_flag``). An interval of 00:00-00:00 is
        taken as unused, as the schedule editor means it; here Odoo departs
        from the firmware on purpose, which matches such an interval during
        the minute 00:00 and so lets a card in then. On a public holiday the
        Holiday row applies, when the schedule has its own hours for them.
        """
        self.ensure_one()
        if self.number == 0:
            return True
        row = local_dt.weekday()
        if self.use_holidays and self._public_holidays(
                self.company_id or self.env.company, day=local_dt.date()):
            row = polimex.TS_HOLIDAY_ROW
        now = local_dt.hour * 100 + local_dt.minute
        for number in range(4):
            interval = self._get_interval_from_day_str(row, number)
            if len(interval) < 8 or interval == '00000000':
                continue
            start, stop = int(interval[:4]), int(interval[4:])
            if start <= now <= stop:
                return True
        return False

    def reset_ts_data(self):
        for ts in self:
            ts.ts_data = '%02X' % ts.number + DEFAULT_TS_LINE[2:]
            ts._send_to_controllers()

    # ORM
    def write(self, vals):
        turned = self.filtered(lambda ts: 'use_holidays' in vals and ts.use_holidays != bool(vals['use_holidays']))
        res = super().write(vals)
        for ts in turned:
            # What the switch says holds from now on, not the list of another
            # software the schedule was brought in with.
            ts.ts_data = '%02X' % ts.number + ts._get_day()[:polimex.TS_HOURS_LENGTH] + '00'
        turned._send_to_controllers()
        return res

    def unlink(self):
        raise exceptions.ValidationError(_('Cannot delete time schedules!'))

    # Installation helpers

    @api.model
    def _default_for_company(self, company=None):
        """The working time to offer, from the right company.

        An unfiltered search returns whichever tenant's schedule sorts first,
        so on a multi-company database a form would open with another
        company's working hours already filled in - and taking [0] of an empty
        result raised IndexError instead of saying what was missing.
        """
        company = company or self.env.company
        schedule = self.search(
            [('company_id', 'in', [company.id, False])], limit=1, order='number')
        if not schedule:
            raise exceptions.UserError(self.env._(
                "No working time has been defined yet. Create one before "
                "granting access to doors."
            ))
        return schedule

    @api.model
    def set_company_ts(self):
        # .with_context(force_company=vals['company_id'])
        for company_id in self.env['res.company'].sudo().search([]):
            if self.env['hr.rfid.time.schedule'].sudo().search_count([('company_id', '=', company_id.id)]) == 0:
                self.env['hr.rfid.time.schedule'].sudo().create(
                    [{
                        'name': i and "TS %02d" % (i) or _("Not using TS"),
                        'number': i,
                        'company_id': company_id.id
                    } for i in range(16)]
                )


class HrRfidTimeScheduleWizDayLine(models.TransientModel):
    _name = 'hr.rfid.ctrl.ts.line'
    _description = "Time Schedule line Wizard"
    _order = 'day'
    _rec_name = 'display_name'

    display_name = fields.Char(
        compute='_compute_display_name',
        help='Display name showing the day and interval number for easy identification.'
    )
    begin = fields.Float(
        help='Start time for this access period. Enter in 24-hour format (e.g., 8.5 for 8:30 AM, '
             '17.25 for 5:15 PM). Leave at 0:00 if this interval is not used.'
    )
    end = fields.Float(
        help='End time for this access period. Enter in 24-hour format (e.g., 17.5 for 5:30 PM, '
             '23.75 for 11:45 PM). Must be after the begin time. Set to 0:00 to disable this interval.'
    )
    number = fields.Integer(
        readonly=True,
        help='Interval number (1-4). Each day can have up to 4 separate access periods. '
             'For example: Interval 1 for morning (8:00-12:00), Interval 2 for afternoon (13:00-17:00).'
    )
    day_number = fields.Integer(
        readonly=True,
        help='Internal day number (0-7) used for data processing.'
    )
    day = fields.Selection(
        selection=[
            ('0', 'Monday'),
            ('1', 'Tuesday'),
            ('2', 'Wednesday'),
            ('3', 'Thursday'),
            ('4', 'Friday'),
            ('5', 'Saturday'),
            ('6', 'Sunday'),
            ('7', 'Holiday')
        ],
        string="Day",
        help="Day of the week or Holiday. The hours of the Holiday row apply on the public holidays of the "
             "company instead of those of the weekday, when the schedule has its own hours on public holidays.",
        readonly=True
    )
    week_id = fields.Many2one(
        comodel_name='hr.rfid.ctrl.ts.week.wiz',
        help='Reference to the parent time schedule week wizard.'
    )

    @api.constrains('begin', 'end', 'number')
    def _check_description(self):
        # Each bound is checked on its own: a chained "0 > x > 24" is never
        # true, so none of these used to fire.
        for record in self:
            if not 0 <= record.begin <= 24:
                raise ValidationError(_("Begin is not in range"))
            if not 0 <= record.end <= 24:
                raise ValidationError(_("End is not in range"))
            # The editor numbers a day's periods 1-4 (_default_interval_ids).
            if not 1 <= record.number <= 4:
                raise ValidationError(_("The number is not in range"))
            if record.begin >= record.end != 0:
                raise ValidationError(_("The begin time have to be before end time"))

    @api.depends('day', 'number', )
    def _compute_display_name(self):
        for line in self:
            line.display_name = f"{line.day}-{line.number}"

    @api.model
    def _get_float_to_str(self, f: float):
        # Rounded to whole minutes: 17:20 is 17.333... as a float.
        return '%02d%02d' % divmod(round(f * 60), 60)

    def get_interval_str(self):
        self.ensure_one()
        return self._get_float_to_str(self.begin) + self._get_float_to_str(self.end)

    def get_set_str(self):
        ordered_self = self.sorted(key=lambda i: i.day + str(i.number))
        return ''.join([i.get_interval_str() for i in ordered_self])


class HrRfidTimeScheduleWizWeek(models.TransientModel):
    _name = 'hr.rfid.ctrl.ts.week.wiz'
    _description = 'Time Schedule Week Wizard'

    @api.model
    def _default_interval_ids(self):
        ts_id = self.env['hr.rfid.time.schedule'].browse(self.env.context.get('active_id', None))[0]
        data = ts_id.ts_data[2:]
        new_lines = self.env['hr.rfid.ctrl.ts.line'].create([{
            'day': str(j),
            'day_number': j,
            'begin': ts_id._get_interval_from_day_tuple(j, i)[0],
            'end': ts_id._get_interval_from_day_tuple(j, i)[1],
            'number': i + 1} for i in range(4) for j in range(8)])
        week = [(6, 0, new_lines.mapped('id'))]
        # week = [(0, 0, {
        #     'day': str(j),
        #     'day_number': j,
        #     'begin': ts_id._get_interval_from_day_tuple(j, i)[0],
        #     'end': ts_id._get_interval_from_day_tuple(j, i)[1],
        #     'number': i + 1}) for i in range(4) for j in range(8)]
        return week

    ts_id = fields.Many2one(
        string='Time Schedule',
        comodel_name='hr.rfid.time.schedule',
        default=lambda self: self.env.context.get('active_id', None),
        help='The time schedule being edited. This wizard allows you to configure when access is '
             'allowed for each day of the week and holidays.'
    )

    interval_ids = fields.One2many(
        comodel_name='hr.rfid.ctrl.ts.line',
        inverse_name='week_id',
        default=_default_interval_ids,
        help='Define up to 4 time periods per day when access is allowed. The schedule works as a '
             '7x24 grid: 7 days plus holidays, with up to 4 intervals each day. Outside these '
             'periods, access will be denied. Leave intervals at 0:00 - 0:00 to skip them.'
    )

    @api.constrains('interval_ids')
    def _check_interval_ids(self):
        for day in range(8):
            record = self.interval_ids.filtered(lambda i: i.day_number == day)
            ranges = [[i.begin, i.end] for i in record]
            # Sort intervals based on start time
            ranges.sort(key=lambda x: x[0])

            # Check for overlap
            for i in range(1, len(ranges)):
                # If the start of the current interval is less than the end of the previous, there's an overlap
                if ranges[i][0] < ranges[i - 1][1]:
                    raise ValidationError(_("The intervals for day %d are overlapping" % day))

    def save_ts(self):
        # Written and sent as the superuser: asked before it.
        self.ts_id.check_access('write')
        ts =self.sudo().ts_id
        ts.ts_data = '%02X' % ts.number + self.interval_ids.get_set_str() + ts._get_day()[polimex.TS_HOURS_LENGTH:]
        ts._send_to_controllers()
        act_id = self.env.ref('hr_rfid.hr_rfid_time_schedule_action').sudo().read()[0]
        return act_id


class ResourceCalendarLeaves(models.Model):
    _inherit = 'resource.calendar.leaves'

    @api.model_create_multi
    def create(self, vals_list):
        leaves = super().create(vals_list)
        leaves._tell_the_controllers()
        return leaves

    def write(self, vals):
        # Before as well: a public holiday turned into the time off of one person.
        self._tell_the_controllers()
        res = super().write(vals)
        self._tell_the_controllers()
        return res

    def unlink(self):
        self._tell_the_controllers()
        return super().unlink()

    def _tell_the_controllers(self):
        """A public holiday changed: the job that writes them in the
        controllers runs as soon as this is saved, and not for whoever is
        typing the list."""
        if all(leave.resource_id for leave in self) or not self.env[
                'hr.rfid.time.schedule'].sudo().search_count([('use_holidays', '=', True)], limit=1):
            return
        job = self.env.ref('hr_rfid.hr_rfid_write_holidays_cron', raise_if_not_found=False)
        if job:
            job.sudo()._trigger()
        else:
            _logger.warning(
                'The job hr_rfid.hr_rfid_write_holidays_cron is missing: the changed public holidays do not '
                'reach the controllers.')
