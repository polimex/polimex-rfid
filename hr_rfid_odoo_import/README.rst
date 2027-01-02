========================
RFID Odoo Data Import
========================

..
   :target: https://polimex.co
   :alt: License: AGPL-3

Import RFID access control data from older Odoo instances (v14-v19) into Odoo 20
via XML-RPC API.

Overview
========

This module provides a multi-step wizard for migrating RFID access control data
from older Odoo instances into Odoo 20. It connects to the source Odoo via
XML-RPC API, reads configuration and historical data, and recreates it in the
target database.

Features
========

* **XML-RPC connection** - works with any Odoo instance (local or remote, v14-v19)
* **Version-tolerant reads** - each phase names the fields it wants and checks
  them against the source with ``fields_get()``, so a field that only exists in
  some versions is used where present and skipped where absent
* **Multi-company support** - select which company to import
* **Runs in the background** - the transfer is handed to a scheduled job and
  continues after the dialog is closed. A real site carries tens of thousands of
  events, which is far more than a single web request is allowed to spend. Work
  is done in committed pieces; an interrupted transfer continues where it
  stopped instead of starting over.
* **Phases, each declaring what it needs** - a phase states which feature the
  source must have and which models this system must provide. A phase that
  cannot run is recorded with the reason, rather than leaving a silent gap:

  - Core & Hardware (webstacks, controllers, doors, readers, time schedules)
  - People (employees, partners, departments, categories)
  - Zones (after People - membership lists are the people)
  - Sites (the tree of locations, the equipment on it, the contacts in it)
  - Access Control (access groups, relations, cards -> card-door regeneration)
  - Cameras (ANPR cameras, their readers and doors, their plate lists)
  - Site Groups (a site's own access group goes on following its doors; when it
    does not open the same doors as the site, it comes as it was, the option Make
    access group of the site stays off and the protocol names the site)
  - Events (user events, system events, temperature/humidity logs)
  - Vending (rows, events, balance history, auto-refill)
  - Attendance (hr.attendance, hr.attendance.extra)
  - Services (rfid.service, rfid.service.sale, tags)

* **Deduplication** via ``ir.model.data`` with ``__import__`` prefix
* **Nothing is said to the hardware** - no controller and no camera receives a
  command while a transfer is running. The site stays guarded throughout.
* **Conflict detection** - a record that would break an existing unique
  constraint is reported for the operator to decide, never merged silently
* **Direct SQL batch insert** for large datasets (events, attendance, balance history)
* **A stay is never recorded twice** - an attendance of the other system that
  would overlap one already recorded here is not brought over, by the same rule
  Odoo itself applies to two stays of one person. One that is the same to the
  second is counted as already here. One that differs is left out, and what is
  recorded here stays as it is; the protocol names the people, and the
  downloaded protocol lists every such stay with both times, in the person's
  own time zone, for the people who keep the records to look at. A later run
  checks again, so a stay left out today arrives once nothing here collides
  with it any more.
* **An account of what happened** - one line per step, including what was left
  behind and why, written in the language of the person who started the
  transfer
* **A final check against the other system** - every kind of data is counted
  on both sides, company by company. A difference counts as a problem only in
  what this transfer was asked to bring: in a kind left unticked it is shown as
  a remark, with both numbers, and the transfer still finishes. A record of a
  person (or other owner) who is not in this system, of a kind left unticked,
  is said the same way

Configuration
=============

No special configuration is needed. The module adds a menu entry under
**RFID System -> Hardware Manager -> Import from Odoo**.

Usage
=====

1. Go to **RFID System -> Hardware Manager -> Import from Odoo**.
2. Enter the address of the other system and an account that can read it. That
   account needs to be able to see everything you want moved - including the
   camera passwords, if you have cameras. The address can be typed as in a
   browser: `192.168.1.10:8069` becomes `http://192.168.1.10:8069`. A server
   reached over https needs `https://` typed in front.

   - **Source identity** on the same page is normally left empty: the transfer
     then files everything under the name of the database it read, which is
     right for a one-off move. Fill it in when you read the SAME system from
     two places - a restored backup for the bulk of it, then the live server
     for what changed since. Both transfers must carry the same identity, or
     the second one treats the live server as a different system and brings
     everything across a second time.
   - If this database already holds records from another system, you are told
     so before you start, with the name that system was filed under. Leave the
     box empty and the transfer will not start: put the earlier name in it if
     it is the same system, or type a name of your own to say it is a
     different one.

