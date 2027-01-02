---
id: hr_rfid_odoo_import
title: RFID Odoo Data Import
module: hr_rfid_odoo_import
module_version: 20.0.3.1.28
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Import RFID access control data from older Odoo instances (v14-v19)
last_updated: '2027-01-01'
source_digest: sha256:d67428de5f3f56747fbad10fffceac80abcb5f3dec73c0f86613dbc4e6275ad6
depends:
- hr_rfid
entities:
  primary: hr.rfid.odoo.import.wiz
  related:
  - hr.department
  - hr.employee
  - hr.rfid.odoo.import.conflict
  - hr.rfid.odoo.import.log
  - hr.rfid.odoo.import.company.line
  - hr.rfid.odoo.import.run
keywords:
- access
- conflict
- control
- data
- department
- employee
- from
- import
- instances
- log
- odoo
- older
- rfid
- wiz
license: AGPL-3
author: Polimex Dev Team
category: HR
installable: true
application: false
auto_install: false
counts:
  models: 7
  views: 3
  access_rules: 5
  record_rules: 0
  crons: 1
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:59f183ef4222a305536e9807295060ab946eb6997b5b51f230354b94cc0e656b
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:930d0f997f334d8326e1a954f13302c603e0e56ca15ff2b14031c2d84629156e
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Odoo Data Import - `hr_rfid_odoo_import` v20.0.3.1.28

Import RFID access control data from older Odoo instances (v14-v19)

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_odoo_import`
- **Version**: `20.0.3.1.28`
- **Category**: HR
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`

### README (verbatim)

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


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_odoo_import --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.department` <a id='model-hr-department'></a>
Python class `HrDepartment` in `models/hr_department.py:6`.  Model.  Inherits: `hr.department`.

### `hr.employee` <a id='model-hr-employee'></a>
Python class `HrEmployee` in `models/hr_employee.py:50`.  Model.  Inherits: `hr.employee`.

#### Notable methods

- **`_transferred_attendance_message(self, groups, total)`** - decorators: `@api.model`
  - What the operator is told, in their own terms.

### `hr.rfid.odoo.import.conflict` <a id='model-hr-rfid-odoo-import-conflict'></a>
Python class `HrRfidOdooImportConflict` in `models/import_conflict.py:7`.  TransientModel (wizard).  Description: *RFID Odoo Import Conflict*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `wizard_id` | Many2one → \`hr.rfid.odoo.import.wiz\` | Wizard | ✓ | ✓ | Parent import-run wizard this conflict belongs to. |
| `source_model` | Char | Model |  | ✓ | Odoo model name of the conflicting record (e.g. hr.rfid.card, res.partner). |
| `source_id` | Integer | Source ID |  | ✓ | Database ID of the record on the source instance. |
| `source_name` | Char | Source Record |  | ✓ | Display name of the record on the source instance - shown so the operator can identify it. |
| `source_ref` | Char | Unique Key |  | ✓ | The natural key that triggered the conflict (e.g. card number, EGN). Both sides match on this value. |
| `target_id` | Integer | Target ID |  | ✓ | Database ID of the matching record on this (target) instance. |
| `target_name` | Char | Existing in Target |  | ✓ | Display name of the existing target record - operator decides whether to keep it (Link) or create a new one (Create). |
| `conflict_field` | Char | Conflict Field |  | ✓ | Field on which the two records collide (typically the unique constraint that fired). |
| `resolution` | Selection | Resolution |  | ✓ | What to do with this conflict during the import - Link: treat the existing record here as the same thing and re-use it. Create: bring the record over as a separate one. Skip: leave it out of the import. Left empty the import will not start, so nothing is merged behind your back. |

### `hr.rfid.odoo.import.log` <a id='model-hr-rfid-odoo-import-log'></a>
Python class `HrRfidOdooImportLog` in `models/import_conflict.py:62`.  Model.  Description: *RFID Odoo Import Log*.  Default order: `id`.

> What happened, step by step - kept, not cleaned away.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `run_id` | Many2one → \`hr.rfid.odoo.import.run\` | Run |  | ✓ | The transfer this line belongs to. |
| `phase` | Char | Phase |  | ✓ | Stage of the import pipeline (e.g. 'companies', 'access_groups', 'users', 'events'). Used to group log rows for the operator. |
| `model` | Char | Model |  | ✓ | Odoo model processed during this phase. |
| `source_count` | Integer | Source Count |  | ✓ | Number of records the source instance reported for this model+phase. |
| `imported_count` | Integer | Imported |  | ✓ | Number of records actually created in the target during this phase. |
| `skipped_count` | Integer | Skipped |  | ✓ | Number of records skipped (operator chose Skip in conflicts, or validation rejected them). |
| `rejected_count` | Integer | Rejected |  | ✓ | Number of records the database refused because another record already holds the same unique value. Unlike Skipped, these were meant to come across - any figure above zero means data did not arrive and the run needs a look. A missing required value is a different case: it fails the whole step, which shows up as Error. |
| `linked_count` | Integer | Linked |  | ✓ | Number of source records mapped to an existing target record instead of being created anew. |
| `status` | Selection | Status |  | ✓ | How this step ended. Done: everything the other system had came across. Partly: some records did not - the Error column says how many. Error: nothing came across, or the step could not run. Skipped: there was nothing to do, either because the option was left unticked or because the other system does not keep this kind of record. |
| `duration` | Float | Duration (s) |  | ✓ | Wall-clock seconds this phase took. Useful to spot slow phases for the next run. |
| `error_message` | Text | Error |  | ✓ | Error message captured if the phase status is Error - full traceback for debugging. |

### `hr.rfid.odoo.import.company.line` <a id='model-hr-rfid-odoo-import-company-line'></a>
Python class `HrRfidOdooImportCompanyLine` in `models/import_conflict.py:153`.  TransientModel (wizard).  Description: *RFID Odoo Import Company Mapping*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `wizard_id` | Many2one → \`hr.rfid.odoo.import.wiz\` | Wizard | ✓ | ✓ | Parent import-run wizard this company mapping belongs to. |
| `source_id` | Integer | Source Company ID |  | ✓ | res.company ID on the source instance - the natural key used to match across instances. |
| `source_name` | Char | Source Company |  | ✓ | Display name of the company on the source instance - shown for operator cross-check. |
| `do_import` | Boolean | Import |  | ✓ | Untick to skip this source company entirely. Useful when you only want to migrate one tenant out of a multi-company source. |
| `target_company_id` | Many2one → \`res.company\` | Target Company |  | ✓ | Which company here receives this tenant's data. It must already exist - create it first if it does not, or untick Import to leave this tenant behind. |

### `hr.rfid.odoo.import.run` <a id='model-hr-rfid-odoo-import-run'></a>
Python class `HrRfidOdooImportRun` in `models/import_run.py:43`.  Model.  Inherits: `mail.thread`.  Description: *RFID Data Transfer*.  Default order: `create_date desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | ✓ | Short label of this transfer, built from the source it reads. |
| `state` | Selection | State | ✓ | ✓ | Where this transfer has got to. It continues on its own; you can close the page. |
| `user_id` | Many2one → \`res.users\` | Started by | ✓ | ✓ | Who started the transfer. The work runs in the background, so this is who gets told when it finishes. |
| `source_url` | Char | Source Url | ✓ | ✓ | Address of the system being read. |
| `source_db` | Char | Source Db |  | ✓ | Which database on that system. |
| `source_login` | Char | Source Login | ✓ | ✓ | Account used to read it. |
| `source_password` | Char | Source Password |  | ✓ | Password for that account. Kept only while the transfer runs and cleared the moment it ends. |
| `source_uid` | Integer | Source Uid |  | ✓ | Internal id of that account, from the login. |
| `source_slug` | Char | Source Slug |  | ✓ | Which source system these records are recorded against. Left empty it follows the database name of the system being read. |
| `installed_modules_json` | Text | Installed Modules Json |  | ✓ | What the other system was found to keep. |
| `options_json` | Text | Options Json |  | ✓ | What the operator chose to bring across. |
| `company_map_json` | Text | Company Map Json |  | ✓ | Which company on the other side becomes which here. |
| `resolution_json` | Text | Resolution Json |  | ✓ | Decisions the operator made about records that clash with existing ones. |
| `done_phases_json` | Text | Done Phases Json |  | ✓ | Which steps have already finished, so a resumed transfer does not repeat them. |
| `read_cursors_json` | Text | Read Cursors Json |  | ✓ | How far each long read got, so the next pass carries on instead of reading the same records again. |
| `step_totals_json` | Text | Step Totals Json |  | ✓ | Running totals of the resumable steps. A pass counts only the slice it read itself; the protocol reports the whole transfer. |
| `refused_json` | Text | Refused Json |  | ✓ | What the other system did not let this transfer see, kept from pass to pass until the summary says it. |
| `brought_json` | Text | Brought Json |  | ✓ | What this transfer brought that a person may change here: the vending money and rules, the site of the equipment, the option Make access group of a site, the doors of the access groups. The next transfer leaves alone what was changed since. |
| `current_phase` | Char | Current Phase |  | ✓ | The step being worked on right now. |
| `done_count` | Integer | Done Count |  | ✓ | Steps finished. |
| `total_count` | Integer | Total Count |  | ✓ | Steps in total. |
| `progress` | Integer | Progress |  | - | How far along the transfer is. |
| `log_ids` | One2many → \`hr.rfid.odoo.import.log\` | What happened |  | ✓ | One line per step, with what came across and what did not. |

#### Notable methods

- **`_compute_name(self)`** - decorators: `@api.depends`
- **`_compute_progress(self)`** - decorators: `@api.depends`
- **`action_start(self)`** - decorators: -
  - Ask for the work to begin. Returns at once.
- **`action_refresh(self)`** - decorators: -
  - Show what the worker has done since the page was opened.
- **`action_download_protocol(self)`** - decorators: -
  - The whole protocol as one plain-text file the operator can send.
  - touches: `ir.attachment`
- **`_cron_process(self)`** - decorators: `@api.model`
  - One pass of work. Called by the scheduler.
  - effects: `log_error`
  - touches: `hr.rfid.odoo.import.run`
- **`_abandon_stalled_runs(self)`** - decorators: `@api.model`
  - End transfers that stopped being worked on, and drop their password.
  - effects: `log_warn`

### `hr.rfid.odoo.import.wiz` <a id='model-hr-rfid-odoo-import-wiz'></a>
Python class `HrRfidOdooImportWiz` in `models/import_wizard.py:32`.  TransientModel (wizard).  Description: *Import RFID Data from Odoo*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `state` | Selection | State | ✓ | ✓ | Step the wizard is currently on - Connection: enter source URL + creds. Configure: pick what to import. Confirm: review preview + conflicts. Importing: run in progress. Done: results shown. |
| `source_url` | Char | Source URL | ✓ | ✓ | Full URL of the source Odoo server, e.g. https://erp.example.com |
| `source_db` | Char | Source Database |  | ✓ | Leave empty if the source server hosts a single database - it will be auto-detected. If the source has multiple databases, enter the exact database name here. |
| `source_slug` | Char | Source Identity |  | ✓ | Which system the records come from. Leave it empty and it follows the name of the database being read, which is right for a one-off transfer. Fill it in when the same system is read from more than one place - a restored backup for the bulk of it, then the live server for what changed since. Both transfers must carry the SAME identity here, or the second one treats the live server as a different system and brings everything across a second time. |
| `source_login` | Char | Username | ✓ | ✓ | Login of an admin-level user on the source Odoo instance - the user must have read access to every model the import will fetch. |
| `source_password` | Char | Password | ✓ | ✓ | Password for the source user above. Use an API key if the source enforces 2FA. Stored only for the wizard's lifetime. |
| `source_version` | Char | Source Odoo Version |  | ✓ | Major Odoo version detected on the source instance (e.g. '14.0', '15.0'). Used to dispatch the right importer per phase. |
| `source_uid` | Integer | Source UID |  | ✓ | res.users ID of the connected source user. Cached after Test Connection. |
| `installed_modules_json` | Text | Installed Modules (JSON) |  | ✓ | JSON list of installed modules on the source instance. |
| `company_line_ids` | One2many → \`hr.rfid.odoo.import.company.line\` | Company Mapping |  | ✓ | One row per company discovered on the source. Operator picks which to import and which existing target company to merge into. |
| `import_hardware` | Boolean | Import Hardware |  | ✓ | Include webstacks, controllers, doors, readers and time schedules. |
| `import_people` | Boolean | Import People |  | ✓ | Include employees and partner contacts referenced by the imported access groups and cards. |
| `import_access` | Boolean | Import Access Control |  | ✓ | Include access groups (and their door/department bindings) and zones. |
| `import_cards` | Boolean | Import Cards |  | ✓ | Include the cards of the people and contacts. Left unticked, the access groups come without the cards. |
| `import_sites` | Boolean | Import sites |  | ✓ | Include the tree of sites, the equipment assigned to them and the contacts that belong to them. |
| `import_cameras` | Boolean | Import cameras |  | ✓ | Include ANPR cameras, the readers and doors that belong to them, and the plate lists they hold. |
| `import_leaves` | Boolean | Import leaves |  | ✓ | Include leave types, approved allocations and the absences themselves (approved or awaiting approval). They come across quietly - no approval emails are sent again. |
| `import_all_partners` | Boolean | Import all partners |  | ✓ | Import all partners from selected companies, not just RFID-linked ones. |
| `import_all_employees` | Boolean | Import all employees |  | ✓ | Import all employees from selected companies, not just RFID-linked ones. |
| `import_images` | Boolean | Import photos |  | ✓ | Import employee and partner photos (may slow down import). |
| `import_users` | Boolean | Create users |  | ✓ | Create the users of the employees that come across. They come without a password: set one or send them the invitation before they sign in here. |
| `import_user_groups` | Boolean | Transfer user groups |  | ✓ | Give the users the groups they have over there. Administrator rights never come across: give them by hand. |
| `import_user_events` | Boolean | Import user events |  | ✓ | Include the historical hr.rfid.event.user log. Can be large - disable for first pass, re-run separately later if needed. |
| `import_system_events` | Boolean | Import system events |  | ✓ | Include the historical hr.rfid.event.system log (controller power loss, tamper, etc.). |
| `import_th_logs` | Boolean | Import temperature/humidity logs |  | ✓ | Include temperature-controller log records. Disable unless the source actually used temperature controllers. |
| `event_date_from` | Date | Events from date |  | ✓ | Only import events newer than this date. Leave empty for all events. |
| `orphan_event_cutoff` | Date | Module-only events from date |  | ✓ | Some system events are recorded against the communication module alone, with no controller attached (power-on, module connected). They are usually the bulk of the log. Set a date to bring across only the recent ones and leave the older noise behind; leave empty to bring all of them. Events that do name a controller are always imported in full. |
| `import_vending` | Boolean | Import vending data |  | ✓ | Include vending balances, history and events. Only visible if both source and target have hr_rfid_vending installed. |
| `import_attendance` | Boolean | Import attendance |  | ✓ | Include hr.attendance records linked to RFID events. |
| `import_attendance_extra` | Boolean | Import attendance extra |  | ✓ | Include the daily roll-ups produced by hr_attendance_late (late/overtime/extra time). |
| `import_service` | Boolean | Import service data |  | ✓ | Include rfid.service catalog and rfid.service.sale records from the source. |
| `source_has_vending` | Boolean | Source Has Vending |  | ✓ | Source instance has the hr_rfid_vending module installed (detected from Test Connection). |
| `source_has_attendance` | Boolean | Source Has Attendance |  | ✓ | Source instance has hr_attendance_multi_rfid installed. |
| `source_has_attendance_late` | Boolean | Source Has Attendance Late |  | ✓ | Source instance has hr_attendance_late installed. |
| `source_has_service` | Boolean | Source Has Service |  | ✓ | Source instance has rfid_service_base installed. |
| `target_has_vending` | Boolean | Target Has Vending |  | - | This (target) instance has hr_rfid_vending installed - the related import_vending toggle is only meaningful when both source and target have it. |
| `target_has_attendance` | Boolean | Target Has Attendance |  | - | This (target) instance has hr_attendance_multi_rfid installed. |
| `target_has_attendance_late` | Boolean | Target Has Attendance Late |  | - | This (target) instance has hr_attendance_late installed. |
| `target_has_service` | Boolean | Target Has Service |  | - | This (target) instance has rfid_service_base installed. |
| `warnings` | Json | Warnings |  | - | Pre-flight warnings calculated from the configuration (e.g. asked to import vending but target doesn't have the module). Shown on the confirm page. |
| `has_blocking` | Boolean | Has Blocking |  | - | True while something must be sorted out before the transfer can start. |
| `has_advisory` | Boolean | Has Advisory |  | - | True when there is something worth knowing that does not stop the transfer. |
| `blocking_html` | Html | Blocking Html |  | - | What must be sorted out first, written for the operator to read. |
| `advisory_html` | Html | Advisory Html |  | - | What is worth knowing before starting, written for the operator to read. |
| `preview_text` | Text | Preview |  | ✓ | Human-readable summary of what will be created/linked if the operator confirms. Filled by the dry-run preview. |
| `conflict_ids` | One2many → \`hr.rfid.odoo.import.conflict\` | Conflicts |  | ✓ | Per-record collisions detected against the target. Operator must pick a resolution (Link / Create / Skip) before running the import. |
| `dry_run` | Boolean | Full dry-run |  | ✓ | Execute full import + rollback to verify everything works. |
| `progress_text` | Text | Progress |  | ✓ | Live status of the running import job (current phase, processed records). Updated by the worker that performs the import. |
| `progress_percent` | Float | Progress % |  | ✓ | Estimated completion percentage. Driven by the phase log - useful for the operator to gauge runtime. |
| `error_message` | Text | Error |  | ✓ | Top-level error captured if the run aborted mid-way. Individual phase errors are also stored on their log rows. |

#### Notable methods

- **`_compute_warning_render(self)`** - decorators: `@api.depends`
  - Render the warnings as something a person can read.
- **`_compute_warnings(self)`** - decorators: `@api.depends`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`action_test_connection(self)`** - decorators: -
  - Step 1 → Step 2: Test connection and load companies.
  - effects: `raise:UserError`, `write`
  - touches: `hr.rfid.odoo.import.company.line`
- **`action_preview(self)`** - decorators: -
  - Step 2 → Step 3: Generate preview with counts and detect conflicts.
  - effects: `raise:UserError`, `write`
- **`action_back(self)`** - decorators: -
  - Navigate back one step.
- **`action_import(self)`** - decorators: -
  - Step 3 → Step 4 → Step 5: Execute the import.
  - effects: `raise:UserError`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_employee.py`

