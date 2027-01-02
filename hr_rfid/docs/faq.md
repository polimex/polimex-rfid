## How Odoo talks to a module

How Odoo answers the reports of an RFID module and delivers its commands to the
controllers - for whoever maintains or supports this module.

### The command queue (`controllers/polimex.py`)

- **`CMD_ANSWER_TIMEOUT_S`** *(scalar)* = `15` - how long a command handed to a module may stay unanswered before it counts as lost; shared by the classic delivery and the real-time channel
- **`CMD_MAX_RETRIES`** *(scalar)* = `5` - how many times a lost command is handed over again
- **`ROUTINE_COMMANDS`** *(collection)* = `('D7', 'B3')` - the clock and the status reading: `single_attempt`, one system event when the controller stops answering them
- **`ERROR_NO_ANSWER`** = `'30'`, **`ERROR_CONTROLLER_SILENT`** = `'20'` - the reasons a command is closed for
- **`WS_CMD_REPUBLISH_TIMEOUT_S`** = `CMD_ANSWER_TIMEOUT_S` (15) and **`WS_CMD_MAX_RETRIES`** = `CMD_MAX_RETRIES` (5) in `models/hr_rfid_command_ws.py` - the real-time channel uses the same limits

### Commands in `hr.rfid.command`

- **`_next_waiting(self, webstack)`**
  - The next command to hand to a module: a door opened or closed from the
    screen first (unless an older command about the same output waits), then
    the oldest in `Wait`. The one rule
    for both deliveries - `hr.rfid.webstack.check_for_unsent_cmd` (the reply
    to a module's report) and the real-time channel
    (`_ws_publish_next_command`, `_ws_on_connect_sync`).
- **`_is_still_awaited(self)`**
  - True while less than `CMD_ANSWER_TIMEOUT_S` (15 s, `controllers/polimex.py`)
    has passed since `sent_at`: the module may still be carrying the command
    out. A command with no `sent_at` (from before the field existed) counts
    as overdue.
- **`_may_be_sent_again(self)`**
  - False for a `single_attempt` command and once `retries` reached
    `CMD_MAX_RETRIES` (5).
- **`_close_unanswered(self, error='30')`**
  - Gives a command up: `status='Failure'`, the reason in `error` ('30' no
    answer from the module, '20' the module said the controller was silent),
    `ex_timestamp`. The controller's log gets a system event naming the
    command, the card and the number of attempts ("No answer came to ..." -
    whether the controller carried it out is not known). Routine upkeep
    (`ROUTINE_COMMANDS`: D7, B3) gets its event once, when the controller
    stops answering (`_controller_was_answering`), not at every failure after
    it. The event is written inside a savepoint: a failure to write it is
    logged and never keeps the command open. A `single_attempt` command that
    is not upkeep (a door opened or closed from the screen, an answer to a
    card) says instead that it is not sent again, because it was meant for
    that moment.
- **`_finds_the_line_taken(self, error)`, `_wait_for_the_line(self, error, post_data)`, `_held_by_the_line(self)`**
  - The module refused the command without trying: '15' (it writes firmware to
    a controller), '23' (a program uses the module as a bridge), or '24' (no
    room) with the attempts used up. The command goes back to `Wait` without
    spending an attempt, `hr.rfid.webstack.line_taken_until` is set
    `LINE_TAKEN_PAUSE_S` (60 s) ahead and one line goes to the controller's
    log for the whole episode. What was meant for the moment, and upkeep, is
    closed instead. During the rest `_next_waiting` hands over only commands
    meant for the moment that do not wait behind an older one about the same
    output. After it the next report of the module, or
    `_ws_republish_cron` in real time, offers the first waiting command again.
  - The module says it for itself: `id` 255, `c` "FF", `e` 23 or 24 with HTTP
    200, or HTTP 503 with `{"response": {"e": 15}}` on a direct call
    (`_says_the_line_is_taken`); `parse_response` matches it to the command
    that is out.
- **Error '22' (the answer came damaged)** is repeated like '20' and closed by
  `_close_unanswered` with its own text; a `single_attempt` command is not
  repeated.
- **`_meant_for_the_moment(self)`**
  - `single_attempt` and not routine upkeep. Such a command that Odoo could
    not hand straight to a module it reaches (`_not_delivered_directly`,
    `hr.rfid.ctrl._base_command`) is closed at once instead of waiting for
    the module's next report; upkeep still waits.
- **`_gc_clean_old_commands(self)`** *(autovacuum)*
  - Removes commands created more than 14 days ago, except those still to be
    delivered: `Wait` or `Process` and in `_KEPT_UNTIL_DELIVERED` (D1 the
    rights of a card, D3 a time schedule, D4 the public holidays) or the erasing of all cards
    (DC 0303). A card taken away while the module
    was out of touch for weeks still reaches the controller; an old clock,
    setting or door opened from the screen does not.
- **`_queue_card_change(...)`**
  - The one place a card's D1 is queued (`add_remove_card`,
    `_add_remove_card_relay`). The change joins only the LAST waiting command
    of the card at that controller, a right taken away is always said, and
    waiting commands it settles completely are dropped - so the controller
    ends with the last decision, whatever waited. It never joins a command
    waiting ahead of an erasing of all cards, one of another module, or one
    already sent (the module answers those from memory).
