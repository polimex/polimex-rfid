---
id: hr_rfid_site_manager
title: RFID Site Manager
module: hr_rfid_site_manager
module_version: 20.0.1.5.15
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: "\n        Add classification of the access control equipment\n    "
last_updated: '2027-01-01'
source_digest: sha256:90cbdd2a9300bfbf649e28b873649f1e488297c0cd94f4c4e618086abd737904
depends:
- hr_rfid
- web_hierarchy
entities:
  primary: hr.rfid.site
  related:
  - hr.rfid.access.group
  - hr.rfid.ctrl
  - hr.rfid.ctrl.alarm.group
  - hr.rfid.door
  - hr.rfid.event.system
  - hr.rfid.event.user
  - hr.rfid.webstack
  - res.partner
  - hr.rfid.webstack.replace.wiz
keywords:
- access
- alarm
- classification
- control
- ctrl
- door
- equipment
- group
- manager
- rfid
- site
license: AGPL-3
author: Polimex Team <software@polimex.co>
category: Administration
installable: true
application: false
auto_install: false
counts:
  models: 10
  views: 18
  access_rules: 1
  record_rules: 1
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:c75437470368339597c035f2e65346baf9fd162ad2db14b2d10f8a7cc7e7dff1
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:016e221f55c709d5f156401842f0f4ebb8b4f17d6204675fb68f1ce5860c7330
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Site Manager - `hr_rfid_site_manager` v20.0.1.5.15


        Add classification of the access control equipment
    

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid_site_manager`
- **Version**: `20.0.1.5.15`
- **Category**: Administration
- **License**: AGPL-3
- **Author**: Polimex Team <software@polimex.co>
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `web_hierarchy`

### README (verbatim)

.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.svg
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: License: AGPL-3

====================
HR RFID Site Manager
====================

Groups access-control equipment into a tree of sites, so a building, a floor
and a room are records an operator can open, instead of a flat list of
webstacks, controllers and doors.

Configuration
-------------

No configuration is required. The module adds a Site Manager menu; create the
first site and attach webstacks, controllers or doors to it.

A site can create its own access group (the *Make access group* option), so
granting somebody the whole building is one assignment rather than one per
door.

The group of a site opens the doors of the site and of every site below it, and
follows the tree: when a floor is added, moved, archived or deleted, or a door is
put on it or taken off it, the groups of all the sites above change at once and
the controllers are told. Whoever makes such a change needs the right to manage
the access groups it touches; otherwise the change is refused. A group gets only
the doors its company may use: its own and those of a module shared with it.
When a module is shared, no longer shared or given to another company, the
groups follow. If somebody in the group would then hold a door through two
groups, the module is still shared; the history of the group says which doors
were left out and why.

The access group shows in *Made by site* which site it belongs to. Only that
group follows the doors, and switching the option off removes it. An access
group you made yourself and linked to the site is never changed and stays; when
the option is switched off, the history of the site names the groups that stay.
Deleting a site deletes every access group linked to it.

Updating from a version before 19.0.1.5.9
-----------------------------------------

Until that version every access group linked to a site with the option on
followed its doors and was removed with the option. The update keeps it so: all
of them are marked as made by the site. To keep one as a group of your own,
empty its *Site* field; with its next change the site makes itself a new group
if it has none left.

Earlier versions left some groups without doors of the sites below. The update
does not open these doors for anybody; it writes a warning in the server log for
every group that differs, with the numbers of the site, the group and the doors.
Until it is brought up to date, such a group gets the doors with the next change
of the site or of a site below it. The same change takes the extra doors in the
warning off the group; whoever is to keep them needs them in another group
first. To bring a group up to date at once, open Site Manager, make a
new empty site with the site in question as its *Parent site*, save, and delete
the empty site.

Usage
-----

Open RFID System > Hardware Manager > Site Manager. Each site shows what
is attached to it - webstacks, controllers, doors, access groups and alarm
line groups - with the counts of everything below it in the tree, and its
own state.

Sites nest: a child site's doors are counted on its parent as well, so the
top of the tree answers "how much equipment does this building hold".

The pages of the site form add what is already in the system and is at no site
yet: doors, controllers, modules, access groups and alarm line groups. An access
group taken off the site there is not deleted and stays with its people. The
group the site made itself cannot be taken off there: switch off *Make access
group* to delete it, or empty its *Site* to keep it as a group of your own.

A contact with sites is offered the access groups of those sites and of the
sites below them, and the groups that belong to no site. A contact without
sites is offered every group.

A site is found by any part of its full name, the path from the top of the
tree: typing "North Building" in a site field offers the building and every
site in it, and "North Building / Floor 2" offers that floor and its rooms,
not floor 2 of another building. The AI assistant finds sites the same way.

The alarm line groups of a site are armed and disarmed from its box in the
tree. The two buttons are shown to who has *View the door arm/disarm buttons*
in their user, and nobody else can send the command.

Contributors
------------

Polimex Holding Development team

Maintainer
----------

.. image:: https://raw.githubusercontent.com/polimex/logos/5c5af675ad5d6ef12bb29664c250196c51ac2bc8/company_logo.png
   :alt: Polimex Logo
   :target: https://polimex.co

This module is created and maintained by the Polimex Dev Team.


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid_site_manager --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.access.group` <a id='model-hr-rfid-access-group'></a>
Python class `HrRFIDAccessGroup` in `models/hr_rfid_access_group.py:5`.  Model.  Inherits: `hr.rfid.access.group`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Site this access group is linked to. Only a group the site made itself follows the doors of the site and its child sites; any other keeps the doors you gave it. Deleted when the site is deleted. |
| `made_by_site_id` | Many2one → \`hr.rfid.site\` | Made by site |  | ✓ | The site this group belongs to, because its option Make access group is on: the group follows the doors of the site and is removed when the option is switched off. Empty for a group a person made. |

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`raise:UserError` · post=-
  - effects: `raise:UserError`

### `hr.rfid.ctrl` <a id='model-hr-rfid-ctrl'></a>
Python class `HrRfidController` in `models/hr_rfid_ctrl.py:4`.  Model.  Inherits: `hr.rfid.ctrl`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Physical site where this controller is installed. Used for organizing controllers by location and for site-based access control and reporting. |

### `hr.rfid.ctrl.alarm.group` <a id='model-hr-rfid-ctrl-alarm-group'></a>
Python class `HrRfidCtrlAlarmGroup` in `models/hr_rfid_ctrl_alarm_group.py:3`.  Model.  Inherits: `hr.rfid.ctrl.alarm.group`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Site where this alarm group is active. Used for organizing security systems by location and enabling site-wide alarm control operations. |

### `hr.rfid.door` <a id='model-hr-rfid-door'></a>
Python class `HrRFIDDoor` in `models/hr_rfid_door.py:4`.  Model.  Inherits: `hr.rfid.door`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Physical site where this door is located. Doors are automatically included in site access groups and used for hierarchical access control. |

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.event.system` <a id='model-hr-rfid-event-system'></a>
Python class `HrRfidSystemEvent` in `models/hr_rfid_event_system.py:7`.  Model.  Inherits: `hr.rfid.event.system`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | - | Where it happened: the site of the door, else of the controller, else of the module. |

