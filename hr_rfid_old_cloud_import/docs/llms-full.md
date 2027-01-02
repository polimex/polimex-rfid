---
id: hr_rfid_old_cloud_import
title: RFID Polimex Old Cloud Import
module: hr_rfid_old_cloud_import
module_version: 20.0.1.3.4
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Import access control data from my.polimex.online and schoolsafety.online
last_updated: '2027-01-01'
source_digest: sha256:e744168d968567aa05f6e708fe34df9a6a2f4856d1d86c75493f2144c4d6275f
depends:
- hr_rfid
entities:
  primary: hr.rfid.old.cloud.import.wiz
  related:
  - hr.rfid.old.cloud.import.users
  - hr.rfid.old.cloud.welcome.wiz
keywords:
- access
- cloud
- control
- data
- from
- import
- old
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
  sha256: sha256:7d6fb2756374f9beeeb3f775d2725d1c821b218c50aebc72fa4c7451a5919d93
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:f5fccc63d9a8613e11bb4324167184a02fb6f0aaf3f35b41fb09ed7d72b32540
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Polimex Old Cloud Import - `hr_rfid_old_cloud_import` v20.0.1.3.4

Import access control data from my.polimex.online and schoolsafety.online

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_old_cloud_import`
- **Version**: `20.0.1.3.4`
- **Category**: HR
- **License**: AGPL-3
- **Author**: Polimex
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`

### README (verbatim)

#### Introduction
This module extends the RFID Access Control (hr_rfid) module, allowing it to import user data from Cloud based Access Control System by Polimex

https://my.polimex.online

https://schoolsafety.online

#### Features
* Import all Users and cards.
* Import All Access Control Groups.
* Import all Access Users Rights.

Controllers, modules and user events are not imported.

People of a customer who are in no department there get a department with the name
of the customer. An employee with no department at all comes with the cards but
without access. After every import a message says how many people were imported
and how many came without access.

#### Configuration

Nothing has to be set up after the module is installed: everything the import
asks for is chosen in its own windows, each time it is run.

- In the first window: the cloud, the access token, and whether people come as
  employees or as contacts.
- In the second window: the department for employees who have none in the old
  cloud, and the company for contacts.

#### Usage

1. Switch on the developer mode (the menu is shown only there).
2. As an administrator of the access control, open RFID System > Hardware
   Manager > Old Cloud Import.
3. Choose the cloud, paste the access token from your account there and press
   "Check Connection & continue".
4. Tick the people to import and press "Start Full Import".

The access token is used for this import only. It is cleaned from Odoo together
with the window, about an hour after it was typed; after that the import asks
for it again.

When the old cloud cannot be read, the window says what to check. The exact
reason is in the log of the server, without the access token.

#### Running the import again

The import can be run as often as you like. Everything it creates is marked
with the cloud record it came from, so a later run finds that work instead of
doing it a second time:

- Somebody already imported is not offered in the list again; the window says how
  many there are. With "List people already imported" ticked in the first window
  they are listed too, and importing them gives them the cards and access groups
  they have in the old cloud and not in Odoo. That includes a card deleted or
  access taken away in Odoo while the old cloud still has it, so take it away
  there as well. Somebody archived in Odoo is not offered.
- A customer, a department, a person or a card that is already here is used as
  it is - no second copy is made.
- An access group somebody already has is not given to them again.
- A card entered in Odoo by hand is recognised by its number when the same person
  has it. When somebody else has the number, or the card is archived, it is left
  out and the message names it. The other cards still come.
- Access through a group that is not in Odoo yet is left out, and the message says
  for how many people. Import the access groups and then these people again.

The two clouds are kept apart, so the same record number on
my.polimex.online and on schoolsafety.online is never taken for the same
person. Nothing is deleted, and nothing already corrected here is overwritten.

**One thing to check first.** Databases filled by a version of this import from
before August 2026 were marked in a different way, which the current version
does not read. On such a database the people imported back then are offered
again and would come in as new records. If you are not sure which case you are
in, import one person first and see whether a second copy appears before doing
the rest.

#### Requirements

* No

```console

```


* PIP envirement

```code

```

