---
id: hr_rfid_payroll_export
title: RFID Payroll Export
module: hr_rfid_payroll_export
module_version: 20.0.1.0.4
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Hand the passes through the doors or the attendance of each day to a payroll system as a file
  - kept for download, written to a folder or sent over SFTP, by hand or every day at a set hour
last_updated: '2027-01-01'
source_digest: sha256:36b1cd02c7b2834a103ec4f0a764647a0c22c0629d3ed7c74b05591c1a27f516
depends:
- hr_rfid
- hr_attendance_multi_rfid
- mail_tracking
entities:
  primary: hr.rfid.payroll.export
  related:
  - hr.rfid.payroll.export.run
keywords:
- attendance
- doors
- download
- each
- every
- export
- file
- folder
- hand
- hour
- kept
- over
- passes
- payroll
- rfid
- run
- sent
- sftp
- system
- through
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: false
auto_install: false
counts:
  models: 2
  views: 8
  access_rules: 2
  record_rules: 2
  crons: 1
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:b526ed8cd55276672e9139b2bb47240b0085c159ea43a51b59cc4ea4bc1e9c71
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:2ac35e13c73ef728613fa3f904d08c9502a47168121fd337596c929f83355673
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Payroll Export - `hr_rfid_payroll_export` v20.0.1.0.4