- **`_queue_new(vals)`**
  - Every command is written down here. One that sets a state
    (`_SETS_A_STATE`: a schedule, the I/O table, a lasting output, the mode,
    the input masks) drops the waiting ones that set the same thing. Line 00
    of the I/O table (D9) is the whole table and is about every line: it drops
    the waiting lines, a line does not drop the table waiting before it. The
    line number is a byte in hex (`change_io_table`): line 11 is `0B`.
- **`resend_action(self)`**
  - Refuses a command that a newer one about the same card or setting has
    replaced (`_newer_about_the_same`); of a card's command, the rights nothing
    newer has settled are queued as a new one, and an I/O table goes with the
    lines changed since. An old erasing of all cards is
    refused once cards were written after it.
- **`_follow_moved_controllers(controllers)`**
  - Called when a module is replaced: the undelivered rights and settings go
    to the new module; a door opened for a moment does not.
- **The time of an output (DB)** (`hr.rfid.ctrl._output_time`)
  - A byte in hex, 1-255. With `rfid_output_once` in the context (Open, Close,
    "Open / close doors") 99 counts as seconds; without it 99 means "until
    changed", and 0 always does. What a controller does with it is its own:
    iCON50, iCON110 and iCON111 stay on at 99 and turn the output over at 98 (an
    opening for either is sent as 97), every other one stays on at 0 and counts
    the rest (`controllers/polimex.py`,
    `OUTPUT_*`).
  - A door output that is to stay on is switched off first on iCON115, iCON130,
    iCON180 and the hotel reader (`change_output_state` queues both, sending a
    failed one again does too): "stays on" does not stop an opening that already
    counts, and it would lock the door when it ends. A card or an exit button
    used later starts a new count and the door locks after it.
  - The "off" of such a pair is never sent again alone: it would close the door
    the "on" has opened. Send the "on" again, it brings its own "off".
  - On upgrade to 19.0.2.36.25 the commands already written get the numbers the
    module reads. An output switched on for "99" that is not delivered yet stays
    153 seconds: the row does not say whether the door was to stay unlocked.
- **`write_io_table_cmd` on iCON180 and the hotel RF189** (`ALARM_STATE_IN_IO_TABLE_HW_VERSIONS`)
  - Out5 - Out8 of rows 27 and 28 hold which alarm lines are on. A whole table
    (D9 with line 00) from Odoo's copy would switch them off, so these
    controllers never get one: rows 1-26 go one by one, rows 27 and 28 are read
    (F9 1B, 1C) and written with the state just read, only if their delays
    differ (`_write_alarm_delays`). No answer to the reading: nothing is
    written and a system event says so. A failed table or row of these is resent
    the same way.
  - The RF189 (`ALARM_LINES_SWITCHED_IN_IO_TABLE_HW_VERSIONS`) takes no B0: OUT8
    of row 27 is the only way to switch its lines, one bit for each. The screen
    sends it only when the person changed it since the opening
    (`alarm_lines_shown`); `alarm_delays_asked` is then OUT8 and the delays (10
    characters), otherwise the delays alone (8). A later save that leaves OUT8
    keeps a switching still waiting; a lost row is asked again with it
    (`_alarm_delays_it_writes`). Not carried out, a system event says so.
    The firmware reads the row only at start, so a change works after a power
    cycle. An older hotel firmware says hw 10; its hotel readers tell it apart
    (`_switches_alarm_lines_in_io_table`).
  - What reads or changes that state goes in the order asked, also on a module
    Odoo reaches directly (`_waits_behind_alarm_rows`): the rows, a reading
    after them (F9), the switching of alarm lines (B0) and the status after it
    (B3). `io_table` keeps rows 27 and 28 as the controller told them until it answers
    the D9 that changes them; the
    screen opens with those still waiting (`_io_table_with_delays_asked`).
  - From the firmware source (protocol team, 22.12.2026), not tried on a device.
- **`_waits_behind_another(self)`**
  - A module Odoo reaches directly is handed a new command at once, after the
    older ones about the same output or I/O table line that still wait
    (`_after_what_waits_before`). If one of them gets no answer the new one waits
    too: the older one, handed over later, would undo it.
