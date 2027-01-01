---
id: spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost
title: Labour Cost Dashboard
module: spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost
module_version: 19.0.1.0.2
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Ready-made Dashboards KPI board for RFID labour cost
last_updated: '2027-01-01'
source_digest: sha256:bc24e288b5c474af0f4b8c49dff7349e6ba770a5340d36599abf99bec671dc90
depends:
- spreadsheet_dashboard
- hr_attendace_rfid_hr_hourly_cost
entities:
  primary: spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost
  related: []
keywords:
- attendace
- board
- cost
- dashboard
- dashboards
- hourly
- labour
- rfid
- spreadsheet
- spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost
license: AGPL-3
author: Polimex Dev Team
category: Human Resources/Dashboard
installable: true
application: false
auto_install: true
counts:
  models: 0
  views: 0
  access_rules: 0
  record_rules: 0
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:869902308df8d55c34904bea7b0e48e6f1594dd68ae043003565ce14f9096bd1
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:1007932dc65d9220171190d83b91a60f967ae815f0f4e34512426131a763ae3e
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Labour Cost Dashboard - `spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost` v19.0.1.0.2

Ready-made Dashboards KPI board for RFID labour cost

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost`
- **Version**: `19.0.1.0.2`
- **Category**: Human Resources/Dashboard
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: yes
- **Installable**: yes
- **Depends on**: `spreadsheet_dashboard`, `hr_attendace_rfid_hr_hourly_cost`

### README (verbatim)

=====================
Labour Cost Dashboard
=====================

Adds a ready-made **Labour Cost** board to the standard Odoo *Dashboards*
application, under the *Human Resources* section. Install the module and the
board appears for attendance managers - no configuration required.

Overview
========

The board surfaces labour-cost KPIs derived from the RFID attendance cost layer
(``hr.attendance.extra`` cost fields):

* **Total Cost** - actual worked-time cost in the period
* **Overtime Cost** and **Night Supplement** - premium components
* **Avg Hourly Cost** - blended hourly rate
* Charts: cost and overtime cost by department, cost trend, cost share by department

Interactive filters at the top of the board: **Period**, **Department** and
**Company**. Monetary values are shown in the company currency (EUR).

Configuration
=============

None. The dashboard is published on install and is visible to members of the
*Attendance / Manager* group (cost figures are management-only).

Technical
=========

A thin bridge module shipping one ``spreadsheet.dashboard`` record whose
``spreadsheet_binary_data`` is a pre-built o-spreadsheet document
(``data/files/labour_cost_dashboard.json``). Depends on ``spreadsheet_dashboard``
and ``hr_attendace_rfid_hr_hourly_cost``; auto-installs whenever the latter is present.

Credits
=======

* Polimex Holding Ltd. <https://polimex.co>


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost --stop-after-init
```

> **Auto-install**: Odoo installs it by itself only in an operation that installs `hr_attendace_rfid_hr_hourly_cost`. Its other dependencies (`spreadsheet_dashboard`) do not trigger it; Odoo installs them along with it. A database that already has `hr_attendace_rfid_hr_hourly_cost` does not get it by itself - not on an upgrade (`-u`), not on Update Apps List: install it once from Apps or with the command above.


## Models <a id='models'></a>

This module does not define or extend any Odoo models.


## Module Constants <a id='constants'></a>

No module-level UPPER_CASE constants are declared by this module.


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

This module does not create or extend any `ir.ui.view` records.


## Security <a id='security'></a>

This module does not declare any access rules, record rules or groups of its own. It relies entirely on permissions inherited from its dependencies.


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `spreadsheet.dashboard`: 1 record(s)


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

- Module: `spreadsheet_dashboard_hr_attendace_rfid_hr_hourly_cost`
- Source digest: `sha256:bc24e288b5c474af0f4b8c49dff7349e6ba770a5340d36599abf99bec671dc90`
- Generated at: `2027-01-01T17:34:29+00:00`
- Generator: `polimex_module_knowledge`