- **`ATTENDANCE_MODEL`** *(scalar)* = `'hr.attendance'`  - line 32
- **`EXTERNAL_ID_NAME_PATTERN`** *(expression)* = `'%s%%_%s_%%' % (EXTERNAL_ID_PREFIX, ATTENDANCE_MODEL.replace('.', '_'))`  - line 39
- **`NAMES_SHOWN`** *(scalar)* = `3`  - line 43
- **`DEFAULT_LOOKBACK_DAYS`** *(scalar)* = `30`  - line 47

### `models/import_run.py`

- **`PASS_SECONDS`** *(scalar)* = `5.0`  - line 35
- **`STALLED_MINUTES`** *(scalar)* = `30`  - line 40

### `models/importers/access_importer.py`

- **`DOOR_PERMISSIONS`** *(scalar)* = `'hr.rfid.access.group.door.rel'`  - line 15
- **`NAMED_DOORS`** *(scalar)* = `8`  - line 18

### `models/importers/attendance_importer.py`

- **`ATTENDANCE_LINKS`** *(collection)* = `{'in_zone_id': 'hr.rfid.zone', 'out_zone_id': 'hr.rfid.zone', 'department_id': 'hr.department'}`  - line 22
- **`ATTENDANCE_CURSOR`** *(scalar)* = `'attendance:hr.attendance'`  - line 29
- **`FIGURES_KEY`** *(scalar)* = `'attendance:figures'`  - line 32
- **`FIGURE_TOLERANCE`** *(scalar)* = `0.0005`  - line 35
- **`PEOPLE_NAMED`** *(scalar)* = `5`  - line 37
- **`FIGURES_DATA_ERRORS`** *(collection)* = `(UserError, psycopg2.IntegrityError, psycopg2.DataError)`  - line 41
- **`FIGURES_TIMES`** *(collection)* = `['check_in', 'check_out']`  - line 44
- **`SAME_HERE_KEY`** *(scalar)* = `'same_here'`  - line 48
- **`DIFFERS_KEY`** *(scalar)* = `'differs'`  - line 52
- **`EXTRA_OPTIONAL_FIELDS`** *(collection)* = `['for_date', 'shift_number', 'actual_work_time', 'actual_work_time_day', 'actual_work_time_night', 'theoretical_work_time', 'late_time', 'early_come_time', 'early_leave_time', 'overtime', 'overtime_night', 'extra_time', 'extra_night']`  - line 102

### `models/importers/base_importer.py`

- **`EXTERNAL_ID_MODULE`** *(scalar)* = `'__import__'`  - line 19
- **`EXTERNAL_ID_PREFIX`** *(scalar)* = `'rfid_import_'`  - line 24
- **`MAX_REJECT_PROBES`** *(scalar)* = `10`  - line 29
- **`NAMED_PEOPLE`** *(scalar)* = `8`  - line 32
- **`REFUSALS`** *(collection)* = `(UserError, ValidationError, AccessError, IntegrityError)`  - line 36
- **`NOTES_KEY`** *(scalar)* = `'notes'`  - line 40
- **`LEFT_OUT`** *(scalar)* = `'left out'`  - line 44
- **`SITE_OF`** *(scalar)* = `'site of %s'`  - line 49
- **`OWN_GROUP`** *(scalar)* = `'own group of hr.rfid.site'`  - line 53
- **`MODELS_HERE`** *(collection)* = `{'hr.leave.type': 'hr.work.entry.type'}`  - line 61
- **`SHIPPED_HERE`** *(collection)* = `{'hr_holidays.leave_type_paid_time_off': 'hr_work_entry.generic_work_entry_type_legal_leave', 'hr_holidays.leave_type_sick_time_off': 'hr_work_entry.generic_work_entry_type_sick_leave', 'hr_holidays.leave_type_compensatory_days': 'hr_work_e  # ...truncated`  - line 70
- **`IMPORT_CONTEXT`** *(collection)* = `{'no_hardware_commands': True, 'tracking_disable': True, 'mail_create_nolog': True, 'mail_create_nosubscribe': True, 'mail_activity_automation_skip': True, 'no_reset_password': True}`  - line 98

### `models/importers/camera_importer.py`

- **`SAFE_LIST_CATEGORY`** *(scalar)* = `'blacklist'`  - line 27
- **`KNOWN_LIST_CATEGORIES`** *(collection)* = `('whitelist', 'blacklist')`  - line 28

### `models/importers/consistency_importer.py`

- **`NAMED_OFFENDERS`** *(scalar)* = `8`  - line 23

### `models/importers/core_importer.py`

- **`CTRL_OPTIONAL_FIELDS`** *(collection)* = `['serial_number', 'hw_version', 'sw_version', 'mode', 'external_db', 'max_cards_count', 'max_events_count', 'readers', 'time_schedules', 'io_table_lines', 'alarm_lines', 'temperature', 'humidity', 'system_voltage', 'input_voltage', 'emergen  # ...truncated`  - line 26
- **`ASKS_FOR_A_CARD`** *(scalar)* = `'64'`  - line 37
- **`REFUSED_FOR_ANTI_PASSBACK`** *(scalar)* = `'4'`  - line 40
- **`REFUSED_FOR_AN_OPEN_DOOR`** *(scalar)* = `'16'`  - line 41
- **`EVENT_SIDES`** *(collection)* = `('user_event', 'system_event')`  - line 42
- **`DEPARTMENT_TOLERANCE_FIELDS`** *(collection)* = `['ignore_early_come_time', 'ignore_late_time', 'ignore_early_leave_time', 'ignore_overtime', 'ignore_extra_time']`  - line 47

### `models/importers/leave_importer.py`

- **`LEAVE_AS_APPROVED_THERE`** *(scalar)* = `'rfid_import_leave_as_approved_there'`  - line 36
- **`APPROVED_STATES`** *(collection)* = `('validate',)`  - line 41
- **`LEAVE_STATES`** *(collection)* = `('confirm', 'validate1', 'validate')`  - line 55
- **`NEEDS_BALANCE_WORDS`** *(collection)* = `{'yes': True, 'true': True, '1': True, 'no': False, 'false': False, '0': False, '': False, 'fixed': True, 'fixed_allocation': True, 'unlimited': False}`  - line 65
- **`LEAVE_TYPE_SAME_NAME_FIELDS`** *(collection)* = `('active', 'requires_allocation', 'request_unit', 'color', 'sequence', 'unpaid', 'support_document', 'create_calendar_meeting', 'form76_code', 'form76_description')`  - line 81
- **`LEAVE_TYPE_ONLY_THERE`** *(collection)* = `('company_id', 'country_id', 'time_type')`  - line 90
- **`WORKING_ALL_THE_SAME`** *(scalar)* = `'other'`  - line 94
- **`WHO_APPROVES`** *(collection)* = `{'officer': 'hr', 'no': 'no_validation', 'no_validation': 'no_validation', 'hr': 'hr', 'manager': 'manager', 'both': 'both'}`  - line 100
- **`WHO_APPROVES_FIELDS`** *(collection)* = `('leave_validation_type', 'allocation_validation_type')`  - line 108
- **`HOLIDAYS_LEFT_OUT_THERE`** *(scalar)* = `'exclude_public_holidays'`  - line 112
- **`HOLIDAYS_COUNTED_HERE`** *(scalar)* = `'include_public_holidays_in_duration'`  - line 113
- **`LEAVE_APPROVERS`** *(collection)* = `('first_approver_id', 'second_approver_id')`  - line 116
- **`ALLOCATION_APPROVERS`** *(collection)* = `('approver_id', 'second_approver_id')`  - line 117
- **`HOW_MUCH_OF_THE_DAY`** *(collection)* = `('request_unit_half', 'request_date_from_period', 'request_date_to_period')`  - line 120
- **`ALLOCATION_APPROVER_BEFORE`** *(scalar)* = `'first_approver_id'`  - line 124

### `models/importers/people_importer.py`

- **`EMPLOYEE_LINKS`** *(collection)* = `{'job_id': 'hr.job', 'parent_id': 'hr.employee', 'coach_id': 'hr.employee', 'leave_manager_id': 'res.users'}`  - line 19
- **`EMPLOYEE_DEPARTURE`** *(collection)* = `['departure_date', 'departure_reason_id', 'departure_description']`  - line 28
- **`DEPARTURE_REASONS_OF_14`** *(collection)* = `{'fired': 'hr.departure_fired', 'resigned': 'hr.departure_resigned', 'retired': 'hr.departure_retired'}`  - line 32
- **`ADMIN_GROUPS`** *(collection)* = `('base.group_erp_manager', 'base.group_system')`  - line 41
- **`OLD_COMMON_PASSWORD`** *(scalar)* = `'ChangeMe123!'`  - line 45
- **`OLD_ACCOUNTS_CURSOR`** *(scalar)* = `'people:accounts of earlier transfers'`  - line 48

### `models/importers/phase.py`

- **`_REGISTRY`** *(scalar)* = `None`  - line 234

### `models/importers/reconcile_importer.py`

- **`NAMED_TENANTS`** *(scalar)* = `6`  - line 48
- **`KIND_LABELS`** *(collection)* = `{'hr.rfid.webstack': _lt('communication modules'), 'hr.rfid.ctrl': _lt('controllers'), 'hr.rfid.door': _lt('doors'), 'hr.rfid.reader': _lt('readers'), 'hr.rfid.time.schedule': _lt('time schedules'), 'hr.rfid.access.group': _lt('access group  # ...truncated`  - line 55
- **`CARRYABLE_LEAVE_STATES`** *(collection)* = `['confirm', 'validate1', 'validate']`  - line 80
- **`RECONCILED`** *(collection)* = `[('hr.rfid.webstack', '', 'import_hardware'), ('hr.rfid.ctrl', 'webstack_id', 'import_hardware'), ('hr.rfid.door', 'controller_id.webstack_id', 'import_hardware'), ('hr.rfid.reader', 'controller_id.webstack_id', 'import_hardware'), ('hr.rfi  # ...truncated`  - line 98
- **`CARRIED_BY`** *(expression)* = `{entry[0]: entry[2] for entry in RECONCILED}`  - line 129
- **`OWNED_BY`** *(collection)* = `{'hr.rfid.access.group.employee.rel': [('employee_id', 'hr.employee')], 'hr.rfid.access.group.contact.rel': [('contact_id', 'res.partner')], 'hr.rfid.card': [('employee_id', 'hr.employee'), ('contact_id', 'res.partner')], 'hr.attendance': [  # ...truncated`  - line 137
- **`OWNER_CARRIED_BY`** *(collection)* = `{'hr.employee': 'import_people', 'res.partner': 'import_people'}`  - line 150
- **`OWNER_LABELS`** *(collection)* = `{'hr.employee': KIND_LABELS['hr.employee'], 'res.partner': _lt('contacts')}`  - line 153

### `models/importers/service_importer.py`

- **`SERVICE_SETTINGS`** *(collection)* = `['active', 'color', 'service_type', 'visits', 'time_interval_number', 'time_interval_type', 'time_interval_start', 'time_interval_end', 'fixed_time', 'generate_barcode_card']`  - line 15

### `models/importers/site_importer.py`

- **`SITE`** *(scalar)* = `'hr.rfid.site'`  - line 35
- **`DOOR`** *(scalar)* = `'hr.rfid.door'`  - line 36
- **`GROUP`** *(scalar)* = `'hr.rfid.access.group'`  - line 37
- **`EQUIPMENT_LINE`** *(scalar)* = `'hr.rfid.site (equipment)'`  - line 40
- **`OWN_GROUP_LINE`** *(scalar)* = `'hr.rfid.site (own group)'`  - line 41

### `models/importers/vending_importer.py`

