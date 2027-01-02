---
id: hr_rfid_andromeda_import
title: RFID Andromeda Data Import
module: hr_rfid_andromeda_import
module_version: 20.0.1.4.6
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Import access control data from Polimex Andromeda Database
last_updated: '2027-01-01'
source_digest: sha256:4491c89f5e08cbe0c3bd2b218b828f5ca3a1ae0d365d2453cbd8b452a0f9380a
depends:
- hr_rfid
entities:
  primary: hr.rfid.andromeda.import.wiz
  related:
  - hr.rfid.andromeda.import.users
  - hr.rfid.andromeda.welcome.wiz
keywords:
- access
- andromeda
- control
- data
- database
- from
- import
- polimex
- rfid
- users
- welcome
- wiz
license: AGPL-3
author: Polimex
category: HR
installable: true
application: false
auto_install: false
counts:
  models: 3
  views: 2
  access_rules: 3
  record_rules: 3
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:0f9f3d97ecc4416c4cb1db2148900680ec48fbb6abf57e778d6386bcaf970de9
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:6cbe0b619267877ef792dfb69849390da2fc8193461dd19df349e320a90c9c77
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Andromeda Data Import - `hr_rfid_andromeda_import` v20.0.1.4.6

Import access control data from Polimex Andromeda Database

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_andromeda_import`
- **Version**: `20.0.1.4.6`
- **Category**: HR
- **License**: AGPL-3
- **Author**: Polimex
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`
- **External python**: `fdb`

### README (verbatim)

#### Introduction
This module extends the RFID Access Control (hr_rfid) module, allowing it to import user data from Windows based Andromeda Access Control System by Polimex

#### Features
* Import all Users and cards.
* Import All Access Control Groups.
* Import all Access Users Rights.

#### Configuration

Nothing is set up in Odoo after installing. What the import needs is outside
Odoo, on the server that runs it:

1. The Firebird client library and the Python package `fdb` (see Requirements
   below).
2. The Windows computer with Andromeda must be reachable from the Odoo server on
   the Firebird port (3050).

#### Usage

1. Switch on the developer mode (the menu is shown only there).
2. As an administrator of the access control, open RFID System > Hardware Manager > Andromeda Import.
3. Type the IP address of the Andromeda computer, the path of its database
   file and the user name and password of that database, choose what to import (people, access groups) and whether people come in
   as employees or as contacts, then press "Check Connection & continue".
4. In the next window choose the department or company for people that have none
   in Andromeda, tick the people to import (or "Select all") and press
   "Start Full Import". A message says how many were imported.

People of a company who are in no department there get a department with the name
of the company. An employee with no department at all comes with the cards but
without access, and the message says how many there are.

The password is used for this import only. It is cleaned from Odoo together with
the window, about an hour after it was typed; after that the import asks for it
again.

#### Running the import again

The import can be run as often as you like. Everything it creates is marked
with the Andromeda record it came from, so a later run finds that work instead
of doing it a second time:

- Somebody already imported is not offered in the list again; the window says how
  many there are. With "List people already imported" ticked in the first window
  they are listed too, and importing them gives them the cards and access groups
  they have in Andromeda and not in Odoo. That includes a card deleted or access
  taken away in Odoo while Andromeda still has it, so take it away there as well.
  Somebody archived in Odoo is not offered.
- A company, a department, a person or a card that is already here is used as
  it is - no second copy is made.
- An access group somebody already has is not given to them again.
- A card that was switched off in Andromeda is not handed out again as a
  working one. When its number works for another person there, only the working
  card comes, and the message does not mention the other.
- A card entered in Odoo by hand is recognised by its number when the same person
  has it. When somebody else has the number, or the card is archived, it is left
  out and the message names it. The other cards still come.
- Access through a group that is not in Odoo yet is left out, and the message says
  for how many people. Import the access groups and then these people again.

Nothing is deleted and nothing already corrected here is overwritten: a name
you have put right in Odoo stays as you left it.

**One thing to check first.** Databases filled by a version of this import from
before August 2026 were marked in a different way, which the current version
does not read. On such a database the people imported back then are offered
again and would come in as new records. If you are not sure which case you are
in, import one person first and see whether a second copy appears before doing
the rest.

#### Requirements

* System packs

```console
sudo apt install libfbclient2
```


* PIP envirement