- **`_controller_was_answering(self)`**
  - True unless the controller's previous finished command was closed for no
    answer ('30' or '20'); True when there is none before.

### Replies and reports (`controllers/main.py`, `models/hr_rfid_webstack.py`)

- **The shape of the reply** is settled per request by `_decode_post` and kept on the request (`request.rfid_reply_shape`: `json_rpc`, `id`, `plain`), never on the controller object, which is shared by every request. `_make_response` reads it: JSON-RPC envelope, plain JSON for a 100.1 (serial starting with '4'), and for a 10.3 an empty body or `{"cmd": {...}}` and nothing else - no `status`, no `ws` block.
- **One command out at a time** (`check_for_unsent_cmd`): while ANY command in `Process` is still awaited nothing is handed over and none is re-sent; once all are overdue, those that may not be sent again are closed (`_close_unanswered`), the oldest of the rest is re-sent (`retries + 1`), and with none left the next waiting one goes out in the same reply.
- **What the module answers to a command** (`parse_response`): `e=20` (controller silent) in the reply to a report re-sends the command in place (`_retry_command`) or closes it with '20'; on a delivery of its own (`direct_cmd=True`: the real-time channel, a module Odoo reaches) it goes back to `Wait` with `retries + 1` or is closed, because no reply carries a command there. `e=24` (module full) puts the command back to `Wait`. Neither re-queues a `single_attempt` command: it is closed.
- **On reconnect** (`_ws_on_connect_sync`): a `Process` command that may not be sent again is closed if its time is up, and holds the slot if it is still awaited; so does a command the module took in the reply to a report (`sent_on_channel` False) while it is still awaited - it has no id the module knows, and published now it would be carried out a second time. Otherwise the oldest `Process` command is published again (one of the channel is recognised by the module by its id), else the next waiting one.
- **A controller that has not described itself** (`_hw_description_is_on_its_way`): a card event for a controller with no `hw_version` is answered 400 while its F0 is `Wait`/`Process` (asked here if it never was), with a system event that keeps the report. After an F0 that ended without describing it, the event is noted ("Could not find a reader with that id") and accepted, so the module is not held back.
- **`_reply_with_command(command, status_code)`** - used by the reports that are answered with a command of their own (event 30 the clock, event 25/31 the status reading, an unknown controller its F0): the command goes out in the reply only when nothing else is out; otherwise it waits its turn.
- **`single_attempt`** commands are never re-sent: the answer to event 64 (DB, and DB2 for vending credit) and routine upkeep.
- **The answer to event 64** (a controller in external database mode asks about a card it does not keep) follows the same rights Odoo writes to the controllers that keep their cards (`hr.rfid.card._doors_it_opens_now`): the card is valid now (`card_ready`) and of the door's card type; the owner's place in the access group has started, has not expired and has visits left; the doors of inherited groups count; and the door's time schedule in that group covers the controller's local time (server time plus the module's time zone, `hr.rfid.time.schedule._lets_in_at`: Monday-first weekday rows, the last minute of a period included, schedule 0 at any time, 00:00-00:00 unused, the Holiday row on a public holiday of the company when the schedule has `use_holidays`). A group whose minimum time between passes is not over opens nothing - the member's group and, for an inherited door, the group the door comes from. A relay controller opens only the doors the card opens now.
- **Hours on public holidays** (`hr.rfid.time.schedule.use_holidays`, off by default): the days are the company's `resource.calendar.leaves` without a resource (`_public_holidays`: for every calendar or for the company's own; a day counts when the holiday covers its noon in the company's time zone; a year ahead). `hr.rfid.ctrl._write_holidays` sends the nearest 32 as D4 (day and month in BCD, as in the clock: 25 December is 25 12) to list 8, before the schedule (D3), whose last byte says which list its Holiday row goes by (`_for_the_controller`: 08 with the switch on; with it off, the list another software set, never ours). `holidays_written` keeps what was sent: the daily job `hr_rfid_write_holidays_cron`, also run when a public holiday is entered, changed or deleted, sends only where it differs. A D4 or a D3 that failed on such a controller leaves '?' there: the form of the schedule names it, and the job sends the days and the schedules again, also when the switch was turned off. iCON50 has neither command (`NO_HOLIDAYS_HW_VERSIONS`): it is named on the form of the schedule.
- **Which reader asked (relay iCON115 and iCON EL, hardware 31)** (`_reader_asking_in_event_64`): both readers report the same `reader`; the real one is the second of the four 3-digit numbers in `dt` (characters 11-12 when `reader` is 1, characters 9-10 when `reader` is 0 - the builds that send the numbers before the reader byte). The rights, the answer (3/4 for reader 1, 7/8 for reader 2) and the event follow that reader. In modes 1 and 3 all relays answer to both readers (`_doors_answering_to`), in mode 2 each reader has its own. In mode 3 the answer carries the number of ONE relay, in modes 1 and 2 a bit for each (`_relay_answer_to_event_64`); "open" never goes out without a relay. Hardware 30 and 32 keep the answer they always had.
- **The door of a passage on a relay controller** (`_door_named_by_event`): mode 3 names one relay by number, modes 1 and 2 carry a bit for each; one bit among the relays of that reader is one door, several bits name none and the door is taken from the card's own doors as before. The builds that send the numbers before the reader byte report what is left after counting off the relay boards (floor 10 as 2), so in mode 3 their passage is kept for the one relay the card may open there.
- **Visits through an inherited door** count on the membership that gave the door (`filter_by_door` reads `all_door_ids`): a day pass whose group includes the gym is used up at the gym door.
- **The working time editor** numbers a day's periods 1-4 and keeps every minute on save (whole minutes, rounded; the 4th period's end is read in full).
- **A report that fails here** is recorded as a system event with the traceback AND the raw report (`with_context(keep_report=True)` bypasses the "save communications" setting, up to `KEPT_REPORT_MAX_CHARS` = 20000): a 10.3 reads an empty reply as "accepted" and forgets the event, so this record is its only copy. The kept copy leaves out the module's key (`_report_without_key`). Only for a module that has proved its key; before that the report is kept only if the site keeps its communication. The work on the report runs inside a savepoint (`post_event`, and the vending override): a failure undoes what was half done, and the record can still be written after a database error. The real-time channel does the same per event (`_ws_on_event_batch`).
- **The module's own inputs and outputs** (`models/hr_rfid_webstack_io.py`): a 100.1 sends a block for every change (`io_event` by `POST /hr/rfid/event` or as a real-time message) and repeats it until it is told 200. `hr.rfid.ws.dedup` claims serial + kind + `boot` + `n` (`_message_key`), one claim for both ways; the claim is taken back with everything else when the block fails (500, the module sends it again). 400 = it cannot be read and is not wanted again. A change is a system event of its own (context `sys_ev_own_row` skips the counting together of `_check_duplicate_sys_ev`); a block without `kind`, `num`, `on` updates the state, and is how a module says that a connected device stopped or is back. With `"io_points": 1` beside `io_event` (announced by the module and answered by Odoo, `_io_welcome`) the lists go on with the inputs and outputs of the connected devices: `null` is a number nothing stands behind, -1 one whose device does not answer; `_io_record_silence` writes one event for all that stopped and one for all that are back, and `silent` in `io_report` is what was told. A block with a change does not tell it (its time is that of the change); after a loss the module sends the state alone, which settles it. An older block never replaces a newer state of the same `boot`. Odoo says that it takes the blocks (`"io_event": 1`) only to a module that announces them: in the heartbeat, or in `cap` of the hello (`_ws_hello_ack_from`, polimex_ws 19.0.1.7.0; with an older one the real-time connection stays silent about it). Everybody else gets the reply as it always was.
- **`no_password`** of a module comes from `health.no_password` of its heartbeat, hello or real-time heartbeat. Silence clears it.
- **The condition of a module** (`models/hr_rfid_webstack_health.py`): the same `health` object carries `rst`, `cnt`, `img`, `elf`, `up`, `mem`, `blk` and, after something the module did by itself, `evt`. `polimex_ws` (19.0.1.8.0 or newer) reads it and keeps it on `polimex.ws.endpoint` (`_ws_take_health`), once for the device; the module has the `ws_*` fields through `_inherits`. Real-time messages are read by `polimex_ws` itself; the heartbeat over HTTP by `_take_health_from_heartbeat`, in a savepoint: a failure is a system event, and the heartbeat is answered. `_ws_on_health_event` writes a restart (`evt.c` 1) or a return to the previous firmware (2) in the system events, once for an event, however many times and over whichever connection the module repeats it. No `health` in a heartbeat keeps what is known.
- **A report with no key** is refused like a wrong key (400, "Webstack key and key in json did not match"); it used to raise.
- **A refused report** (wrong key, archived module) is written by `webstack._report_a_refusal`: one row per reason, counted in `occurrences`. The payload is not compared (context `rfid_any_payload`), because a module counts its own reports in it; for every other system event it still is.
- **Events 27/28** (alarm zone delay) are logged and acknowledged; they used to raise.
- **A late passage** (`hr.rfid.zone._passage_is_overtaken`): a granted passage more than `LATE_PASSAGE_AFTER_MINUTES` (10) old on arrival, with a newer one of the same person through a door of the zone, does not change the zone's people or the anti-passback flags; it is still recorded and still counts for attendance by its own time. A "newer" passage stamped after the server's own time is not counted (a controller with its clock ahead), and a passage that is not late always moves the zone. Each skip is logged at INFO with both passages.
- **Vending without a server for it** (`_hw_vending_request_for_balance`): logged as "the vending add-on is not installed here" and accepted. Reached only on a site without `hr_rfid_vending`: the add-on overrides `_hw_parse_event` and answers the reports of vending controllers itself, on the classic route and in real time alike.