- **`EMPLOYEE_VENDING_FIELDS`** *(collection)* = `['hr_rfid_vending_in_attendance', 'hr_rfid_vending_limit', 'hr_rfid_vending_balance', 'hr_rfid_vending_auto_refill', 'hr_rfid_vending_refill_amount', 'hr_rfid_vending_refill_type', 'hr_rfid_vending_refill_max', 'hr_rfid_vending_negative_bal  # ...truncated`  - line 23
- **`EMPLOYEE_VENDING_BALANCE`** *(scalar)* = `'hr_rfid_vending_balance'`  - line 33
- **`EMPLOYEE_VENDING_PRIVATE`** *(scalar)* = `'hr_rfid_vending_recharge_balance'`  - line 34
- **`EMPLOYEE_VENDING_MONEY`** *(collection)* = `(EMPLOYEE_VENDING_BALANCE, EMPLOYEE_VENDING_PRIVATE)`  - line 35
- **`EMPLOYEE_VENDING_BROUGHT_LATER`** *(collection)* = `('daily_limit_type',)`  - line 39
- **`EMPLOYEE_VENDING_LINE`** *(scalar)* = `'hr.employee (vending fields)'`  - line 43
- **`VENDING_BROUGHT`** *(scalar)* = `'vending'`  - line 47
- **`AUTO_REFILL_OPTIONAL_FIELDS`** *(collection)* = `['auto_refill_total', 'create_date']`  - line 53
- **`HISTORY`** *(scalar)* = `'hr.rfid.vending.balance.history'`  - line 56
- **`HISTORY_FIELDS`** *(collection)* = `('balance_change', 'balance_result', 'vending_event_id', 'auto_refill_id', 'item_id', 'department_id', 'person_responsible', 'create_date')`  - line 59
- **`HISTORY_PARTS`** *(collection)* = `('recharge_balance_change', 'recharge_balance_result', 'balance_parts_known')`  - line 65
- **`HISTORY_LINKS`** *(collection)* = `{'vending_event_id': 'hr.rfid.vending.event', 'auto_refill_id': 'hr.rfid.vending.auto.refill', 'item_id': 'product.template', 'department_id': 'hr.department', 'person_responsible': 'res.users'}`  - line 69
- **`IDS_AT_ONCE`** *(scalar)* = `1000`  - line 78
- **`ROW_PRODUCTS`** *(collection)* = `('item1', 'item2', 'item3', 'item4')`  - line 81


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Public helpers

- **`source_address(value)`** - `models/import_wizard.py:15`
  - The address of the other server, as the connection needs it.
- **`AccessImporter.run(self, wizard)`** - `models/importers/access_importer.py:37`
  - Execute Phase 4. Each step stands on its own.
- **`DoorRelFinisher.run(self, wizard)`** - `models/importers/access_importer.py:842`
- **`refused_beside(start, stop, other_start, other_stop)`** - `models/importers/attendance_importer.py:55`
  - Whether core refuses a stay of a person beside another of theirs.
- **`people_by_id(env, ids)`** - `models/importers/attendance_importer.py:82`
  - {id: employee} for the protocol: archived people included, deleted ones left out.
  - effects: `with_context`
- **`AttendanceImporter.run(self, wizard)`** - `models/importers/attendance_importer.py:130`
  - Execute Phase 6b.
- **`model_here(model)`** - `models/importers/base_importer.py:82`
  - The model of this system that keeps the records of that model.
- **`normalise_source_slug(value)`** - `models/importers/base_importer.py:87`
  - The source identity as it appears inside an external ID.
- **`BaseImporter.accumulate(self, key, **counts)`** - `models/importers/base_importer.py:485`
  - Add this pass's slice to the step's running totals; return them.
- **`BaseImporter.read_is_finished(self, cursor_key)`** - `models/importers/base_importer.py:497`
  - Whether that read has reached the end of the source.
- **`BaseImporter.accumulated_result(self, cursor_key, model, source_count, imported_count, linked_count=0, skipped_count=0, duration=0, status='done', error='', rejected_count=0)`** - `models/importers/base_importer.py:506`
  - One protocol row for a RESUMABLE step - counting the whole transfer.
- **`BaseImporter.keep_notes(self, cursor_key)`** - `models/importers/base_importer.py:537`
  - What this pass has to say, joined to what the passes before it said.
- **`BaseImporter.progress_snapshot(self)`** - `models/importers/base_importer.py:575`
  - Where every read got to and what every step has counted, copied.
- **`BaseImporter.restore_progress(self, snapshot)`** - `models/importers/base_importer.py:591`
  - Put the reading position and the counts back where they were.
- **`BaseImporter.everything_brought(self)`** (`@property`) - `models/importers/base_importer.py:604`
  - {kind: {source id as text: value}} of this transfer (``brought``).
- **`BaseImporter.brought(self, kind)`** - `models/importers/base_importer.py:611`
  - What this transfer remembers of one kind: {source id as text: value}.
- **`BaseImporter.brought_before(self, kind)`** - `models/importers/base_importer.py:620`
  - The same from every transfer of this system, the newest first.
- **`BaseImporter.earlier_transfers(self)`** - `models/importers/base_importer.py:629`
  - The transfers from this system kept here, the newest first.
  - effects: `sudo`
  - touches: `hr.rfid.odoo.import.run`
- **`BaseImporter.forgetful_transfers(self)`** - `models/importers/base_importer.py:636`
  - Those made by a version that remembered nothing.
- **`BaseImporter.may_have_been_brought(self, model, source_ids, line, that_brought=())`** - `models/importers/base_importer.py:640`
  - The records a transfer that remembered nothing may have worked on.
  - effects: `sudo`
  - touches: `hr.rfid.odoo.import.log`
- **`BaseImporter.arrived(self, model, source_ids, operator, moment)`** - `models/importers/base_importer.py:655`
  - Which of these records came across before (or after) a moment.
  - effects: `sudo`
  - touches: `ir.model.data`
- **`BaseImporter.leave_out(self, model, source_id)`** - `models/importers/base_importer.py:664`
  - A record of the other system that a person took away here.
- **`BaseImporter.recall_left_out(self)`** - `models/importers/base_importer.py:674`
  - What earlier passes of this transfer left out, into the memory.
- **`BaseImporter.link_to_the_site_that_made_it(self)`** - `models/importers/base_importer.py:680`
  - The field of an access group over there that names the site it belongs to.
- **`BaseImporter.identity_prefix(self, model)`** - `models/importers/base_importer.py:692`
  - How this transfer starts the identity name of a record of that model.
- **`BaseImporter.identities(self, model)`** - `models/importers/base_importer.py:696`
  - This transfer's identity rows for that model: [{'name', 'res_id'}].
  - effects: `sudo`
  - touches: `ir.model.data`
- **`BaseImporter.ids_brought_over(self, model)`** - `models/importers/base_importer.py:710`
  - The records here of that model that came from the other system.
- **`BaseImporter.rewind_cursors(self, *cursor_keys)`** - `models/importers/base_importer.py:714`
  - Forget where the named reads got to, so they start over.
- **`BaseImporter.find_what_was_refused(self)`** - `models/importers/base_importer.py:848`
  - Tell the fields we may not see from those that are not there.
  - effects: `log_warn`
- **`BaseImporter.write_what_differs(self, record, vals)`** - `models/importers/base_importer.py:928`
  - Write onto a record only the values it does not hold already.
  - effects: `with_context`
- **`BaseImporter.what_differs(record, vals)`** (`@staticmethod`) - `models/importers/base_importer.py:945`
  - The part of ``vals`` that a record does not hold already.
- **`BaseImporter.fill_what_is_empty(self, record, vals, as_one=False)`** - `models/importers/base_importer.py:979`
  - Write onto a record only what nobody has set on it here.
  - effects: `write`
- **`BaseImporter.made_here(self, model, field, values)`** - `models/importers/base_importer.py:995`
  - Which of ``values`` a record made in this system carries in ``field``.
  - effects: `sql`
  - touches: `ir.model.data`
- **`BaseImporter.linked_here(self, model, source_val)`** - `models/importers/base_importer.py:1021`
  - The record here behind a link of the other system, or False.
- **`BaseImporter.already_imported(self, model, source_ids)`** - `models/importers/base_importer.py:1141`
  - Map source ids that were already imported to their target ids.
  - effects: `sql`
- **`BaseImporter.prefetch_external_ids(self, model, source_ids)`** - `models/importers/base_importer.py:1213`
  - Load what a previous pass already imported into the in-memory map.
- **`BaseImporter.all_brought(self, model, domain)`** - `models/importers/base_importer.py:1230`
  - {source id: target id} of every record the transfer has brought.
- **`BaseImporter.find_by_external_id(self, model, source_id, expect_text=None, text_field='name')`** - `models/importers/base_importer.py:1245`
  - The only identity allowed: the source id, through its external ID.
  - effects: `log_warn`, `with_context`
- **`BaseImporter.link_existing(self, model, source_id, target_id)`** - `models/importers/base_importer.py:1287`
  - Record a source->target mapping for a record we did NOT create.
  - effects: `sql`
- **`BaseImporter.adopt_existing(self, model, source_id, record)`** - `models/importers/base_importer.py:1551`
  - Attach the transfer identity to a record the TARGET's own automation created - instead of building a twin next to it.
  - effects: `log_info`
  - touches: `ir.model.data`
- **`BaseImporter.describe_unmatched_door(self, source_id)`** - `models/importers/base_importer.py:1599`
  - One sentence from the SOURCE about a door we could not match.
  - effects: `log_warn`, `with_context`
  - touches: `hr.rfid.door`
- **`BaseImporter.note_skip(self, model, source_id, count=1)`** - `models/importers/base_importer.py:1886`
  - Remember why a row was left behind, for the current protocol line.
- **`BaseImporter.note_skip_reason(self, text, count=1)`** - `models/importers/base_importer.py:1898`
  - Free-text variant for causes that are not a missing record.
- **`BaseImporter.note_refusal(self, name, refusal)`** - `models/importers/base_importer.py:1906`
  - Why this system did not take something, with whose it is.
- **`BaseImporter.note_lost_link(self, model, source_id, outside=False)`** - `models/importers/base_importer.py:1912`
  - Remember a link that could not be made, for the current protocol line.
  - effects: `log_warn`
- **`BaseImporter.forget_pending_notes(self)`** - `models/importers/base_importer.py:1934`
  - Drop what was noted for a protocol line that will never be written.
- **`BaseImporter.first_few(self, items, describe, limit, separator='; ')`** - `models/importers/base_importer.py:2014`
  - ``items`` described one by one up to ``limit``, then "and N more".
- **`CameraImporter.run(self, wizard)`** - `models/importers/camera_importer.py:54`
- **`ConsistencyImporter.run(self, wizard)`** - `models/importers/consistency_importer.py:70`
  - effects: `log_warn`
- **`CoreImporter.run(self, wizard)`** - `models/importers/core_importer.py:69`
  - Execute Phase 1 + Phase 3.
- **`ZoneImporter.run(self, wizard)`** - `models/importers/core_importer.py:1414`
- **`IoTableImporter.run(self, wizard)`** - `models/importers/core_importer.py:1442`
- **`events_from_domain(options, field='event_time')`** - `models/importers/event_importer.py:19`
  - The "Events from date" limit, as a source domain.
- **`module_only_events_from_domain(options, time_field='timestamp')`** - `models/importers/event_importer.py:25`
  - The "Module-only events from date" limit of the system events.
- **`system_event_time_field(source_fields)`** - `models/importers/event_importer.py:37`
  - What the other system calls the time of a system event.
- **`EventImporter.run(self, wizard)`** - `models/importers/event_importer.py:66`
  - Execute Phase 5.
- **`LeaveImporter.run(self, wizard)`** - `models/importers/leave_importer.py:137`
- **`PeopleImporter.run(self, wizard)`** - `models/importers/people_importer.py:81`
  - Execute Phase 2.
- **`PhaseImporter.run(self, wizard)`** - `models/importers/phase.py:80`
- **`PhaseImporter.steps(self, *steps)`** - `models/importers/phase.py:83`
  - Run the steps of this phase, each one on its own.
  - effects: `log_warn`
- **`registry()`** - `models/importers/phase.py:127`
  - The phases, built on first use.
- **`phase_plan(env, options, source_modules)`** - `models/importers/phase.py:156`
  - [(phase class, reason it is skipped or None)] in execution order.
- **`source_probe_modules()`** - `models/importers/phase.py:169`
  - Every module the source is asked about, derived from the phases.
- **`total_weight()`** - `models/importers/phase.py:175`
  - Sum of the phase weights, for turning them into a progress range.
- **`build_registry()`** - `models/importers/phase.py:180`
  - The phases, in the order they must run.
- **`capabilities_the_target_lacks(env, options, source_modules)`** - `models/importers/phase.py:237`
  - [(phase class, wanted)] - data the source keeps but this system cannot take over yet.
- **`ReconcileImporter.run(self, wizard)`** - `models/importers/reconcile_importer.py:172`
  - effects: `log_warn`
- **`ServiceImporter.run(self, wizard)`** - `models/importers/service_importer.py:35`
  - Execute Phase 6c.
- **`Linked.total(self)`** (`@property`) - `models/importers/site_importer.py:69`
- **`SiteImporter.run(self, wizard)`** - `models/importers/site_importer.py:226`
- **`SiteGroupImporter.run(self, wizard)`** - `models/importers/site_importer.py:422`
- **`VendingImporter.run(self, wizard)`** - `models/importers/vending_importer.py:99`
  - Execute Phase 6a: Vending.

### Private helpers

- **`AccessImporter._leave_the_cards(self)`** - `models/importers/access_importer.py:49`
  - The operator left "Import Cards" unticked: say so, bring none.
- **`AccessImporter._import_access_groups(self)`** - `models/importers/access_importer.py:58`
  - Step 20: hr.rfid.access.group - TWO PASSES (inherited_ids M2M self-ref).
- **`AccessImporter._link_groups(self, model, source_records)`** - `models/importers/access_importer.py:142`
  - Pass 2, once every group is here: the groups they inherit and the departments.
  - effects: `with_context`
- **`AccessImporter._groups_that_went_with_the_option(self)`** - `models/importers/access_importer.py:172`
  - Tells a group a person removed here together with the option of its site.
- **`AccessImporter._of_groups_that_come(self, model, records)`** - `models/importers/access_importer.py:190`
  - The doors or people of access groups, without those of a group that was removed here: they are left out with it.
- **`AccessImporter._import_ag_door_rels(self)`** - `models/importers/access_importer.py:202`
  - Step 21: hr.rfid.access.group.door.rel - AG↔Door relations.
  - effects: `sudo`
- **`AccessImporter._door_of_group(self, permission)`** - `models/importers/access_importer.py:336`
  - touches: `hr.rfid.access.group`, `hr.rfid.door`
- **`AccessImporter._import_ag_employee_rels(self)`** - `models/importers/access_importer.py:343`
  - Step 22: hr.rfid.access.group.employee.rel - exact copy from source.
- **`AccessImporter._copy_ag_rels_verbatim(self, model, owner_column, refused)`** - `models/importers/access_importer.py:429`
  - Copy memberships the v19 model layer refuses to create (D41).
  - effects: `log_debug`, `log_warn`, `with_context`
- **`AccessImporter._import_ag_contact_rels(self)`** - `models/importers/access_importer.py:526`
  - Step 23: hr.rfid.access.group.contact.rel - exact copy from source.
- **`AccessImporter._import_cards(self)`** - `models/importers/access_importer.py:605`
  - Step 24: hr.rfid.card - with EXACT active state from source.