```code
pip install fdb
```


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_andromeda_import --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.andromeda.import.users` <a id='model-hr-rfid-andromeda-import-users'></a>
Python class `AndromedaImportusers` in `models/import_wizard.py:62`.  TransientModel (wizard).  Description: *Andromeda Import Users*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `do_import` | Boolean | Import This User |  | ✓ | Select whether to import this specific user. • When enabled: User will be included in the import process • When disabled: User will be skipped during import • Bulk control: Use 'Select All' to toggle all users at once Note: Only selected users will be imported from the Andromeda database. |
| `import_as` | Selection | Import As |  | ✓ | Choose how to import this user into Odoo. • Contact: Creates a contact/partner record • Employee: Creates an employee record with HR functionality • Default: Set by the wizard's global import type Note: Employee import includes HR features like attendance and access groups. |
| `u_id` | Integer | Internal ID |  | ✓ | Unique user identifier from Andromeda system. • Source: Andromeda database user ID • Purpose: Links imported records back to original system • Reference: Used for avoiding duplicate imports Note: This ID is used to track which users have already been imported. |
| `u_code` | Char | User Code |  | ✓ | User identification code from Andromeda system. • Usage: Employee badge number or identification code • Import: Becomes employee identification_id or card reference • Format: Alphanumeric code unique per user Note: This code often matches physical RFID card numbers. |
| `u_name` | Char | Username |  | ✓ | Username from Andromeda access control system. • Login: Original login name in Andromeda • Reference: Used for cross-system identification • Display: Shown for administrator reference Note: May differ from the person's actual name - often a login identifier. |
| `u_fname` | Char | First Name |  | ✓ | First name field from the Andromeda DB. Maps to the Odoo record's structured name. |
| `u_sname` | Char | Second Name |  | ✓ | Middle / second name from the Andromeda DB. |
| `u_lname` | Char | Last Name |  | ✓ | Last name from the Andromeda DB. |
| `d_id` | Integer | Department ID |  | ✓ | Numeric department ID from Andromeda. Translated to a local hr.department through the welcome-wizard mapping. |
| `d_name` | Char | Department Name |  | ✓ | Department display name from Andromeda - shown for human cross-check. |
| `c_id` | Integer | Company ID |  | ✓ | Numeric company ID from Andromeda. Translated to a local res.company via company_dict. |
| `c_name` | Char | Company Name |  | ✓ | Company display name from Andromeda - shown for human cross-check. |
| `already_here` | Boolean | Already Here |  | ✓ | Imported before. Importing the person again adds only the cards and access groups they have in the old system and not in Odoo. |
| `cards_left_out` | Text | Cards Left Out |  | ✓ | Cards of the person that did not come, and why. |
| `access_left_out` | Boolean | Access Left Out |  | ✓ | The person has access in the old system through a group that is not in Odoo. |
| `import_id` | Many2one → \`hr.rfid.andromeda.import.wiz\` | Import |  | ✓ | Parent import-run wizard this user row belongs to. Set automatically when the wizard fetches the user list. |

#### Notable methods

- **`get_full_name(self)`** - decorators: -
- **`get_record_for_note(self)`** - decorators: -
- **`import_row(self)`** - decorators: -
  - effects: `log_debug`

### `hr.rfid.andromeda.import.wiz` <a id='model-hr-rfid-andromeda-import-wiz'></a>
Python class `AndromedaImportWiz` in `models/import_wizard.py:183`.  TransientModel (wizard).  Inherits: `hr.rfid.andromeda.welcome.wiz`, `balloon.mixin`.  Description: *Import*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `db_user` | Char | Db User |  | ✓ |  |
| `company_list` | Selection | Company List |  | ✓ | The companies found in the Andromeda database being imported. |
| `default_department` | Many2one → \`hr.department\` | Default Department |  | ✓ | Use this department if Employee have no Company and Department |
| `force_default_department` | Boolean | Force Default Department |  | ✓ | Force use only this department for selected import |
| `default_company` | Many2one → \`res.partner\` | Default Company |  | ✓ | Use this company if Contact have no Company and Department |
| `force_default_company` | Boolean | Force Default Company |  | ✓ | Force use only this company for selected import |
| `already_here_count` | Integer | Already Here Count |  | ✓ | People of the other system who were imported before and are not in the list. |
| `not_offered_count` | Integer | Not Offered Count |  | ✓ | People of the other system who were imported before and are not in the list, because they are archived in Odoo or in a company that is not selected. |
| `users_ids` | One2many → \`hr.rfid.andromeda.import.users\` | Users |  | ✓ | Users discovered in the Andromeda DB. Operator picks per-row which ones to import and as what (contact vs employee). |
| `import_as` | Selection | Import As |  | ✓ | Bulk-applied default for the per-row Import As column. Changing this rewrites every users_ids row. |
| `select_all` | Boolean | Select All |  | ✓ | Master toggle that ticks/un-ticks the do_import flag on every users_ids row. |

#### Notable methods

- **`go_back(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`default_get(self, fields_list)`** - decorators: `@api.model`
  - calls `super() `default_get``
  - touches: `hr.rfid.andromeda.import.users`
- **`get_context_list(self, field)`** - decorators: `@api.model`
- **`get_user_data_as_dict(self, u_data, import_id, import_as)`** - decorators: `@api.model`
- **`create_res_partner_company(self, user_id)`** - decorators: -
  - effects: `message_post`, `with_context`
  - touches: `res.partner`
- **`create_res_partner(self, user_id)`** - decorators: -
  - effects: `create`, `message_post`, `with_context`
  - touches: `res.partner`
- **`create_department(self, d_id, d_name, c_id=0)`** - decorators: -
  - effects: `message_post`, `with_context`
  - touches: `hr.department`
- **`create_employee(self, user_id, department_id)`** - decorators: -
  - effects: `message_post`, `with_context`
  - touches: `hr.employee`
- **`create_tags(self, user_id, employee_id=None, partner_id=None)`** - decorators: -
  - effects: `log_warn`, `message_post`, `raise:ValidationError`, `with_context`
  - touches: `hr.rfid.card`
- **`create_user_ag_relation(self, user_id, employee_id=None, partner_id=None)`** - decorators: -
  - effects: `log_info`, `raise:ValidationError`
- **`do_import_user_as_employee(self, user_id)`** - decorators: -
  - effects: `create`
- **`do_import_user_as_contact(self, user_id)`** - decorators: -
  - effects: `create`
- **`import_ags(self)`** - decorators: -
  - effects: `message_post`, `with_context`
  - touches: `hr.rfid.access.group`
- **`import_u(self, selected=False)`** - decorators: -
  - effects: `log_info`
- **`do_import(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`_database_window(self)`** - decorators: `@api.model`
  - The first window, where the login of the Andromeda database was typed.
  - effects: `raise:UserError`
  - touches: `hr.rfid.andromeda.welcome.wiz`
- **`_do_fb_sql_context(self, sql, params=())`** - decorators: `@api.model`
  - The rows of one of the queries above.

### `hr.rfid.andromeda.welcome.wiz` <a id='model-hr-rfid-andromeda-welcome-wiz'></a>
Python class `AndromedaWelcomeWiz` in `models/welcome_wizard.py:13`.  TransientModel (wizard).  Description: *Andromeda Import Welcome*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `ip_address` | Char | IP address | ✓ | ✓ | IP address of the Windows host running the Andromeda Firebird DB engine. Reachable from this Odoo box on the Firebird port (3050). |
| `database_path` | Char | Database Path | ✓ | ✓ | Absolute path to the Andromeda.fdb file as seen by the Firebird server (Windows path on a Windows host). Default points to a typical install. |
| `db_user` | Char | User Name | ✓ | ✓ | The user name of the Andromeda database. On most installations it is the one proposed here. |
| `db_password` | Char | Password | ✓ | ✓ | The password of this user of the Andromeda database. Whoever installed or supports Andromeda knows it; it is kept only for this import. |
| `users_count` | Integer | Users Count |  | ✓ | Number of users discovered in the Andromeda DB after Test Connection - informational, used to size the import. |
| `company_dict` | Char | Company Dict |  | ✓ | Internal JSON mapping (Andromeda company ID → Odoo res.company ID) populated after Test Connection. Not user-editable. |
| `ag_dict` | Char | Ag Dict |  | ✓ | Internal JSON mapping (Andromeda access group → Odoo hr.rfid.access.group) populated after Test Connection. Not user-editable. |
| `connection_checked` | Boolean | Connection Checked |  | ✓ | True after a successful Firebird login and structural probe. Gates the Import button. |
| `default_import_as` | Selection | Default Import As |  | ✓ | Where Andromeda users land in Odoo by default - hr.employee for staff, res.partner for external contacts. |
| `import_access_groups` | Boolean | Import Access Groups |  | ✓ | Include Andromeda access groups and their door bindings in the import. |
| `import_users` | Boolean | Import Users |  | ✓ | Include Andromeda users (with cards) in the import. Disable to import only structure first. |
| `offer_imported` | Boolean | List people already imported |  | ✓ | People imported before are listed too. Importing them again gives them every card and access group the old system still has for them, also those taken away in Odoo. Nothing else about them is changed. |

#### Notable methods

- **`do_check_connection(self)`** - decorators: -
  - touches: `ir.actions.act_window`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/import_wizard.py`

- **`USERS_SQL`** *(scalar)* = `'select\n            u_id, U_CODE, u_name, u_fname, u_sname, u_lname,D_id, D_NAME, c_id, C_NAME\n            from USERS\n            left join USER_JOB UJ on USERS.U_ID = UJ.USERS_U_ID\n            left join COMPANY C on UJ.COMPANY_C_ID = C`  - line 13
- **`AG_USER_SQL`** *(scalar)* = `'select users_u_id, access_groups_ag_id, agu_start_timestamp,\n            agu_expire_timestamp, agu_active from AG_USERS\n            where agu_active=1 and USERS_U_ID=?'`  - line 20
- **`TAGS_SQL`** *(scalar)* = `'select tag_id, tag_active, tag_number\n            from USERS_TAGDATA t\n            where (tag_active = 1 or not exists (\n                select 1 from USERS_TAGDATA w\n                where w.tag_number = t.tag_number and w.tag_active =`  - line 25
- **`AG_DOORS_SQL`** *(scalar)* = `'select CD_NAME\n            from CTRLS_DOORS\n            right join AG_DOORS AD on CTRLS_DOORS.CD_ID = AD.CTRLS_DOORS_CD_ID\n            where AD.ACCESS_GROUPS_AG_ID = ?'`  - line 31
- **`LEDGER_MODULE`** *(scalar)* = `'__import__'`  - line 40
- **`SOURCE_SLUG`** *(scalar)* = `'andromeda'`  - line 46
- **`SRC_USER`** *(scalar)* = `'u'`  - line 50
- **`SRC_COMPANY`** *(scalar)* = `'c'`  - line 51
- **`SRC_DEPARTMENT`** *(scalar)* = `'d'`  - line 52
- **`SRC_ACCESS_GROUP`** *(scalar)* = `'ag'`  - line 53
- **`SRC_TAG`** *(scalar)* = `'tag'`  - line 54
- **`SRC_AG_USER`** *(scalar)* = `'agu'`  - line 55
- **`SRC_PLACEHOLDER_AG`** *(scalar)* = `'placeholder'`  - line 56
- **`NAMED_CARDS`** *(scalar)* = `10`  - line 59


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `andromeda_import_wizard_form` | `hr.rfid.andromeda.import.wiz` | - |  | `views/import_wizard.xml` |
| `andromeda_welcome_wizard_form` | `hr.rfid.andromeda.welcome.wiz` | - |  | `views/welcome_wizard.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.andromeda.welcome.wiz`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_andromeda_welcome_wiz`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`andromeda_welcome_wiz_own_rule`)

#### `hr.rfid.andromeda.import.wiz`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_andromeda_import_wiz`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`andromeda_import_wiz_own_rule`)