### The inputs of a controller (`hr.rfid.ctrl.input.mask`)

- **FB (read) and DD (write)** carry seven inputs to a byte
  (`INPUTS_IN_A_MASK_BYTE`), two bytes of inputs and two of outputs (relay
  controllers). Bit 1: active when closed. Before 19.0.2.37.8 the second byte
  was read as zeros, and the next change of any input wrote it back: the
  emergency input of iCON130, iCON180 and the turnstile was turned over and the
  doors stayed open.
- **`inputs_known`**: the controller has answered FB. Until then
  `write_input_masks_cmd()` asks (FB) instead of writing; what a person changed
  carries `waits_to_be_sent` (`relay_output_mask_waits` for the relay outputs)
  and `process_input_masks()` sends it after the answer. A controller that never
  answered is asked again with the clocks (`_send_inputs_still_waiting`, every
  3 hours); one replaced by another device, or that reports another firmware,
  is asked anew. An answer too short for the inputs the controller has is not
  taken (a warning in the log). **Read Input Masks** on the form asks at any time.
- An FB answer older than a DD still waiting is left aside: it is the state
  before that change. A failed DD sent again is made from the inputs as they
  are set now; when they are no longer as it asked, it is not sent and the
  screen says so.
- **Outputs turned over** (`outputs_turned`, `outputs_known`): the last two
  bytes say which outputs the controller works the other way round. They are set
  with another program, kept from FB and written back with every change of an
  input; before 19.0.2.38.43 Odoo wrote zeros there and the output went back to
  normal. iCON110 and iCON111 report them in the third byte and are told in the
  second. The upgrade to that version asks (FB) every controller read before it;
  a change of an input waits for the answer. A vending machine does not say
  output 8 while its input 8 is active when closed: what was known of it stays.
  On a relay controller the relay output setting decides.
