# -*- coding: utf-8 -*-
from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, fields, models

# Hours a stay may last in a zone that does not say otherwise.
MAX_TIME_IN_ZONE = 12
# Passages read again, at most, around one that is told late.
LATE_PASSAGES_READ = 200


class LateReading:
    """One person's passages around one that was told late, read again in order.

    `visits` is the outcome: an entry, the exit that ended it, the stay it
    already has and an end that no exit gave.
    """

    def __init__(self, person, moment, passages, known):
        self.person = person
        self.moment = moment
        self.passages = passages
        self.entries = passages.filtered(
            lambda e: e.reader_id.reader_type == '0' and e.door_id.zone_ids._first_for(person))
        self.exits = passages.filtered(lambda e: e.reader_id.reader_type != '0')
        self.exit_times = self.exits.mapped('event_time')
        entry_at = {}
        for entry in self.entries:
            entry_at.setdefault(entry.event_time, entry)
        self.stays = {stay.check_in: stay for stay in known if stay.check_in in entry_at}
        self.no_stay = known.browse()
        self.typed = [
            (stay.check_in, stay.check_out or datetime.max)
            for stay in known if stay.check_in not in self.stays
        ]
        self.closes_itself = not ('no_autoclose' in person._fields and person.no_autoclose)
        self.spans = [
            (begin, stay.check_out or self._latest_end(entry_at[begin]))
            for begin, stay in self.stays.items()
        ]
        self.visits = []
        self.visit = None
        self.end_left = False
        self.repeated = self.entries.browse()

    def _latest_end(self, entry):
        """Until when the stay of this entry may last."""
        if not self.closes_itself:
            return datetime.max
        zone = entry.door_id.zone_ids._first_for(self.person)
        end = entry.event_time + timedelta(hours=zone.max_time_in_zone or MAX_TIME_IN_ZONE)
        stay = self.stays.get(entry.event_time)
        return max(end, stay.check_out) if stay and stay.check_out else end

    def _given_end(self, stay):
        """An end that no exit gave."""
        return stay.check_out if stay.check_out not in self.exit_times else False

    def _is_over(self, now):
        """Has the visit being read ended by itself before this moment."""
        entry, end = self.visit['entry'], self.visit['end']
        if end:
            over = end <= now
        else:
            over = self._latest_end(entry) < now
        return over or any(entry.event_time < start <= now for start, _end in self.typed)

    def read_again(self):
        """:return: False when the outcome does not join the old one within the limit"""
        for passage in self.passages:
            now = passage.event_time
            if self.visit and self._is_over(now):
                self.visit = None
            if (not self.visit and now > self.moment
                    and not any(start < now <= end for start, end in self.spans)):
                # Outside, as before: from here on nothing changes.
                return True
            if any(start <= now <= end for start, end in self.typed):
                continue
            if passage in self.entries:
                self._enter(passage)
            elif passage in self.exits:
                self._leave(passage)
        return len(self.passages) < LATE_PASSAGES_READ

    def _enter(self, passage):
        now = passage.event_time
        stay = self.stays.get(now, self.no_stay)
        if self.visit:
            self.repeated |= passage
            if not self.visit['stay']:
                self.visit.update(stay=stay, end=self._given_end(stay))
            return
        end_left = self.end_left if self.end_left and self.end_left > now else False
        self.visit = {
            'entry': passage,
            'exit': self.exits.browse(),
            'stay': stay,
            'end': self._given_end(stay) or end_left,
        }
        self.end_left = False
        self.visits.append(self.visit)

    def _leave(self, passage):
        visit, now = self.visit, passage.event_time
        if not visit:
            self._move_the_end(passage)
            return
        if now <= visit['entry'].event_time or not visit['entry']._is_left_through(passage, self.person):
            return
        if visit['end']:
            if not any(now < e.event_time < visit['end'] for e in self.entries):
                return
            # The person came back: that end is of the stay after this one.
            self.end_left = visit['end']
        visit.update(exit=passage, end=False)
        self.visit = None

    def _move_the_end(self, passage):
        """A zone that takes the last exit had moved the end to this one; it stays there."""
        last = self.visits[-1] if self.visits else None
        if (last and last['exit']
                and last['entry'].door_id.zone_ids._first_for(self.person).overwrite_check_out
                and last['stay'].check_out and passage.event_time <= last['stay'].check_out
                and last['entry']._is_left_through(passage, self.person)):
            last['exit'] = passage