- **`AccessImporter._department_second_pass(self)`** - `models/importers/access_importer.py:734`
  - Step 25: hr.department SECOND PASS - update AG back-references.
- **`DoorRelFinisher._say_which_schedules_are_misread(self)`** - `models/importers/access_importer.py:848`
  - The controllers came before their groups, so none had what to say.
- **`AttendanceImporter._import_attendance(self)`** - `models/importers/attendance_importer.py:148`
  - Step 36: hr.attendance - Direct SQL batch.
  - effects: `log_error`
- **`AttendanceImporter._break_taken_there(rec)`** (`@staticmethod`) - `models/importers/attendance_importer.py:257`
  - The hours of a stay that the other system did not count as worked.
- **`AttendanceImporter._time_type_of(self, employee_id, time_types)`** - `models/importers/attendance_importer.py:273`
  - The time type an attendance of this person gets here: the one their company uses.
  - effects: `sudo`
  - touches: `hr.employee`
- **`AttendanceImporter._leave_out_stays_recorded_here(self, columns, rows, src_ids)`** - `models/importers/attendance_importer.py:286`
  - Leave out every stay core would refuse beside what is recorded here.
- **`AttendanceImporter._stays_recorded_here(self, people, pending)`** - `models/importers/attendance_importer.py:353`
  - {person: [(check-in, check-out)]} of what this system holds near them.
  - effects: `sql`
  - touches: `hr.attendance`, `hr.time.rule`
- **`AttendanceImporter._companies_of(self, people)`** - `models/importers/attendance_importer.py:402`
  - {person: company} here, read once for a page.
  - effects: `sql`
- **`AttendanceImporter._remember_left_out(self, page_ids, same, differs)`** - `models/importers/attendance_importer.py:408`
  - Put a landed page's verdicts into the transfer's running totals.
- **`AttendanceImporter._differs_note(self)`** - `models/importers/attendance_importer.py:426`
  - The protocol's word on the stays left out, over the whole transfer.
- **`AttendanceImporter._person_tz(employee)`** (`@staticmethod`) - `models/importers/attendance_importer.py:458`
  - The zone core cuts this person's days and weeks in for the time rules (hr_time_rule_source_mixin.py, _collect_time_rule_outputs).
  - effects: `sudo`
- **`AttendanceImporter._attendance_date(self, employee_id, check_in, zones)`** - `models/importers/attendance_importer.py:463`
  - The date core gives an attendance that began at this moment.
  - touches: `hr.employee`
- **`AttendanceImporter._settle_attendance_figures(self)`** - `models/importers/attendance_importer.py:484`
  - Give the transferred attendance the figures the ORM would have.
- **`AttendanceImporter._settle_people(self)`** - `models/importers/attendance_importer.py:512`
  - Work through the people whose figures do not hold, as time allows.
  - effects: `log_info`, `with_context`
  - touches: `hr.attendance`, `hr.employee`
- **`AttendanceImporter._next_person_to_settle(self, after)`** - `models/importers/attendance_importer.py:544`
  - The next person of this transfer whose figures do not hold.
  - effects: `sql`
- **`AttendanceImporter._settle_person(self, Attendance, employee)`** - `models/importers/attendance_importer.py:575`
  - Put one person's figures right. False when their rows are busy.
  - effects: `log_warn`
- **`AttendanceImporter._figures_to_settle(self, employee)`** - `models/importers/attendance_importer.py:625`
  - This person's rows without worked hours, split by their cure.
  - effects: `sql`, `with_context`
- **`AttendanceImporter._note_unfigured(self, employee, rows, exc)`** - `models/importers/attendance_importer.py:667`
  - Remember, with the cursors, whose figures could not be worked out.
- **`AttendanceImporter._figures_result(self, duration)`** - `models/importers/attendance_importer.py:690`
  - The protocol line for the hours worked, over the whole transfer.
- **`AttendanceImporter._name_unfigured(self, failed)`** - `models/importers/attendance_importer.py:708`
  - Who, from which day, and what the system said - the first few.
- **`AttendanceImporter._drop_days_already_summed_here(self, columns, rows, src_ids)`** - `models/importers/attendance_importer.py:724`
  - Leave out the days this system has already summed up itself.
  - effects: `sudo`
  - touches: `hr.attendance.extra`
- **`AttendanceImporter._note_hourly_cost(self, source_ids)`** - `models/importers/attendance_importer.py:791`
  - The rate and the cost of the days that have just come.
  - effects: `sudo`
  - touches: `hr.attendance.extra`
- **`AttendanceImporter._import_attendance_extra(self)`** - `models/importers/attendance_importer.py:806`
  - Step 37: hr.attendance.extra - Direct SQL batch.
  - effects: `log_error`
- **`_SourceFields.__init__(self, *args)`** - `models/importers/base_importer.py:117`
  - calls `super()`
- **`_SourceFields.__contains__(self, name)`** - `models/importers/base_importer.py:121`
  - calls `super()`
- **`BaseImporter.__init__(self, env, source_url, source_db, source_uid, source_password, company_map, options, source_slug=None)`** - `models/importers/base_importer.py:135`
- **`BaseImporter._search_read(self, model, domain, fields, order='id asc', limit=0, include_archived=True)`** - `models/importers/base_importer.py:212`
  - Read records from source via XML-RPC, as ``search`` + ``read``.
- **`BaseImporter._search_dropping_refused_filters(self, model, domain, search_kwargs)`** - `models/importers/base_importer.py:273`
  - Search, and when the source refuses a FIELD used in the filter, drop that filter - never the whole step.
  - effects: `log_warn`
- **`BaseImporter._domain_fields(domain)`** (`@staticmethod`) - `models/importers/base_importer.py:326`
  - Field names a domain filters by, dotted paths by their first hop.
- **`BaseImporter._domain_without_fields(domain, fields_)`** (`@staticmethod`) - `models/importers/base_importer.py:337`
  - The same domain minus every leaf on the given fields.
- **`BaseImporter._read_dropping_refused_fields(self, model, ids, fields, read_kwargs)`** - `models/importers/base_importer.py:358`
  - Read, and when the source refuses a FIELD, leave the field - never the records.
  - effects: `log_warn`
- **`BaseImporter._read_all(self, model, domain, fields, cursor_key, batch_size=1000)`** - `models/importers/base_importer.py:427`
  - ID-based pagination for large datasets.
  - effects: `log_info`
- **`BaseImporter._count_refreshed_as_matched(self, model, imported_count, linked_count)`** - `models/importers/base_importer.py:560`
  - Move the records that were here already from "brought" to "matched".
- **`BaseImporter._search_count(self, model, domain)`** - `models/importers/base_importer.py:726`
  - Count records in source (including archived - see SOURCE_READ_CONTEXT).
- **`BaseImporter._has_field(self, model, field_name)`** - `models/importers/base_importer.py:742`
  - Check if field exists in source model via fields_get().
- **`BaseImporter._has_stored_field(self, model, field_name)`** - `models/importers/base_importer.py:746`
  - Whether the source can actually READ that field back.
- **`BaseImporter._readable_fields(self, model, candidates)`** - `models/importers/base_importer.py:764`
  - The subset of ``candidates`` this source can actually hand over.
  - effects: `log_warn`
- **`BaseImporter._can_read_fields(self, model, fields)`** - `models/importers/base_importer.py:803`
  - Whether one row of ``model`` can be read with exactly these fields.
- **`BaseImporter._get_source_fields(self, model)`** - `models/importers/base_importer.py:821`
  - Get all source fields metadata (cached).
- **`BaseImporter._has_model(self, model)`** - `models/importers/base_importer.py:831`
  - Whether the source keeps that kind of data and lets us read it.
- **`BaseImporter._is_refused(self, model, fields)`** - `models/importers/base_importer.py:879`
  - Whether the source forbids this account to read those fields.
- **`BaseImporter._load_records(self, model_name, data_list)`** - `models/importers/base_importer.py:894`
  - Create by external ID, or refresh what that external ID already names.
  - effects: `with_context`
- **`BaseImporter._is_untouched(self, record, name)`** - `models/importers/base_importer.py:963`
  - Whether a value here is still what a new record starts with.
- **`BaseImporter._find_target(self, model, source_id)`** - `models/importers/base_importer.py:1036`
  - The record here that a record of the other system became.
- **`BaseImporter._count_already_here(self, data_list)`** - `models/importers/base_importer.py:1050`
  - How many of the records about to be loaded exist here already.
- **`BaseImporter._note_refreshed(self, model_name, already_here)`** - `models/importers/base_importer.py:1056`
  - Remember, for the step's protocol line, records that were loaded over themselves (_count_refreshed_as_matched).
- **`BaseImporter._try_load_records(self, model_name, data_list, note=True)`** - `models/importers/base_importer.py:1066`
  - Load records with savepoint - skip silently on failure.
  - effects: `log_warn`
- **`BaseImporter._try_load_records_quiet_env(self, model_env, data_list)`** - `models/importers/base_importer.py:1092`
  - _try_load_records on a caller-prepared environment.
  - effects: `log_warn`
- **`BaseImporter._direct_sql_insert(self, table, columns, rows, batch_size=5000)`** - `models/importers/base_importer.py:1112`
  - Direct SQL INSERT into target DB - bypass ORM.
- **`BaseImporter._match_by_external_id(self, model, source_ids)`** - `models/importers/base_importer.py:1172`
  - Map source records to the SAME records shipped with our modules.
  - effects: `log_warn`
- **`BaseImporter._shipped_on_both_sides(self, model, source_ids)`** - `models/importers/base_importer.py:1192`
  - _match_by_external_id for a step that has to say why it could not.
- **`BaseImporter._direct_sql_insert_tracked(self, table, columns, rows, model, source_ids, batch_size=5000)`** - `models/importers/base_importer.py:1308`
  - Idempotent bulk INSERT: SQL speed + ``ir.model.data`` external ID.
  - effects: `log_info`, `log_warn`, `raise:UserError`, `sql`
- **`BaseImporter._explain_refused_rows(self, table, columns, model, refused)`** - `models/importers/base_importer.py:1420`
  - Name the exact constraint behind every refused row, in the protocol.
  - effects: `log_warn`, `sql`
- **`BaseImporter._xml_id_name(self, model_prefix, source_id)`** - `models/importers/base_importer.py:1469`
  - Name part of the external ID (without the module prefix).
- **`BaseImporter._xml_id(self, model_prefix, source_id)`** - `models/importers/base_importer.py:1479`
  - Full XML ID for ir.model.data.
- **`BaseImporter._get_target_id(self, model, source_id)`** - `models/importers/base_importer.py:1486`
  - Get target ID from previously imported record.
- **`BaseImporter._set_target_id(self, model, source_id, target_id)`** - `models/importers/base_importer.py:1498`
  - Store source → target ID mapping.
- **`BaseImporter._require_target_id(self, model, source_id, context_msg='')`** - `models/importers/base_importer.py:1502`
  - Get target ID or raise error if not found (fail hard).
  - effects: `raise:UserError`
- **`BaseImporter._resolve_from_imd(self, model, source_id)`** - `models/importers/base_importer.py:1531`
  - The record here that an external ID of this source names, or False.
  - effects: `sudo`
  - touches: `ir.model.data`
- **`BaseImporter._source_company_named(self, company)`** - `models/importers/base_importer.py:1700`
  - The company of a record of the other system, as the operator knows it.
  - effects: `sudo`
  - touches: `res.company`
- **`BaseImporter._modules_left_out_named(self, rows)`** - `models/importers/base_importer.py:1713`
  - 'ID 228, serial 243585 (ESBC)' for each module left out by decision.
- **`BaseImporter._map_company(self, source_company_id)`** - `models/importers/base_importer.py:1721`
  - Map source company ID to target company ID.
- **`BaseImporter._company_domain(self)`** - `models/importers/base_importer.py:1731`
  - Return domain filter for source companies being imported.
- **`BaseImporter._target_columns(self, model)`** - `models/importers/base_importer.py:1738`
  - Real database columns of a target model.
- **`BaseImporter._scoped_domain(self, path='')`** - `models/importers/base_importer.py:1753`
  - Domain restricting a model to the companies in scope.
- **`BaseImporter._source_company_ids(self)`** - `models/importers/base_importer.py:1775`
  - Return list of source company IDs being imported.
- **`BaseImporter._m2o_id(value)`** (`@staticmethod`) - `models/importers/base_importer.py:1782`
  - Bare id of a Many2one value, whichever shape the read returned.
- **`BaseImporter._map_m2o(self, model, source_val)`** - `models/importers/base_importer.py:1796`
  - Map Many2one field: [id, name] or id → target_id or False.
- **`BaseImporter._map_m2m(self, model, source_ids, may_be_outside=False, note=True)`** - `models/importers/base_importer.py:1820`
  - Map Many2many field: [id1, id2, ...] → [(6, 0, [target_ids])].
- **`BaseImporter._common_fields(self, source_model, target_model)`** - `models/importers/base_importer.py:1861`
  - Get fields that exist in both source and target.
- **`BaseImporter._drain_links(self, name)`** - `models/importers/base_importer.py:1946`
  - The links noted under ``name`` since the last line: how many, and which records they point at.
- **`BaseImporter._drain_lost_links(self)`** - `models/importers/base_importer.py:1965`
  - What is to be said about the links lost since the last line.
- **`BaseImporter._drain_skip_summary(self)`** - `models/importers/base_importer.py:1989`
  - The reasons collected since the last line, as one sentence.
- **`BaseImporter._make_result(self, model, source_count, imported_count, linked_count=0, skipped_count=0, duration=0, status='done', error='', rejected_count=0, decided_count=0)`** - `models/importers/base_importer.py:2026`
  - One row of the import protocol.
- **`BaseImporter._log(self, msg, *args)`** - `models/importers/base_importer.py:2082`
  - Log a message.
  - effects: `log_info`
- **`CameraImporter._check_credentials_are_readable(self)`** - `models/importers/camera_importer.py:67`
  - Stop early if the other system will not hand over the passwords.
  - effects: `raise:UserError`
- **`CameraImporter._retarget_server_setup(setup_text, local_ip)`** (`@staticmethod`) - `models/importers/camera_importer.py:92`
  - The notification address, re-aimed at the server that now runs.
- **`CameraImporter._import_cameras(self)`** - `models/importers/camera_importer.py:116`
- **`CameraImporter._import_camera_readers(self)`** - `models/importers/camera_importer.py:175`
  - Readers bound to a camera rather than to a controller.
  - effects: `with_context`
- **`CameraImporter._import_camera_doors(self)`** - `models/importers/camera_importer.py:242`
  - Doors whose readers belong to a camera.
  - effects: `with_context`
- **`CameraImporter._link_camera_readers(self)`** - `models/importers/camera_importer.py:327`
  - The camera's own reader list - the field the event handler reads.
  - effects: `sudo`, `with_context`
  - touches: `hr.rfid.reader`
- **`CameraImporter._import_plate_links(self)`** - `models/importers/camera_importer.py:378`
  - Which plate sits in which bucket on which camera.
  - effects: `log_warn`
- **`CameraImporter._say_what_is_left_to_do(self)`** - `models/importers/camera_importer.py:438`
  - Tell the operator what the transfer deliberately did NOT do.
- **`ConsistencyImporter._same_shape_on_the_source(self, name)`** - `models/importers/consistency_importer.py:41`
  - effects: `log_warn`