- **Upgrade to 19.0.2.37.8**: controllers with more than 7 inputs and relay
  controllers are asked again. One whose emergency input was already turned over
  shows the warning on its form after it answers - check the input there.

### Cards and their schedules

- **`hr.rfid.card._update_cards()`** (every minute)
  - Switches on the cards whose start has come (the same moment as in
    `card_ready()`), with or without an end and however long ago, gives their
    doors to those that were on before their start, and stops the ones whose end
    has passed. Each card is changed by itself
    (`models/each_by_itself.py`, `each_by_itself()`), in its own savepoint and
    under its own lock; the scheduled run commits after each. A refusal is
    written once in the history of the card, a clash with another run is only
    tried again the next minute.
  - `hr.rfid.access.group.*.rel._check_expirations()` goes the same way: the
    accesses that end first, then those that begin; a refusal is written in the
    history of the person. The steps of `do_cron_jobs()` do not stop one another.
  - A card created with `active=False` and a start not ahead gets
    `stopped_by='hand'`, and is not switched on by time. The same for one that
    waits for its start and is archived, or written `active=False` without new
    dates.
  - Only a date that really changes takes the `hand` mark away; the same dates
    written again, another number or an end date that is cleared do not.
  - A start chosen on the form sends `waits_for_start`: whether the card is on
    is then decided when it is saved, not when the date was chosen.
- **`add_acc_gr(access_groups, expiration=None)`** on the employee and the contact
  - A group the person already has keeps its end date when `expiration` is not
    given; `False` removes the date, a date replaces it. A date already passed
    stays too: applying the default group of a department to everyone names the
    people whose access has expired.

- **`hr.rfid.card._take_the_doors_of_the_holder(old_pin)`**
  - A card given to another person opens what that person may open NOW: access
    expired, not started or with its visits used up gives no door
    (`_filter_active`), and the schedule, alarm right and PIN are the new
    holder's. The upgrade to 19.0.2.37.8 takes from the cards the doors only
    such idle access gives; a schedule left from an earlier holder is corrected
    by "Reload cards" on the controller or by the next change of the card.

