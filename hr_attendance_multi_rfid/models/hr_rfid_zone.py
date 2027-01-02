# -*- coding: utf-8 -*-
import logging

from datetime import timedelta

from odoo import models, fields, _
from odoo.exceptions import UserError

from .hr_attendance import SETTLING_REFUSED

_logger = logging.getLogger(__name__)


class HrRfidZone(models.Model):
    _name = 'hr.rfid.zone'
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

    # The hours that used to live here - Maximum Hours in Zone, Auto-close
    # Worked Hours, Delete if Late More Than - are gone. The first two asked
    # the same question as Settings -> Attendances -> Automatic Check-Out and
    # answered it with a different number (12 against core's 10 on the
    # installation this came from), and the third was never read by anything
    # at all: an operator could set it and nothing happened. The migration
    # carries what the first two said onto the company.

    # How many days back a passage reported late still has the person's days
    # worked out again as it arrives. A module that was off line for longer
    # hands over thousands of old passages, and working weeks out again for
    # each of them would hold up the door it is reporting from; a period that
    # old is put right with Re-create Attendance records.
    _late_passage_replay_days = 7

    def _replayed_for_a_late_passage(self, person, event):
        """A passage reported after a LATER one: the days are worked out again.

        A module sends its passages in batches, not always in the order they
        happened, and a module that was off line sends them late. Read one at
        a time, late news cannot be placed: the entry that came first but was
        told second found no stay beginning before it and opened another, so
        one visit became two stays, overlapping to the second, each closed by
        the automatic check-out - the day counted twice. Where it belongs
        depends on everything that happened after it, and only the passages
        themselves, read in the order they happened, say that. So the
        person's days from this passage on are replayed the way Regenerate
        Attendances replays them: same doors, same story, whichever order
        the news came in.

        :return: True when the days were replayed and nothing is left to do
        """
        if not event or not event.event_time:
            return False
        if not self.filtered('attendance')._that_follow(person, event.department_id):
            return False
        now = fields.Datetime.now()
        moment = event.event_time
        # A "later" passage stamped after this server's own time is not
        # believed (hr_rfid, _passage_is_overtaken): one controller with its
        # clock ahead would have every passage of the person replayed.
        if not self.env['hr.rfid.event.user'].search_count([
            ('employee_id', '=', person.id),
            ('event_time', '>', moment),
            ('event_time', '<=', now),
            ('event_action', '=', '1'),
            ('door_id.zone_ids.attendance', '=', True),
        ], limit=1):
            return False
        # A stay of ours that already holds this moment began where the
        # replay has to begin: a night shift is split by its break only when
        # it is read from its own entry.
        holding = self.env['hr.attendance'].search([
            ('employee_id', '=', person.id),
            ('in_mode', '=', 'rfid'),
            ('check_in', '<=', moment),
            ('check_out', '>=', moment),
        ], order='check_in', limit=1)
        today = person._local_day(now)
        from_date = person._local_day(holding._whole_stay().check_in if holding else moment)
        if (today - from_date).days > self._late_passage_replay_days:
            _logger.info(
                'Passage %s of %s is reported more than %s days late: its days '
                'are not worked out again as it arrives.',
                event.id, person.display_name, self._late_passage_replay_days)
            return False
        # Days with a passage through a zone that moves the check-in to a
        # newer entry are read one passage at a time: the replay moves it at
        # every later entry, the live reading only after a closed stay, and
        # late news must not change a start that was right.
        passed = self.env['hr.rfid.event.user'].search([
            ('employee_id', '=', person.id),
            ('event_time', '>=', person._local_days_window(from_date, today)[0]),
            ('event_action', '=', '1'),
        ])
        if passed.door_id.zone_ids.filtered(lambda z: z.attendance and z.overwrite_check_in):
            return False
        # Nor days with a stay made at a door that counts no more: the replay
        # takes the stay away and does not read that door.
        if passed.filtered(
            lambda e: e.in_or_out in ('in', 'out') and not e.door_id.zone_ids.filtered('attendance')
        ):
            return False
        try:
            person._check_recalc_allowed(from_date, today)
        except UserError as refusal:
            if type(refusal) is not UserError:
                raise
            # Those days hold attendance that may not be rebuilt (brought
            # over from another system); the add-on that refuses has said so
            # in the log. The passage is read on its own, as before.
            return False
        # from_event: the replay closes and opens stays of the past. It is not
        # the person leaving, so neither the zone's list nor anti-passback on
        # the doors may change because of it (hr.attendance.write).
        replayed = person.with_context(from_event=True)
        # cr.savepoint() flushes before the savepoint exists: somebody else's
        # pending write must fail here, not inside the guard below.
        self.env.cr.flush()
        try:
            with self.env.cr.savepoint():
                replayed._recalc_attendance_one(
                    from_date, today, replayed._recalc_attendance_context(judged_stands=True))
        except SETTLING_REFUSED:
            # A door passage is never refused because of old data
            # (hr.attendance._settle_before_new_entry): the days stay as they
            # were and the passage is read on its own.
            _logger.warning(
                'Could not work out again the days of %s from %s for passage '
                '%s, reported late; the passage is read on its own.',
                person.display_name, from_date, event.id, exc_info=True)
            return False
        return True

    # TODO Need to added .with_context(no_validity_check=True) for attendance management!!!
    def person_entered(self, person, event):
        is_employee = isinstance(person, type(self.env['hr.employee']))
        if not is_employee:
            return super(HrRfidZone, self).person_entered(person, event)

        # Callers pass a bare False when they act on their own clock rather
        # than on a passage; the empty recordset behaves the same in every
        # test below and lets the reason be recorded without a guard.
        event = event or self.env['hr.rfid.event.user']

        if self._replayed_for_a_late_passage(person, event):
            return super().person_entered(person, event)

        for zone in self.filtered(lambda z: z.attendance):
            if not zone._that_follow(person, event.department_id):
                event._mark_no_attendance('not_tracked_here')
                continue
            before_dt = event.event_time or None
            moment = before_dt or fields.Datetime.now()
            check = person._last_open_checkin(zone.id, before_dt=before_dt)
            # A stay that has already outlived the person's day is a badge-out
            # that never happened: it is settled, and this entry begins a new
            # stay. More than one can stand open on data from before this rule.
            while check and check._settle_before_new_entry(moment):
                check = person._last_open_checkin(zone.id, before_dt=before_dt)

            if check and not zone.overwrite_check_in:
                # Already checked in and this zone keeps the first entry -
                # nothing to do, but the passage must not read as an
                # unexplained blank in the operator's list.
                event._mark_no_attendance('already_inside')
                continue

            if check:
                # This zone moves the check-in to the newer entry. It only
                # does so when a LATER, already closed attendance says the
                # open one started too early; otherwise the person is simply
                # inside already and nothing changes - and the passage says
                # that instead of claiming a check-in nobody made.
                if event:
                    moved_by = person._last_stay()
                    if moved_by.check_out and moved_by.check_out < event.event_time:
                        check.with_context(no_validity_check=True, rfid_machinery_write=True).write({
                            'check_in': event.event_time
                        })
                        event._mark_attendance('in')
                    else:
                        event._mark_no_attendance('already_inside')
                else:
                    check.with_context(no_validity_check=True, rfid_machinery_write=True).write({
                        'check_in': fields.Datetime.now()
                    })
            else:
                if event:
                    event._mark_attendance('in')
                    person.with_context(no_validity_check=True).attendance_action_change_with_date(event.event_time,
                                                                                               zone.id)
                else:
                    person.with_context(no_validity_check=True).attendance_action_change_with_date(fields.Datetime.now(),
                                                                                                   zone.id)
        return super(HrRfidZone, self).person_entered(person, event)

    def _open_stay_of(self, employee, moment):
        """The attendance of the employee begun in this zone by `moment` and
        not ended yet."""
        self.ensure_one()
        return self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('in_zone_id', '=', self.id),
            ('check_in', '<=', moment),
            ('check_out', '=', False),
        ], order='check_in desc', limit=1)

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

        # See person_entered: a missing event is the empty recordset here.
        event = event or self.env['hr.rfid.event.user']

        if self._replayed_for_a_late_passage(person, event):
            return super().person_left(person, event)

        for zone in self.filtered(lambda z: z.attendance):
            # A stay begun here ends here, also when the person changed their
            # department or tag while inside.
            open_stay = zone._open_stay_of(person, event.event_time or fields.Datetime.now())
            if not open_stay and not zone._that_follow(person, event.department_id):
                event._mark_no_attendance('not_tracked_here')
                continue
            
            # For out-of-order events, we need more sophisticated attendance matching
            if event:
                # First, try to find an open attendance that should be closed by this event.
                # The attendance must have started AT or BEFORE this event time:
                # controller clocks have 1-second resolution, so an entry and an
                # exit on adjacent readers can legitimately carry the same
                # timestamp. A strict '<' here silently dropped such check-outs,
                # leaving the attendance open forever (core allows
                # check_out == check_in, see hr_attendance
                # _check_validity_check_in_check_out).
                attendance_to_close = open_stay

                if attendance_to_close:
                    # Found an open attendance to close
                    event._mark_attendance('out')
                    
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
                    # No open attendance found, but zone allows overwriting recent check-outs.
                    # The person's last stay the machine recorded, as the rebuild
                    # takes it (hr.employee.recalc_attendance, previous_attendance_id).
                    # Not by in_zone_id: it is cleared when the stay closes
                    # (hr.attendance.write), so a closed stay never matched and
                    # the last exit never moved the check-out. A record a
                    # person typed is theirs and is not moved, and neither is
                    # an older stay behind it: that would run over the typed
                    # one, also while it is open or ends after this exit.
                    last_att_id = person._last_stay(event.event_time).filtered(
                        lambda a: a.in_mode == 'rfid' and a.check_out and a.check_out < event.event_time)
                    
                    # Only update if the event is within 8 hours of the last check-out
                    # This prevents updating very old records with out-of-order events
                    if last_att_id and (event.event_time - last_att_id.check_out) < timedelta(hours=8):
                        # Ensure the new check_out is still after check_in
                        if event.event_time > last_att_id.check_in:
                            # Only now is this passage a check-out. Saying so
                            # before the write meant every exit that reopened
                            # nothing still read as one.
                            event._mark_attendance('out')
                            last_att_id.with_context(
                                from_event=True, no_validity_check=True,
                            )._as_one_record().write({
                                'check_out': event.event_time
                            })
                        else:
                            _logger.warning(
                                'Cannot update check-out to %s as it would be before check-in %s',
                                event.event_time, last_att_id.check_in
                            )
                            event._mark_no_attendance('nothing_to_close')
                    else:
                        event._mark_no_attendance('nothing_to_close')
                else:
                    # An exit with nothing open, and this zone does not reopen
                    # the previous record. The commonest silent discard there is.
                    event._mark_no_attendance('nothing_to_close')
            elif not self.env.context.get('stay_being_closed'):
                # Real-time event (no specific event time)
                # Use the standard logic for finding open attendance
                checkin = person._last_open_checkin(zone.id)
                if checkin:
                    checkin.with_context(from_event=True, no_validity_check=True).write({
                        'check_out': fields.Datetime.now()
                    })
                elif zone.overwrite_check_out and person.last_attendance_id._of_a_person():
                    # Update the last attendance if zone allows it. When a day
                    # was missed since, core's mark of it is the last one, and
                    # the stay before that day did not last until now.
                    person.last_attendance_id.with_context(
                        from_event=True, no_validity_check=True,
                    )._as_one_record().write({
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