Hand the passes through the doors or the attendance of each day to a payroll system as a file - kept for download, written to a folder or sent over SFTP, by hand or every day at a set hour

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_payroll_export`
- **Version**: `20.0.1.0.4`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `hr_attendance_multi_rfid`, `mail_tracking`

### README (verbatim)

.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.svg
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

=====================
RFID Payroll Export
=====================

Hands the passes through the doors - or the attendance of each day - to the
payroll system the company already uses, as the file that system imports. The
file is made by hand or every day at a set hour, and is put in a folder on the
server or on the payroll system's SFTP server. Every file made is kept with
what went into it, who was left out and why, and whether it reached its place.

This module is the mechanism. The layout of the file belongs to one payroll
system and comes with that system's module (for HeRMeS:
``hr_rfid_payroll_export_hermes``). Without such a module no export can be
created.

Configuration
=============

1. Install the module of your payroll system (for HeRMeS:
   ``hr_rfid_payroll_export_hermes``); this module comes with it.
2. Open *RFID System > Configuration > Payroll exports* (access control
   managers) and create an export:

   - *Payroll system* and its own settings (HeRMeS: the organisation code);
   - *Person is known by*: the number the payroll system knows each person by
     (an employee field such as the identification number, or the number of
     the RFID card of the pass). A person without it is left out of the file
     and named in the run, so the number can be filled in. When the module
     that brought the chosen number is removed, no file is made and the
     export asks for another choice;
   - *Days back*: how many full days before today the file holds, together
     with today until the moment it is made - from 1 to 366;
   - *Run every day* and the hour, in the company's time zone: its own
     zone, else the one of the company's own contact, else
     UTC - never the zone of the person who presses a button;
   - *Where the file goes*: kept for download only, a folder on the Odoo
     server, or an SFTP server.

3. For a folder on the server: only an administrator of the system (Settings
   rights) can type the folder; an access control manager sees it but cannot
   change it. The folder must exist and Odoo must be allowed to write into it.
   A manager's *Duplicate* of an export keeps the folder the administrator set.
4. For an SFTP server: the server, port, user, password and folder. Odoo logs
   in with this password only, never with keys the server's own account may
   hold. The password is seen only by access control managers and is not
   written in the history of the export. The SFTP library (``paramiko``) must
   be installed on the Odoo server; without it the export says so. A server
   address that cannot be a name on the network (an empty part, as in
   ``sftp..example.com``, or a part over 63 characters) is refused when it is
   saved.
5. Press *Test delivery*: Odoo checks that it can write into the folder, or
   logs in to the SFTP server and looks at the folder, without writing; with
   no folder set, it names the folder the SFTP user lands in.

Usage
=====

*Generate now* makes the file and delivers it; the run opens with the file,
the days it covers, the number of lines and the people left out.

Every day, the schedule checks each hour which exports are due: an export that
runs every day gets its file at the first check after its hour, on the
company's wall clock. For a late hour such as 23:30 that check is after
midnight; it serves the hour of the day before, and its file, like every file,
holds the days counted back from the moment it is made. When the last file the
schedule handed over is older than that, the next one starts from the last day
in it, so a server or a folder that was down for a week loses no days. While
the schedule has handed over no file yet, the next one starts from the first
day of the files that failed. An export switched off and on again starts no
earlier than *Days back* before the day it was switched on: the days before
that are made by hand, with a larger *Days back* and *Generate now*. Once a
file was handed over (made by hand or by the schedule) after the hour last
passed, there is no second one until the hour passes again; a file made by
hand before the hour does not count for it. A new export set to run every day
gets its first file at the first check, even before its hour (for the hour of
the day before). A file that could
not be made, or was made but not delivered, is tried again at the next check;
one export that breaks does not stop the others, nor does a clash with
another change of the same records at the same moment (that export is tried
again at the next check). The exports of every company are made. When the
scheduler's time is up, the exports not reached yet wait for its next turn.
The runs made by the schedule say so (*By the schedule*).

When a file is not delivered, the export shows the reason in red and the run
stays *Not delivered* with the file. The followers of the export get one
message the first time the schedule's file does not reach payroll; the hourly
retries of the same trouble send no more; a file handed over in between, by
the schedule or by hand, ends the trouble, and the next failure is told again.
A file made by hand that failed is seen by the person who made it and does not
silence the schedule's message.
Once the cause is fixed, *Deliver again* on the run hands over the same file.
Only the newest file of an export can be delivered again (a newer run that
made no file does not count), so an older file never replaces a newer one in
the payroll system; an export kept for download only delivers nothing. A run
whose stored file is missing from the database (a database restored without
its files) sends nothing, so an empty file never replaces the good one; make a
new file with *Generate now*.

The file reaches its place whole or not at all: it is written under a
temporary name next to the final one and then renamed over the old file in
one step, in a folder and on an SFTP server alike. An SFTP server without the
OpenSSH rename extension gets the old file moved aside, the new one renamed
in and the old one removed; if the new one cannot go in, the old file is put
back, and if even that fails, the message names the file the old one is now
under, for the server's administrator to rename back. A failed upload leaves
no temporary file behind. A file written to a
folder can be read by the payroll system's own user.

SFTP server key: the first delivery or test that works remembers the key of
the SFTP server and shows it on the export. A server that later shows another
key gets nothing - not even the password - and the export shows that key
under *Key the server shows now*. Only when the server's administrator
confirms that this is the server's new key, press *Trust the new server key*:
exactly the key shown on the page is remembered, and a server that shows yet
another key is still refused. If the server showed another key after the page
was opened, nothing is trusted and the export asks to reload the page and
compare again. Changing the server's address or port forgets the key too; a
*Duplicate* of an export to the same server and port keeps it.

Old files: 90 days after it was made, the file of a run is deleted; the run
stays as the record of what was handed over and says that its file was
deleted. Such a run cannot be delivered again; make a new file with
*Generate now*. Deleting an export deletes its runs with their files.

A run with nobody passing in its days still hands over a file - an empty one -
so the payroll system does not read the previous file twice.

Technical
=========

Models:

- ``hr.rfid.payroll.export`` - the export (the profile): what goes into the
  file, when, and where it goes;
- ``hr.rfid.payroll.export.run`` - one file made: the period, the file, the
  lines, the people left out, the delivery state. Read-only for managers;
  written by the export's methods.

A payroll system's module adds its value to ``target`` (``selection_add``) and
overrides:

- ``_build_file(rows)`` - the file as bytes and its name;
- ``_allowed_sources()`` - what the payroll system takes: passes, attendance or
  both;
- ``_identifier_problem(value)`` - why a person cannot go into the file with
  this number (call ``super()``).

The rows come from ``_rows_passes`` and ``_rows_attendance`` (one row per
person and day of work, of the people of the export's company, including those
who left; a day nobody came has no row). The day is the local day of the
arrival; with ``hr_attendance_late`` installed it is the day of the daily
figures, so an arrival at 23:50 for a shift from midnight is in the row of the
next day. A pass belongs to the company of its
door (the company of the reader's controller, or of the module a barcode reader
is on, as the RFID set scopes its events), whichever company employs the
person; its way, in or out, is ``_direction()`` of the event - the reader's
direction, or the work code of a reader that takes work codes. A pass without a
way is left out. Times are in each person's local time - the time
zone of the employee, as the attendance of the RFID set reads it. A person
whose number cannot go into the file is left out whole, not pass by pass.

The scheduled action *Payroll exports: make the daily files* runs every hour
as its own user, over all companies; a clash with another transaction is only
logged, so it never counts as a failure of the scheduled action.
``_gc_expired_files`` is a daily clean-up of the database (``@api.autovacuum``);
it also deletes the stored files of runs that no longer exist.

Records follow the company: an export and its runs are seen only in their
company. Each run keeps the company it was made for, and an export that made
files keeps its company.

The tests of this module are in ``hr_rfid_payroll_export_hermes``: without a
payroll system's module no export can exist, so this module has no tests of
its own.

Credits
=======

Authors
-------

* Polimex Holding Ltd.

Maintainer
----------

Polimex Dev Team - https://polimex.co


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_payroll_export --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.payroll.export` <a id='model-hr-rfid-payroll-export'></a>
Python class `HrRfidPayrollExport` in `models/hr_rfid_payroll_export.py:133`.  Model.  Inherits: `mail.thread`.  Description: *Payroll export profile*.  Default order: `name, id`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | What this export is called in the list, e.g. the payroll system and the site it serves: 'HeRMeS - head office'. |
| `company_id` | Many2one → \`res.company\` | Company | ✓ | ✓ | The file holds the passes through the doors of this company - the doors of its access control modules - or the attendance of its employees. It cannot be changed once the export has made a file. |
| `target` | Selection | Payroll system | ✓ | ✓ | The payroll system that reads the file. It decides the file's name, its layout and what it takes - passes or attendance. Each system comes with its own module. |
| `source` | Selection | What is exported | ✓ | ✓ | Passes: every entry and exit through a reader with a direction, only when the door let the person through. Attendance: one line per person and day with the first arrival and the last departure. Some payroll systems take only one of the two. |
| `days_back` | Integer | Days back | ✓ | ✓ | How many whole days before today go into the file, together with today so far. With 3, a file made on the 7th holds the 4th, 5th and 6th and the 7th until the moment it is made. From 1 to 366. Each person's day is counted in their own time zone. When the daily file was not handed over for longer, the next one starts from the last day handed over, but not from before the export was switched on. |
| `employee_identifier` | Selection | Person is known by | ✓ | ✓ | Which number of the person the payroll system knows them by. A person who has no such number is left out of the file and named in the run, so it can be filled in. |
| `delivery` | Selection | Delivery | ✓ | ✓ | Where the file goes after it is made. Keep for download: it stays only on the run. Folder: written into a folder on the server Odoo runs on, e.g. a folder the payroll server shares. SFTP: sent to the payroll system's SFTP server. Every run keeps its file either way. |
| `folder_path` | Char | Folder |  | ✓ | Full path of the folder on the Odoo server the file is written into. The folder must exist and Odoo must be allowed to write there; the file in it is replaced on every run. Only an administrator of the system can set it, because it is a place on the server itself. |
| `folder_path_display` | Char | Folder on the server |  | - | The folder on the Odoo server the file is written into. Only an administrator of the system can change it. |
| `sftp_host` | Char | SFTP server |  | ✓ | Address of the payroll system's SFTP server, as its administrator gave it. |
| `sftp_port` | Integer | SFTP port |  | ✓ | Port of the SFTP server; 22 unless its administrator said otherwise. |
| `sftp_user` | Char | SFTP user |  | ✓ | User name for the SFTP server. |
| `sftp_password` | Char | SFTP password |  | ✓ | Password of the SFTP user. Only access control managers can see or change it. |
| `sftp_path` | Char | SFTP folder |  | ✓ | Folder on the SFTP server the file goes into, written with forward slashes. Empty means the folder the user lands in. |
| `sftp_host_key` | Char | Trusted server key |  | ✓ | The SFTP server's key, remembered at the first delivery or test that worked. Odoo sends the file only to a server that shows this key, so no other machine can pose as it. |
| `sftp_host_key_offered` | Char | Key the server shows now |  | ✓ | Another key than the trusted one, shown by the SFTP server at the last delivery or test; nothing was sent to it. Compare it with the key the server's administrator gives you. Only when they match, press 'Trust the new server key'. |
| `auto_run` | Boolean | Run every day |  | ✓ | Make and deliver the file once a day, at the hour below. When off, a file is made only with 'Generate now'. |
| `run_hour` | Float | At |  | ✓ | Hour of the day the daily file is made, in the company's time zone. The schedule checks every hour, so the file is made within the hour after this time, once a day. |
| `run_ids` | One2many → \`hr.rfid.payroll.export.run\` | Runs |  | ✓ | Every file this export has made, newest first, with what happened to its delivery. |
| `run_count` | Integer | Run Count |  | - | How many files this export has made. |
| `last_run_id` | Many2one → \`hr.rfid.payroll.export.run\` | Last run |  | - | The most recent file this export made. |
| `last_run_state` | Selection | Last run result |  | - | What happened with the most recent file: delivered, made but not delivered, or not made at all. |
| `last_run_started` | Datetime | Last run at |  | - | When the most recent file was made. |
| `last_run_message` | Text | Last run problem |  | - | What went wrong with the most recent file, if anything. |

#### Notable methods

- **`_check_days_back(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_run_hour(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_source_allowed(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_delivery_settings(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`, `sudo`
- **`_selection_employee_identifier(self)`** - decorators: `@api.model`
  - touches: `hr.employee`
- **`copy_data(self, default=None)`** - decorators: -
  - calls `super() `copy_data``
- **`copy(self, default=None)`** - decorators: -
  - Duplicate; the copy keeps the folder the administrator set.
  - calls `super() `copy``
  - effects: `sudo`
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`raise:UserError` · post=-
  - effects: `raise:UserError`
- **`_compute_source(self)`** - decorators: `@api.depends`
- **`_compute_last_run(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.payroll.export.run`
- **`action_generate(self)`** - decorators: -
  - Make the file now, deliver it as the profile says, open the run.
- **`action_view_runs(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`action_trust_new_host_key(self)`** - decorators: -
  - Trust exactly the key the person saw on the form and compared.
  - effects: `raise:UserError`, `write`
- **`action_test_delivery(self)`** - decorators: -
  - Check the way the file goes out, without writing anything.
  - effects: `raise:UserError`
- **`_cron_run_due_exports(self)`** - decorators: `@api.model`
  - effects: `log_warn`
  - touches: `ir.cron`

### `hr.rfid.payroll.export.run` <a id='model-hr-rfid-payroll-export-run'></a>
Python class `HrRfidPayrollExportRun` in `models/hr_rfid_payroll_export_run.py:17`.  Model.  Description: *Payroll export run*.  Default order: `started desc, id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | The export and the moment this file was made. |
| `profile_id` | Many2one → \`hr.rfid.payroll.export\` | Export | ✓ | ✓ | The export this file was made for. |
| `company_id` | Many2one → \`res.company\` | Company | ✓ | ✓ | Company whose doors the passes in the file are from, as it was when the file was made. |
| `started` | Datetime | Made at | ✓ | ✓ | When the file was made. |
| `period_from` | Date | From |  | ✓ | First day in the file. |
| `period_to` | Date | To |  | ✓ | Last day in the file; when it is the day the file was made, the file holds that day up to the moment it was made. |
| `row_count` | Integer | Lines |  | ✓ | How many lines the file holds. |
| `skipped_count` | Integer | People left out |  | ✓ | How many people were left out because the payroll system could not know them by the chosen number. Their names are below. |
| `skipped_note` | Text | Left out |  | ✓ | Each person left out of the file and why. Fill in what is missing on the employee and make the file again. |
| `file` | Binary | File |  | ✓ | The file as it was made and handed over. |
| `file_name` | Char | File Name |  | ✓ | Name of the file, as the payroll system expects it. |
| `file_removed` | Boolean | File Removed |  | ✓ |  |
| `can_deliver_again` | Boolean | Can Deliver Again |  | - | On when this file was not delivered and is still the newest file of its export, so sending it again cannot replace a newer one. |
| `scheduled` | Boolean | By the schedule |  | ✓ | On when the daily schedule made this file; off when a person pressed 'Generate now'. |
| `delivered` | Boolean | Delivered |  | ✓ | On when the file reached its folder or SFTP server. Off for a file kept for download only and for a delivery that failed. |
| `state` | Selection | Result | ✓ | ✓ | Done: the file was made and handed over as the export says. Not delivered: the file was made but did not reach its folder or SFTP server; fix the cause and press 'Deliver again'. Not made: the file could not be made; the message says why. |
| `message` | Text | Message |  | ✓ | What went wrong, when something did. |

#### Notable methods

- **`_compute_name(self)`** - decorators: `@api.depends`
- **`_compute_can_deliver_again(self)`** - decorators: `@api.depends`
- **`action_deliver_again(self)`** - decorators: -
  - Send the same file again, after the cause of the failure is fixed.
  - effects: `raise:UserError`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_rfid_payroll_export.py`

- **`SFTP_TIMEOUT`** *(scalar)* = `10`  - line 23
- **`EMPLOYEE_IDENTIFIER_FIELDS`** *(collection)* = `('registration_number', 'identification_id', 'barcode')`  - line 27
- **`CARD_IDENTIFIER`** *(scalar)* = `'card'`  - line 28
- **`GRANTED`** *(scalar)* = `'1'`  - line 31
- **`SOURCES`** *(collection)* = `('passes', 'attendance')`  - line 32
- **`MAX_DAYS_BACK`** *(scalar)* = `366`  - line 35

### `models/hr_rfid_payroll_export_run.py`

- **`FILE_RETENTION_DAYS`** *(scalar)* = `90`  - line 14


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Public helpers

- **`error_reason(error)`** - `models/hr_rfid_payroll_export.py:38`
  - The reason of an error in a person's message: the system's own text.
- **`sftp_errors()`** - `models/hr_rfid_payroll_export.py:47`
  - What an SFTP call raises when the server or the connection fails.
- **`clean_host(host)`** - `models/hr_rfid_payroll_export.py:59`
  - An SFTP server address as it is connected to: without spaces around it.
- **`sftp_host_problem(host)`** - `models/hr_rfid_payroll_export.py:64`
  - Why a server address cannot be looked up, or False.
- **`host_key_fingerprint(key)`** - `models/hr_rfid_payroll_export.py:78`
  - A server key as OpenSSH prints it (ssh-keygen -lf): type and SHA256.
- **`notify_then_reload(title, message, kind='success')`** - `models/hr_rfid_payroll_export.py:97`
  - A notification, then the form reloaded to show what the action changed.
- **`PinnedHostKeyPolicy.missing_host_key(self, client, hostname, key)`** - `models/hr_rfid_payroll_export.py:127`

### Private helpers

- **`HostKeyChanged.__init__(self, seen)`** - `models/hr_rfid_payroll_export.py:87`
  - calls `super()`
- **`PinnedHostKeyPolicy.__init__(self, trusted)`** - `models/hr_rfid_payroll_export.py:123`


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_rfid_payroll_export_run_view_list` | `hr.rfid.payroll.export.run` | - |  | `views/hr_rfid_payroll_export_run_views.xml` |
| `hr_rfid_payroll_export_run_view_kanban` | `hr.rfid.payroll.export.run` | - |  | `views/hr_rfid_payroll_export_run_views.xml` |
| `hr_rfid_payroll_export_run_view_form` | `hr.rfid.payroll.export.run` | - |  | `views/hr_rfid_payroll_export_run_views.xml` |
| `hr_rfid_payroll_export_run_view_search` | `hr.rfid.payroll.export.run` | - |  | `views/hr_rfid_payroll_export_run_views.xml` |
| `hr_rfid_payroll_export_view_list` | `hr.rfid.payroll.export` | - |  | `views/hr_rfid_payroll_export_views.xml` |
| `hr_rfid_payroll_export_view_kanban` | `hr.rfid.payroll.export` | - |  | `views/hr_rfid_payroll_export_views.xml` |
| `hr_rfid_payroll_export_view_form` | `hr.rfid.payroll.export` | - |  | `views/hr_rfid_payroll_export_views.xml` |
| `hr_rfid_payroll_export_view_search` | `hr.rfid.payroll.export` | - |  | `views/hr_rfid_payroll_export_views.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.payroll.export`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_payroll_export_manager`)
- **Restriction** for everyone: create, read, update, delete, condition `[('company_id', 'in', company_ids)]` (`ir_rule_hr_rfid_payroll_export_multi_company`)

#### `hr.rfid.payroll.export.run`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: read, all records (`access_hr_rfid_payroll_export_run_manager`)
- **Restriction** for everyone: create, read, update, delete, condition `[('company_id', 'in', company_ids)]` (`ir_rule_hr_rfid_payroll_export_run_multi_company`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Cron jobs

- **`ir_cron_hr_rfid_payroll_export_run_due`** (Payroll exports: make the daily files) on `model_hr_rfid_payroll_export`, runs every 1 hours, active=True

### Data records summary

- `ir.actions.act_window`: 2 record(s)
- `ir.cron`: 1 record(s)


## UI & Frontend <a id='assets'></a>

This module ships no frontend assets (no JavaScript, SCSS, OWL components or QWeb templates).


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

No FAQ candidates have been mined yet. Run the skill with the `chat_history` miner enabled, or author `docs/faq.md` manually to populate this section.


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_payroll_export`
- Source digest: `sha256:36b1cd02c7b2834a103ec4f0a764647a0c22c0629d3ed7c74b05591c1a27f516`
- Generated at: `2027-01-01T23:06:57+00:00`
- Generator: `polimex_module_knowledge`