3. Press **Check Connection**. The wizard then lists the companies it found.
4. Pick which company to bring across and which company here it becomes.
5. Choose what to include. Anything the other system does not keep, or this one
   cannot receive, is shown with the reason and cannot be ticked.
6. Review the summary. Records that would clash with something already here are
   listed for you to decide about; the transfer will not start until you have.
7. Press **Start Import**. The transfer opens on its own page and continues in
   the background - close the page whenever you like.
8. Come back to **RFID System -> Hardware Manager -> Data Transfers** to see how far it got and, line by
   line, what it moved and what it did not.

What it brings across
=====================

- Equipment: communication modules, controllers, doors, readers, working times
- People: employees with their job, manager, coach and who approves their time
  off, contacts, departments with their manager, tags. Somebody a person points
  at who did not come across is left empty and counted, never replaced. Who has
  left comes with the day and the reason
- Jobs. A job this system already keeps in the same department under the same
  name is not merged with the one from the other system: the line of the step
  names it, and its people come without a job
- Zones, and who belongs to them
- Sites: the whole tree, the equipment on it, the contacts in it
- Access groups and their door, employee and contact assignments
- Cards, including vehicle plates
- Cameras: their settings, the serial numbers they are recognised by, their
  readers and doors, and their plate lists
- History: card events, system events, recognised plates, temperature logs
- Vending: the machines with the products in them, the sales with what was
  bought, the balances of the people and their history: what was a purchase, a
  reversal, a refill or a change by hand, and whose money it was. An older
  system does not keep this, so it is told from its sales and refills; what
  cannot be told stays empty. Price lists do not come: the protocol names the
  machines that sell by one there, so that theirs is chosen here
- Attendance, with the department the person worked in at the time
- Visitor services as they are sold there - period, visits, hours - with their
  sales. An archived service stays archived

Common questions
================

**Can I run it twice?** Yes, as often as you like - nothing is ever brought
across a second time. What a repeat transfer does to what is already here is
not the same for everything, and the summary page says so before you start:
the equipment, the cards, the products in the vending machines and the services
are put back to what the other system holds, so a card switched off here comes
back on and a door renamed here gets its old name back. People, contacts, departments and access groups keep the details
corrected here; what is still empty is filled in - the user, department, job,
manager, coach and approver of a person, the day and the reason of who has left,
the manager of a department, its
tolerances for lateness and overtime while nobody has changed any of them here.
Tolerances put back by hand to exactly what a new department has count as not
changed and are filled in again. Vending money and rules follow the other system
only while they are exactly as the last transfer left them. A list the other
system keeps - the departments of an access group, the doors a reader serves -
is rebuilt from it, so an entry added here is taken out again. No record is
deleted.

**What about the sites and their access groups?** Nobody gets or loses a door
because of a site. A site, a piece of equipment or an access group that was put
elsewhere here stays there, a door taken out of an access group here stays out,
and the option Make access group switched off here stays off; the protocol says
so. Where the access group of a site does not open the same doors as the site,
the option stays off and the protocol names the site. Give both the same doors,
leave the option off and run the transfer again: the group then follows the
site. After a transfer made by an older version of this module it is not known
which doors were taken out of a group here, so those come back once.

**What if a person already has attendance here for the same time?** The
attendance from the other system is not brought over - a day is never counted
twice. If it is exactly the same, it is counted as already here. If it is
different, the attendance recorded here stays as it is, and the transfer's
summary names the people; the downloaded protocol lists every such case with
both times, so the people who keep the records can look at them. A later
transfer checks again, so once the record here is put right, the next run
brings the other system's attendance across.