#### Notable methods

- **`_compute_site_id(self)`** - decorators: `@api.depends`

### `hr.rfid.event.user` <a id='model-hr-rfid-event-user'></a>
Python class `HrRfidUserEvent` in `models/hr_rfid_event_user.py:4`.  Model.  Inherits: `hr.rfid.event.user`.  Description: *RFID User Event*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Site where this RFID event occurred, computed automatically from the door, controller, or webstack location. • Source: Determined from door location, controller site, or webstack site • Purpose: Enables site-based filtering and reporting of access events • Usage: Track activity by location, generate site-specific reports This field helps analyze access patterns and security events by physical location. |

#### Notable methods

- **`_compute_site_id(self)`** - decorators: `@api.depends`

### `hr.rfid.site` <a id='model-hr-rfid-site'></a>
Python class `HrRFIDSite` in `models/hr_rfid_site.py:15`.  Model.  Inherits: `mail.thread`, `avatar.mixin`.  Description: *Building manager site classification*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Name of the site (building, floor, room, etc.). Must be unique within the parent site. |
| `complete_name` | Char | Complete Name |  | ✓ | The site with every site above it, for example North Building / Floor 2 / Room 5. A search for a site finds it by any part of this path. |
| `active` | Boolean | Active |  | ✓ | Uncheck to archive this site. Archived sites are hidden from most views but preserve historical data. |
| `color` | Integer | Color Index |  | ✓ | Color coding for visual identification in hierarchy view. Choose different colors to distinguish site types or importance levels. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns this site. Used for multi-company access control and data separation. |
| `make_access_group` | Boolean | Make access group |  | ✓ | Automatically create and maintain an access group for this site. • When enabled: Creates an access group containing all doors in this site and child sites • Access control: Assign people to this group to grant access to all site doors • Automatic updates: Door changes and sites added, moved, archived or deleted below update the access group • A door of another company: Joins the group while its module is shared with the company of the group • When switched off: Removes the group the site made • Groups you made yourself and linked to the site: Never changed and never removed by this option Useful for: Building access, department access, or hierarchical permissions. |
| `parent_path` | Char | Parent Path |  | ✓ |  |
| `parent_id` | Many2one → \`hr.rfid.site\` | Parent site |  | ✓ | Parent site in the hierarchy. For example: Building > Floor > Room. Leave empty for top-level sites. Prevents deletion if child sites exist. |
| `child_ids` | One2many → \`hr.rfid.site\` | Child sites |  | ✓ | Sites that are hierarchically below this site. For example: floors within a building, or rooms within a floor. Child sites inherit access permissions when using access groups. |
| `webstack_ids` | One2many → \`hr.rfid.webstack\` | Modules |  | ✓ | RFID communication modules (webstacks) installed at this site. Each module can manage multiple controllers and provides network connectivity. |
| `controller_ids` | One2many → \`hr.rfid.ctrl\` | Controllers |  | ✓ | RFID controllers located at this site. Controllers manage individual doors and readers, handling access control decisions and event logging. |
| `door_ids` | One2many → \`hr.rfid.door\` | Doors |  | ✓ | Physical doors and access points at this site. Each door can have entry and exit readers for tracking person movement and access control. |
| `child_door_ids` | One2many → \`hr.rfid.door\` | Child doors |  | - | The doors of all active sites below this one, without its own doors. Computed from the Site of each door; the access group the site makes opens them too. |
| `access_group_ids` | One2many → \`hr.rfid.access.group\` | Access groups |  | ✓ | Access groups linked to this site: the one the site made, when Make access group is on, and those a person linked. Only the first follows the doors of the site and its child sites. |
| `alarm_line_group_ids` | One2many → \`hr.rfid.ctrl.alarm.group\` | Alarm Groups |  | ✓ | Security alarm groups configured for this site. Used for arming/disarming security systems and managing intrusion detection across the site. |
| `state` | Selection | Alarm Group State |  | - | Current security state of alarm groups at this site. Shows whether security systems are armed or disarmed. Changes automatically when alarm state changes. |
| `child_count` | Integer | Child Count |  | - | Number of child sites under this site in the hierarchy. |
| `webstack_count` | Integer | Module Count |  | - | Number of RFID communication modules (webstacks) at this site and the sites below it. |
| `controller_count` | Integer | Controller Count |  | - | Number of RFID controllers at this site and the sites below it. |
| `door_count` | Integer | Door Count |  | - | Number of doors and access points at this site and the sites below it. |
| `access_group_count` | Integer | Access Group Count |  | - | Number of access groups linked to this site and the sites below it. |
| `alarm_line_group_count` | Integer | Alarm Line Group Count |  | - | Number of security alarm groups configured for this site and the sites below it. |

#### Notable methods

- **`_compute_count(self)`** - decorators: `@api.depends`
- **`_compute_complete_name(self)`** - decorators: `@api.depends`
- **`_compute_display_name(self)`** - decorators: `@api.depends`
- **`_compute_child_door_ids(self)`** - decorators: `@api.depends`
- **`create_child(self)`** - decorators: -
- **`get_child_access_groups(self)`** - decorators: -
  - touches: `hr.rfid.access.group`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `write``