- **`ConsistencyImporter._source_controllers_behind_archived_module(self)`** - `models/importers/consistency_importer.py:58`
- **`ConsistencyImporter._source_readers_without_door(self)`** - `models/importers/consistency_importer.py:66`
- **`ConsistencyImporter._name_them(self, offenders)`** - `models/importers/consistency_importer.py:131`
- **`ConsistencyImporter._target_companies(self)`** - `models/importers/consistency_importer.py:139`
- **`ConsistencyImporter._cameras_without_reader_list(self)`** - `models/importers/consistency_importer.py:144`
  - The event handler reads the camera's OWN reader list; readers merely pointing at the camera do not count. Empty list = every recognition dropped - the live defect this phase was born from.
  - effects: `with_context`
  - touches: `cctv.camera`
- **`ConsistencyImporter._controllers_behind_archived_module(self)`** - `models/importers/consistency_importer.py:158`
  - An archived module hides everything under it from every dotted company scope (an EXISTS never matches through it) - the equipment looks gone while it is merely veiled. Measured on a live source: one door, four readers…
  - effects: `with_context`
  - touches: `hr.rfid.ctrl`
- **`ConsistencyImporter._doors_off_the_chain(self)`** - `models/importers/consistency_importer.py:175`
  - A door reaches a company through its controller's module - or, with cameras installed, through a camera. One with neither is unattributable: invisible to scopes, unfixable from the UI.
  - effects: `with_context`
  - touches: `hr.rfid.door`
- **`ConsistencyImporter._readers_without_door(self)`** - `models/importers/consistency_importer.py:187`
  - A reader records passages through its door; without one its events have nowhere to belong. ``door_id`` is computed, not stored - the walk is in Python, over the readers reachable through either chain.
  - effects: `with_context`
  - touches: `hr.rfid.reader`
- **`ConsistencyImporter._chain_company_mismatch(self)`** - `models/importers/consistency_importer.py:202`
  - Every link of module -> controller -> door must stay inside ONE company; a mixed chain shows different equipment to different people and record rules quietly hide the mismatch itself.
  - effects: `with_context`
  - touches: `hr.rfid.door`
- **`ConsistencyImporter._cards_with_foreign_owner(self)`** - `models/importers/consistency_importer.py:222`
  - A card of one company held by a person of another crosses the record rules: the card works, but the people managing that company cannot see why.
  - effects: `with_context`
  - touches: `hr.rfid.card`
- **`ConsistencyImporter._doors_without_readers(self)`** - `models/importers/consistency_importer.py:241`
  - A door nobody reads for cannot grant or refuse anyone.
  - effects: `with_context`
  - touches: `hr.rfid.door`
- **`ConsistencyImporter._readers_without_owner(self)`** - `models/importers/consistency_importer.py:249`
  - Every reader hangs off a controller or (with cameras installed) a camera; one with neither answers to nothing and its events can never be attributed.
  - effects: `with_context`
  - touches: `hr.rfid.reader`
- **`ConsistencyImporter._cards_without_owner(self)`** - `models/importers/consistency_importer.py:261`
  - A card with no employee and no contact opens doors for nobody - and can never be blocked through a person either.
  - effects: `with_context`
  - touches: `hr.rfid.card`
- **`ConsistencyImporter._door_rels_cross_company(self)`** - `models/importers/consistency_importer.py:270`
  - An access group granting a door of ANOTHER company is a leak the record rules will later hide from the very people managing it.
  - touches: `hr.rfid.access.group.door.rel`
- **`CoreImporter._import_card_types(self)`** - `models/importers/core_importer.py:99`
  - Step 1: hr.rfid.card.type - match by name.
- **`CoreImporter._import_employee_categories(self)`** - `models/importers/core_importer.py:149`
  - Step 2: hr.employee.category - match by name.
- **`CoreImporter._import_departments(self)`** - `models/importers/core_importer.py:188`
  - Step 3: hr.department - TWO PASSES (parent_id self-ref).
  - effects: `with_context`
- **`CoreImporter._department_tolerances(self)`** - `models/importers/core_importer.py:282`
  - The tolerance fields of a department that both systems keep.
- **`CoreImporter._tolerances_of(rec)`** (`@staticmethod`) - `models/importers/core_importer.py:290`
  - Zero is an answer: a department that forgives nothing.
- **`CoreImporter._import_workcodes(self)`** - `models/importers/core_importer.py:294`
  - Step 4: hr.rfid.workcode - filtered by company.
- **`CoreImporter._import_time_schedules(self)`** - `models/importers/core_importer.py:345`
  - Step 5: hr.rfid.time.schedule - match by number + company.
  - effects: `with_context`
- **`CoreImporter._import_alarm_groups(self)`** - `models/importers/core_importer.py:431`
  - Step 8: hr.rfid.ctrl.alarm.group - TWO PASSES (parent_id self-ref).
  - effects: `with_context`
- **`CoreImporter._import_emergency_groups(self)`** - `models/importers/core_importer.py:486`
  - Step 9: hr.rfid.ctrl.emergency.group - company-level.
- **`CoreImporter._import_webstacks(self)`** - `models/importers/core_importer.py:525`
  - Step 10: hr.rfid.webstack - filtered by company.
- **`CoreImporter._import_controllers(self)`** - `models/importers/core_importer.py:614`
  - Step 11: hr.rfid.ctrl - filtered by webstack.
  - effects: `with_context`
  - touches: `hr.rfid.ctrl`
- **`CoreImporter._import_doors(self)`** - `models/importers/core_importer.py:713`
  - Step 12: hr.rfid.door - filtered by ctrl→ws→company chain.
  - effects: `with_context`
- **`CoreImporter._import_readers(self)`** - `models/importers/core_importer.py:790`
  - Step 13: hr.rfid.reader - filtered by ctrl.
  - effects: `with_context`
- **`CoreImporter._import_input_masks(self)`** - `models/importers/core_importer.py:862`
  - Step 14: hr.rfid.ctrl.input.mask - per controller.
- **`CoreImporter._import_output_ts(self)`** - `models/importers/core_importer.py:912`
  - Step 15: hr.rfid.ctrl.output.ts - per controller.
- **`CoreImporter._import_alarms(self)`** - `models/importers/core_importer.py:964`
  - Step 16: hr.rfid.ctrl.alarm - depends on ctrl + door + alarm_group.
- **`CoreImporter._import_th_sensors(self)`** - `models/importers/core_importer.py:1031`
  - Step 17: hr.rfid.ctrl.th - depends on ctrl + door.
- **`CoreImporter._import_zones(self)`** - `models/importers/core_importer.py:1092`
  - Step 18: hr.rfid.zone - M2M: door_ids, departments, categories, employees, contacts.
- **`CoreImporter._carry_forgotten_badge_settings(self, source_zones)`** - `models/importers/core_importer.py:1177`
  - What the OLD zones said about forgotten badges, said here properly.
  - effects: `log_info`
  - touches: `res.company`
- **`CoreImporter._import_notifications(self)`** - `models/importers/core_importer.py:1225`
  - Step 19: hr.rfid.notification - owned by its zone.
- **`CoreImporter._put_beside(self, xml_id, vals, notification, told_before, side, event)`** - `models/importers/core_importer.py:1326`
  - A second notification beside this one, as the update of hr_rfid makes, which tells the same people of ``event``. A later transfer brings it up to date together with the first.
  - effects: `log_warn`, `sudo`
  - touches: `ir.model.data`
- **`CoreImporter._leave_the_second_one_to_the_other_system(self, source_id, notification)`** - `models/importers/core_importer.py:1356`
  - The other system was updated since the last transfer: it has made its own second notifications, and they come as all others. The one made beside this one goes, or the same people would be told twice.
- **`CoreImporter._remove_the_second_ones(self, source_id, but=())`** - `models/importers/core_importer.py:1371`
- **`CoreImporter._names_from_the_transfer(self, notification)`** - `models/importers/core_importer.py:1377`
- **`CoreImporter._who_is_told(self, notification)`** - `models/importers/core_importer.py:1381`
- **`CoreImporter._telling_of(self, told, side, event)`** - `models/importers/core_importer.py:1386`
  - The notifications of ``event`` alone that tell the same people.
- **`IoTableImporter._ask(self, ctrl, question)`** - `models/importers/core_importer.py:1488`
  - One unreachable controller must not stop the others. The step can simply be run again once it is back.
  - effects: `log_warn`
- **`EventImporter._event_date_domain(self, field='event_time')`** - `models/importers/event_importer.py:76`
  - Build date filter domain for events.
- **`EventImporter._read_both_legs(self, model, module_domain, fields_to_read, cursor_prefix, date_field='event_time')`** - `models/importers/event_importer.py:80`
  - Two plain reads - one per attribution leg - merged by id.
- **`EventImporter._with_camera_branch(self, model, domain)`** - `models/importers/event_importer.py:111`
  - Add the camera-side events to a controller-scoped domain.
- **`EventImporter._camera_event_fields(self, model, source_fields, target_fields)`** - `models/importers/event_importer.py:125`
  - The camera columns worth carrying over, when both sides have them.
- **`EventImporter._camera_expected(self, model, date_domain=None)`** - `models/importers/event_importer.py:136`
  - How many camera events the source holds for this run's scope.
- **`EventImporter._report_camera_events(self, model, camera_rows, expected, wanted=True)`** - `models/importers/event_importer.py:156`
  - Say in the protocol how the camera events fared, against ``expected``.
- **`EventImporter._import_user_events(self)`** - `models/importers/event_importer.py:218`
  - Step 26: hr.rfid.event.user - Direct SQL batch.
  - effects: `log_error`, `log_warn`
- **`EventImporter._plain_event_value(rec, col)`** (`@staticmethod`) - `models/importers/event_importer.py:388`
  - A value of an event that is not a link, as the database takes it.
- **`EventImporter._completed_events_note(self, count)`** - `models/importers/event_importer.py:400`
- **`EventImporter._complete_user_events(self, columns, rows, src_ids, batch_size=5000)`** - `models/importers/event_importer.py:407`
  - Direction and controller number of events that are here without them.
  - effects: `sql`
- **`EventImporter._import_system_events(self)`** - `models/importers/event_importer.py:455`
  - Step 27: hr.rfid.event.system - Direct SQL batch.
  - effects: `log_error`
- **`EventImporter._import_th_logs(self)`** - `models/importers/event_importer.py:620`
  - Step 28: hr.rfid.ctrl.th.log - Direct SQL batch.
  - effects: `log_error`
- **`AsApprovedThere.__init__(self)`** - `models/importers/leave_importer.py:50`
- **`LeaveImporter._needs_balance(value)`** (`@staticmethod`) - `models/importers/leave_importer.py:145`
  - The older system's word for it, as the yes/no box here.
  - effects: `log_warn`
- **`LeaveImporter._who_approves(self, rec, field)`** - `models/importers/leave_importer.py:163`
  - The other system's word for who approves, in this system's words.
  - effects: `raise:UserError`
- **`LeaveImporter._approvers(self, rec, fields_to_read, approver_fields)`** - `models/importers/leave_importer.py:181`
  - Who approved over there, as employees here.
- **`LeaveImporter._as_counted_there(self, leave, rec, as_approved_there)`** - `models/importers/leave_importer.py:202`
  - Give an approved absence the days and hours it has over there.
  - effects: `log_warn`
- **`LeaveImporter._leave_env(self, model, as_approved_there=None)`** - `models/importers/leave_importer.py:247`
  - The model, entered the way core imports leaves - quietly.
  - effects: `with_context`
- **`LeaveImporter._whose_type(self, rec, countries, with_kinds)`** - `models/importers/leave_importer.py:272`
  - The country a kind of leave is offered in here.
  - effects: `sudo`
  - touches: `res.company`
- **`LeaveImporter._said_of_who_is_offered(self, came, with_kinds)`** - `models/importers/leave_importer.py:307`
  - Where the kinds that came are offered to others than over there.
  - effects: `sudo`
  - touches: `res.company`
- **`LeaveImporter._asked_as_here(self, rec, leave_type, employee)`** - `models/importers/leave_importer.py:363`
  - How much of the day an absence takes, asked the way this system asks.
- **`LeaveImporter._hour_of(moment, day, zone)`** (`@staticmethod`) - `models/importers/leave_importer.py:395`
  - The hour of that day at a moment, between 0 and 24 (its midnight).
- **`LeaveImporter._import_leave_types(self)`** - `models/importers/leave_importer.py:402`
  - Step 2c-1: hr.leave.type, which are time types here.
- **`LeaveImporter._import_allocations(self)`** - `models/importers/leave_importer.py:535`
  - Step 2c-2: hr.leave.allocation - approved balances only.
- **`LeaveImporter._approve_as_there(self, allocation)`** - `models/importers/leave_importer.py:647`
  - Approve a balance that is approved over there.
  - effects: `log_warn`, `with_context`
- **`LeaveImporter._approvers_not_here_note(self, count)`** - `models/importers/leave_importer.py:665`
- **`LeaveImporter._import_leaves(self)`** - `models/importers/leave_importer.py:674`
  - Step 2c-3: hr.leave - the absences, in their real states.
  - effects: `sudo`
  - touches: `hr.employee`
- **`PeopleImporter._contacts_this_tenant_uses(self, co_domain)`** - `models/importers/people_importer.py:98`
  - Ids of the contacts this tenant's cards and access groups refer to.
- **`PeopleImporter._import_partners(self)`** - `models/importers/people_importer.py:119`
  - Step 5: res.partner - scope depends on user choice.
- **`PeopleImporter._link_partner_parents(self, model, domain)`** - `models/importers/people_importer.py:252`
  - Attach every imported contact to its parent contact.
  - effects: `log_warn`, `with_context`
- **`PeopleImporter._resolve_country(self, source_country)`** - `models/importers/people_importer.py:276`
  - ID на държавата в целта, по ISO код от external ID-то на източника.
  - effects: `log_warn`
- **`PeopleImporter._import_users(self)`** - `models/importers/people_importer.py:306`
  - Step 6: res.users - optional, recognised by external ID only.
  - effects: `log_warn`, `with_context`
- **`PeopleImporter._first_people(self, names)`** - `models/importers/people_importer.py:451`
- **`PeopleImporter._what_users_still_need(self, source_records, groups)`** - `models/importers/people_importer.py:454`
  - What an administrator here has to give the brought users by hand.
  - effects: `sql`
  - touches: `res.users`
- **`PeopleImporter._admin_groups(self)`** (`@cached_property`) - `models/importers/people_importer.py:505`
  - The groups that make an administrator, as records.
  - touches: `res.groups`
- **`PeopleImporter._groups_to_transfer(self, source_records)`** - `models/importers/people_importer.py:510`
  - The groups of the source users, matched by external ID.
  - effects: `log_warn`
  - touches: `res.groups`
- **`PeopleImporter._groups_of(self, rec, groups)`** - `models/importers/people_importer.py:535`
  - The groups here that a user of the other system is to have.
  - touches: `res.groups`
- **`PeopleImporter._not_for_portal(self, wanted)`** - `models/importers/people_importer.py:542`
  - Groups that make an internal user: a portal one cannot hold them.
- **`PeopleImporter._groups_missing_here(self, rec, groups)`** - `models/importers/people_importer.py:547`
  - The groups over there that this user does not get here, by id there.
