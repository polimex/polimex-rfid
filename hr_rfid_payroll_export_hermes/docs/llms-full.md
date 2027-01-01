---
id: hr_rfid_payroll_export_hermes
title: RFID Payroll Export - HeRMeS
module: hr_rfid_payroll_export_hermes
module_version: 19.0.1.0.2
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: The passes through the doors as the HeRMeS import file IMP_PA_CHECKINS.TXT - entries and exits
  with the person's number, replaced on every run
last_updated: '2027-01-01'
source_digest: sha256:c91f675292425c73ce030d1a82c7ce19b3492694d54baaf22c0fba1e3292ef41
depends:
- hr_rfid_payroll_export
entities:
  primary: hr.rfid.payroll.export
  related: []
keywords:
- doors
- entries
- every
- exits
- export
- file
- hermes
- import
- number
- passes
- payroll
- replaced
- rfid
- through
- with
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: false
auto_install: false
counts:
  models: 1
  views: 1
  access_rules: 0
  record_rules: 0
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:419233f8171e8f1a5682fa03e38488fd3e2f2ce650377c7e97a25a32fdbead9f
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:38aab03e613c9c81c739f0769032b6db52fea4b79ab75dcfc87215139e891e26
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Payroll Export - HeRMeS - `hr_rfid_payroll_export_hermes` v19.0.1.0.2

The passes through the doors as the HeRMeS import file IMP_PA_CHECKINS.TXT - entries and exits with the person's number, replaced on every run

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_payroll_export_hermes`
- **Version**: `19.0.1.0.2`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid_payroll_export`

### README (verbatim)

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


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_payroll_export_hermes --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.payroll.export` <a id='model-hr-rfid-payroll-export'></a>
Python class `HrRfidPayrollExport` in `models/hr_rfid_payroll_export.py:15`.  Model.  Inherits: `hr.rfid.payroll.export`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `target` | Selection | Target |  | ✓ |  |
| `hermes_org_code` | Char | Organisation code |  | ✓ | The code of your organisation in HeRMeS - the first column of every line of the file. Ask the HeRMeS administrator for it; Latin letters, digits and signs only. |

#### Notable methods

- **`_check_hermes_org_code(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_rfid_payroll_export.py`

- **`HERMES_FILENAME`** *(scalar)* = `'IMP_PA_CHECKINS.TXT'`  - line 6
- **`HERMES_DEVICE`** *(scalar)* = `'AUTO'`  - line 8
- **`HERMES_DIRECTION`** *(collection)* = `{'in': 'IN', 'out': 'OUT'}`  - line 9
- **`HERMES_LINE_END`** *(scalar)* = `'\r\n'`  - line 12


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_rfid_payroll_export_view_form` | `hr.rfid.payroll.export` | - | hr_rfid_payroll_export.hr_rfid_payroll_export_view_form | `views/hr_rfid_payroll_export_views.xml` |


## Security <a id='security'></a>

This module does not declare any access rules, record rules or groups of its own. It relies entirely on permissions inherited from its dependencies.


## Data & Automation <a id='data'></a>

No XML data records or cron jobs are declared by this module.


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (1): `static/tests/tours/payroll_export_tours.js`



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

- Module: `hr_rfid_payroll_export_hermes`
- Source digest: `sha256:c91f675292425c73ce030d1a82c7ce19b3492694d54baaf22c0fba1e3292ef41`
- Generated at: `2027-01-01T17:34:22+00:00`
- Generator: `polimex_module_knowledge`