- **`get_children_site_ids(self)`** - decorators: -
  - touches: `hr.rfid.site`
- **`get_site_hierarchy(self)`** - decorators: -
- **`open_child_site_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`open_door_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`open_controller_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`open_webstack_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`open_access_group_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`open_alarm_line_group_list_action(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`arm(self)`** - decorators: -
- **`disarm(self)`** - decorators: -

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRFIDWebStack` in `models/hr_rfid_webstack.py:4`.  Model.  Inherits: `hr.rfid.webstack`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_id` | Many2one → \`hr.rfid.site\` | Site |  | ✓ | Physical site where this communication module (webstack) is installed. Used for organizing network infrastructure and site-based management. |

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - calls `super() `write``

### `res.partner` <a id='model-res-partner'></a>
Python class `ResPartner` in `models/res_partner.py:4`.  Model.  Inherits: `res.partner`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `site_ids` | Many2many → \`hr.rfid.site\` | Sites |  | ✓ | Sites where this person has access or is responsible for. • For employees: Sites where they work or have access • For visitors: Sites they are permitted to visit • For companies: Sites they manage or have contracts with This affects which access groups are available for assignment. |

#### Notable methods

- **`default_get(self, fields)`** - decorators: `@api.model`
  - Contacts are made by people who do not work with sites as well: they have none to pass on, and even an empty list would be refused to them.
  - calls `super() `default_get``
  - touches: `hr.rfid.site`

### `hr.rfid.webstack.replace.wiz` <a id='model-hr-rfid-webstack-replace-wiz'></a>
Python class `HrRfidWebstackReplaceWiz` in `wizards/hr_rfid_webstack_replace_wiz.py:5`.  TransientModel (wizard).  Inherits: `hr.rfid.webstack.replace.wiz`.

#### Notable methods

- **`confirm_transfer(self)`** - decorators: -
  - calls `super() `confirm_transfer``


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_rfid_site.py`

- **`STRUCTURE_FIELDS`** *(collection)* = `{'make_access_group', 'parent_id', 'active'}`  - line 5
- **`COUNTED_WITH_THOSE_BELOW`** *(collection)* = `{'webstack_count': 'webstack_ids', 'controller_count': 'controller_ids', 'door_count': 'door_ids', 'access_group_count': 'access_group_ids', 'alarm_line_group_count': 'alarm_line_group_ids'}`  - line 6


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_rfid_access_group_view_form_inherit` | `hr.rfid.access.group` | - | hr_rfid.hr_rfid_access_group_view_form | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_view_tree_inherit` | `hr.rfid.access.group` | - | hr_rfid.hr_rfid_access_group_view_list | `views/hr_rfid_access_group.xml` |
| `hr_rfid_ctrl_view_form_inherit` | `hr.rfid.ctrl` | - | hr_rfid.hr_rfid_controller_view_form | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_controller_view_search` | `hr.rfid.ctrl` | - | hr_rfid.hr_rfid_controller_view_search | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_controller_view_kanban` | `hr.rfid.ctrl` | - | hr_rfid.hr_rfid_controller_view_kanban | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_ctrl_alarm_group_form_view_inherit` | `hr.rfid.ctrl.alarm.group` | - | hr_rfid.hr_rfid_ctrl_alarm_group_form_view | `views/hr_rfid_ctrl_alarm_line.xml` |
| `hr_rfid_door_view_form_inherit` | `hr.rfid.door` | - | hr_rfid.hr_rfid_door_view_form | `views/hr_rfid_door.xml` |
| `hr_rfid_door_view_kanban_inherit` | `hr.rfid.door` | - | hr_rfid.hr_rfid_door_view_kanban | `views/hr_rfid_door.xml` |
| `hr_rfid_user_ev_view_form_inherit` | `hr.rfid.event.user` | - | hr_rfid.hr_rfid_user_ev_view_form | `views/hr_rfid_event_user.xml` |
| `hr_rfid_user_ev_view_tree_inherit` | `hr.rfid.event.user` | - | hr_rfid.hr_rfid_user_ev_view_list | `views/hr_rfid_event_user.xml` |
| `hr_rfid_site_view_tree` | `hr.rfid.site` | - |  | `views/hr_rfid_site.xml` |
| `hr_rfid_site_view_form` | `hr.rfid.site` | - |  | `views/hr_rfid_site.xml` |
| `view_site_filter` | `hr.rfid.site` | - |  | `views/hr_rfid_site.xml` |
| `hr_rfid_site_hierarchy_view` | `hr.rfid.site` | - |  | `views/hr_rfid_site.xml` |
| `hr_rfid_webstack_view_form_inherit` | `hr.rfid.webstack` | - | hr_rfid.hr_rfid_webstack_view_form | `views/hr_rfid_webstack.xml` |
| `webstack_view_search_inherit` | `hr.rfid.webstack` | - | hr_rfid.webstack_view_search | `views/hr_rfid_webstack.xml` |
| `hr_rfid_webstack_view_kanban` | `hr.rfid.webstack` | - | hr_rfid.hr_rfid_webstack_view_kanban | `views/hr_rfid_webstack.xml` |
| `hr_view_partner_form_inherit_rfid_site` | `res.partner` | - | hr_rfid.hr_view_partner_form_inherit_hr_rfid | `views/res_partner_views.xml` |

#### Sample XPath operations

- In `hr_rfid_access_group_view_form_inherit`:
  - `//form/sheet/group [inside]`

- In `hr_rfid_access_group_view_tree_inherit`:
  - `//field[@name='company_id'] [before]`
  - `//list [attributes]`

- In `hr_rfid_controller_view_search`:
  - `//field[@name='sw_version'] [after]`

- In `hr_rfid_controller_view_kanban`:
  - `//field[@name='emergency_state'] [after]`
  - `//ul[hasclass('list-unstyled', 'text-muted', 'small')] [inside]`

- In `hr_rfid_ctrl_alarm_group_form_view_inherit`:
  - `//group [inside]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_guard`, `group_own_sites`, `group_`


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `hr.rfid.site`

- **Grant** to `hr_rfid_site_manager.group_guard`: create, read, update, delete, all records (`access_hr_rfid_site`)
- **Restriction** for everyone: create, read, update, delete, condition `[('company_id', 'in', company_ids + [False])]` (`ir_rule_hr_rfid_site_multi_company`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `hr.rfid.site`: 12 record(s)
- `ir.actions.act_window`: 2 record(s)
- `res.partner`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**OWL components**: `SiteChart`


**JS files** (1): `static/src/components/site_chart/site_chart.js`


**SCSS files** (1): `static/src/components/site_chart/site_chart.scss`


**QWeb templates** (1): `static/src/components/site_chart/site_chart.xml`


**Asset bundles extended in the manifest**: `web.assets_backend`, `web.assets_unit_tests` (tests only), `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (4): `static/tests/site_chart.test.js`, `static/tests/tours/group_of_a_building_tour.js`, `static/tests/tours/new_site_is_filled_tour.js`, `static/tests/tours/site_chart_navigation_tour.js`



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
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (4)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [FIX] hr_rfid_site_manager: site_chart click navigation + Hoot tests

Commit `9d0b24319b` (2026-05-01): [FIX] hr_rfid_site_manager: site_chart click navigation + Hoot tests

#### Fix: [FIX] hr_rfid_site_manager: Fix XPath inheritance and improve ...

Commit `50d27edfbb` (2025-11-03): [FIX] hr_rfid_site_manager: Fix XPath inheritance and improve documentation


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid_site_manager`
- Source digest: `sha256:90cbdd2a9300bfbf649e28b873649f1e488297c0cd94f4c4e618086abd737904`
- Generated at: `2027-01-01T23:06:59+00:00`
- Generator: `polimex_module_knowledge`
