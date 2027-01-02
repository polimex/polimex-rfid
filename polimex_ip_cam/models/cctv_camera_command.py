import json
import logging
import traceback
from datetime import datetime, timedelta
from functools import partial

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import UserError
from odoo.http.retrying import MAX_TRIES_ON_CONCURRENCY_FAILURE
from odoo.modules.registry import Registry
from odoo.sql_db import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from .cctv_camera import PLATE_SYNC_BATCH, WAITING_IS_TOLD_AFTER

_logger = logging.getLogger(__name__)

#: The commands that change what a camera lets through. They are sent until the
#: camera has them; no other command ever goes out a second time by itself - a
#: barrier must not open an hour after it was asked to.
PLATE_COMMANDS = ('add_plate', 'remove_plate')
#: How long after each refusal of a plate it is offered again. A refusal is an
#: answer: asked the same way at once, the camera says the same.
REFUSAL_PAUSES = tuple(timedelta(hours=hours) for hours in (1, 4, 12, 24))
MAX_REFUSALS = len(REFUSAL_PAUSES) + 1
#: When a plate was taken off to be changed and then refused, it is offered
#: again after this, once: its person is not let in meanwhile.
TAKEN_OFF_PAUSE = timedelta(minutes=1)
#: A camera that answers for longer than this that it is not ready is not only
#: starting; until then what it was asked first stays first.
STARTING_TAKES = timedelta(minutes=10)
#: Commands one camera is sent before the next camera has its turn.
PLATE_COMMANDS_PER_TURN = 50
#: Turns in a row right after a save; the scheduled job goes on from there.
TURNS_AFTER_A_SAVE = 20
#: Context key: the new commands are sent by whoever creates them.
SENT_BY_THE_CALLER = 'camera_commands_sent_by_the_caller'

