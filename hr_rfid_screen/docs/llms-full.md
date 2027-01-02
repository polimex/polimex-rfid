---
id: hr_rfid_screen
title: RFID Messages on the Screen Next to a Door
module: hr_rfid_screen
module_version: 20.0.1.0.2
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Why a card was refused, a note for the person, attendance recorded
last_updated: '2027-01-01'
source_digest: sha256:7cae495702c8220d9cedb873f482a714931e2123ee03af1a48593f17febcbaa2
depends:
- hr_rfid
entities:
  primary: hr.rfid.screen.note
  related:
  - hr.rfid.screen
  - hr.rfid.screen.message
  - hr.rfid.webstack
  - res.partner
keywords:
- attendance
- card
- message
- note
- partner
- person
- recorded
- refused
- res
- rfid
- screen
- webstack
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: false
auto_install: false
counts:
  models: 5
  views: 14
  access_rules: 1
  record_rules: 2
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:831f678acf00c6b3d4d77c6fc11eae4df16a13fa0f1917b853b6e45bffd5fbff
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:24446e87295d4c367731df59669a39628553c8bc5a2a57f92fa79c094faef7a9
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Messages on the Screen Next to a Door - `hr_rfid_screen` v20.0.1.0.2

Why a card was refused, a note for the person, attendance recorded

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_screen`
- **Version**: `20.0.1.0.2`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`

### README (verbatim)

============================================
RFID Messages on the Screen Next to a Door
============================================

A screen that a module drives stands next to a door. After a card this module
shows one message on it:

- why the card was refused: outside the allowed hours, already inside, another
  door is open; in any other case the person is sent to the reception;
- a note somebody wrote for this employee or contact;
- that the attendance was recorded, and when, or why it was not. This one is
  offered only when *RFID Attendance* is installed.

When there is more than one thing to say, the refusal goes first, then the
note, then the attendance. No message has the name of the person. A card under
duress brings nothing.

Setting up
==========

A screen appears by itself in *RFID System > Hardware Manager > Screens* when
its module reports it. A manager opens it and

1. chooses the readers it stands next to. Until then nothing is sent, and the
   page says so;
2. switches on the messages it shows. All are off at first. *Attendance Recorded*
   alone needs a reader of a door that counts attendance, and the page says when
   there is none;
3. sets for how many seconds a message stands, 3 to 60.

When the chosen readers are at more than one door, each message begins with the
name of its door.

Usage
=====

Notes
-----

An officer presses *Write a Note* on an employee or a contact, or *New* in
*RFID System > Card Management > Notes*. Everybody at the door can read a note.

A note comes out when the card of the person is accepted. One that did not stand
on the screen long enough, because another message took its place, waits for the
next passage. *Valid Until* is optional: after it the note does not come out.
Of several notes the oldest comes out first, one at each passage. One too long
for a screen does not hold back the others there. A note changed after it was sent
comes out again as it is now. The list of the notes says what keeps each of them
from the screen: no screen shows notes, the person has no active card, the text is
too long.

An officer who sees only their own department may write a note for anybody, and
sees the notes for their department and those they wrote.

What was shown
--------------

*RFID System > Events > Shown on the Screen* lists each message for 30 days: when,
on which screen, what it was about and whether it was shown. The text and the
person are not there.