- **`hr.rfid.ctrl._cards_were_counted(count)`**
  - The answer to F2 at position 0: the number of records in the card table, on
    every model with cards. Asked by `_ask_how_many_cards()` from the daily
    `_cron_count_the_cards()`, from "Reload cards" and after the last portion of
    a renewal. Compared with `_cards_it_should_hold()` (distinct cards of
    `hr.rfid.card.door.rel` for the doors of the controller) only when no D1 and
    no erasing waits; `cards_difference_told` keeps the difference last reported,
    so the same one is reported once and again after a reload that did not help. A temperature controller answers the same question
    with the number of its sensors and is not compared.

- **`hr.rfid.access.group.door.rel._check_schedule_fits_the_controller()`**
  - Refuses a schedule above what the door's controller holds for a card: `hr.rfid.ctrl._card_schedule_max()` from `controllers/polimex.py` `CARD_SCHEDULE_MAX` (protocol D47: iCON130/iCON180/hotel 0-3, iCON110/iCON115/turnstile 0-15, others no known limit). The controller would otherwise refuse the whole card write (e=4). A new choice on an iCON115 (hotel too) or a turnstile is held to 0-8 (`_working_card_schedule_max()`, `WORKING_CARD_SCHEDULE_MAX`): they take 9-15 and do not keep their hours; what a transfer brings is held to 0-15. A controller that refuses a card anyway is explained in its system events by `hr.rfid.command._explain_a_refused_card_schedule()` (D1 with error 4 and a schedule above the limit).
- **`hr.rfid.card.door.rel.get_ts_code_string()`**
  - The card's schedule for each of the four readers, every reader of the door included. The card write itself does not read it: `hr.rfid.command.add_card` sends one D1 per reader, merged per slot by `hr.rfid.ctrl.add_remove_card`.
- **`hr.rfid.card._number_as_kept(number, card_type)`**
  - The number in the form the card stores it, or a refusal, applied in
    `create` and `write` BEFORE the ORM takes the value. The `number` field
    has `size=10` and the ORM cuts a longer value to fit (Char.convert_to_cache),
    so no constraint ever saw a number that was too long: the card was saved
    under its first 10 characters. Calls the card type's
    `check_and_fix_card_numer` (leading zeros; a number plate without its
    separators) and raises when the result is longer than the field.

### Searching the user events by name (`hr.rfid.event.user`)

- **`_search_name(self, operator, value)`** - the search method of the computed,
  unstored `name` (first field of the events' search view and part of
  `_rec_names_search`, so also the name search of an event link): `like` /
  `ilike` become an OR over `employee_id.name`, `contact_id.name`,
  `door_id.name` and the `event_action` keys whose label, in the searcher's
  language, contains the text (`_search_name_actions`); `in` (what `=` and
  "is set" arrive as) reads each exact name back into action, owner and door
  (`_search_name_equal`), and `False` matches nothing because every name
  holds the action; a negative operator returns `NotImplemented` and the ORM
  negates the positive search. `hr.rfid.vending.event` inherits it and
  overrides `_search_name_containing` / `_search_name_equal` for sales, whose
  name is "product - buyer". Without it every text search in that box raised "Cannot convert
  hr.rfid.event.user.name to SQL because it is not stored" (client case,
  10.11.2026).

### The barcode entry (`controllers/main.py`, `models/hr_rfid_barcode_*.py`)

- **Addresses:** `POST /hr/rfid/barcode`; the same documents are also recognised
  at `/v11` and `/hr/rfid/event` (`_is_barcode_request`). The answer is a bare
  JSON array of commands with status 200; every refusal is the same 403 with an
  empty body (unknown serial, wrong key, module switched off, locked serial, a
  body that cannot be read). A body that is not UTF-8 is read as Latin-1 at all
  three addresses, so the bytes of a code are kept. The answer is never longer
  than 1900 bytes, because a module reads 2048: commands that do not fit are not
  sent and their scans end as `unconfirmed`.
- **Limits, from what the firmware can send** (a batch of 20 scans, a buffer of
  6144 bytes at the reader port, a code sent twice): a body of 128 KiB
  (`BARCODE_BODY_MAX_BYTES`), 100 scans or answers in a request
  (`BARCODE_MAX_ITEMS`), a code of 8192 characters (`CODE_MAX_CHARS`). A bigger
  request is refused before anything of it is looked up or kept (413 at its own
  address, 403 at the shared ones); a longer code counts as a scan that cannot be
  read. The reports of ordinary modules have no such limits.
- **The log** has one line for a barcode request: the serial, how many scans and
  of which types, how many answers. The key and the codes are never written there,
  also when the request lacks its serial or its key and so is not handled as one.
- **The language:** what is written because of a module (its system events, the
  names of its readers and door, the error of a request) is in the language of the
  module's company (`_bc_in_company_lang`), whoever handles the request again. Why a
  code was refused is a value (`hr.rfid.barcode.scan.reason`), read by everybody in
  his own language.