* Token from old account


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_old_cloud_import --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.old.cloud.import.users` <a id='model-hr-rfid-old-cloud-import-users'></a>
Python class `OldCloudImportusers` in `models/import_wizard.py:42`.  TransientModel (wizard).  Description: *Old Cloud Import Users*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `do_import` | Boolean | Do Import |  | ✓ | Tick the user to include them in the import run. Auto-set to True when you change Import As. |
| `import_as` | Selection | Import As |  | ✓ | Whether this particular user becomes an hr.employee or a res.partner in Odoo. Defaults from the welcome wizard's Default Import As; override per row. |
| `u_id` | Integer | Internal ID |  | ✓ | Numeric user ID in the source cloud. Used as the dedup key during import. |
| `u_code` | Char | User code |  | ✓ | External / facility user code from the source cloud (often the RFID card number). |
| `u_name` | Char | User name |  | ✓ | Display name as stored in the source cloud — used as Odoo record name when the structured first/second/last name fields are empty. |
| `u_fname` | Char | First Name |  | ✓ | First name field from the source cloud. Maps to res.partner.firstname / hr.employee personal name. |
| `u_sname` | Char | Second Name |  | ✓ | Middle / second name field from the source cloud. |
| `u_lname` | Char | Last Name |  | ✓ | Last name / surname field from the source cloud. |
| `d_id` | Integer | Department ID |  | ✓ | Numeric department ID from the source cloud. Translated to a local hr.department via the welcome-wizard mapping. |
| `d_name` | Char | Department Name |  | ✓ | Department display name from the source cloud — shown here for human cross-check. |
| `c_id` | Integer | Company ID |  | ✓ | Numeric company ID from the source cloud. Translated to a local res.company via company_dict. |
| `c_name` | Char | Company Name |  | ✓ | Company display name from the source cloud — shown here for human cross-check. |
| `json_data` | Char | Json Data |  | ✓ | Full raw JSON record from the source cloud, kept for audit and for replay if the import needs to be re-run after a mapping fix. |
| `already_here` | Boolean | Already Here |  | ✓ | Imported before. Importing the person again adds only the cards and access groups they have in the old system and not in Odoo. |
| `cards_left_out` | Text | Cards Left Out |  | ✓ | Cards of the person that did not come, and why. |
| `access_left_out` | Boolean | Access Left Out |  | ✓ | The person has access in the old system through a group that is not in Odoo. |
| `import_id` | Many2one → \`hr.rfid.old.cloud.import.wiz\` | Import |  | ✓ | Parent import-run wizard this user row belongs to. Set automatically when the wizard fetches the user list. |

#### Notable methods

- **`get_full_name(self)`** - decorators: -
- **`get_record_for_note(self)`** - decorators: -
- **`import_row(self)`** - decorators: -
  - effects: `log_debug`

### `hr.rfid.old.cloud.import.wiz` <a id='model-hr-rfid-old-cloud-import-wiz'></a>
Python class `OldCloudImportWiz` in `models/import_wizard.py:140`.  TransientModel (wizard).  Inherits: `hr.rfid.old.cloud.welcome.wiz`, `balloon.mixin`.  Description: *Import*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `url_token` | Char | Url Token |  | ✓ |  |
| `default_department` | Many2one → \`hr.department\` | Default Department |  | ✓ | Use this department if Employee have no Company and Department |
| `force_default_department` | Boolean | Force Default Department |  | ✓ | Force use only this department for selected import |
| `default_company` | Many2one → \`res.partner\` | Default Company |  | ✓ | Use this company if Contact have no Company and Department |
| `force_default_company` | Boolean | Force Default Company |  | ✓ | Force use only this company for selected import |
| `already_here_count` | Integer | Already Here Count |  | ✓ | People of the other system who were imported before and are not in the list. |
| `not_offered_count` | Integer | Not Offered Count |  | ✓ | People of the other system who were imported before and are not in the list, because they are archived in Odoo or in a company that is not selected. |
| `users_ids` | One2many → \`hr.rfid.old.cloud.import.users\` | Users |  | ✓ | Users discovered in the source cloud. Operator picks per-row which ones to import and as what (contact vs employee). |
| `import_as` | Selection | Import As |  | ✓ | Bulk-applied default for the per-row Import As column. Changing this rewrites every users_ids row. |
| `select_all` | Boolean | Select All |  | ✓ | Master toggle that ticks/un-ticks the do_import flag on every users_ids row. |
| `user_data` | Char | User Data |  | ✓ | Raw payload received from the source cloud's user list endpoint, kept for diagnostics if the row-level parse misbehaves. |

#### Notable methods

- **`go_back(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`default_get(self, fields_list)`** - decorators: `@api.model`
  - calls `super() `default_get``
  - touches: `hr.rfid.old.cloud.import.users`
- **`_cloud_window(self)`** - decorators: `@api.model`
  - The first window, where the access token was typed.
  - effects: `raise:UserError`
  - touches: `hr.rfid.old.cloud.welcome.wiz`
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

### `hr.rfid.old.cloud.welcome.wiz` <a id='model-hr-rfid-old-cloud-welcome-wiz'></a>
Python class `OldCloudWelcomeWiz` in `models/welcome_wizard.py:12`.  TransientModel (wizard).  Description: *Old Polimex Cloud Import Welcome*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `url_domain` | Selection | Url Domain |  | ✓ | Which legacy cloud to import from — the public Polimex cloud or the School Safety variant. Determines the API base URL used by the wizard. |
| `url_token` | Char | Access token | ✓ | ✓ | Bearer token that authenticates this Odoo instance with the legacy cloud's REST API. Generate one from your account on the source cloud (My account → API Keys) and paste it here. |
| `users_count` | Integer | Users Count |  | ✓ | Number of users discovered in the source cloud after Test Connection — informational, used to estimate import volume. |
| `company_dict` | Char | Company Dict |  | ✓ | Internal mapping JSON (source-cloud company ID → local res.company ID) cached after Test Connection. Not user-editable. |
| `ag_dict` | Char | Ag Dict |  | ✓ | Internal mapping JSON (source-cloud access-group ID → local hr.rfid.access.group ID) cached after Test Connection. Not user-editable. |
| `connection_checked` | Boolean | Connection Checked |  | ✓ | True after Test Connection succeeded and the mapping dictionaries are populated. Gates the Import button. |
| `default_import_as` | Selection | Default Import As |  | ✓ | How users from the source cloud become Odoo records — Employees: imported into hr.employee (full HR profile); Contacts: imported into res.partner (lighter, suitable for visitors). |
| `import_hardware` | Boolean | Import Hardware |  | ✓ | Include webstacks, controllers, doors and readers in the import. |
| `import_access_groups` | Boolean | Import Access Groups |  | ✓ | Include access groups and their door bindings in the import. |
| `import_users` | Boolean | Import Users |  | ✓ | Include users (employees or contacts depending on Default Import As) and their card assignments. |
| `import_events` | Boolean | Import Events |  | ✓ | Include the historical access-event log. May be large — disable for a faster first import and re-run separately later. |
| `offer_imported` | Boolean | List people already imported |  | ✓ | People imported before are listed too. Importing them again gives them every card and access group the old system still has for them, also those taken away in Odoo. Nothing else about them is changed. |

#### Notable methods

- **`do_check_connection(self)`** - decorators: -
  - touches: `ir.actions.act_window`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/import_wizard.py`

- **`LEDGER_MODULE`** *(scalar)* = `'__import__'`  - line 17
- **`SOURCE_SLUG_BY_DOMAIN`** *(collection)* = `{'pc': 'old_cloud_pc', 'ss': 'old_cloud_ss'}`  - line 22
- **`DEFAULT_SOURCE_DOMAIN`** *(scalar)* = `'pc'`  - line 26
- **`SRC_USER`** *(scalar)* = `'u'`  - line 30
- **`SRC_COMPANY`** *(scalar)* = `'c'`  - line 31
- **`SRC_DEPARTMENT`** *(scalar)* = `'d'`  - line 32
- **`SRC_ACCESS_GROUP`** *(scalar)* = `'ag'`  - line 33
- **`SRC_TAG`** *(scalar)* = `'tag'`  - line 34
- **`SRC_AG_USER`** *(scalar)* = `'agu'`  - line 35
- **`SRC_PLACEHOLDER_AG`** *(scalar)* = `'placeholder'`  - line 36
- **`NAMED_CARDS`** *(scalar)* = `10`  - line 39


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `old_cloud_import_wizard_form` | `hr.rfid.old.cloud.import.wiz` | - |  | `views/import_wizard.xml` |
| `old_cloud_welcome_wizard_form` | `hr.rfid.old.cloud.welcome.wiz` | - |  | `views/welcome_wizard.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.old.cloud.welcome.wiz`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_old_cloud_welcome_wiz`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`old_cloud_welcome_wiz_own_rule`)