- **`PeopleImporter._names_of_groups(self, source_ids)`** - `models/importers/people_importer.py:555`
  - How the other system calls its groups; their numbers if it won't say.
  - effects: `log_warn`
- **`PeopleImporter._close_old_accounts(self)`** - `models/importers/people_importer.py:567`
  - The accounts earlier transfers made with one password for all.
  - effects: `sql`, `with_context`
  - touches: `res.users`
- **`PeopleImporter._accounts_brought(self)`** - `models/importers/people_importer.py:625`
  - The accounts here that came from the other system, archived too.
  - effects: `with_context`
  - touches: `res.users`
- **`PeopleImporter._import_jobs(self)`** - `models/importers/people_importer.py:630`
  - hr.job - the positions of the companies in scope.
  - effects: `with_context`
- **`PeopleImporter._here_by_source_id(self, model, records)`** - `models/importers/people_importer.py:689`
  - [(source record, record here)] of those that are here.
- **`PeopleImporter._write_links(self, record, vals)`** - `models/importers/people_importer.py:700`
  - One record's links, on their own: a refusal costs only them.
  - effects: `with_context`
- **`PeopleImporter._accepted(self, record, vals, write)`** - `models/importers/people_importer.py:705`
  - Whether this system took the values; why not is noted for the protocol.
  - effects: `log_warn`
- **`PeopleImporter._describe_departure(self, employee, vals)`** - `models/importers/people_importer.py:717`
  - Write down that somebody who has left here too has left, and when.
  - effects: `with_context`
  - touches: `hr.employee.departure`
- **`PeopleImporter._place_employees(self)`** - `models/importers/people_importer.py:760`
  - The user and the department of everybody who has none here.
- **`PeopleImporter._note_not_here(self, model, records, pairs)`** - `models/importers/people_importer.py:832`
  - Records of the other system a step had to pass over, as reasons.
- **`PeopleImporter._set_department_managers(self)`** - `models/importers/people_importer.py:843`
  - The manager of every department that has none here.
- **`PeopleImporter._link_employees(self)`** - `models/importers/people_importer.py:868`
  - Job, manager, coach and approver of everybody - what is empty here.
- **`PeopleImporter._bring_departures(self)`** - `models/importers/people_importer.py:928`
  - Why and when somebody left - who has left here too, and has none.
- **`PeopleImporter._departure_reason_of_14(self, employee, choice)`** - `models/importers/people_importer.py:968`
- **`PeopleImporter._departure_reasons(self, records)`** - `models/importers/people_importer.py:977`
  - {reason there: reason here}; the ones somebody added are made here.
- **`PeopleImporter._find_user(self, source_val)`** - `models/importers/people_importer.py:997`
  - The user here, None when left out by choice, False when not here.
- **`PeopleImporter._claimed_users(self)`** (`@cached_property`) - `models/importers/people_importer.py:1002`
  - Users who already are somebody here: one user, one person.
  - effects: `with_context`
  - touches: `hr.employee`
- **`PeopleImporter._employees_domain(self)`** (`@cached_property`) - `models/importers/people_importer.py:1012`
  - Which employees of the other system come, or None when nobody does.
- **`PeopleImporter._import_employees(self)`** - `models/importers/people_importer.py:1025`
  - Step 7: hr.employee - scope depends on user choice.
- **`_target_available(env, requirement)`** - `models/importers/phase.py:16`
  - Whether this system can receive that kind of data.
- **`PhaseImporter.__init__(self, base)`** - `models/importers/phase.py:75`
- **`_skip_reason(env, cls, options, source_modules)`** - `models/importers/phase.py:140`
  - Why this phase will not run, in words the operator can act on.
- **`ReconcileImporter.__init__(self, base)`** - `models/importers/reconcile_importer.py:167`
  - calls `super()`
- **`ReconcileImporter._ticked(self, option)`** - `models/importers/reconcile_importer.py:201`
  - Whether the operator asked this transfer to bring what ``option`` carries.
- **`ReconcileImporter._carried(self, model)`** - `models/importers/reconcile_importer.py:213`
  - Whether this transfer was asked to bring that kind.
- **`ReconcileImporter._reconcile(self, model, path, label, start, extra=())`** - `models/importers/reconcile_importer.py:221`
  - One protocol line for one kind: its numbers there and here.
- **`ReconcileImporter._skipped_by_decision(self, model)`** - `models/importers/reconcile_importer.py:310`
  - Source ids of ``model`` the operator chose not to bring over.
- **`ReconcileImporter._left_out_by_decision(self, model, path, source_company, extra)`** - `models/importers/reconcile_importer.py:321`
  - How many of that tenant's records stayed over there by decision.
- **`ReconcileImporter._left_out_note(self, model, label, count)`** - `models/importers/reconcile_importer.py:342`
  - The protocol's sentence for what was left out by decision.
- **`ReconcileImporter._explained_by_owners(self, model, path, source_company, extra, gap)`** - `models/importers/reconcile_importer.py:358`
  - How much of a tenant's gap the records of owners not here explain.
- **`ReconcileImporter._verdict(self, label, carried, owners, found, unplaced_total)`** - `models/importers/reconcile_importer.py:377`
  - The line's status and the sentences that explain it.
- **`ReconcileImporter._kept_here_on_purpose(self, model, target_company)`** - `models/importers/reconcile_importer.py:437`
  - Records of that tenant the transfer left out because this system has its own.
- **`ReconcileImporter._attendance_verdicts(self)`** - `models/importers/reconcile_importer.py:456`
  - What the attendance step decided, as far as this check can know it.
- **`ReconcileImporter._as_far_back_as_carried(self, model)`** - `models/importers/reconcile_importer.py:475`
  - The date limits the steps themselves read events with.
- **`ReconcileImporter._older_than_carried(self, model, path, extra)`** - `models/importers/reconcile_importer.py:491`
  - How many records of the tenants compared lie before those dates.
- **`ReconcileImporter._count_on_the_source(self, model, path, source_company, extra=())`** - `models/importers/reconcile_importer.py:512`
  - How many the OTHER system holds for that tenant.
  - effects: `log_warn`
- **`ReconcileImporter._count_that_arrived(self, model, path, source_company, target_company)`** - `models/importers/reconcile_importer.py:530`
  - How many of that tenant's records are HERE, by transfer identity.
  - effects: `log_warn`, `with_context`
- **`ReconcileImporter._owned_by_owners_not_here(self, model, path, source_company, extra)`** - `models/importers/reconcile_importer.py:554`
  - How many of that tenant's records over there belong to an owner that is not here, of a kind this transfer did not carry. ``None`` when it cannot be told.
- **`ReconcileImporter._owners_here_of(self, owner)`** - `models/importers/reconcile_importer.py:586`
  - The other system's ids of that owner kind still here, read once a phase.
- **`ReconcileImporter._source_ids_here(self, model)`** - `models/importers/reconcile_importer.py:592`
  - The other system's ids of that kind that this system still holds.
  - effects: `log_warn`, `sudo`
- **`ReconcileImporter._name_them(self, rows)`** - `models/importers/reconcile_importer.py:618`
  - touches: `res.company`
- **`ServiceImporter._import_service_tags(self)`** - `models/importers/service_importer.py:41`
  - Step 38: rfid.service.tags - ORM create.
- **`ServiceImporter._import_services(self)`** - `models/importers/service_importer.py:90`
  - Step 39: rfid.service - depends on AG, zone, partner, card_type, tags.
  - effects: `log_warn`
- **`ServiceImporter._resolve_template_by_xmlid(self, source_val, model)`** - `models/importers/service_importer.py:192`
  - The template here with the external ID of the one there.
  - effects: `log_warn`
- **`ServiceImporter._import_service_sales(self)`** - `models/importers/service_importer.py:227`
  - Step 40: rfid.service.sale - Direct SQL batch.
  - effects: `log_error`
- **`_DoorsWouldChange.__init__(self, groups)`** - `models/importers/site_importer.py:47`
  - calls `super()`
- **`SitePhase._try(self, sites, change, groups=None)`** - `models/importers/site_importer.py:80`
  - Make a change of the sites, unless people get or lose a door by it.
  - effects: `log_warn`, `with_context`
- **`SitePhase._doors_by_group(self, groups)`** - `models/importers/site_importer.py:112`
  - {id of an access group: the ids of its doors}, as the database has them.
  - effects: `sudo`
  - touches: `hr.rfid.access.group.door.rel`
- **`SitePhase._give_sites(self, model, records, linked, last_look=False)`** - `models/importers/site_importer.py:120`
  - Put the records on their site, where nobody has decided otherwise.
  - effects: `with_context`
- **`SitePhase._linked_result(self, label, linked, start)`** - `models/importers/site_importer.py:178`
  - The protocol line of _give_sites.
- **`SiteImporter._check_operator_may_write_sites(self)`** - `models/importers/site_importer.py:235`
  - Fail with an explanation rather than an access traceback.
  - effects: `raise:UserError`
- **`SiteImporter._parent_first(records)`** (`@staticmethod`) - `models/importers/site_importer.py:255`
  - Sites ordered so that a parent always precedes its children.
- **`SiteImporter._import_sites(self)`** - `models/importers/site_importer.py:276`
- **`SiteImporter._create_site(self, source_id, vals)`** - `models/importers/site_importer.py:333`
  - :return: why the site was not created, '' when it was
- **`SiteImporter._link_sites_to_hardware(self)`** - `models/importers/site_importer.py:350`
  - Fill site_id on the equipment that was imported before the sites.
- **`SiteImporter._link_sites_to_partners(self)`** - `models/importers/site_importer.py:368`
  - Give the contacts back the sites they belong to.
  - effects: `with_context`
- **`SiteGroupImporter._put_the_waiting_doors(self)`** - `models/importers/site_importer.py:425`
  - The doors SiteImporter could not put on their site yet.
- **`SiteGroupImporter._give_back_the_groups(self)`** - `models/importers/site_importer.py:441`
  - The option on, and the group that came with the people as its own.
  - effects: `with_context`
- **`SiteGroupImporter._switch_on(site, groups)`** (`@staticmethod`) - `models/importers/site_importer.py:504`
- **`SiteGroupImporter._groups_made_by_sites(self)`** - `models/importers/site_importer.py:508`
  - {source id of a site: the groups it made there, by their id here}.
- **`SiteGroupImporter._what_a_person_does(self, problems, stays_off)`** - `models/importers/site_importer.py:521`
  - What the line says: which sites, and how to go on with them.
- **`VendingImporter._import_products(self)`** - `models/importers/vending_importer.py:110`
  - Step 29: product.template - match by default_code, fallback name.
- **`VendingImporter._import_vending_rows(self)`** - `models/importers/vending_importer.py:186`
  - Step 30: hr.rfid.ctrl.vending.row - depends on ctrl + product.
  - effects: `sudo`
- **`VendingImporter._import_vending_settings(self)`** - `models/importers/vending_importer.py:255`
  - Step 31: hr.rfid.ctrl.vending.settings - depends on ctrl.
- **`VendingImporter._price_lists_left_behind(self)`** - `models/importers/vending_importer.py:299`
  - Which machines sell by a price list there. Price lists do not come.
- **`VendingImporter._import_auto_refill(self)`** - `models/importers/vending_importer.py:317`
  - Step 32: hr.rfid.vending.auto.refill - company-level.
- **`VendingImporter._import_vending_events(self)`** - `models/importers/vending_importer.py:379`
  - Step 33: hr.rfid.vending.event - Direct SQL batch (separate table).
  - effects: `log_error`
- **`VendingImporter._import_balance_history(self)`** - `models/importers/vending_importer.py:481`
  - Step 34: hr.rfid.vending.balance.history - Direct SQL batch.
  - effects: `log_error`
- **`VendingImporter._history_value(self, col, rec)`** - `models/importers/vending_importer.py:561`
  - One value of a line, as its column here takes it.
- **`VendingImporter._kind_of_line(self, rec)`** - `models/importers/vending_importer.py:577`
  - What a line of a system that does not keep the kind was.
- **`VendingImporter._complete_history_lines(self, columns, rows, source_ids)`** - `models/importers/vending_importer.py:591`
  - Lines an earlier transfer brought without their kind or whose money they moved get it now. What is known here stays, and so do the amounts.
  - effects: `sql`
- **`VendingImporter._link_reversals(self, source_records, kept_there)`** - `models/importers/vending_importer.py:628`
  - Which purchase each reversal gave back.
  - effects: `sql`
- **`VendingImporter._purchases_given_back(self, reversals)`** - `models/importers/vending_importer.py:661`
  - {reversal: purchase} of an older system, in its own ids. It is asked again, because the purchase may have come with an earlier pass.
- **`VendingImporter._update_employee_vending_fields(self)`** - `models/importers/vending_importer.py:683`
  - Step 35: the vending money and rules of the people.
  - touches: `hr.employee`
- **`VendingImporter._vending_value(self, name, value)`** - `models/importers/vending_importer.py:786`
  - A vending value as this system keeps it: nothing is a value too.
  - touches: `hr.employee`
- **`VendingImporter._follows_the_other_system(self, employee, name, brought)`** - `models/importers/vending_importer.py:793`
  - Whether nobody has changed a value here since a transfer.
- **`VendingImporter._vending_brought_before(self, source_ids)`** - `models/importers/vending_importer.py:805`
  - What the last transfer of this system brought to each person.
- **`VendingImporter._kept_vending_note(self, money, rules)`** - `models/importers/vending_importer.py:826`
  - Who keeps what they have here, with both amounts where it is money.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_rfid_odoo_import_run_list` | `hr.rfid.odoo.import.run` | - |  | `views/import_run_views.xml` |
| `hr_rfid_odoo_import_run_form` | `hr.rfid.odoo.import.run` | - |  | `views/import_run_views.xml` |
| `hr_rfid_odoo_import_wiz_form` | `hr.rfid.odoo.import.wiz` | - |  | `views/import_wizard_views.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.odoo.import.wiz`

- **Grant** to `base.group_system`: create, read, update, delete, all records (`access_hr_rfid_odoo_import_wiz`)

#### `hr.rfid.odoo.import.company.line`

- **Grant** to `base.group_system`: create, read, update, delete, all records (`access_hr_rfid_odoo_import_company_line`)

#### `hr.rfid.odoo.import.conflict`

- **Grant** to `base.group_system`: create, read, update, delete, all records (`access_hr_rfid_odoo_import_conflict`)

#### `hr.rfid.odoo.import.log`

- **Grant** to `base.group_system`: create, read, update, delete, all records (`access_hr_rfid_odoo_import_log`)

#### `hr.rfid.odoo.import.run`

- **Grant** to `base.group_system`: create, read, update, delete, all records (`access_hr_rfid_odoo_import_run`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Cron jobs

- **`ir_cron_import_run`** (RFID: continue data transfers) on `model_hr_rfid_odoo_import_run`, runs every 1 days, active=True

### Data records summary

- `hr.rfid.odoo.import.log`: 73 record(s)
- `ir.actions.act_window`: 2 record(s)
- `ir.cron`: 1 record(s)
- `hr.rfid.odoo.import.run`: 1 record(s)
- `mail.message`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (1): `static/tests/tours/transfer_gate_tour.js`



## Diagrams & Screenshots <a id='images'></a>
Visual assets shipped with the module.

<figure id='fig-static-description-icon-png'>

![Icon](static/description/icon.png)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`