- **Three documents:** scans (`events`, key as four hexadecimal characters),
  results of our commands (`results`, key as a decimal number) and an error
  (`err`; 67 = the module could not read our answer), which becomes a system
  event of the module.
- **`hr.rfid.barcode.exchange`** keeps each request, without its key, before it
  is handled; the handling runs in a savepoint and a failure leaves the request
  `failed`, with a system event of the module. `action_reprocess` and the cron
  (up to 3 attempts, then a second event) handle it again as history: no answer,
  no door. Nobody writes a request (its `webstack_id` and `body` are handled as sent
  by the module): `action_reprocess` asks for the manager group and works with all
  rights. `body` holds the codes of everybody, so only `base.group_system` reads
  it. A scan or a result that cannot be read is counted in `error` and told
  by a system event; the others in the request are recorded. A conflict of the
  database is raised, for Odoo to run the request again; in the cron it stops
  only its own request, which keeps its attempts and waits for the next run. The
  cron commits after each request (`_commit_progress`). `error` never holds the
  text of the exception: it gives the number of the request to look for in the log.
- **`webstack._bc_tell`** writes the system events about the module itself; the
  same one within a few minutes is counted in `occurrences`.
- **A shared module:** `_module_of_the_door()` is the module of a door with or
  without a controller - use it, and not `door.webstack_id`, wherever sharing is
  asked about. The company the module is shared with sees the door, its readers and
  what its own people did; scans and passes with no person, the system events that
  name the door and the exchanges are the owner's only. The owner in turn does not
  see the scans of the other company's people. The system event of an answer the
  module could not carry out names the scan, not the code, when the person is known.
  A guard with "own department" sees only the scans of the employees of his
  department.
- **Which module a barcode reader is of, and which door it opens**, is written by
  the system only (`hr.rfid.reader._bc_links_kept`), also through the door, the
  module or the controller. Call such code with `sudo()`. The readers of controllers
  are free as before.
- **System events with no controller** belong to the company of their module, or
  of their camera; only an event with neither is seen by every company.
- **Record rules of another module:** `polimex_ip_cam` replaces the rules of the
  readers and events by the same external id, so a branch added here is added
  there too (`test_barcode_readers_beside_cameras.py`).
- **Replacing a module:** the wizard calls `webstack._bc_take_over(source,
  replace_existing)`: the readers and the door change module, and what a door made
  by the first scan of the new module recorded goes to the door that came.
- **No reader, no door:** deleting the module or its last barcode reader deletes
  the door (`_bc_unlink_without_readers`). A door of a controller is not touched.
- **A scan somebody waits for** has `q`, or is alone, with a reader number that
  is not 0 and a time within 10 seconds (`_bc_is_quick`). Everything else is
  history. The same code at the same second and module is one scan, however late it
  comes again (`_bc_seen_before` looks in the scans, then takes a claim); the time 0
  and the type 3 of a module without a clock are not compared. A time that cannot
  be true is compared (the repeat brings the same one), by the claim only, so for
  the days claims are kept.
- **Requests of a module of no company** are kept as long as a new company keeps its
  events (the default of `event_lifetime`); the others by the setting of the company.
- **An old scan opens nothing**, also with `q`: more than 5 minutes by the clock of
  the module (`QUICK_SCAN_MAX_AGE_S`) and it is history, with a system event that
  asks to check the clock. A time more than a day ahead of the reception of the
  request (`is_clock_set`) is treated as a clock that is not set: the scan gets the
  time of the reception, also when the request is handled again days later.
- **A module whose clock is not set yet** sends every read at once as type 3, with
  the time 0, whatever its settings for checking in the cloud, and Odoo answers it
  by its own time. Newer module software adds `code` (without the prefix and
  suffix) and the kind of the code (`bc_t` 1 barcode, 2 card), and the scan is
  decided like any other. Older software sends only `data`, as read: with a prefix
  or suffix set on the module it is in the code, so the code is not recognised
  and the door stays shut until the clock is set. Odoo does not know the prefix;
  set the clock of the module (or update its software).
- **Such a scan without `q`** opens only when the request has no `bc_t` (firmware 1.66
  and 1.69 send a scan at once without it) or names the kind of the code (1 or 2). With
  `bc_t` 0 it may come from the memory of the module, also when it names a reader, so
  it is recorded as history.
- **Events:** granted -> user event "64", and only a result 0 of the module adds
  the passage "1"; any other result of an approval -> `not_opened` (11 = too
  late; the rest are faults and leave a system event); nothing within 60 seconds
  -> `unconfirmed` (cron), and a result that comes later still counts.
