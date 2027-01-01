# RFID Attendance

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.0.0-green.svg)](https://apps.odoo.com)

Seamless integration between RFID access control and Odoo HR attendance tracking.

## 🎯 Overview

RFID Attendance bridges the gap between physical access control and time tracking, automatically creating attendance records from RFID door events. It supports multiple check-in/out locations, zone-based attendance, and automatic session closure.

## ✨ Key Features

### Attendance Automation
- **Automatic Check-in/out**: Convert RFID events to attendance records
- **Zone-based Tracking**: Different zones for different attendance types
- **Multi-location Support**: Track attendance across multiple sites
- **Flexible Rules**: Configure which doors/zones create attendance

### Smart Processing
- **Event Filtering**: Ignore rapid consecutive events
- **Session Management**: Automatic session closure after timeout
- **Break Handling**: Support for multiple check-ins/outs per day
- **Overtime Calculation**: Automatic overtime tracking

### Integration Features
- **Real-time Sync**: Instant attendance from access events
- **Bulk Processing**: Handle high-volume event streams
- **Error Recovery**: Resilient to network/system issues
- **Multi-company**: Separate attendance per company

### Reporting
- **Attendance Reports**: Standard Odoo attendance reports
- **RFID Event Correlation**: Link attendance to access events
- **Exception Reporting**: Missing check-outs, anomalies
- **Export Capabilities**: Excel, CSV exports

## 📋 Requirements

- Odoo 18.0+
- hr_rfid module installed and configured
- hr_attendance module (Odoo standard)

### Dependencies
```python
'depends': ['hr_rfid', 'hr_attendance']
```

## 🛠️ Installation

1. Install the hr_rfid module first (if not already installed)

2. Install this module:
```bash
./odoo-bin -d your_database -i hr_attendance_multi_rfid
```

3. Configure attendance zones in existing RFID setup

## 🔧 Configuration

### Zone Configuration

1. **Navigate to**: RFID → Configuration → Zones
2. **Enable Attendance**: Check "Attendance Zone" on relevant zones
3. **Set Type**: Choose attendance behavior:
   - `auto`: Automatic in/out detection
   - `in`: Always check-in
   - `out`: Always check-out
   - `toggle`: Alternate between in/out

### Door Assignment

1. **Assign Zones to Doors**: RFID → Doors → Edit
2. **Select Zone**: Choose attendance-enabled zone
3. **Save**: Doors in this zone will generate attendance

### Employee Setup

1. **RFID Cards**: Ensure employees have active RFID cards
2. **Working Hours**: Set employee working schedules. On a schedule, **Hours
   for a Forgotten Badge** says what a day nobody badged out of is worth for
   the people on it (0 = the schedule's working day)
3. **PIN Codes**: Optional PIN for attendance validation

### Where the rules live

This module reads no system parameters. What decides how passages become
attendance is on the zone: **Attendance**, **Overwrite check-in** and
**Overwrite check-out**. When a stay counts as a forgotten badge and what is
then recorded is in **Settings → Attendances**: Automatic Check-Out with its
tolerance, and Forgotten Badge right under it; a working schedule can set its
own number of hours for a forgotten day. A forgotten day is never credited
past the end of the schedule the person came in under: late in the morning and
no badge-out is credited to the end of the schedule, not a full day from the
hour they came.

- **Attendance** - passages at this zone's doors make attendance.
- **Overwrite check-in** - off (the usual setting) means a SECOND entry while
  the person is already inside changes nothing: the first entry of the day
  stands. The passage says "Already inside" in Why Not Counted. An entry after
  the limit of the working day is a new day - see "A forgotten badge".
- **Overwrite check-out** - off means an exit with no attendance open changes
  nothing; it says "Nothing open to close".

The tolerances that swallow small deviations (a few minutes late, a few
minutes of overtime) are on the DEPARTMENT, not here - see hr_attendance_late.
They work on amounts of time, not on passages: nothing there ignores a second
badge.

The days to fix by hand are found in **Attendances**: the filter **Forgotten
Badge**, next to core's Automatically Checked-Out, lists every stay the system
closed for a forgotten badge; the list shows the mark in its own column, and
the attendance form under the check-out mode. On **Overwrite check-out**, the
last exit badged within 8 hours of a stay the system recorded moves its
check-out; a check-out a person entered stays as entered.

An attendance says how it began and how it ended: the entry and the exit of a
stay made at a door read **RFID** in the mode fields of the attendance form
(in the list: the optional columns Input Mode (In) and Input Mode (Out)). A check-in or check-out
somebody types over it reads Manual from then on, a stay closed for a
forgotten badge reads Automatic Check-Out, and the kiosk and the systray keep
their own names. A badge shows no browser, address or position, also where
device tracking is on.

## 📖 Usage

### Automatic Attendance

1. **Employee enters**: Scans card at entrance
2. **System creates**: Check-in record automatically
3. **Employee exits**: Scans card at exit
4. **System creates**: Check-out record

### Manual Overrides

Managers can still:
- Edit attendance records
- Add missing entries
- Correct errors
- Override automatic entries

### Monitoring

1. **Real-time View**: Attendance → Dashboard
2. **Who's Present**: See current on-site employees
3. **Event History**: Track all RFID events
4. **Anomalies**: Review attendance exceptions

## Rebuilding attendance from door events

When attendance for a past period is wrong - an area was only set to count
towards attendance afterwards, a reader was on the wrong side of a door, a
batch of events arrived late - it can be built again from the door events of
that period.

### How to start one

1. Open the employee list, tick the people concerned and choose **Re-create
   Attendance records**.
2. Give the first and the last day. The last day is included whole, and a day
   ends where midnight passes for the person, not in London.
3. Press **Re-Create**. You are told at once that the work has started and
   taken to the page that shows it.

Only an attendance manager can start a rebuild.

A rebuild somebody starts reads the zones and the tags of the people as they
are today. The department is read as it was at each passage. If a person was
given a tag or lost one during the period, look at those days after it.

### What it refreshes

The attendance itself, and the daily figures of EVERY day in the period - the
days with no passage at all included. Those are most days on a real
installation, and nothing else would ever touch them again: there is no
attendance record to save, so no other calculation is triggered. Pressing
Recalculate for a period is therefore enough; there is no second thing to run
afterwards.

### It runs in the background

A rebuild is not done while you wait. The people are worked through one at a
time, each finished before the next is begun, so a rebuild covering a whole
site is not cut short halfway. You can close the page and carry on working;
come back through **Attendance -> Attendance Rebuilds** at any time.

- The bar does not move by itself. **Continue now** refreshes what you see.
- An interrupted rebuild picks up where it stopped - nobody is done twice.
- A rebuild that has not moved for half an hour is closed by itself, so it
  cannot hold up the ones asked for after it. Everybody it had already done
  keeps their rebuilt attendance; start a new one for the rest.
- If the scheduled task that does the work has been switched off, the rebuild
  is refused on the spot rather than accepted and never done. An administrator
  is offered the task to switch back on; anyone else is told to ask for it.

### What it does to existing attendance

For each person, the attendance the system made in that period is removed and
the door events of that period are replayed in its place. **What somebody
typed in by hand is left alone** wherever the site records why an attendance
exists. Where nothing records that, a typed-in record cannot be told from a
made one and the whole period is replaced - so on such a site, check that
nothing was entered by hand before rebuilding a period.

**A stay that began before the first day is not counted twice.** Somebody who
came in the evening before and left on the first morning keeps that one stay
as it was: the passages it already accounts for (their exit, and any entry
while they were still inside) are not replayed into a second record. Somebody
still inside when the period starts is settled at their next passage, exactly
as the door would settle them, instead of being left open under the days that
follow. Days before the first day are never changed otherwise.

**A stay that began on the last day keeps its end.** Somebody on a night shift
who came in on the last evening and left the next morning gets that exit,
although it lies after the period. Nothing else after the last day changes:
the next stay there stays as it was.

### How it ends, and what each ending means

| Result | What it means |
|---|---|
| **Finished** | The attendance of everybody on the list was replayed. |
| **Nothing to rebuild** | Nothing was put back. Either nobody had a door event between those dates - usually because no area is set to count towards attendance, which leaves no doors to read - or the events made no attendance at all, which normally means the doors they came from have no reader set as the way in. Read the message: it says which of the two it was and who it concerns. |
| **Refused** | Their attendance is not for this system to rebuild - see below. |
| **Stopped by a problem** | At least one person could not be rebuilt. Their attendance was put back exactly as it was; everybody else is done. The line for that person says so, and your administrator can see what went wrong. |

Whoever asked for the rebuild is told the result on screen when it ends, and
the same account stays on the rebuild itself. Under **What happened** there is
one line per person: how many door events were read, how much attendance came
out of them, and, where nothing did, why.

Note that **People dealt with** counts everybody the rebuild has got through -
including people who had nothing to rebuild and people it failed on. How many
were actually rebuilt is in the closing message.

### Attendance that came from somewhere else

Attendance brought into this system by a data transfer is a copy of what the
old system recorded. It cannot be worked out again here, so a rebuild that
would touch it is refused, and the records are left untouched. The refusal
names the people concerned and says what to do instead: run the transfer again
to refresh that data, or choose a period - or a set of people - without it.

A refusal is not a breakdown and nothing is wrong: asking for the same rebuild
again gets the same answer.

### Old rebuilds

A rebuild is kept for a week after it ends - long enough to answer "what did
yesterday's rebuild do?" while anybody still cares. The attendance itself is
the record; this log is only the receipt of the job that rebuilt it. One still
waiting or under way is never tidied away, however long ago it was asked for.


## A forgotten badge

Crossing midnight is ordinary work: the evening that runs to 01:00 belongs,
whole, to the evening it started on, and it is counted there and nowhere else.
Counting it on both days used to turn eight hours worked into sixteen.

A stay that runs longer than the working day allows is a different thing - a
badge-out that never happened.

### One setting, in one place

**Settings -> Attendances -> Automatic Check-Out** decides WHEN: the hours the
person's own schedule says for that day, plus the tolerance beside the switch.
An eight-hour day with four hours of tolerance means a stay is settled once it
passes twelve.

A night shift is one day. On a schedule from 22:00 to 06:00 the night is judged
as eight hours from the evening it began in, although the calendar writes it on
two days (22:00-24:00 and 00:00-06:00 the next morning). Whoever comes in after
midnight, while the shift is still running, is on that same shift. Enter both
parts in the working schedule: without the morning part the shift ends at
midnight.

Right under it, **Forgotten badge** decides WHAT is then recorded:

| Setting | What the person gets |
|---|---|
| Credit the scheduled day | Their working day - the unpaid break included, so the day is worth exactly what a normal one is worth - and never past the end of the schedule they came in under. |
| Credit the scheduled day, minus a penalty | The same, less the hours set beside it - for companies that treat a forgotten badge as time off site. |
| Count nothing for that day | No working time at all. The stay is marked as a forgotten badge and the real hours have to be entered by hand - which is the point: the person has to say why they forgot. |

### Never more than a day badged out of

A forgotten badge-out pays no more than a day the person badged out of when
their schedule ended. Somebody in at 08:00 on an 08:00-17:00 schedule is
credited to 17:00. Somebody in at 09:07 is credited to 17:00 as well, not to
18:07: the hour they were late is not made up by forgetting, and nothing of
the day lies after the schedule. The penalty, where the company takes one,
comes off the day as it ends with the schedule, and the schedule's own
**Hours for a Forgotten Badge** stop there too.

The day is counted from the moment the person came in only where no end of
their schedule lay ahead of them: somebody called in for the evening, after
their schedule had ended, is credited a working day from then instead of
nothing. The same holds on a day off, on a floating schedule (a frame people
may work in, with no hour to be late for) and on a schedule that runs round
the clock.

Somebody in a quarter of an hour before the schedule ends is credited that
quarter of an hour. If they really stayed on, the hours are entered by hand on
the record: it is marked **Forgotten Badge**, so it can be found.

Days settled before this rule keep their check-out; a rebuild of the period
(Re-create Attendance records) settles them again by it.

### What a forgotten day is worth on one schedule

A working schedule can carry its own number: **Employees -> Configuration ->
Working Schedules**, open the schedule, **Hours for a Forgotten Badge**. It
replaces "the scheduled day" in the setting above for the people on that
schedule, and only for them. A floating schedule of fourteen hours describes
the frame people may work in; with 7:00 here, a day somebody forgot to badge
out of is credited seven hours, while the office on its eight-hour schedule
keeps eight. Left at 0:00, the schedule's working day is credited as before.

The number can only lower what a forgotten day pays: above the schedule's own
day it pays that day, and a negative number is refused. The company setting
still decides whether anything is credited: a penalty comes off the
schedule's number, and "Count nothing for that day" credits nothing whatever
the schedule says. The hours are hours of work: on a schedule with an unpaid
lunch break, a day worth six hours from eight ends at three, and one worth
four and a half ends at half past one. A day is judged by the schedule the
person was on that day, and so is its number - after a move to another
schedule, past days keep the old one's.

Changing the number does not touch days that are already settled; a rebuild
of the period (Re-create Attendance records) credits them again with the number set
now. On a database where forgotten days have not been settled yet, switch
Automatic Check-Out off before updating the module, set the number, and switch
it back on: the scheduled task then settles every waiting day with the new
number.

Nothing is settled at all where Automatic Check-Out is off, or where not even
the person's calendar says how long a working day is: there is nothing to
measure against, and a made-up duration would land in somebody's hours. The
log says so. On a day off, their calendar's ordinary working day stands in.

A record the system settled reads **Automatically Checked-Out**, is marked as
a **Forgotten Badge**, and - where a check-out was already there and had to be
moved - keeps in its chatter what it used to say. A number nobody can explain
is worse than a number somebody changed on purpose.

### When the person comes in again

The scheduled task settles forgotten stays as it passes, and the next entry
does not wait for it. An entry that finds a stay already past the limit settles
it the same way, and the entry begins a new stay. Tuesday stands on its own,
whatever Monday forgot. Coming back through the door inside the limit changes
nothing: the passage says "Already inside".

The limit and the credit are for the day, not for one stay. Somebody who badged
from eight to twelve, came back at one and forgot is credited until five, so the
day is worth the eight hours it was supposed to hold.

Where nothing is credited (**Count nothing for that day**, or a penalty larger
than what is left of the day), the stay ends where it began, worth no hours and
marked. The real hours are entered on it by hand, as for any forgotten badge.

A rebuild follows the same rule, so the same doors tell the same story whichever
of the two read them. Rebuilding a period also takes apart a stay that ran across
several days under the old behaviour, provided it was not entered or corrected
by hand. An entry whose stay would run into a record typed in by hand gets no
record of its own: the person's record stands, and the passage says so.

### When an operator enters the real hours

The check-out somebody types is their word on when the person left. The stay
stops reading as a forgotten badge, its hours count in full in the daily figures,
and neither the scheduled task nor a rebuild moves it, however long it is.

### Overlapping attendance

An operator cannot enter a stay that overlaps another stay of the same person:
the form refuses it with Odoo's own message. An overlap breaks Odoo's overtime
calculation for that whole day, so it is stopped where it is typed. Door
passages are never refused because of this.

Earlier versions kept a second pair of hours on each zone (Maximum Hours in
Zone, Auto-close Worked Hours) that answered the same question with a
different number. They are gone; an upgrade carries what they said onto the
company, so nothing changes for an installation that had them set.

Measured on a live installation: 1827 records ran longer than a day, the
longest 361 days, and each of them lent its whole length to every day it
touched. After settling them, 551 records still cross midnight - those are the
real night shifts, and they were not touched.

### Passages reported late

A module does not always report passages in the order they happened: it sends
them in batches, and a module that was off line sends what it gathered when it
comes back. The attendance is the same either way. When a passage arrives
after a later passage of the same person is already recorded, that person's
days from the late passage on are worked out again from the door events, the
way **Re-create Attendance records** does it: an entry that came first but was
reported second becomes the start of the stay, a morning reported after the
afternoon began is a morning and an afternoon, and no day is counted twice.

Seven things to know:

- What was decided at a passage stands: a zone that did not follow the person
  then does not begin to because a tag was given to them later, and the other
  way round.
- If one of those days has a stay made at a door that no longer belongs to an
  attendance zone, the days are not worked out again: the late passage is read
  on its own.
- Attendance somebody entered by hand is not touched, as in any rebuild.
- If the last stay of those days was already closed as a forgotten badge, it
  stands open again until the automatic check-out next runs and settles it
  the same way.
- Days on which the person passed through a zone with **Overwrite check-in**
  are not worked out again: there a late passage is read on its own.
- An overtime decision already taken on one of those days has to be taken
  again if the hours of the day changed.
- A passage reported more than seven days late is read on its own, without
  working the days out again. If a module was off line for longer, run
  **Re-create Attendance records** for that period once it is back.

## Which day a stay belongs to

A stay belongs, whole, to the day it began on, as the person lived it: in the
employee's own **Timezone** (employee form, *Settings* tab). In Sofia,
someone who badges in at 00:30 on Tuesday worked Tuesday, and is judged by
Tuesday's schedule - although the database stores that moment with Monday's
date. Night hours, absences, the holiday rate and Form 76 read the day the
same way.

Keep each employee's Timezone and the timezone of their working schedule the
same. Days computed before this rule keep their figures until they are
computed again with **Recompute Extra Attendance**.

## When the hours of a day look wrong

Every attendance shows the hours worked, the extra hours and the regular hours,
and the regular hours are always the worked hours minus the extra ones.

If a day shows 0 hours worked although the person was in, or regular hours that
are not worked minus extra, an attendance manager can put it right with
**Regenerate overtimes** on the overtime ruleset (**Attendances ->
Configuration -> Overtime Rulesets**, open the ruleset). Know the cost before
pressing it: it works the overtime of every employee on that ruleset out again
from the rules, so every decision already taken on an overtime line in that
period - approved or refused - has to be taken again. The hours of days that
are already right do not change.

How far back it reaches: to the earliest date from which this ruleset applies
to anybody (the first contract version that uses it), for every employee on
the ruleset.

Attendance from before that, typically the history brought over from another
system, is put right by an administrator: run the transfer again (**RFID
System -> Hardware Manager -> Import from Odoo**) with only "Import
attendance" ticked. The transfer touches only the days that are wrong, so the
decisions on the other days stay; days from before a person's first contract
version get their hours worked and no overtime.

## Why a passage was not counted

A person walks through the door, the access is granted, and the attendance
does not change. That is usually correct - most often the person was already
checked in - but until now the event list simply said "No Info" and there was
no way to tell an ordinary second badge from something set up wrong.

Every granted passage that changes no attendance now says why, in the
**Why Not Counted** column of the User Events list (also a filter section in
the search panel, so the whole list can be narrowed to one reason at a time):

| What it says | What happened |
|---|---|
| Already inside | The person was already checked in, inside the limit of their working day, and this zone keeps the first entry of the day. Ordinary. |
| Not tracked in this zone | The zone follows only certain departments or tags, and this person is not one of them. |
| Nothing open to close | An exit arrived with no attendance open, and this zone does not reopen the previous one. |
| Covered by a manual record | The moment falls inside attendance somebody typed in by hand, which is never overwritten. |
| Replaced by a later entry | A second entry came before any exit, and the zone keeps the later one. |
| Reader direction not set | The reader is neither In nor Out, so the passage cannot be read as an arrival or a departure. Set its direction on the controller. |

An empty column on a passage the system has seen since this was installed
means the passage did count - it is the check-in or the check-out shown in the
Attendance column beside it.

Passages from BEFORE the update carry no reason: nothing was recorded at the
time and it cannot be worked out afterwards. To fill in a past period, rebuild
it (Attendances -> Configuration -> Attendance Rebuilds) - the rebuild writes a
reason on every passage it replays. Keep that in mind when filtering by reason:
the filter shows what has been marked, not the whole history.

Both the live processing and a rebuild fill this in, and they agree: a rebuild
that turns a discarded passage into a real check-out clears the old reason.
## 🔌 API Extension

### Custom Event Processing

```python
class CustomAttendance(models.Model):
    _inherit = 'hr.attendance'
    
    def process_rfid_event(self, event):
        # Custom logic before standard processing
        if self.custom_validation(event):
            return super().process_rfid_event(event)
```

### Zone Handlers

```python
# Custom zone attendance logic
class CustomZone(models.Model):
    _inherit = 'hr.rfid.zone'
    
    def get_attendance_action(self, employee, last_attendance):
        # Custom logic for check-in/out decision
        return 'check_in' or 'check_out'
```

## 🐛 Troubleshooting

### Common Issues

1. **No attendance created**
   - Check zone configuration
   - Verify door has attendance zone
   - Confirm employee has valid card
   - Check system parameters

2. **Duplicate entries**
   - A second badge while the person is already inside creates nothing when
     the zone's "Overwrite check-in" is off - the passage says "Already
     inside" in Why Not Counted. If duplicates DO appear, that switch is on,
     or the entry came after the limit of the working day and began a new one.
   - Check whether the door belongs to more than one attendance zone: each
     zone counting the same door opens its own attendance for the same day.
   - Review the event list, filtered by Why Not Counted.

3. **Wrong in/out detection**
   - Verify zone type settings
   - Check last attendance state
   - Review employee schedule

### Debug Mode

Enable detailed logging:
```python
# In Odoo config
log_handler = hr_attendance_multi_rfid:DEBUG
```

## ⚙️ Advanced Features

### Multi-Zone Attendance

Configure complex scenarios:
- Entry zones (parking → building → office)
- Break areas with different rules
- Restricted zones with no attendance

### Shift Management

Integration with hr_attendance features:
- Shift planning
- Overtime rules
- Break policies
- Holiday handling

### Notifications

Set up alerts for:
- Missing check-outs
- Overtime threshold
- Unusual patterns
- System errors

## 📊 Reports

### Standard Reports
- Daily attendance summary
- Monthly timesheets
- Overtime analysis
- Late arrival tracking

### Custom Reports
- RFID event correlation
- Zone utilization
- Access vs attendance comparison
- Exception reports

## 🤝 Contributing

We welcome contributions! Please:
1. Fork the repository
2. Create feature branch
3. Add tests for new features
4. Submit pull request

## 📄 License

This module is licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

## 👥 Credits

### Authors
- Polimex Dev Team

### Contributors
- See [contributors](https://github.com/polimex/odoo-apps/contributors)

### Maintainer
- [Polimex](https://polimex.co)

## 🌐 Links

- [Documentation](https://polimex.co/docs/rfid-attendance)
- [Support](https://polimex.co/support)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_attendance_multi_rfid/)

---

For more information, visit [polimex.co](https://polimex.co)