The language is the one of the person, else the one of the company of the module.
A note is shown as it was written.


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_screen --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.screen` <a id='model-hr-rfid-screen'></a>
Python class `HrRfidScreen` in `models/hr_rfid_screen.py:21`.  Model.  Inherits: `hr.rfid.screen`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `say_refusal` | Boolean | Why a Card Was Refused |  | ✓ | Whoever is refused at the readers of this screen reads why: outside the allowed hours, already inside, another door is open. In any other case the screen sends them to the reception. |
| `say_note` | Boolean | Notes for a Person |  | ✓ | A note written for an employee or a contact comes out here when their card is accepted. Everybody at the door can read it. |
| `say_attendance` | Boolean | Attendance Recorded |  | ✓ | The employee reads that the entry or the exit was recorded, and when, or why it was not. Only at doors that count attendance. |
| `show_s` | Integer | Seconds on the Screen | ✓ | ✓ | For how many seconds a message stands on the screen, 3 to 60. The next message may take its place sooner. |
| `offers_attendance` | Boolean | Offers Attendance |  | - | Attendance is counted by the passages on this system, so the screen can say what was recorded. Computed from the installed applications. |
| `several_doors` | Boolean | Several Doors |  | - | The chosen readers are at more than one door, so each message begins with the name of its door. Computed from the chosen readers. |
| `why_silent` | Char | Why Nothing Is Sent |  | - | What is missing for Odoo to send messages to this screen. Empty when nothing is missing. Computed from the settings of the screen. |

#### Notable methods

- **`_compute_several_doors(self)`** - decorators: `@api.depends`
- **`_compute_why_silent(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_check_show_s(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`

### `hr.rfid.screen.message` <a id='model-hr-rfid-screen-message'></a>
Python class `HrRfidScreenMessage` in `models/hr_rfid_screen.py:253`.  Model.  Inherits: `hr.rfid.screen.message`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `about` | Selection | About |  | ✓ | What the message was about: why a card was refused, a note somebody wrote for the person, or what was recorded as attendance. |
| `note_id` | Many2one → \`hr.rfid.screen.note\` | Personal Note |  | ✓ | The note this message carried to the screen. The note is marked as shown when the module says that the message was. |

### `hr.rfid.screen.note` <a id='model-hr-rfid-screen-note'></a>
Python class `HrRfidScreenNote` in `models/hr_rfid_screen_note.py:7`.  Model.  Description: *Note for a Person on the Screen Next to a Door*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `employee_id` | Many2one → \`hr.employee\` | Employee |  | ✓ | The employee the note is for. It comes out when their card is accepted. |
| `contact_id` | Many2one → \`res.partner\` | Contact |  | ✓ | The contact the note is for, when it is not for an employee. It comes out when their card is accepted. |
| `company_id` | Many2one → \`res.company\` | Company | ✓ | ✓ | The company of the person. For a contact of no company, the one of whoever wrote the note. |
| `text` | Char | Text | ✓ | ✓ | What the person reads on the screen at the next passage, exactly as it is written here. Everybody at the door can read it. |
| `valid_until` | Datetime | Valid Until |  | ✓ | After this moment the note does not come out any more. Empty: it waits until it is shown. |
| `shown_at` | Datetime | Shown At |  | ✓ | When Odoo learned that the note stood on a screen long enough to be read. |
| `shown_screen_id` | Many2one → \`hr.rfid.screen\` | Shown On |  | ✓ | The screen the note was shown on. |
| `state` | Selection | State |  | - | Waiting: it comes out at the next passage of the person. Shown: it stood on a screen. Expired: its time passed before it was shown. Computed from when it was shown and until when it is good. |
| `why_waiting` | Char | What Keeps It From the Screen |  | - | Why the note would not come out as it is now. Empty when nothing is in the way. Computed from the screens that show personal notes and the cards of the person. |

#### Notable methods

- **`_compute_company_id(self)`** - decorators: `@api.depends`
- **`_compute_display_name(self)`** - decorators: `@api.depends`
  - The person, never the text: the name stands where others read it.
- **`_compute_state(self)`** - decorators: `@api.depends`
- **`_search_state(self, operator, value)`** - decorators: `@api.model`
- **`_compute_why_waiting(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_next_for(self, event, screen)`** - decorators: `@api.model`
  - The oldest note that waits for the person of this passage. One that is too long for this screen does not hold back those after it.
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`sudo` · post=-
  - effects: `sudo`
  - touches: `hr.rfid.screen.message`

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstack` in `models/hr_rfid_webstack.py:4`.  Model.  Inherits: `hr.rfid.webstack`.

#### Notable methods

- **`_screens_are_welcome(self)`** - decorators: `@api.model`
  - This module has something to say, so the modules are told that Odoo talks to their screens.

### `res.partner` <a id='model-res-partner'></a>
Python class `ResPartner` in `models/res_partner.py:13`.  Model.  Inherits: `res.partner`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `screen_note_offered` | Boolean | Can Be Left a Note |  | - | Whether a note for the screen next to a door can be left for this contact: a person who is not an employee. Not for a company with people of its own, whose notes are left for each of them. Computed from the contact, its people and its employee. |

#### Notable methods

- **`_compute_screen_note_offered(self)`** - decorators: `@api.depends`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_rfid_screen.py`

- **`SHOW_DEFAULT_S`** *(scalar)* = `10`  - line 9
- **`PASSAGE`** *(scalar)* = `'1'`  - line 10
- **`READER_OUT`** *(scalar)* = `'1'`  - line 12
- **`UNKNOWN_CARD_REFUSED`** *(expression)* = `tuple('4 5 6 8 9 10 12 13 14 16 17 18 32 33 64'.split())`  - line 16
- **`HOTEL_CARD_TAKEN_OUT`** *(scalar)* = `'9'`  - line 18

### `models/res_partner.py`

- **`A_NOTE_CAN_BE_LEFT`** *(collection)* = `[('type', '=', 'contact'), ('child_ids', 'not any', [('type', '=', 'contact')]), ('employee', '=', False)]`  - line 6


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_employee_view_form` | `hr.employee` | - | hr.view_employee_form | `views/hr_employee_views.xml` |
| `hr_rfid_screen_message_view_list` | `hr.rfid.screen.message` | - |  | `views/hr_rfid_screen_message_views.xml` |
| `hr_rfid_screen_message_view_kanban` | `hr.rfid.screen.message` | - |  | `views/hr_rfid_screen_message_views.xml` |
| `hr_rfid_screen_message_view_search` | `hr.rfid.screen.message` | - |  | `views/hr_rfid_screen_message_views.xml` |
| `hr_rfid_screen_note_view_form` | `hr.rfid.screen.note` | - |  | `views/hr_rfid_screen_note_views.xml` |
| `hr_rfid_screen_note_view_form_dialog` | `hr.rfid.screen.note` | - |  | `views/hr_rfid_screen_note_views.xml` |
| `hr_rfid_screen_note_view_list` | `hr.rfid.screen.note` | - |  | `views/hr_rfid_screen_note_views.xml` |
| `hr_rfid_screen_note_view_kanban` | `hr.rfid.screen.note` | - |  | `views/hr_rfid_screen_note_views.xml` |
| `hr_rfid_screen_note_view_search` | `hr.rfid.screen.note` | - |  | `views/hr_rfid_screen_note_views.xml` |
| `hr_rfid_screen_view_form` | `hr.rfid.screen` | - |  | `views/hr_rfid_screen_views.xml` |
| `hr_rfid_screen_view_list` | `hr.rfid.screen` | - |  | `views/hr_rfid_screen_views.xml` |
| `hr_rfid_screen_view_kanban` | `hr.rfid.screen` | - |  | `views/hr_rfid_screen_views.xml` |
| `hr_rfid_screen_view_search` | `hr.rfid.screen` | - |  | `views/hr_rfid_screen_views.xml` |
| `res_partner_view_form` | `res.partner` | - | base.view_partner_form | `views/res_partner_views.xml` |


## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.screen.note`

- **Grant** to `hr_rfid.hr_rfid_group_officer`: create, read, update, delete, all records (`access_hr_rfid_screen_note_officer`)
- **Restriction** for everyone: create, read, update, delete, condition `[('company_id', 'in', company_ids)]` (`hr_rfid_screen_note_rule_company`)
- **Restriction** for everyone: create, read, update, delete, condition `['|', ('create_uid', '=', user.id), ('employee_id.department_id', 'in', user.employee_ids.department_id.ids or [0])] if user.has_group('hr_rfid.hr_rfid_view_own_department') else []` (`hr_rfid_screen_note_rule_own_department`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `ir.actions.act_window`: 4 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (1): `static/tests/tours/hr_rfid_screen_tours.js`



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

- Module: `hr_rfid_screen`
- Source digest: `sha256:7cae495702c8220d9cedb873f482a714931e2123ee03af1a48593f17febcbaa2`
- Generated at: `2027-01-01T23:06:58+00:00`
- Generator: `polimex_module_knowledge`