#### `hr.rfid.andromeda.import.users`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_andromeda_import_users`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`andromeda_import_users_own_rule`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `ir.actions.act_window`: 2 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (2): `static/tests/tours/andromeda_import_result_tour.js`, `static/tests/tours/andromeda_import_tour.js`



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

##### How an imported record is recognised again

Every record this wizard creates is registered in Odoo's own external-ID
metadata (`ir.model.data`), against the Andromeda record it came from. That
register is what makes a second run find the first run's work instead of
creating it again - identity is the SOURCE ID, never a name, a code or a card
number.

###### The name

```
__import__.rfid_import_andromeda_{target_model}_{source_table}_{source_id}
```

built by `_xml_id_name(model, source_ref)`; `source_ref` is
`{SRC_*}_{andromeda id}`. The target model is part of the name because one
Andromeda user can land as BOTH an `hr.employee` and a `res.partner`, and both
have to be recognised separately.

###### Helpers on `hr.rfid.andromeda.import.wiz`

| Method | Does |
|---|---|
| `_source_slug()` | The source identity (`SOURCE_SLUG`). Override it if an installation ever needs to keep two Andromeda sources apart. |
| `_xml_id_name(model, source_ref)` / `_xml_id(model, source_ref)` | The name, and the full external ID. |
| `_find_imported(model, source_ref)` | The record an earlier run created for this source record, or an empty recordset. `env.ref(..., raise_if_not_found=False)`. |
| `_mark_imported(record, source_ref)` | Registers a record. Called on EVERY create path: company, contact, department, employee, card, placeholder access group, access-group membership; and for a card the same person already has here under that number. |
| `_imported_people(model)` | `{Andromeda user id: id here}` of the people earlier runs brought into `hr.employee` or `res.partner`; the `SRC_USER` token keeps companies (also `res.partner`) out. |
| `_already_imported_user_ids()` | The user ids of both, so they are not offered for import again. |
| `_cards_here(numbers)` | `{number there: card here}`, archived cards too, in one query. A card of somebody else or an archived one is not taken: `cards_left_out` of the row says so, and the result of the run names it. |
| `_imported_kinds()` | Which of those people are here now, and as what (`employee` or `contact`). With "List people already imported" ticked (`offer_imported`) they are offered again, as what they already are; somebody archived here is not. |

