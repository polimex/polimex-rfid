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
   - *Run every day* and the hour, in the company's time zone: the time zone
     of the company's working hours, else of the company's own contact, else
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