**I transferred only the attendance - why does the last check list people and
events?** The last check compares everything the two systems hold, company by
company, because the numbers are worth knowing. A difference in something you
did not tick is a remark, not a problem, and the transfer still ends as
finished. The same goes for an attendance of a person who is not in this
system when people were not part of the transfer: it cannot come across, and
the check says how many there are. A difference in what you did tick is a
problem, and the transfer says so.

**I set "Events from date" or "Module-only events from date" - does the last
check count the older events as lost?** No. The last check counts in the
other system exactly the events the transfer was set to bring. The older ones
stay there by your choice; the line of the check says how many they are, and
they do not make the transfer fail.

**An approved absence is more than the person's balance here - does it come
across?** Yes. An absence that was approved in the other system is history,
so it is brought as it was approved, and the line of the step says how many
such absences there were. The balance of those people shows the difference
as negative; your leave types are not changed. An absence that was still
waiting for approval is different: it is not accepted until the person has a
balance that covers it.

**Which absences do not come across?** The refused and the cancelled ones, and
drafts. A request entered for a whole company or department, and not for a
person, does not come either: if it still waits for approval, enter it again.

**Who can choose the kinds of leave that came across?** In Odoo 20 a kind of
leave is a time type, and it belongs to a country, not to a company. A company is
offered the time types of its country, or, when its country has none, the ones
without a country. A kind that came therefore gets a country only when that
country already has time types here, or when no company here is in it; otherwise
it stays without one, next to the paid time off of Odoo. Fill in the country of
every company before the transfer: a company without one is not offered the kinds
of its country, and the line of the time off types names it. The same line says
which kinds cannot be chosen in some companies - duplicate such a kind and give
the copy the country of that company - and which can now be chosen in more
companies than before.

**Some absences and balances did not come with an earlier transfer. What now?**
Up to version 19.0.3.1.27 the absences and balances of the time off types that
Odoo itself brings, such as Paid Time Off, were left out. Run the transfer again
and they come. If you entered a balance by hand in the meantime, remove it first,
or the person has both.

**The users step is "Partly" and names a login - what do I do?** A user of the
other system has a login that another user already has here - most often the
other system's administrator, tied to an employee there. They are two different
accounts, so they are not merged: the employee comes across without a user, and
the step says which login it is. Decide by hand whose account it is - give the
employee the right user here, or create one with another login.

**How do the transferred users sign in?** They come without a password, so
nobody can sign in with one until you set it or send the invitation from the
user's page. No letter is sent by the transfer itself. The line of the users
step says how many still have no password. A portal user comes as a portal user.

**An earlier transfer gave the users a password - is it still there?** Older
versions gave every transferred user the same one. The next transfer removes it
wherever it was never changed and names those accounts, so you can send them an
invitation; a password somebody chose here stays. It also names the transferred
accounts that are administrators here, and leaves their rights for you to decide.

**What if a permission group of a user does not exist here?** The user comes
without it. The line of the users step names the groups and the people, so you
can give them the right group by hand. Users who were already here keep the
groups they have.

**Why is an administrator of the other system an ordinary user here?**
Administrator rights are never brought across, also not through a group that
includes them: the administrator of one company would get rights over every
company here. The line of the users step says how many had them - give them by
hand to whoever needs them.

**Can a second transfer change somebody's vending balance?** Only while the
balance here is exactly what the last transfer brought. After a purchase, a
top-up or a correction here it stays, and the line of the step names the people
with both amounts. The same holds for their own money, the limits and the
automatic top-up, one by one - also when somebody here set them to zero. When
an earlier transfer brought the person without the vending, only what nobody
has set here yet is filled in. The history lines an older version of this module
brought without their kind get it from the next transfer; no amount changes.

Each transfer remembers what it brought. If you delete an earlier transfer from
the list, the next one can no longer tell whether a value, a site or a door of
an access group was changed here.

**What if the account of the other system may not see everything?** The transfer
brings what it can read. The summary names the kinds of data and the details that
account may not see - widen its rights over there and run the transfer again.