The people of a company who have no department there (number 0) get one
department per company, under the reference `d_0_c_<company number>`.

###### Memberships have TWO guards

`_add_ag_membership` skips a membership when its external ID exists **or** when
the (person, access group) pair is already there. The second guard is not
redundant: memberships created before this module wrote external IDs at all
carry nothing that says they came from here, and without it the first run after
the change would duplicate every one of them.

###### Placeholder access group

A department with no default access group gets a placeholder, registered
against the source access group that made it necessary
(`SRC_PLACEHOLDER_AG`), so a second run reuses it instead of leaving another
one behind.

###### Records marked by an earlier version

Versions before 19.0.1.3.0 registered their work under `__export__` with names
like `andromeda_u_id_7`. Those names are NOT read any more, and there is no
conversion step: on a database imported with an older version, the users
concerned are offered again and accepted as new. A site in that position should
be checked before a repeat import is run.

###### Tests

`tests/test_import_wizard.py` - the create paths and their repeats (company,
department, employee, contact), an access group is not given twice (by external
ID, and by the pair guard for memberships that predate it), the placeholder is
reused, one badge stays one card, a door keeps exactly one way in, a visitor's
badge is not handed out twice, and a card switched off in Andromeda is not
reissued as a second working copy. The Firebird calls are patched out
(`_do_fb_sql_context`), so no server is needed - and none is needed for any of
this logic.