#### `hr.rfid.old.cloud.import.wiz`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_old_cloud_import_wiz`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`old_cloud_import_wiz_own_rule`)

#### `hr.rfid.old.cloud.import.users`

- **Grant** to `hr_rfid.hr_rfid_group_manager`: create, read, update, delete, all records (`access_hr_rfid_old_cloud_import_users`)
- **Restriction** for everyone: create, read, update, delete, condition `[('create_uid', '=', user.id)]` (`old_cloud_import_users_own_rule`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `ir.actions.act_window`: 2 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (2): `static/tests/tours/old_cloud_import_result_tour.js`, `static/tests/tours/old_cloud_import_tour.js`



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
metadata (`ir.model.data`), against the cloud record it came from. That register
is what makes a second run find the first run's work instead of creating it
again - identity is the SOURCE ID, never a name, a code or a card number.

###### The name

```
__import__.rfid_import_{old_cloud_pc|old_cloud_ss}_{target_model}_{source_table}_{source_id}
```

built by `_xml_id_name(model, source_ref)`; `source_ref` is
`{SRC_*}_{cloud id}`. The target model is part of the name because one cloud
holder can land as BOTH an `hr.employee` and a `res.partner`, and both have to
be recognised separately. The cloud is part of it because the two clouds number
their records independently - `tests/test_import_idempotency.py::test_the_two_clouds_never_share_an_external_id`
pins exactly that.

###### Helpers on `hr.rfid.old.cloud.import.wiz`

| Method | Does |
|---|---|
| `_source_slug()` | The identity of the cloud this run reads, from `url_domain` through `SOURCE_SLUG_BY_DOMAIN`. |
| `_xml_id_name(model, source_ref)` / `_xml_id(model, source_ref)` | The name, and the full external ID. |
| `_find_imported(model, source_ref)` | The record an earlier run created for this source record, or an empty recordset. `env.ref(..., raise_if_not_found=False)` - which is NOT filtered by `active`, so an archived record is still recognised. |
| `_mark_imported(record, source_ref)` | Registers a record. Called on EVERY create path: customer, contact, department, employee, card, placeholder access group, access-group membership; and for a card the same person already has here under that number. |
| `_imported_people(model)` | `{cloud user id: id here}` of the people earlier runs brought into `hr.employee` or `res.partner`; the `SRC_USER` token keeps customers (also `res.partner`) out. |
| `_already_imported_user_ids()` | The user ids of both, so they are not offered for import again. |
| `_cards_here(numbers)` | `{number there: card here}`, archived cards too, in one query. A card of somebody else or an archived one is not taken: `cards_left_out` of the row says so, and the result of the run names it. |
| `_imported_kinds()` | Which of those people are here now, and as what (`employee` or `contact`). With "List people already imported" ticked (`offer_imported`) they are offered again, as what they already are; somebody archived here is not. |

The people of a customer who have no department there (number 0) get one
department per customer, under the reference `d_0_c_<customer number>`.

###### Memberships have TWO guards

`_add_ag_membership` skips a membership when its external ID exists **or** when
the (person, access group) pair is already there. The second guard is not
redundant: memberships created before this module wrote external IDs at all
carry nothing that says they came from here, and without it the first run after
the change would duplicate every one of them.

###### Records marked by an earlier version

Versions before 19.0.1.2.0 registered their work under `__export__` with names
like `old_cloud_u_id_7`. Those names are NOT read any more, and there is no
conversion step: on a database imported with an older version, the holders
concerned are offered again and accepted as new. A site in that position should
be checked before a repeat import is run.

###### Tests

`tests/test_import_idempotency.py` - a second run creates no second employee or
contact, gives no access group twice (by external ID, and by the pair guard for
memberships that predate it), reuses the placeholder group, keeps one badge as
one card, leaves a door with exactly one way in, does not hand a visitor the
same badge twice, and keeps the two clouds apart. The cloud HTTP calls are
patched out, so nothing goes to the network.

##### What the constants of the import mean

- **`LEDGER_MODULE`** = `'__import__'` - the `ir.model.data` module every record
  created here is registered under. It is what core's own `BaseModel.load()`
  writes for imported rows, so a second run recognises the first run's work
  exactly the way core would.
- **`SOURCE_SLUG_BY_DOMAIN`** = `{'pc': 'old_cloud_pc', 'ss': 'old_cloud_ss'}`,
  **`DEFAULT_SOURCE_DOMAIN`** = `'pc'` - the source identity inside the external
  ID. The two legacy clouds (my.polimex.online and schoolsafety.online) are
  separate installations with their own record numbering, so each gets its own
  slug and holder 7 on one is never taken for holder 7 on the other. An
  unrecognised domain falls back to `old_cloud_{domain}`.
- **`SRC_USER`/`SRC_COMPANY`/`SRC_DEPARTMENT`/`SRC_ACCESS_GROUP`/`SRC_TAG`/`SRC_AG_USER`/`SRC_PLACEHOLDER_AG`**
  = `'u'`/`'c'`/`'d'`/`'ag'`/`'tag'`/`'agu'`/`'placeholder'` - source TABLE
  tokens. Holders and customers both land in `res.partner`, so the reference has
  to say which of them an id came from.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (2)

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [FIX] hr_rfid_old_cloud_import: smoke test must supply url_token now

Commit `f2078ff86c` (2026-05-14): [FIX] hr_rfid_old_cloud_import: smoke test must supply url_token now


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_old_cloud_import`
- Source digest: `sha256:e744168d968567aa05f6e708fe34df9a6a2f4856d1d86c75493f2144c4d6275f`
- Generated at: `2027-01-01T23:06:57+00:00`
- Generator: `polimex_module_knowledge`