**Why does a time off balance wait for approval here?** This system refused to
approve it. The line of the step names the person and the reason; put it right
and run the transfer again, or approve it by hand.

**Can I leave the cards behind?** Yes: untick "Import Cards". The access groups
come, the cards do not, and the last check shows them as a remark.

**What language is the summary in?** The language of the person who started
the transfer.

**Transferred attendance shows 0 hours worked - what do I do?** Run the
transfer again with only "Import attendance" ticked. The attendance of the
people it brings into this company then gets its hours worked out, whatever
its date, including attendance an earlier transfer left at 0. The line "Worked
Hours" in the protocol says how many were put right.

- Days from before a person was set up here (their first contract version)
  get their hours worked, and no overtime: there is no working schedule for
  them yet, so nothing can be extra.
- Days from after that also go through the time rules of this system, which
  put the extra hours in attendances of their own. Extra hours a manager has
  already approved or refused on another day keep that decision. A day, or a
  week under a weekly rule, that holds both a transferred stay and one recorded
  here is worked out again as a whole, as Odoo does whenever a stay of that day
  changes.
- The lunch hour the other system left out of the hours worked becomes the
  break of the attendance, so the day reads the same hours as there.
- Records already right are not changed.

If the hours of some people cannot be worked out, the same line names them,
the first day concerned and what the system answered. Put those days right,
then run the transfer again the same way.

**What if it is interrupted?** It carries on from where it stopped. A transfer
that has not moved for half an hour is closed automatically and its stored
credentials are cleared; start a new one and it will pick up the remainder.

**Why does a step say "Partly"?** Some of the records of that kind did not
arrive - usually because what they point at was left out of this transfer. The
line says how many.

**Why is a step a fault when all its records arrived?** One of them arrived
without a link it had in the other system - an access group without one of its
departments, a zone without one of its doors - because what the link points at
did not come across. The line says how many links were left out and names what
is missing. Bring the missing records across and run the transfer again; the
records already here are completed, not doubled.

**Do the cameras start working straight away?** They keep working throughout,
but they still hold their old plate lists. Refresh each camera's list once the
transfer is done.

**Nothing at all came across for one kind of record.** That is shown as a
fault. Look at the step just above it: what those records point at is probably
missing.

**Can I rebuild the attendance that came across?** No, and the attempt is
refused rather than half done. Attendance brought over is a copy of what the
other system recorded: it cannot be worked out again from door events here -
those events may not have come along, and the old system may have been
corrected by hand - and rebuilding it would break the link that lets a later
transfer recognise it, so the next transfer would bring it over a second time.
To refresh that data, run the transfer again. Attendance recorded HERE is
rebuilt as normal; the refusal names the people it concerns, so you can rebuild
a period, or a set of people, that does not include them.

**Does a big customer finish?** Yes, and that is what the passes are for: every
long read remembers where it got to, so the next pass carries on instead of
starting over. Measured on a 27-tenant cloud - 6 176 people, 289 847 access
events, 280 046 vending entries, 200 004 temperature readings - the whole of it
comes across, and each line of the protocol counts the WHOLE transfer rather
than the slice of the last pass.

**A step says the other system keeps no such thing.** Older versions really do
keep less: Odoo 14 has no daily working-time roll-ups at all, for instance. The
line says so and the transfer carries on; the attendances themselves still come
across.

**The final check names things that were already wrong.** It says which of them
the other system has as well - those are carried over as they stand, not caused
by the transfer. Anything it does NOT attribute to the other system appeared
here and is worth looking at.

**Why are there still sixteen time schedules and not thirty-two?** Because this
system makes its own set for every company, and the transfer adopts the
schedule sitting in each slot instead of creating a second one beside it. One
record per slot is the only way a door permission can mean one thing.

Requirements
============

* The source Odoo instance must be running and accessible via HTTP/HTTPS
* The source user must have admin-level access to read all RFID data
* Target database must have ``hr_rfid`` installed
* For vending/attendance/service import, the corresponding modules must be
  installed in the target

Credits
=======

Authors
-------

* Polimex Holding Ltd.

Website: https://polimex.co