class HrRfidZone(models.Model):
    _inherit = 'hr.rfid.zone'

    attendance = fields.Boolean(
        string='Attendance',
        help="Enable automatic attendance tracking for this zone. When employees enter this zone, "
             "they will be automatically checked in for attendance. When they leave, they will be "
             "checked out. Perfect for main entrances or work areas.",
        default=False,
    )

    overwrite_check_in = fields.Boolean(
        string='Overwrite check-in',
        help="When enabled, if an employee who is already checked in enters this zone, their check-in "
             "time will be updated to the current time. Useful when you want the most recent zone entry "
             "to be considered as the actual work start time.",
        default=False,
    )

    overwrite_check_out = fields.Boolean(
        string='Overwrite check-out',
        help="When enabled, if an employee who has already checked out leaves this zone, their check-out "
             "time will be updated to the current time. Useful for ensuring the last zone exit is recorded "
             "as the actual work end time.",
        default=False,
    )

    max_time_in_zone = fields.Float(
        string="Maximum Hours in Zone",
        help="Maximum hours an employee can stay in the zone before attendance is automatically closed. "
             "This prevents forgotten check-outs from creating excessively long attendance records. "
             "Set to 0 to disable automatic closure. Example: 12 hours for a standard work day.",
        default=MAX_TIME_IN_ZONE,
        digits=(2, 2)
    )
    auto_close_time_for_zone = fields.Float(
        string="Auto-close Worked Hours",
        help="When attendance is automatically closed (due to max_time_in_zone), this value will be "
             "recorded as the actual worked hours. For example, if max is 12 hours but this is set to 7, "
             "the system will record 7 hours of work when auto-closing.",
        default=7,
        digits=(2, 2)
    )
    delete_attendance_if_late_more_than = fields.Float(
        string="Delete if Late More Than (Hours)",
        help="Automatically delete attendance records if the employee is late by more than this many hours. "
             "This helps maintain data quality by removing likely erroneous entries. Set to 0 to disable "
             "this feature. Example: Set to 4 to delete attendance if someone is more than 4 hours late.",
        default=0,
        digits=(2, 2)
    )

    def _passages_of(self, person, *domain, **search):
        """The person's accepted passages through doors that count as work, oldest first."""
        return self.env['hr.rfid.event.user'].search([
            ('employee_id', '=', person.id),
            ('event_action', '=', '1'),
            ('door_id.zone_ids.attendance', '=', True),
            *domain,
        ], order='event_time, id', **search)

    def _first_for(self, person):
        """The first of these zones that keeps this person's attendance."""
        return self.filtered(
            lambda z: z.attendance and z._check_employee_permit(person))[:1]

    def _read_late_passage(self, person, event):
        """Read a passage told after a later one as if it had been told in time.

        A module does not always report the passages in the order they
        happened, and one that was out of touch tells its own much later.
        Read by what is known at that moment, an entry told late found no
        stay that began before it and opened another over the one there, and
        an exit told late ended the wrong one.

        So the passages are read again in the order they happened, from the
        stay this one falls in until the outcome is the same as before, and
        only what differs is written. No stay is deleted. One that no entry
        began was typed by hand and is not touched; an end without an exit (a
        guess when nobody badged out, or a correction) stays as it is.

        :return: True when the passage has found its place
        """
        moment = event.event_time
        if (event.event_action != '1' or not self._first_for(person)
                or not self._passages_of(person, ('event_time', '>', moment), limit=1)):
            return False

        Attendance = self.env['hr.attendance'].with_context(
            from_event=True, no_validity_check=True)
        begin = moment
        around = Attendance.search([
            ('employee_id', '=', person.id),
            ('check_in', '<=', moment),
            '|', ('check_out', '=', False), ('check_out', '>', moment),
        ], order='check_in desc', limit=1)
        if around:
            if not self._passages_of(person, ('event_time', '=', around.check_in)).filtered(
                    lambda e: e.reader_id.reader_type == '0'):
                return bool(around.check_out)
            begin = around.check_in
        passages = self._passages_of(
            person, ('event_time', '>=', begin), limit=LATE_PASSAGES_READ)
        known = Attendance.search([('employee_id', '=', person.id), ('check_in', '>=', begin)])
        reading = LateReading(person, moment, passages, known)
        if not reading.read_again():
            return False

        for visit in reading.visits:
            stay, entry, left = visit['stay'], visit['entry'], visit['exit']
            if not stay and entry != event and not any(
                    start <= entry.event_time <= end for start, end in reading.spans):
                # It had no stay before (deleted by hand): not for us to make one.
                continue
            check_out = left.event_time or visit['end']
            vals = {}
            if stay.check_in != entry.event_time:
                vals['check_in'] = entry.event_time
            if stay.check_out != check_out:
                # Without an end it is open again, and closed as a forgotten exit is.
                vals['check_out'] = check_out
            if vals and not check_out:
                vals['in_zone_id'] = entry.door_id.zone_ids._first_for(person).id
            if stay and vals:
                stay.write(vals)
            elif vals:
                Attendance.create(dict(vals, employee_id=person.id))
            entry.in_or_out = 'in'
            left.write({'in_or_out': 'out'})
        reading.repeated.write({'in_or_out': 'no_info'})
        return True

    # TODO Need to added .with_context(no_validity_check=True) for attendance management!!!
    def person_entered(self, person, event):
        is_employee = isinstance(person, type(self.env['hr.employee']))
        if not is_employee:
            return super(HrRfidZone, self).person_entered(person, event)

        if event and self._read_late_passage(person, event):
            return super().person_entered(person, event)

        for zone in self.filtered(lambda z: z.attendance):
            if is_employee and not zone._check_employee_permit(person):
                continue
            check = person._last_open_checkin(zone.id, before_dt=event and event.event_time or None)

            if check and zone.overwrite_check_in:
                if event:
                    event.in_or_out = 'in'
                    if person.last_attendance_id and person.last_attendance_id.check_out and person.last_attendance_id.check_out < event.event_time:
                        check.with_context(no_validity_check=True).write({
                            'check_in': event.event_time
                        })
                else:
                    check.with_context(no_validity_check=True).write({
                        'check_in': fields.Datetime.now()
                    })
            if not check and event and self.env['hr.attendance'].search([
                ('employee_id', '=', person.id),
                ('check_in', '=', event.event_time),
            ], limit=1):
                # The door is of another zone too, and that one opened the stay.
                continue
            if not check:
                if event:
                    event.in_or_out = 'in'
                    person.with_context(no_validity_check=True).attendance_action_change_with_date(event.event_time,
                                                                                               zone.id)
                else:
                    person.with_context(no_validity_check=True).attendance_action_change_with_date(fields.Datetime.now(),
                                                                                                   zone.id)
        return super(HrRfidZone, self).person_entered(person, event)

    def _stay_the_exit_moves(self, person, moment):
        """The person's last stay, when an exit at this moment moves its end.

        Only a stay that a badge began and a badge ended: an end typed by
        hand or guessed for a forgotten exit stays, and so does an older stay
        behind a typed one, also one still open or ending later. Not looked up by in_zone_id: it is
        cleared when the stay closes, so a closed stay never matched. An exit
        8 hours after the end belongs to something else.
        """
        stay = self.env['hr.attendance'].search([
            ('employee_id', '=', person.id),
            ('check_in', '<=', moment),
            ('in_mode', '!=', 'technical'),
        ], order='check_in desc', limit=1)
        if stay.check_out and stay.check_out < moment and moment - stay.check_out < timedelta(hours=8) and all(
                self._passages_of(person, ('event_time', '=', at), limit=1)
                for at in (stay.check_in, stay.check_out)):
            return stay
        return stay.browse()

    def person_left(self, person, event=None):
        """Handle person leaving a zone with improved out-of-order event support.
        
        This method processes exit events and updates attendance records accordingly.
        It handles various scenarios:
        - Normal check-out (open attendance exists)
        - Out-of-order check-out (finding the correct attendance to close)
        - Overwrite check-out (updating recently closed attendances)
        
        :param person: hr.employee or res.partner
        :param event: Optional RFID event that triggered this action
        """
        is_employee = isinstance(person, type(self.env['hr.employee']))
        if not is_employee:
            return super(HrRfidZone, self).person_left(person, event)

        if event and self._read_late_passage(person, event):
            return super().person_left(person, event)

        for zone in self.filtered(lambda z: z.attendance):
            if is_employee and not zone._check_employee_permit(person):
                continue
            
            # For out-of-order events, we need more sophisticated attendance matching
            if event:
                # First, try to find an open attendance that should be closed by this event
                # The attendance must have started BEFORE this event time
                attendance_to_close = self.env['hr.attendance'].search([
                    ('employee_id', '=', person.id),
                    ('check_in', '<', event.event_time),
                    ('check_out', '=', False),
                    ('in_zone_id', '=', zone.id),
                ], order='check_in desc', limit=1)
                
                if not attendance_to_close:
                    # A door of two zones opens one stay, kept under the
                    # first of them; it is left through either.
                    open_stay = person._last_open_checkin(before_dt=event.event_time)
                    if open_stay and zone._passages_of(
                            person,
                            ('event_time', '=', open_stay.check_in),
                            ('door_id', 'in', zone.door_ids.ids)):
                        attendance_to_close = open_stay

                if attendance_to_close:
                    # Found an open attendance to close
                    event.in_or_out = 'out'
                    
                    # Validate check_out time is after check_in
                    check_out_time = event.event_time
                    if check_out_time < attendance_to_close.check_in:
                        _logger.warning(
                            'Check-out time %s is before check-in time %s for employee %s. '
                            'Setting check-out to check-in + 1 minute.',
                            check_out_time, attendance_to_close.check_in, person.name
                        )
                        check_out_time = attendance_to_close.check_in + timedelta(minutes=1)
                    
                    attendance_to_close.with_context(from_event=True, no_validity_check=True).write({
                        'check_out': check_out_time
                    })
                elif zone.overwrite_check_out:
                    # No open attendance: the last exit moves the end of the last stay.
                    last_stay = zone._stay_the_exit_moves(person, event.event_time)
                    if last_stay:
                        event.in_or_out = 'out'
                        last_stay.with_context(from_event=True, no_validity_check=True).write({
                            'check_out': event.event_time
                        })
            else:
                # Real-time event (no specific event time)
                # Use the standard logic for finding open attendance
                checkin = person._last_open_checkin(zone.id)
                if checkin:
                    checkin.with_context(from_event=True).write({
                        'check_out': fields.Datetime.now()
                    })
                elif zone.overwrite_check_out and person.last_attendance_id:
                    # Update the last attendance if zone allows it
                    person.last_attendance_id.with_context(from_event=True).write({
                        'check_out': fields.Datetime.now()
                    })
                    
        return super(HrRfidZone, self).person_left(person, event)

    def attendance_for_current_zone(self):
        self.ensure_one()
        return {
            'name': _("Check In's {}").format(self.name),
            'view_mode': 'list,form',
            'res_model': 'hr.attendance',
            'domain': [('id', 'in', [i.id for i in self.employee_ids])],
            'type': 'ir.actions.act_window',
            # 'help': _('''<p class="o_view_nocontent">
            #         Buy Odoo Enterprise now to get more providers.
            #     </p>'''),
        }
