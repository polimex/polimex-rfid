.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.svg
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

==============================
RFID Payroll Export - HeRMeS
==============================

Gives the HeRMeS payroll system the entries and exits of the company's people
through the doors, as the file HeRMeS imports: ``IMP_PA_CHECKINS.TXT``, the
layout of the HeRMeS import sheet "Data for entries and exits from the access
control system". The file is replaced on every run, so HeRMeS always reads the
passes of the last days.

The making of the file, the daily schedule, the delivery to a folder or an
SFTP server and the record of every file made come from
``hr_rfid_payroll_export``, installed with this module; its README describes
them.

Configuration
=============

1. Ask the HeRMeS administrator for the code of your organisation in HeRMeS,
   and which number HeRMeS knows each person by.
2. Open *RFID System > Configuration > Payroll exports* and create an export
   with *Payroll system* HeRMeS.
3. *Organisation code*: the code from step 1 - Latin letters, digits and
   signs, without ``;``.
4. *Person is known by*: the employee field that holds the number HeRMeS
   knows (for example the identification number), or the number of the RFID
   card of the pass.
5. *Days back*, *Run every day* and *Where the file goes*: as in
   ``hr_rfid_payroll_export`` - usually the folder or the SFTP server HeRMeS
   imports from.

Usage
=====

Every line of the file is one pass that a door of the company let through, in
or out, in the days of the export:

::

    ORG01;2026-11-10 08:00:00;1001;IN;AUTO

- the organisation code;
- the moment of the pass in the person's own local time
  (``YYYY-MM-DD HH:MM:SS``) - a pass shortly after midnight belongs to the
  person's day, not to the day on the server's clock;
- the person's number;
- ``IN`` or ``OUT``: the direction of the reader, or, at a reader where people
  choose a work code, the way that code means;
- ``AUTO``, the device code the sheet asks for.

The lines are sorted by time. A refused pass, a pass let through without an
entry, a pass whose way cannot be told and a pass through a door of another
company are not in the file. A pass belongs to the company of the door, so a
person who passes the doors of two companies is in the file of each.

HeRMeS takes numbers only: a person without the number, or with a number that
holds anything but the digits 0-9 (also digits of another script, such as
full-width ones), is left out of the file with all their passes. The
run names each such person with the reason, so the number can be filled in;
the others are in the file.

An export for HeRMeS cannot be saved without the organisation code, with a
``;`` or a letter outside Latin in it, or with attendance instead of passes.

When nobody passed in the days of the export, an empty file is handed over,
so HeRMeS does not import the previous file a second time.

Known issues
============

- The lines end with CR LF. The HeRMeS import sheet does not say which line
  end HeRMeS reads; this is an assumption to confirm with the HeRMeS vendor.

Technical
=========

The module adds ``hermes`` to ``target`` of ``hr.rfid.payroll.export``, the
field ``hermes_org_code``, and overrides ``_allowed_sources`` (passes only),
``_identifier_problem`` (digits only) and ``_build_file`` (the HeRMeS line,
ASCII).

The tests of the whole export - the file, the settings and who may see and
copy them, the delivery to a folder and over SFTP, the server key, the daily
schedule, the deletion of old files, and three tours through the screens -
live here, because an export needs a payroll system's layout to exist. Tags:
``payroll_export`` (all), ``payroll_export_file``,
``payroll_export_settings``, ``payroll_export_delivery``,
``payroll_export_schedule``, ``payroll_export_tour``. The SFTP tests use a
stand-in for the SFTP library, so they run on a server without ``paramiko``.

Credits
=======

Authors
-------

* Polimex Holding Ltd.

Maintainer
----------

Polimex Dev Team - https://polimex.co