<figure id='fig-static-description-icon-svg'>

![Icon](static/description/icon.svg)

<figcaption>Icon</figcaption>
</figure>

> Tags: `icon`


## FAQ & Troubleshooting <a id='faq'></a>

### Curated (docs/faq.md)

##### Transfer contract

What a caller and a reviewer can rely on. Written by hand; the sections around
it are generated from the code.

**Every long read is resumable, and that is enforced.** `BaseImporter._read_all`
takes a mandatory `cursor_key`, unique to the STEP (two steps reading the same
model through different domains must not share one). The key remembers where
the read got to, on the run record, so the next pass carries on; it is set to
`CURSOR_FINISHED` when the source is exhausted, and a finished read is not
repeated. A step that cannot name its cursor raises rather than silently
restarting from the beginning on every pass - which is what stalled a 6 176
person tenant at 1 001 people for good.

**A step reports the RUN, not the pass.** `BaseImporter.accumulated_result`
takes the same key as the cursor and adds this pass's slice to the running
totals, so a finished step whose last pass legitimately read nothing still
reports what the whole transfer moved.

**Rows, cursors and totals move together.** `progress_snapshot()` /
`restore_progress()` are taken around every step (`PhaseImporter.steps`) and
every phase (`run._run_one_phase`, and the synchronous path in the wizard): when
a savepoint takes the rows back, the reading position and the counts go back
with them, so the next pass does not skip records that never landed.

**A phase declares what it needs, and what it merely ASKS about.**
`REQUIRES_SOURCE` gates the phase; `PROBE_SOURCE` only adds module names to the
list the wizard asks the source about, for data that has its own switch. Both
feed `source_probe_modules()`, so no list is kept by hand.

**Field names are read from BOTH schemas, never assumed.** Each step intersects
its candidates with the source's `fields_get` and the target's columns, so a
name that exists in neither is dropped WITHOUT A WORD. Four such lists shipped
with names that existed in neither version - the controller's capacities
(`readers`, `time_schedules`), the daily roll-up's numbers, the vending profile
of a person, and a refill run's total - and each one cost real data on a live
cloud. When adding a field, check it against both sides.

**What the automation here already made is ADOPTED, not duplicated.**
Controllers, doors and readers by their device key; cameras by their chain; time
schedules by (company, slot). Every one of those exists before a transfer runs,
because this system creates them itself.

**The final check separates inherited from introduced.** Phase 9 asks the source
whether it has the same shape; equal numbers are reported as carried over
rather than as a fault of the transfer.

##### Attendance hours after a transfer

The attendance step writes `hr.attendance` rows with SQL for speed, so the
stored `worked_hours` is not computed and core's time rules (`hr.time.rule`) do not
run: none of it is computed by the insert itself. The one figure it does write, the record's
`date`, is core's own rule for it (`hr_attendance.py`, `_compute_date`: the check-in read in
`employee._get_tz()`), so a stay begun after midnight in Sofia carries that
morning's date as a record made by the doors would; rows an earlier transfer
dated by UTC get the right date when the step below works them out. A step of its own,
`AttendanceImporter._settle_attendance_figures()`, runs after it and puts them
right. It shows in the protocol as the line "Worked Hours".

- **When.** Only once the attendance read is finished, so a person's figures
  are worked out once over all of their rows. A fault in it cannot take back
  attendance that has already landed.
- **Whose.** The people this source brought across (found by their external
  IDs) into the companies of THIS transfer, and every attendance of theirs
  that has no worked hours, whatever its date. A new
  transfer over an earlier one therefore repairs the earlier one.
- **The break.** Odoo 19 and older take the lunch of the schedule out of the
  hours worked; Odoo 20 takes out only the `break_duration` written on the
  attendance. So the difference between the stay and the source's
  `worked_hours` is written there, and the day reads the hours it had.
- **How.** Core's time rules work out again every day in the range they are
  given: they cut the extra time from a stay into attendances of its own
  (`source_attendance_id`, `time_rule_id`), and an output made again loses its
  refusal. They also need the person's schedule, which core has only
  inside a version (`hr.employee._get_version_periods`): before the first
  version the whole day would be extra time. So the rows are cured two ways:
  - before the first version: `modified(['check_in', 'check_out'])` (the idiom
    core uses after its own raw updates) and nothing else;
  - inside a version: the same, then core's `_trigger_time_rules()`, as
    `create` does. It is handed one run of such rows at a time, cut at every
    row that has its hours and at every local week (MO-SU in the person's
    zone), so a correct day between them is never in its range. A day or week
    holding both kinds is worked out again as a whole, as core does on any
    edit of it.
- **Time.** Where it got to (`read_cursors['attendance:figures']`) and what it
  could not do (`step_totals['attendance:figures']`) travel with the cursors.
  A pass that runs out of time stops between people and the next pass carries
  on from there. A person whose rows another process is writing at that
  moment waits for the next pass: the step stops part-way, and
  `import_run._process_pass` returns to any phase that did not finish instead
  of ending the run without it.