- **A new kind of code:** `selection_add` a value to
  `hr.rfid.barcode.validator.validator_type` and add the method
  `_bc_decide_<value>(scan)` returning a `BarcodeVerdict`; add its reasons for a
  refusal to `hr.rfid.barcode.scan.reason` the same way. A verdict may name a
  person without a card (a ticket): both events carry the person. A validator with
  no company decides for every company, so only `base.group_system` changes it.
- **A pattern that would not finish is not saved:** `barcode_pattern.check_pattern`
  counts the ways the pattern can take one code apart and refuses more than 5000 -
  a repeated part inside a repeated part, or several that can take the same
  characters (`.+-.+-[0-9]+`; `[^-]+-[^-]+-[0-9]+` and `.{1,9}-.{1,9}-[0-9]+` are
  fine). Looking ahead or behind from inside a repeated part, settings of one group
  (`(?i:...)`) and conditions on a group cannot be counted and are refused with a
  message of their own. A code longer than 1024
  characters is not compared and matches no pattern.
- **Guessing keys:** `hr.rfid.barcode.auth.fail` counts the wrong keys per
  serial and address (an IPv6 address with its /64 network); ten within ten minutes
  refuse the serial from that address for ten minutes from the last one, also with
  the right key. The module, at another address, works on. Behind a proxy Odoo needs
  `proxy_mode`, else every request has the address of the proxy. Only barcode requests are counted and refused, at
  every address: an ordinary module is never locked out, whatever key it shows.

## The second exit button of a two-door iCON110 does not open its door

Row 22 of the I/O table ("exit button of door 2") was empty in the default table
Odoo keeps for an iCON110 with two doors, while the factory table of the controller
opens output 2 for 3 seconds. The default table is written when the mode of the
controller changes and by **Load factory defaults** in the I/O table editor, so such
a controller recorded the press and did not unlock. Since 19.0.2.37.1 the default is
the factory one. A controller that already has the empty row keeps it: open its I/O
table and set row 22, Out2 to 3 (or use **Load factory defaults**, which resets every
other row as well), then save.

## The last door of an iCON130 stays closed in an emergency

The default table Odoo kept for an iCON130 with two or three doors named outputs 1 and
2 (or 1, 2 and 3) in the rows of the emergency input (19) and of the duress code (1),
while its doors are on outputs 1 and 3 (or 1, 3 and 4). So with the fire panel on,
door 2 of two or door 3 of three did not open. Since 19.0.2.38.22 the default table
names the outputs of the doors. A controller that already has the old rows keeps them
until somebody corrects them: its form shows a red message with the button **Correct
the I/O Table**, which writes only these two rows. The message goes away when the controller
confirms them. If the button is there again, the controller did not take them - check its
connection and press it once more. The upgrade adds a system
event. Afterwards try the emergency input and see that every door opens. An iCON130
with four doors and an iCON180 were not affected.

## A module that asks for a password on its /sdk pages

A module has two users: `admin` for its own settings (`/protect`) and `sdk` for reading
and commands (`/sdk`). Its form in Odoo has one user and one password. Up to 19.0.2.38.22
Odoo sent the chosen user everywhere and no login at all when it read the controllers,
so with the `/sdk` password switched on one of the two parts was refused. Since
19.0.2.38.23 Odoo sends the password with the user each page wants and tries the
user from the form after it, for older modules. A refused login (401, 403) is not repeated.

The set up button also used to switch the `/sdk` password off: the form of the module turns
off every switch that is not named in it. Now Odoo reads the present setting first and
keeps it. A module set up by an older version may have been left without a password: look at
"SDK password required" on its own page.

The set up ends with a question to `/sdk/status.json` (`_refuses_the_commands`), before a 10.3
restarts and only for a module that is not behind NAT. Only a refused login (401) is told to the
person, as a warning; any other answer, or none, goes to the server log and the set up goes on.
`_set_it_up_to_report_here` returns the message, whether the port for controllers was left to
another device, and whether the commands are refused.

A new module with later firmware answers 403 with `status` 103 until it gets an administrator
password. `Test module connection`, the set up, reading the controllers and the restart say so.
A command given for the moment (opening a door) is closed with error 401 and a line in the log of
the controller that says it was the password, and the screen says that the door was not opened;
any other command waits, with one such line a day.

## What goes along when a contact or a department is duplicated

- The PIN code never does: it is of one person, the copy starts with "0000".
- The access groups of a department, its limits for lateness and overtime, and
  the sites of a contact go along only when whoever duplicates may see them.
  Otherwise the copy starts as a new record does, and somebody who works with
  the access control sets them. Before 20.0.2.38.44 such a person was refused
  the whole "Duplicate".
- An emergency group is duplicated by everybody who may create one; the copy has
  no controllers. Who is not shown the companies gets the copy in their own.
  Before 20.0.2.38.45 they were refused.