class CctvCameraCommand(models.Model):
    _name = 'cctv.camera.command'
    _description = 'Camera Command for Execution'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(string="Command Reference", readonly=True, copy=False,
                       default=lambda self: _('New'))
    command_type = fields.Selection([
        ('set_http_host', "Set HTTP Host"),
        ('get_snapshot', "Get Snapshot"),
        ('update_list', "Update List"),
        ('barrier_control', "Barrier Control"),
        ('add_plate', "Add Plate"),
        ('remove_plate', "Remove Plate"),
        ('set_time', "Set Time"),
        ('other', "Other"),
    ], string="Command Type", required=True, tracking=True,
        help="What the camera is asked to do: where to send its events (Set HTTP Host), "
             "take a picture, open or close the barrier, add or remove plates, or set its "
             "clock. Update List is not supported and is refused: the camera's plate list "
             "is kept in step on the camera itself.")
    execution_time = fields.Datetime(
        string="Execution Time",
        readonly=True,
        help="Timestamp the command was successfully delivered to the camera. Empty while the command is queued or has failed.",
    )
    request_data = fields.Text(string="Request Data", tracking=True,
                               help="Data sent to the camera as part of the command, e.g. in param=value per line format.")
    response_data = fields.Text(
        string="Response Data",
        tracking=True,
        help="What the camera answered, or why the command was not sent.",
    )
    plate_numbers = fields.Char(
        string="Plates", compute='_compute_what_of_the_plates',
        help="The plates this command adds or removes. Computed from the Request "
             "Data; it cannot be searched, the search box looks in the Request Data.")
    plates_answer = fields.Text(
        string="Answer of the Camera", compute='_compute_what_of_the_plates',
        help="What the camera answered about the plates, or why they were not "
             "sent. Computed from the Response Data; it cannot be searched, the "
             "search box looks in the Response Data.")
    camera_id = fields.Many2one(
        comodel_name='cctv.camera',
        required=True,
        ondelete='cascade',
        index=True,
        help="Camera this command targets. If the camera is deleted, queued commands cascade-delete with it.",
    )
    retry_count = fields.Integer(
        string="Retry Count",
        default=0,
        tracking=True,
        help="How many times the camera refused this command. After the last automatic try the command stays in Error state and must be re-sent manually. A camera that does not answer is not counted: the command waits for it.",
    )
    state = fields.Selection(
        [
            ('new', "New"),
            ('in_progress', "In Progress"),
            ('done', "Done"),
            ('error', "Error"),
            ('replaced', "Replaced"),
        ],
        string="State", default='new', tracking=True,
        help="Lifecycle of the command - New: queued, not yet sent. In Progress: handler is currently delivering. Done: camera acknowledged. Error: delivery failed (see Response Data). Replaced: never sent, a newer command took its place. A plate that did not reach the camera is sent again by itself; use the Restart Sending server action to requeue any other Error command.",
    )
    waiting_since = fields.Datetime(
        readonly=True, copy=False, index='btree_not_null',
        help="Since when this change of the plate list is waiting to reach the "
             "camera. Empty once the camera has it or a newer command took its place.",
    )
    retry_on = fields.Datetime(
        string="Next Try", readonly=True, copy=False, index='btree_not_null',
        help="When this command is sent again by itself. Empty when it is not: "
             "it is done, or the camera refused it too many times and it waits "
             "for Restart Sending.",
    )
    waiting_told = fields.Selection(
        [
            ('silent', "No Answer"),
            ('refused', "Refused"),
            ('failing', "Not Sent"),
        ],
        string="Told Of", readonly=True, copy=False,
        help="For which reason somebody was already told that this change does "
             "not reach the camera: it does not answer about it or is not ready, "
             "it refuses it, or the sending itself fails. For another reason "
             "he is told again. Restart Sending begins anew.",
    )
    taken_off = fields.Boolean(
        string="Plate Taken Off", readonly=True, copy=False,
        help="The camera took the plate off in order to change it and did not "
             "take the new record, so a plate with access is not let in. "
             "Such a command is sent again a minute later, once.",
    )
    set_back = fields.Boolean(
        readonly=True, copy=False,
        help="The last try of this command came to no end: the camera took it "
             "and gave no answer or was not ready, or it could not be sent. The "
             "other commands go before it, and a list of plates the camera does "
             "not answer about for a second time is sent in two halves.",
    )

    @api.constrains('retry_count')
    def _check_retry_count(self):
        for rec in self:
            if rec.retry_count > MAX_REFUSALS:
                raise UserError(self.env._(
                    "Retry count cannot exceed %(limit)s.", limit=MAX_REFUSALS))

    @api.depends('request_data', 'response_data', 'command_type')
    def _compute_what_of_the_plates(self):
        """Of plates only: the answer to Get Snapshot is a whole picture."""
        plates = self.filtered(lambda c: c.command_type in PLATE_COMMANDS)
        (self - plates).plate_numbers = (self - plates).plates_answer = False
        for command in plates:
            command.plate_numbers = ', '.join(
                filter(None, (entry.get('plateNum') for entry in command._plate_entries())))
            command.plates_answer = command.response_data

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.context.get('no_hardware_commands'):
            now = fields.Datetime.now()
            vals_list = [
                {'waiting_since': now, 'retry_on': now, **vals}
                if vals.get('command_type') in PLATE_COMMANDS and vals.get('state', 'new') == 'new'
                else vals
                for vals in vals_list
            ]
        records = super().create(vals_list)
        if self.env.context.get('no_hardware_commands'):
            # Defence in depth. queue_send registers a postcommit hook, and a
            # postcommit hook SURVIVES a savepoint rollback: it only drops the
            # precommit callbacks (_FlushingSavepoint.rollback, sql_db.py).
            # Guarding just the callers would still let a rolled-back import
            # phase fire at the hardware.
            return records
        if not self.env.context.get(SENT_BY_THE_CALLER):
            records.queue_send()
        return records

    def queue_send(self, now=False):
        """Send the commands once this transaction is saved.

        :param now: do not wait for the pause of a camera that is silent
        """
        if not self or self.env.context.get('no_hardware_commands'):
            return

        cmd_ids = self.ids
        dbname = self.env.cr.dbname
        _context = self.env.context

        # The cursor of a request is closed before this runs: it uses only what
        # was taken above and a cursor of its own.
        @self.env.cr.postcommit.add
        def send_commands_with_new_cursor():
            db_registry = Registry(dbname)
            with db_registry.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, _context)
                # A command whose savepoint was rolled back is not there.
                commands = env['cctv.camera.command'].browse(cmd_ids).exists()
                commands._send_saved(now)

    def _send_saved(self, now=False):
        """What follows a save, on a cursor of its own. Plates that do not get
        through here are taken by the scheduled job."""
        plates = self.filtered(lambda command: command.command_type in PLATE_COMMANDS)
        (self - plates).action_execute()
        # Made while data was brought over and sent by hand afterwards.
        plates.filtered(lambda c: c.state == 'new' and not c.waiting_since).write({
            'waiting_since': fields.Datetime.now(), 'retry_on': fields.Datetime.now()})
        for camera in plates.camera_id:
            for _turn in range(TURNS_AFTER_A_SAVE):
                # The cursor is ours; each step is kept whatever comes next.
                self.env.cr.commit()  # pylint: disable=invalid-commit
                if not self._take_a_turn(camera, now):
                    break

    @api.model
    def _cron_send_waiting_plates(self):
        """Every minute: the plates that have not reached their camera yet.

        A camera that answers comes before one that is silent, and of those the
        one whose turn was longest ago: neither one that is off nor one with a
        very long list holds the others.
        """
        now = fields.Datetime.now()
        cameras = self.env['cctv.camera'].union(
            camera for [camera] in self._read_group([
                ('waiting_since', '!=', False), ('retry_on', '<=', now),
                ('camera_id.active', '=', True),
            ], ['camera_id'])
        ).filtered(lambda camera: not camera.plates_next_try or camera.plates_next_try <= now)
        last_turn = dict(self._read_group(
            [('camera_id', 'in', cameras.ids), ('command_type', 'in', PLATE_COMMANDS),
             ('execution_time', '!=', False)],
            ['camera_id'], ['execution_time:max']))
        cameras = cameras.sorted(
            lambda c: (bool(c.plates_silent_since), last_turn.get(c, datetime.min)))
        with_more = 0
        for turn, camera in enumerate(cameras, 1):
            with_more += self._take_a_turn(camera)
            if not self.env['ir.cron']._commit_progress(
                    1, remaining=len(cameras) - turn + with_more):
                break
        self._tell_of_long_waits()

    @api.model
    def _tell_of_long_waits(self):
        """Tell somebody of the cameras whose plates do not get through, after
        what could be sent was sent. A mistake at one is that camera's only."""
        waiting = self.sudo().search([
            ('waiting_since', '!=', False), ('camera_id.active', '=', True)])
        for camera, commands in waiting.grouped('camera_id').items():
            try:
                self._on_its_own(partial(commands._tell_of_a_long_wait, camera))
            except Exception:
                _logger.exception(
                    "Camera %s does not take its plates and nobody could be told "
                    "of it.", camera.id)

    def _tell_of_a_long_wait(self, camera):
        """Once for a silence, and once for each change and reason why it is
        not in the camera, however many times it was tried."""
        # Some were sent while other cameras were told of.
        self = self.exists().filtered('waiting_since')
        now = fields.Datetime.now()
        long_ago = now - WAITING_IS_TOLD_AFTER
        silent, failing = camera.plates_silent_since, camera.plates_failing_since
        # While the sending itself fails, it is not known what the camera does.
        if failing and failing <= long_ago:
            reason, in_words, held = 'failing', camera._failure_in_words, self
        elif silent and not failing:
            if silent <= long_ago:
                if not camera.plates_silence_told:
                    camera.plates_silence_told = camera._tell_of_the_plates(
                        camera._silence_in_words)
                return
            # It was silent a moment ago and answers about other plates.
            reason, in_words = 'silent', camera._silence_in_words
            held = self.filtered('set_back')
        else:
            # Refused, or put off because others were. A change that nothing is
            # wrong with only waits for its turn.
            reason, in_words = 'refused', camera._refusal_in_words
            held = self.filtered(lambda c: c.retry_count or c.retry_on and c.retry_on > now)
        late = held.filtered(
            lambda c: c.waiting_since <= long_ago and c.waiting_told != reason)
        if late and camera._tell_of_the_plates(in_words):
            late.waiting_told = reason

    @api.model
    def _take_a_turn(self, camera, now=False):
        """One turn of one camera: its waiting commands one after another.

        Each command is a transaction of its own, saved with its result before
        the next one is looked at: what was sent is known whatever comes after,
        and the next one is sent as things stand then. What the camera showed
        of itself is written apart. It reports itself all the time in the same
        row, so that is no place for a transaction that waits for a camera.

        The cursor has to be the sender's own: it is committed and rolled back.

        :param now: also while the pause of a silent camera lasts
        :return: whether there is more that can go at once
        """
        camera = camera.sudo()
        if camera.plates_next_try and camera.plates_next_try > fields.Datetime.now() and not now:
            return False
        refusals, sent = [], False
        for number in range(PLATE_COMMANDS_PER_TURN):
            tried = []
            try:
                result = self._send_next(
                    camera, refusals, tried, among=1 if number else PLATE_COMMANDS_PER_TURN)
                time_left = self.env['ir.cron']._commit_progress(1 if result else 0)
            except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY as error:
                # Between looking what waits and taking it somebody else changed
                # it: nothing was sent, and the next round looks anew.
                self.env.cr.rollback()
                _logger.info("Camera %s: its waiting plates are being changed (%s); "
                             "left for the next round.", camera.id, error)
                return False
            except Exception:
                # A mistake at one camera is that camera's only.
                self.env.cr.rollback()
                _logger.warning(
                    "Camera %s: an error while its waiting plates were sent; they "
                    "stay waiting and are sent again.", camera.id, exc_info=True)
                result = {'outcome': 'failing'}
                if tried:
                    # So that it does not hold the others the next time too.
                    self._note_on(camera, tried.pop()._set_back_after_an_error)
            if result is None:
                break
            if not result:
                continue
            sent = True
            self._note_on(camera, partial(camera._note_plates_outcome, **result))
            if result['outcome'] != 'answered':
                return False
            if len(refusals) >= self.PLATE_FAILURE_STREAK_LIMIT or not time_left:
                break
        if sent:
            self._note_on(camera, camera._note_plates_go)
        return result is not None and bool(
            self.sudo().search_count(self._due_for(camera), limit=1))

    def _note_on(self, camera, note):
        """Write on the camera what sending showed; without it the plates that
        were sent are sent all the same."""
        try:
            self._on_its_own(note)
        except Exception:
            _logger.warning(
                "Camera %s: what came of sending its plates could not be noted on it.",
                camera.id, exc_info=True)

    @api.model
    def _on_its_own(self, write):
        """A short transaction that writes on a camera. When the camera reported
        itself at that very moment, once more, as Odoo does with a request."""
        for tries_left in reversed(range(MAX_TRIES_ON_CONCURRENCY_FAILURE)):
            try:
                write()
                self.env['ir.cron']._commit_progress()
                return
            except Exception as error:
                self.env.cr.rollback()
                if not tries_left or not isinstance(error, PG_CONCURRENCY_EXCEPTIONS_TO_RETRY):
                    raise

    @api.model
    def _due_for(self, camera):
        return [('camera_id', '=', camera.id), ('waiting_since', '!=', False),
                ('retry_on', '<=', fields.Datetime.now())]

    @api.model
    def _send_next(self, camera, refusals, tried, among):
        """Send the first of what is due for one camera.

        A command says which plates to look at; what goes out is what the
        camera has to hold for them now, read in this transaction. An order
        decided before the card was stopped must neither let the plate in nor
        take off one that is allowed since.

        :param refusals: the same answers in a row it refused with this turn
        :param tried: gets the command before it is sent
        :param among: how many of the due are first rebuilt; a stop that is
            found among them goes before the rest
        :return: None when nothing is due or somebody else is sending; empty
            when what was due came to nothing; else what it showed of the
            camera, for its _note_plates_outcome
        """
        waiting = self.sudo().with_context(**{SENT_BY_THE_CALLER: True}).search(
            [('camera_id', '=', camera.id), ('waiting_since', '!=', False)], order='id')
        # Two senders at once could put an old word after a new one, so a
        # camera has one at a time; the other leaves its plates to the job.
        if waiting.try_lock_for_update() != waiting:
            return None
        waiting._drop_overtaken()
        due = waiting.search(self._due_for(camera), order='id')._in_sending_order()
        if not due:
            return None
        command = due[:among]._as_it_holds_now(camera)._in_sending_order()[:1]
        if not command:
            return {}
        tried.append(command)
        return command._send_plates(refusals)

    def _set_back_after_an_error(self):
        # One made in the turn that was undone is not there.
        self.exists().filtered('waiting_since').write({'set_back': True})

    def _put_off(self, refusal):
        """The camera refuses one plate after another the same way: what is due
        for it now waits as if it was refused as well."""
        now = fields.Datetime.now()
        put_off = self.search(self._due_for(self.camera_id)).with_context(tracking_disable=True)
        put_off.write({
            'retry_on': now + REFUSAL_PAUSES[0],
            'response_data': self.env._(
                "Not sent: the camera refused %(limit)s identical plate "
                "commands in a row, so the rest of this batch was stopped. "
                "First answer: %(error)s",
                limit=self.PLATE_FAILURE_STREAK_LIMIT, error=refusal),
        })
        put_off.filtered('taken_off').retry_on = now + TAKEN_OFF_PAUSE

    def _in_sending_order(self):
        """First what nothing is known against, so that one command that comes
        to no end does not hold the others; and of those the removals: a
        stopped plate opens until it is taken off. Else as they were made."""
        return self.sorted(lambda c: (c.set_back, c.command_type != 'remove_plate'))

    def _plate_entries(self):
        """What a plate command carries: a list, one dict for each plate."""
        self.ensure_one()
        params = self._parse_request_data(self.request_data)
        return params if isinstance(params, list) else [params]

    def _keep_entries(self, entries):
        """Leave these plates in the command; without any it is replaced."""
        self.ensure_one()
        quiet = self.with_context(tracking_disable=True)
        if entries:
            quiet.request_data = json.dumps(entries)
        else:
            quiet.write({'state': 'replaced', 'waiting_since': False, 'retry_on': False})

    def _drop_overtaken(self):
        """Of the commands of one camera, oldest first, leave for each plate
        only the newest. It has waited as long as what it takes the place of:
        until it is sent, the camera goes by what it was told before both."""
        entries = {command: command._plate_entries() for command in self}
        newest = {}
        changed = self.browse()
        for command in reversed(self):
            kept = []
            for entry in entries[command]:
                newer, newer_entry = newest.setdefault(
                    # A command without a plate is refused when it is sent.
                    entry.get('plateNum') or command, (command, entry))
                if newer_entry is entry:
                    kept.append(entry)
                    continue
                # The camera may hold what the older command was about.
                newer_entry['replace'] = '1'
                newer.waiting_since = min(newer.waiting_since, command.waiting_since)
                changed |= command + newer
            entries[command] = kept
        for command in changed:
            command._keep_entries(entries[command])

    def _as_it_holds_now(self, camera):
        """The commands to send, rebuilt from what ``camera`` has to hold now.
        All of them, however new: the half of a refused list and the plates of
        a reload are written after a stop they know nothing of."""
        entries = {command: command._plate_entries() for command in self}
        hold = camera._plates_to_hold({
            entry['plateNum'] for command in self for entry in entries[command]
            if entry.get('plateNum')})
        turned = {'add_plate': [], 'remove_plate': []}
        since = min(self.mapped('waiting_since'), default=False)
        for command in self:
            kept = []
            for entry in entries[command]:
                number = entry.get('plateNum')
                adds = command.command_type == 'add_plate'
                data = hold.get(number)
                if number and adds and data:
                    fresh = self._parse_request_data(data)
                    # What it gave no answer about it may hold already.
                    replace = entry.get('replace') or command.set_back
                    kept.append({**fresh, 'replace': '1'} if replace else fresh)
                elif number and adds:
                    turned['remove_plate'].append({'plateNum': number})
                elif number and data:
                    turned['add_plate'].append({**self._parse_request_data(data), 'replace': '1'})
                else:
                    kept.append(entry)
            command._keep_entries(kept)
        made = self._create_for_plates(camera, turned)
        # The camera has been behind for as long as the orders they come from.
        made.waiting_since = since
        return self.filtered('waiting_since') + made

    @api.model
    def _create_for_plates(self, camera, plates):
        """Commands for one camera, as many plates in each as go together.

        :param plates: {command type: [entry of a plate]}
        """
        return self.create([
            {'camera_id': camera.id, 'command_type': command_type,
             'request_data': json.dumps(entries[start:start + PLATE_SYNC_BATCH])}
            for command_type, entries in plates.items()
            for start in range(0, len(entries), PLATE_SYNC_BATCH)
        ])

    def action_send_again(self):
        """Restart Sending: what the camera has not carried out goes now. A
        plate is sent as it stands today, not as it was once ordered."""
        unsent = self.filtered(lambda c: c.state not in ('done', 'replaced'))
        plates = unsent.filtered(lambda c: c.command_type in PLATE_COMMANDS)
        now = fields.Datetime.now()
        # Who only reads may still push what is waiting; the rest is a change:
        # the refused, and those put off because others were refused.
        stuck = plates.filtered(
            lambda c: c.state != 'new' or c.retry_count or c.retry_on and c.retry_on > now)
        for command in stuck:
            command.write({
                'retry_count': 0, 'retry_on': now, 'waiting_told': False, 'taken_off': False,
                'waiting_since': command.waiting_since or now})
        (unsent - plates).filtered(lambda c: c.state != 'new').state = 'new'
        unsent.queue_send(now=True)

    @api.model
    def _settle_old_plate_commands(self):
        """Once, at the upgrade: commands were sent a single time until now,
        and what failed was left behind.

        None of those goes out as it was ordered. For every plate they speak
        of, the camera is sent what it has to hold today; so it is for the
        plates it was told wrongly - a stopped card that was never taken off,
        a term with only an end or only a start. For an archived camera it
        waits until the camera is used again.
        """
        commands = self.sudo().with_context(
            active_test=False, tracking_disable=True, **{SENT_BY_THE_CALLER: True})
        old = commands.search([
            ('command_type', 'in', PLATE_COMMANDS), ('waiting_since', '=', False),
            ('state', 'in', ('new', 'in_progress', 'error'))])
        by_camera = old.grouped('camera_id')
        cameras = self.env['cctv.camera'].sudo().with_context(active_test=False).search([
            ('brand', '=', 'hikvision')])
        for camera in cameras.with_context(active_test=True):
            numbers = {
                entry['plateNum'] for command in by_camera.get(camera, commands.browse())
                for entry in command._plate_entries() if entry.get('plateNum')
            } | camera._plates_told_wrong()
            hold = camera._plates_to_hold(numbers)
            commands._create_for_plates(camera, {
                'remove_plate': [
                    {'plateNum': number} for number in sorted(numbers) if number not in hold],
                'add_plate': [
                    {**self._parse_request_data(data), 'replace': '1'}
                    for _number, data in sorted(hold.items())],
            })
        old.state = 'replaced'

    def _parse_request_data(self, request_data):
        """Парсира request_data: редове 'param=value' дават речник; JSON
        масив (започва с '[') дава списък от речници - една команда, много
        номера. Единичният формат остава непокътнат, за да не се пипа
        работният процес на връзките карта-камера."""
        text = (request_data or '').lstrip()
        if text.startswith('['):
            try:
                data = json.loads(text)
                if isinstance(data, list):
                    return [d for d in data if isinstance(d, dict)]
            except ValueError:
                pass  # не е JSON - пада към ред-по-ред парсване
        data = {}
        if request_data:
            for line in request_data.splitlines():
                if '=' in line:
                    key, value = line.split('=', 1)
                    data[key.strip()] = value.strip()
        return data

    def _execute_barrier_control(self, cam_api, params):
        """Изпълнява командата за контрол на бариерата."""
        operation = params.get('operation', 'on')
        try:
            gate_num = int(params.get('gate_num', 1))
        except ValueError:
            gate_num = 1
        return cam_api.barrier_gate_control(operation, gate_num)

    #: How many identical consecutive refusals from one camera stop the rest
    #: of its plate commands in the same batch. Reloading a 1394-plate list
    #: against a camera that rejects the very MECHANISM produced 1394
    #: identical ERROR lines - the operator read one failure a thousand
    #: times over, and the camera absorbed a thousand pointless requests.
    PLATE_FAILURE_STREAK_LIMIT = 3

    #: After the camera refused to have its clock set, how long before it is
    #: asked again. A camera reports itself every half a minute or so; one
    #: with a wrong password would otherwise be asked - and would refuse, and
    #: fill the log and this list - on every report.
    TIME_SYNC_RETRY_AFTER_REFUSAL_S = 3600

    @api.model
    def _queue_time_sync(self, camera, time_config):
        """Queue setting the camera's clock, unless that is already under way
        or the camera refused it a short while ago.

        :param time_config: what set_time sends (timeMode, timeZone, localTime)
        :return: the queued command, or an empty recordset
        """
        last = self.search([
            ('camera_id', '=', camera.id),
            ('command_type', '=', 'set_time'),
        ], order='id desc', limit=1)
        if last.state in ('new', 'in_progress'):
            waited = (fields.Datetime.now() - last.create_date).total_seconds()
            if waited < self.TIME_SYNC_RETRY_AFTER_REFUSAL_S:
                return self.browse()
            # The process that was to send it is gone; the time in it is old.
            last.state = 'replaced'
        if last.state == 'error':
            asked = last.execution_time or last.create_date
            waited = (fields.Datetime.now() - asked).total_seconds()
            if waited < self.TIME_SYNC_RETRY_AFTER_REFUSAL_S:
                _logger.debug(
                    "Camera %s refused its clock %d s ago; not asked again yet.",
                    camera.display_name, waited)
                return self.browse()
        return self.create([{
            'camera_id': camera.id,
            'command_type': 'set_time',
            'request_data': "\n".join(
                "%s=%s" % (key, value) for key, value in time_config.items()),
        }])

    def action_execute(self):
        """Carry out the commands that are new. Plates are only put in line: they
        go in the turn of their camera, after this transaction is saved. Any
        other command is sent here and now, and is Done or Error after it."""
        new = self.filtered(lambda c: c.state == 'new')
        plates = new.filtered(lambda c: c.command_type in PLATE_COMMANDS)
        plates.queue_send()
        for command in new - plates:
            command._send_one()
        return True

    def _send_plates(self, refusals):
        """Send this plate command and note on it what came of it.

        :param refusals: the same answers in a row the camera refused with
            before; brought up to date. When they are too many, the others that
            are due are put off.
        :return: what it showed of the camera, for its _note_plates_outcome
        """
        self.ensure_one()
        answer, params = self._send_one()
        answer = answer or {'not_asked': True}
        words = self.camera_id._without_event_secret(answer.get('error') or '')
        # A plate that was to be taken off keeps nobody out.
        taken_off = self.command_type == 'add_plate' and bool(answer.get('taken_off'))
        if answer.get('not_asked'):
            # What went wrong here is no word of the camera.
            self.write({'retry_on': fields.Datetime.now(), 'set_back': True,
                        'taken_off': taken_off or self.taken_off})
            return {'outcome': 'failing', 'reason': answer.get('address') and words[:300]}
        no_answer, lost = answer.get('unreachable'), bool(answer.get('lost'))
        if answer.get('busy'):
            # It says so of itself while it starts. Only when that does not end
            # it may be this very command that it trips over.
            since = self.camera_id.plates_silent_since
            lost = bool(since) and since <= fields.Datetime.now() - STARTING_TAKES
        # A silence says nothing about the list, unless the camera took it
        # and gave no answer once more.
        split = (self.state == 'error' and (not no_answer or lost and self.set_back)
                 and isinstance(params, list) and len(params) > 1)
        if split:
            self._split(params, taken_off, lost)
        self._note_when_again(no_answer, lost, split, taken_off)
        if no_answer:
            # A camera that does not ANSWER fails every command of
            # the batch for the same one reason - stop at the first,
            # not the six-hundredth. The identical-answer streak
            # below never catches this case: the network error text
            # embeds a memory address that differs on every attempt.
            _logger.warning(
                "Camera %s is unreachable; stopping the rest of its "
                "plate commands in this batch after the first "
                "failure.", self.camera_id.display_name)
            return {'outcome': 'silent', 'reason': answer.get('busy') and words[:300]}
        if self.state != 'error':
            refusals.clear()
            return {'outcome': 'answered', 'shape': answer.get('shape_used')}
        error = words or self.response_data
        for entry in self._plate_entries():
            # Some answers name the plate; the refusal is the same.
            error = error.replace(entry.get('plateNum') or '', '')
        if error not in refusals:
            refusals.clear()
        refusals.append(error)
        if len(refusals) >= self.PLATE_FAILURE_STREAK_LIMIT:
            # The camera is refusing the mechanism itself, not this
            # particular plate - hammering it with the rest of the batch
            # would repeat the same refusal per record.
            _logger.error(
                "Camera %s refuses its plate commands with the same "
                "answer %s time(s) in a row; stopping the rest of "
                "this batch. Answer: %s",
                self.camera_id.display_name, len(refusals), error)
            self._put_off(error[:300])
        return {'outcome': 'answered'}

    def _send_one(self):
        """Send this command and keep the answer on it.

        :return: the answer, None when an error in the program came before it;
            what was sent
        """
        self.ensure_one()
        result = params = None
        if self.execution_time:
            # Tried before: what a day of tries writes is no history.
            self = self.with_context(tracking_disable=True)
        self.state = 'in_progress'
        self.execution_time = fields.Datetime.now()
        try:
            with self.camera_id.get_api() as cam_api:
                params = self._parse_request_data(self.request_data)
                result = self._ask(cam_api, params)
            # A camera may repeat what it was sent, the key in it included.
            self.response_data = self.camera_id._without_event_secret(
                self._answer_in_words(result))
            self.state = "done" if result.get("status") == "success" else "error"
        except UserError as e:
            # Refused before it was sent: the command is not complete.
            result = {"status": "failed", "error": str(e)}
            self.response_data = self.camera_id._without_event_secret(e)
            self.state = "error"
            _logger.warning("Command %s was not sent: %s", self.id, self.response_data)
        except PG_CONCURRENCY_EXCEPTIONS_TO_RETRY:
            # Another transaction, not a mistake: nothing can be written here.
            raise
        except Exception as e:
            result = None
            self.response_data = self.camera_id._without_event_secret(e)
            self.state = "error"
            # Not with exc_info: the error may carry the key of the camera.
            _logger.error("Error executing command %s: %s", self.id,
                          self.camera_id._without_event_secret(traceback.format_exc()))
        return result, params

    def _answer_in_words(self, result):
        """The answer as a person reads it in the list of commands."""
        words = result.get("error") or result.get("response") or result
        if result.get("not_asked"):
            return self.env._("The camera could not be asked: %(error)s", error=words)
        if result.get("busy"):
            return self.env._("The camera is not ready: %(error)s", error=words)
        if result.get("unreachable"):
            return self.env._("The camera did not answer: %(error)s", error=words)
        return words

    def _ask(self, cam_api, params):
        """The request this type of command makes; the answer of the camera."""
        if self.command_type == 'set_http_host':
            return cam_api.set_http_host(params)
        if self.command_type == 'get_snapshot':
            return cam_api.get_snapshot()
        if self.command_type == 'update_list':
            # Never worked: it called a method the camera client
            # does not have and died with AttributeError. An
            # explained refusal beats a crash.
            return {"status": "failed", "error": self.env._(
                "This command type is not supported - use the "
                "plate list sync on the camera instead.")}
        if self.command_type == 'barrier_control':
            return self._execute_barrier_control(cam_api, params)
        if self.command_type in PLATE_COMMANDS:
            return self._ask_about_plates(cam_api, params)
        if self.command_type == 'set_time':
            return cam_api.set_time_config(params)
        return {"status": "success", "response": "Command executed."}

    def _ask_about_plates(self, cam_api, params):
        entries = params if isinstance(params, list) else [params]
        complete = entries and all(e.get('plateNum') for e in entries)
        if self.command_type == 'add_plate':
            if not complete:
                raise UserError(self.env._("Missing required parameter 'plateNum' for add_plate command."))
            return cam_api.add_plate_to_list(entries)
        if not complete:
            raise UserError(self.env._("Missing required parameter 'plateNum' for remove_plate command."))
        result = cam_api.delete_plate_from_list(
            [{'plateNum': e.get('plateNum')} for e in entries])
        if (result.get('status') != 'success' and not result.get('unreachable')
                and cam_api._uses_lp_audit_api()):
            # Refusing to take off what it does not hold is no failure. A list
            # that was not read whole, or reads as empty, proves nothing and
            # leaves the refusal. So does the list of an older camera (VCL):
            # it need not be the one that can be read.
            held, _refusal = self.camera_id._read_camera_plates(cam_api)
            if held and not held & {e['plateNum'] for e in entries}:
                return {"status": "success", "response": self.env._(
                    "The camera does not hold these plates.")}
        return result

    def _split(self, entries, taken_off, lost):
        """A refused BATCH cannot say WHICH plate the camera objects to. Split
        it in two and let the halves narrow it down to the culprit on their
        own; the streak stop keeps a mechanism-wide refusal from cascading.
        The same with a batch the camera does not manage to answer (``lost``).
        A half is the same change: as old and as often refused."""
        half = len(entries) // 2
        self.sudo().create([
            {'camera_id': self.camera_id.id,
             'command_type': self.command_type,
             'request_data': json.dumps(chunk),
             'waiting_since': self.waiting_since,
             'waiting_told': self.waiting_told,
             'retry_count': self.retry_count,
             'taken_off': taken_off or self.taken_off,
             'set_back': lost}
            for chunk in (entries[:half], entries[half:])])
        self.response_data = (self.response_data or '') + '\n' + self.env._(
            "Split into two smaller commands, which are sent in its place.")

    def _note_when_again(self, no_answer, lost, split, taken_off):
        """After a plate command was tried: when it goes again, if at all.

        :param no_answer: the camera was silent or not ready; the pause is the
            camera's
        :param lost: it took this very command and gave no answer
        :param split: two smaller commands go on in its place
        :param taken_off: not carried out, but the plate is not in the camera
            any more
        """
        self.ensure_one()
        now = fields.Datetime.now()
        if self.state == 'done' or split:
            self.write({'waiting_since': False, 'retry_on': False,
                        'taken_off': False, 'set_back': False})
            return
        off = taken_off or self.taken_off
        if no_answer:
            self.write({'retry_on': now, 'taken_off': off, 'set_back': lost or self.set_back})
            return
        refusals = min(self.retry_count + 1, MAX_REFUSALS)
        again = refusals < MAX_REFUSALS and now + REFUSAL_PAUSES[refusals - 1]
        # Taken off only now, or then no answer came: the soon try is to come.
        if again and off and (self.set_back or not self.taken_off):
            again = now + TAKEN_OFF_PAUSE
        self.write({
            'retry_count': refusals,
            'retry_on': again,
            'taken_off': off,
            'set_back': False,
        })