- **When it cannot.** Each unit has its own savepoint. A unit that core's
  time rules refuse stays without figures, so the next transfer finds it
  again. The line turns "partial" and names the people, the first day (in the
  person's own zone) and what the system answered, with the advice to put
  those days right and run the transfer again. Only data errors (`UserError`,
  integrity and data errors from the database) are counted this way; anything
  else is a fault in the code and shows as a failed step.
- **No history entries.** The step runs with the import context
  (`tracking_disable`), so the transferred attendances get no tracking message.
- Customer case (12.10.2026): after a transfer more than half of the closed
  attendances read 0 hours worked.

Tests: `tests/test_transferred_attendance_has_hours.py`
(tags `rfid_odoo_import`, `rfid_import_attendance_hours`), and
`tests/test_background_run.py` for the return to an unfinished phase.

##### The phase registry

Phases are classes in `models/importers/`, each declaring what it needs:

| Attribute | Meaning |
|---|---|
| `PHASE_ID`, `NAME` | identity in the transfer log |
| `REQUIRES_SOURCE` | module names the SOURCE must have installed |
| `REQUIRES_TARGET` | model names, or `(model, field)` pairs, this system needs |
| `OPTION` / `OPTION_ANY` | key(s) in the options dict that switch it on |
| `WEIGHT` | share of the progress range |

`registry()` returns them in execution order; the order carries meaning and is
asserted by tests, not by comments. `phase_plan(env, options, source_modules)`
is a pure function returning `[(class, skip_reason_or_None)]` - no network, no
writes - which is what makes the gate testable without a source system.

`source_probe_modules()` derives the list of modules asked of the source from
the phases themselves. A list maintained anywhere else falls behind: that is
how the camera module went unqueried and the whole camera dataset was silently
left behind while the run reported success.

`_target_available` refuses abstract and transient models (they resolve in the
registry but own no table) and accepts a `(model, field)` pair, because a model
present under the same name may still lack the column a bulk insert will write.

###### Adding a phase

1. Subclass `PhaseImporter` in `models/importers/`, set the metadata, implement
   `run(wizard)` returning a list of `_make_result` dicts.
2. Add it to `build_registry()` in the position its dependencies require.
3. Add the option field to the wizard and to `_build_options`.

Nothing in the wizard needs to learn its name.

##### Background execution

`hr.rfid.odoo.import.run` is a permanent record; the wizard only fills it in
and triggers the scheduler. The work cannot happen in the HTTP request - it is
cut off at `limit_time_real` (120 s by default) - and the cron thread is NOT
exempt either: `limit_time_real_cron` only replaces the limit when positive,
and exceeding it restarts the server rather than just failing the job. Hence
`PASS_SECONDS`, a safety parameter rather than a tuning knob.

Each pass works through whole phases and commits between them via
`ir.cron._commit_progress`, which also reports how much is left so core
reschedules itself. Long reads stop between pages (`BaseImporter.time_is_up`)
and the phase is marked `partial` rather than done.

Resuming safely rests on two things:

- every write path goes through an external ID, so a repeated read creates
  nothing twice;
- `_map_m2o` falls back to `ir.model.data` when the in-memory map is empty,
  which it always is in a new process. Without that fallback every relation in
  every later pass resolves to nothing and is counted as skipped - a transfer
  that loses its data and reports success.

A run untouched for `STALLED_MINUTES` is closed automatically and its stored
credentials cleared. `_abandon_stalled_runs()` RETURNS what it closed and
`_cron_process` commits that before starting the next pass: a pass rolls the
transaction back when it fails, which would otherwise undo exactly the closures
that unblock the queue, leaving the same dead runs in the way on every wake-up.

##### Identity of a transferred record

**A record is recognised by its source id, carried in Odoo's own external-ID
metadata (`ir.model.data`) - never by name, serial, e-mail or card number.**
There is no separate register: the "ledger" of earlier versions was always
`ir.model.data`, and the word has been dropped because it named a thing that
does not exist.

| Piece | Where | Value |
|---|---|---|
| `EXTERNAL_ID_MODULE` | `models/importers/base_importer.py` | `'__import__'` - what core's own `BaseModel.load()` writes for imported rows |
| `EXTERNAL_ID_PREFIX` | same | `'rfid_import_'` |
| `_xml_id_name(model_prefix, source_id)` | `BaseImporter` | `rfid_import_{source_slug}_{model_prefix}_{source_id}` |
| `normalise_source_slug(value)` | module-level function | `-` and `.` to `_`; an external-ID name may not carry dots, so every producer and every reader must apply the SAME rule or a check answers about one spelling while the transfer writes another |

`source_slug` is the identity of the SOURCE SYSTEM. It defaults to the source
database name and is overridable on the wizard (`source_slug`, "Source
Identity") for the case that made it necessary: the same installation read from
two places - a restored backup for the bulk, then the live server for the
delta - must write ONE set of ids. Two names for one system means nothing
matches and everything arrives twice; measured on the o15 cloud, 298 937
duplicated events alone.

Helpers (renamed from the `*_ledger` names, same behaviour):

- `find_by_external_id(model, source_id, expect_text=None, text_field='name')` -
  the only identity lookup. `expect_text` is a SECOND check on the record
  already found by id: a mismatch is reported, never used to search elsewhere.
  `find_by_ledger` remains as a temporary alias for the camera, people and
  service importers, which have not been renamed yet.
- `prefetch_external_ids(model, source_ids)` - reads the durable half of the
  in-memory map back in one query. A new process starts with `id_map` empty, so
  without this every relation resolves to False and the row is counted as
  skipped while the protocol reads as a clean run.
- `link_existing`, `_bulk_insert_with_xmlid`, `_match_by_external_id` - all
  write or read the same names.

###### Links between people, users and vending money

- `PeopleImporter._place_employees` fills `user_id` and `department_id` of
  people who came earlier without them. The department is written on
  `version_id`, past `hr_rfid`'s `hr.employee.write`: a new department there
  gives its default access group and takes away the ones it does not allow.
- `PeopleImporter._link_employees` runs once the read of the employees is
  finished. Manager, coach and approver go in ONE write: given `parent_id`
  alone, core makes the manager coach and approver too. The department
  managers are written first, with `rfid_import_keep_managers` in the context,
  so `hr.department._update_employee_manager` moves nobody.
- `hr.job` is matched only by external ID. A job made here with the same name,
  company and department stops the one from the other system.
- Users are created without `password` (the column stays NULL). Groups whose
  `all_implied_ids` hold `base.group_erp_manager` or `base.group_system` are
  not transferred. The line of the step is read from the users as they are,
  so it stays true in a later pass or run. `share` over there makes a portal
  user here; groups that imply `base.group_user` are left out for them.
- `PeopleImporter._close_old_accounts` runs in every transfer, with or without
  the users: accounts with an external ID of this source whose password still
  verifies as `OLD_COMMON_PASSWORD` get `password = NULL`. The check is slow on
  purpose, so it is resumable by a cursor of its own.

- `PeopleImporter._bring_departures` makes the departure
  (`hr.employee.departure`) of who is archived here too and has none, already
  applied, so core's daily job leaves it alone. Core keeps a departure only
  with its day and its reason; without one of them the line of the step names
  the person. The reasons that ship with `hr` are matched by their external ID,
  the others are made here.

###### Settings that come with a record

- `SERVICE_SETTINGS`, `ROW_PRODUCTS`, `EMPLOYEE_DEPARTURE` name the fields; the
  test `test_a_record_comes_with_its_settings.py` fails for a name that exists
  on no model here, which the step itself would leave out in silence.
- Products come before the rows and the sales: those in the four slots of a row
  and those sold, archived ones included. A product of a company that is not
  part of the transfer is shared here, or the machine that sells it could not
  show it.
- Raw INSERTs do not fill stored related fields, so `department_id` of
  attendances, sales and balance entries is carried over. Rows brought by an
  earlier version are recognised by their external ID and stay without it.
- `AttendanceImporter._note_hourly_cost` has `hr_attendace_rfid_hr_hourly_cost`,
  when it is here, work out the rate and the cost of the days by its own rule:
  the rate that was in force on the day.

###### What a transfer remembers

`hr.rfid.odoo.import.run.brought_json` keeps `{kind: {source id: value}}` for
what a person may change here and the next transfer must leave alone. In code:
`brought(kind)` is what this transfer writes, `brought_before(kind)` merges the
runs of the same source, newest first. A run without the field was made by a
version that remembered nothing (`forgetful_transfers`); for those
`may_have_been_brought` compares the date of the external ID with the last
protocol line of the step, and in doubt what is here is a decision made here.

- `vending`: `{field: value}` per person, `null` for a person who arrived and
  whose vending has not come yet. A field is written when what is here equals
  what was brought; with `null`, when it is still the default of its field.
  With nothing known (`{}`) what differs stays and what is equal is remembered.
  Besides that, `made_here('hr.rfid.vending.balance.history', ...)` keeps the
  company balance of people with an entry no transfer brought.
- `site of <model>`: the id here of a record that got its site. Only a record
  without a site that never got one is given one. A record deleted here and
  brought again has another id and counts as new.
- `own group of hr.rfid.site`: the id here of a site whose option Make access
  group was given back; `false` for one that had another own group. Given back
  once and off now means switched off here. The group that went with it is left
  out (`leave_out`) with its doors and people.
- `hr.rfid.access.group.door.rel`: `[group, door]` here. The same pair without
  the permission means a person took the door out. Older runs do not say it, so
  after them such a door comes back.
- `left out`: records this run leaves out, applied again on every pass.

###### Sites and the doors of people

With Make access group on, `hr_rfid_site_manager` brings the group of a site
and of every site above it in line on each change of a door, a site or the
company of a module. `SitePhase._try` makes such a change in a savepoint,
compares the doors of those groups before and after, and undoes it when they
differ. A door that would open for more people waits for Phase 7d
(`SiteGroupImporter`), after all rights, the cameras' included; then it is
named. `CoreImporter` does not write the company of a module again when it is
the same, for the same reason.

###### What the other system refuses

- `fields_get` leaves out a field the account may not see, so it looks like a
  field that does not exist. `_SourceFields` remembers the names a step looked
  for in vain, and `find_what_was_refused` asks for each after the phase: fault
  code 4 is a refusal, anything else means the field is not there.
- `_has_model` keeps a refused model in `refused_models`. Both travel from pass
  to pass in `refused_json` and become lines of the summary (phase `fields`).
- A step that takes several passes keeps its reasons, lost links and extra
  counters in `step_totals` (`keep_notes`, `accumulate`), because every pass
  writes the line again.
- Only `REFUSALS` are written down as "this system did not take it". A busy row
  or a lost connection goes up and stops the step, which is then retried.

###### What a second run does

`_load_records` looks the external ID up first and WRITES to the record it
names, so a second run **refreshes from the source**. The `'noupdate': True`
carried in `data_list` is recorded on the metadata row but changes nothing
here: core honours it only when called with `update=True`
(`if not (update and d_noupdate)`), and this call does not. That is the owner's
decision, not an accident - so the wizard says it out loud before the start
(`_warn_about_refresh_on_rerun`), in three parts that are each true of the code:

- equipment and cards are written again (put back to the source's version);
- people, contacts, departments, staff tags, card types, access groups and
  sites are recognised and what they say here stays. Only what is still EMPTY
  is filled (`fill_what_is_empty`: a value is empty when it is unset or still
  the default of its field): `user_id`, `department_id`, `job_id`, `parent_id`, `coach_id`,
  `leave_manager_id` of an employee, `manager_id` of a department, its five
  `ignore_*` tolerances as ONE setting, the approver of an allocation,
  `in_or_out` / `ctrl_addr` of an event (an event with a
  `no_attendance_reason` was judged here and stays);
- a list the source keeps as a whole - an access group's DEPARTMENTS, the
  groups it inherits, the doors a reader serves - is written back whole, so an
  entry added here is taken out again. The DOORS of an access group are not
  such a list: they are permissions of their own, only ever added, and one
  taken out here stays out.

Regression tests for each clause:
`tests/test_second_run_changes_nothing.py`.

###### Recognising another system's records

`_warn_about_other_source_identity` asks the question the only way that can be
answered: for each identity a transfer started IN THIS DATABASE has read
(`hr.rfid.odoo.import.run` is the permanent account of that), is anything from
it still here (`_holds_records_from`, one `=like` per identity). It does NOT
sample what is already present - a sample answers with whichever rows it meets
first, so in a database that also holds a large import from another tool the
one name that matters can fall outside it. Reading a sample also cannot tell
this module's records from the Andromeda or old-cloud imports, which write the
same module with names of their own; asking "which systems have WE read" can.

Empty box + records from another identity = `danger`, which blocks the start.
Filling the box IS the decision, so it drops to `warning` and the transfer
proceeds.

##### Attendance brought over is never rebuilt

`models/hr_employee.py` implements `hr.employee._check_recalc_allowed` (the
hook declared in `hr_rfid`) and refuses when the requested window holds
attendance carrying this transfer's external ID.

- Detection is ONE query: the external IDs are used as a sub-select
  (`ir.model.data` has no link back to attendance), matched on
  `EXTERNAL_ID_NAME_PATTERN` = `rfid_import_%_hr_attendance_%` - the module
  alone would also match an ordinary spreadsheet import.
- The window comes from the rebuild itself (`_local_days_window`, in the
  person's own zone - `_local_tz`), so the two cannot drift; people are
  grouped by that zone to keep it to one query.
- The `ir.model.data` side is read `sudo()` (not readable by whoever runs a
  rebuild); the attendance side is read with the CALLER's rights, so the
  refusal is about exactly the records the rebuild would have deleted and no
  name from another company leaks into the message.
- Why refuse at all: the rebuild deletes the record together with its metadata
  row, so the next transfer no longer recognises the row it already brought
  over and adds it a second time. The message tells the operator to run the
  transfer again instead.

Tests: `tests/test_recalc_guard.py` - refused at the wizard button with nothing
queued, and a run driven through `_cron_process` ending `refused` with the
attendance AND its `ir.model.data` row untouched.

##### A stay already recorded here is kept

The attendance step inserts with SQL, past core's `hr.attendance._check_validity`
(`hr_attendance.py`), so before the insert
`AttendanceImporter._leave_out_stays_recorded_here` holds every row not yet
carried by this transfer (its source id has no external ID) to that rule:

- `refused_beside(start, stop, other_start, other_stop)` is core's check asked
  of the new stay AND of an open one at the moment it is closed: two open stays
  side by side; a stay beginning while another runs; another beginning inside a
  closed one. An open stay holds all the time from its check-in on - core
  accepts a closed stay begun after it, then refuses to close the open one (or,
  with the check bypassed, counts the time twice). The test asks core's own
  method, called directly, for every shape, and again after closing the open
  stay of the shape.
- The same stay to the second is asked first, before the rule: a stay that
  begins and ends at one moment collides with nothing, not even its twin.
- Compared with what is recorded here (`_stays_recorded_here`, one query per
  page, earliest first; a page with an open stay has no upper bound) and with
  the rows of the same read accepted before it, in source order.
- The same to the second: counted as already here (`linked`), under
  `SAME_HERE_KEY` as `{source id: company}`. Different: left out (`skipped`),
  under `DIFFERS_KEY` as `{source id: [person, company, check-in, check-out,
  check-in here, check-out here]}`. By source id, and every id of a page loses
  its earlier verdict first: a write that fails sends the read back to the
  start, and the page read again replaces what it said instead of saying it
  twice. The line is `partial`, names the first people with the first local
  day (`BaseImporter.first_few`), and
  `hr.rfid.odoo.import.run._protocol_stays_left_out` adds the whole list to the
  downloaded protocol, both times in the person's zone (`format_datetime`,
  `short`); the people are read as superuser (`people_by_id`), because the
  operator downloading it has one tenant selected.
- Both live in the step totals of `attendance:hr.attendance`, so they survive
  the passes and are undone with the rows. The reconciliation counts them as
  accounted for (`ReconcileImporter._kept_here_on_purpose`), not as lost; a
  transfer that carried no attendance takes them from the latest earlier
  transfer of the same system that did (`_attendance_verdicts`), since the
  check compares every kind whatever was ticked (see "The final check: a
  problem only in what was carried").
- Nothing links a left-out row to the record here, so every run checks again:
  a stay that collides today arrives on the run after the stay here is put
  right.

Customer case, 23.10.2026: a second transfer from an older copy of the other
system would have laid 11 116 stays over the ones rebuilt here from the door
events, 9 808 of them the same to the second. Rehearsed on a copy of that
database: 8 824 arrived (the three months the system had no attendance for),
9 808 counted as already here, 1 327 listed, no new overlap, and a second run
changed nothing.

##### The final check: a problem only in what was carried

`ReconcileImporter` (Phase 10) counts every kind of `RECONCILED` on both
sides, tenant by tenant, whatever was ticked. Each entry is `(model, path,
option[, extra domain])`; `option` is the operator's tick that asks for the
kind (`import_cards` for the cards, which come with the access step). `CARRIED_BY` maps model to option; the label the
operator reads is `KIND_LABELS[model]`, a lazy translation.

- Asked for = `_ticked(option)`: the option itself or the operator's raw tick
  in `options['ticked']`. The wizard (`_build_options`) folds a tick with
  module availability for vending, attendance, extra attendance and services,
  so the step switch is off when this system cannot take the data; the raw
  tick keeps such data, asked for and left behind, a problem.
- A kind not asked for: no difference - `done`; any difference, either way -
  `skipped` with a remark that it was not part of this transfer, both numbers
  per tenant. A check that breaks on such a kind is `skipped` too. None of it
  makes the run fail (owner's decision, 10.11.2026).
- A kind asked for and short: before calling it a loss, the check asks the
  other system how many of those records belong to an owner that is not here
  (`_owned_by_owners_not_here`). Owners are listed explicitly in `OWNED_BY`:
  the person of an attendance, daily summary, vending balance entry, absence,
  leave balance and staff membership of an access group; the contact of a
  contact membership; the person of a card, then - only for a card with no
  person - its contact. They are tried in the order the steps try them, and
  only owners whose kind was not asked for count (`OWNER_CARRIED_BY`: both
  come with People). The same tenant filter and extra domain as the main
  count apply. "Here" is the transfer's identity of the owner with a record
  still behind it, archived included (`_source_ids_here`; a ledger row whose
  record was deleted around the ORM does not count; a name that does not end
  in the source id makes the answer unknown).
  - those records fill the gap: a remark (`partial`), with their count;
  - the other system will not say (`None`): the whole gap stays a loss and the
    line says it was not told;
  - more of them than the gap: the two counts do not describe the same records
    and explain nothing - the whole gap stays a loss;
  - what is still short after them: `error`.
  When the owner's kind WAS asked for, nothing is excused: the owner's own line
  says who is missing.
- "Arrived" is read from the transfer's own identity rows by the exact prefix
  the steps write (`_identity_prefix`, model included): the identity of one
  source must not take in another's whose name continues it ("acme" and
  "acme_old").
- `KIND_LABELS` is a separate mapping on purpose: core's term extractor
  (`odoo/tools/babel/python_extractor.py`) keeps the last NAME it saw, so the
  `(` opening a tuple right after a `_lt(...)` or `env._(...)` call is read as
  one more call, and the tuple's model names went out for translation. The
  wizard's preview counts keep their labels in a mapping for the same reason.

Customer case, 10.11.2026: a second transfer of the attendance alone carried
8 824 stays and kept 1 327 recorded here, and was reported "stopped by a
problem" over people (209 there, 208 here), access and system events, daily
summaries and one stay of a person this system does not have. With the rule it
ends as finished, with those as remarks; a second run changes nothing.

The background worker writes the protocol in the language of the person who
started the transfer (`_in_starters_language`, used by `_cron_process`, its
failure path and `_abandon_stalled_runs`), not in the scheduler's - only when
that person has a language, as core does (`mail_activity.py:422-424`).

Tests: `tests/test_reconcile_with_the_source.py` (every rule above, each with
its negative twin, and the whole pass of an attendance-only transfer ending as
finished), `tests/test_a_stay_recorded_here_is_kept.py`,
`tests/test_background_run.py::test_the_protocol_is_written_in_the_language_of_who_started_it`.

##### Reference data vs migrated data

Records shipped with a module - card types being the case in point - exist on
both sides under the same external id. `_match_by_external_id` links them
instead of creating copies. Creating a second "License Plate" makes plate
numbers land on a type the card validation does not recognise as plates, and
every plate is then refused for "digits must be from 0 to 9", taking the camera
links with them.

##### Talking to hardware

`IMPORT_CONTEXT` carries `no_hardware_commands`, honoured by `hr_rfid` and, as
of 19.0.1.12.0, by `polimex_ip_cam`. The guard sits on `cctv.camera.command`
itself as well as on the callers, because `queue_send` registers a postcommit
hook and postcommit hooks survive a savepoint rollback - a rolled-back phase
would otherwise still have fired at the cameras.

Any new write in an importer must carry this context. The site phase originally
did not, and its access-group cascade reached live cameras through three
separate paths.


##### The identity a transfer files its records under

- **`_effective_source_identity(self)`** - decorators: -
  - `normalise_source_slug(source_slug or source_db)` - the name this transfer
    will file its records under. Everything that compares identities must go
    through it, or it compares one spelling with another.
- **`_identities_this_transfer_has_read(self)`** / **`_holds_records_from(self, identity)`** / **`_other_source_identities(self)`** - decorators: -
  - The other-source check, asked per identity rather than by sampling what is
    already here. See "Recognising another system's records".
- **`_warn_about_other_source_identity(self)`** / **`_warn_about_refresh_on_rerun(self)`** - decorators: -
  - The two warnings whose wording is load-bearing: the operator decides
    whether to start on the strength of them, so every clause has to be true of
    the code (and is covered by a behaviour test).

##### The transfer record (`hr.rfid.odoo.import.run`)

The permanent record of a transfer - the wizard is transient and would take the
job with it. It carries what the work needs to continue in another process:
the connection (`source_url`, `source_db`, `source_login`, `source_password`,
`source_uid`), the identity (`source_slug`), the operator's choices
(`options_json`, `company_map_json`, `resolution_json`), and the cursors
(`done_phases_json`, `read_cursors_json`, `current_phase`, `done_count`,
`total_count`). `state` is `queued` / `running` / `done` / `failed`; `log_ids`
is one line per phase, and a phase that stopped early is `partial` ("Partly"),
not `done`.

`hr_attendance_multi_rfid.hr.attendance.recalc.run` is deliberately the same
shape - one pattern for long jobs in this codebase, not two.

Key methods: `action_start`, `_cron_process` (one pass; closes stalled runs and
COMMITS that before starting a pass), `_process_pass`, `_run_one_phase`,
`_save_progress` (`ir.cron._commit_progress`), `_abandon_stalled_runs` (returns
what it closed; clears the stored credentials), `_finish_reporting_failures`.

##### What the constants mean

- **`EXTERNAL_ID_MODULE`** = `'__import__'` - the `ir.model.data` module every
  transferred record is registered under, the same one core's own
  `BaseModel.load()` writes.
- **`EXTERNAL_ID_PREFIX`** = `'rfid_import_'` - start of every external-ID name
  this transfer writes. Read by anything that has to recognise a transferred
  record (`models/hr_employee.py` builds its pattern from it).
- **`ATTENDANCE_MODEL`** = `'hr.attendance'`
- **`EXTERNAL_ID_NAME_PATTERN`** = `'rfid_import_%_hr_attendance_%'` (built from
  the two constants above, source installation wildcarded)
- **`NAMES_SHOWN`** = `3`, **`DEFAULT_LOOKBACK_DAYS`** = `30` (the same window
  the rebuild starts from when no date is given)
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (7)

#### Fix: [FIX] hr_rfid_odoo_import: конфликт != идентичност; архивирано ...

Commit `11cb74648d` (2026-07-27): [FIX] hr_rfid_odoo_import: конфликт != идентичност; архивирано устройство не скрива данни v19.0.1.8.0

#### Fix: [FIX] hr_rfid_odoo_import: идентичност само по ИД, никога по текст ...

Commit `fee2db0807` (2026-07-26): [FIX] hr_rfid_odoo_import: идентичност само по ИД, никога по текст v19.0.1.7.0

#### Fix: [FIX] hr_rfid_odoo_import: паднала фаза вече не трови следващите ...

Commit `6e3933e11c` (2026-07-26): [FIX] hr_rfid_odoo_import: паднала фаза вече не трови следващите v19.0.1.6.0

#### Fix: [FIX] hr_rfid_odoo_import: external ID и при СВЪРЗВАНЕ на ...

Commit `31d2dba2c5` (2026-07-26): [FIX] hr_rfid_odoo_import: external ID и при СВЪРЗВАНЕ на съществуващ запис

#### Fix: [FIX] hr_rfid_odoo_import: multi-company хардънинг (12 дефекта) ...

Commit `1ba32196af` (2026-07-26): [FIX] hr_rfid_odoo_import: multi-company хардънинг (12 дефекта) v19.0.1.4.0

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [FIX] hr_rfid_odoo_import: Improve data completeness and fix ...

Commit `b839ce5dc2` (2026-03-19): [FIX] hr_rfid_odoo_import: Improve data completeness and fix multi-company import


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_odoo_import`
- Source digest: `sha256:d67428de5f3f56747fbad10fffceac80abcb5f3dec73c0f86613dbc4e6275ad6`
- Generated at: `2027-01-01T23:26:09+00:00`
- Generator: `polimex_module_knowledge`