##### What the constants of the import mean

- **`LEDGER_MODULE`** = `'__import__'` - the `ir.model.data` module every record
  created here is registered under. It is what core's own `BaseModel.load()`
  writes for imported rows, so a second run recognises the first run's work
  exactly the way core would.
- **`SOURCE_SLUG`** = `'andromeda'` - the source identity inside the external
  ID. One slug for every Andromeda source: the Firebird connection exposes no
  stable installation identifier (the IP can change between runs and the
  database path is the same on every default install).
- **`SRC_USER`/`SRC_COMPANY`/`SRC_DEPARTMENT`/`SRC_ACCESS_GROUP`/`SRC_TAG`/`SRC_AG_USER`/`SRC_PLACEHOLDER_AG`**
  = `'u'`/`'c'`/`'d'`/`'ag'`/`'tag'`/`'agu'`/`'placeholder'` - source TABLE
  tokens. USERS and COMPANY both land in `res.partner`, so the reference has to
  say which Andromeda table an id came from, or user 7 and company 7 are the
  same record.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (4)

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [FIX] hr_rfid_andromeda_import: drop @api.returns decorators ...

Commit `5f1c3fa934` (2026-05-03): [FIX] hr_rfid_andromeda_import: drop @api.returns decorators (removed in v19)

#### Fix: v2.1 Added portal functionality, barcode generation and RFID ...

Commit `3c84986ac4` (2023-07-24): v2.1 Added portal functionality, barcode generation and RFID services. Many bugfixes

#### Fix: fix from 14.0

Commit `8a074b5388` (2022-05-12): fix from 14.0


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_andromeda_import`
- Source digest: `sha256:4491c89f5e08cbe0c3bd2b218b828f5ca3a1ae0d365d2453cbd8b452a0f9380a`
- Generated at: `2027-01-01T23:06:52+00:00`
- Generator: `polimex_module_knowledge`
