---
id: spreadsheet_dashboard_hr_attendance_late
title: Working Time Dashboard
module: spreadsheet_dashboard_hr_attendance_late
module_version: 20.0.1.0.3
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Ready-made Dashboards KPI board for RFID working time
last_updated: '2027-01-02'
source_digest: sha256:a8a8028661cd307e9a5acbadc8ff2936e041b2824b42dae2fe7bba347cd13645
depends:
- spreadsheet_dashboard
- hr_attendance_late
entities:
  primary: spreadsheet_dashboard_hr_attendance_late
  related: []
keywords:
- attendance
- board
- dashboard
- dashboards
- late
- rfid
- spreadsheet
- spreadsheet_dashboard_hr_attendance_late
- time
- working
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
  sha256: sha256:6bc5b15a3d5c3342fd2bf5f87e0846727e82035a93820fa21cbe4fc537c7c0ce
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:3158c04a734ea0ec35257423920942bb613482b0ea5907f18bc8e65177c53cb7
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Working Time Dashboard - `spreadsheet_dashboard_hr_attendance_late` v20.0.1.0.3

Ready-made Dashboards KPI board for RFID working time

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `spreadsheet_dashboard_hr_attendance_late`
- **Version**: `20.0.1.0.3`
- **Category**: Human Resources/Dashboard
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: yes
- **Installable**: yes
- **Depends on**: `spreadsheet_dashboard`, `hr_attendance_late`

### README (verbatim)

======================
Working Time Dashboard
======================

Adds a ready-made **Working Time** board to the standard Odoo *Dashboards*
application, under the *Human Resources* section. Install the module and the
board appears for attendance officers - no configuration required.

Overview
========

The board surfaces the most important working-time KPIs from the RFID
attendance measurement layer (``hr.attendance.extra``):

* **Worked Hours** - total actual worked time in the period
* **Late Arrivals** / **Early Leaves** - discipline counts
* **Overtime Hours** - recorded overtime
* **Utilization** - actual vs. theoretical work time
* Charts: worked hours and overtime by department, worked-hours trend,
  overtime share by department

Interactive filters at the top of the board: **Period**, **Department** and
**Company**.

Configuration
=============

None. The dashboard is published on install and is visible to members of the
*Attendance / Officer* group.

Usage
=====

#. Open the *Dashboards* application and choose *Working Time* in the
   *Human Resources* section.
#. Choose the period at the top of the board; the cards and the charts follow it.
#. Choose a department or a company to see only its people.

Technical
=========

A thin bridge module shipping one ``spreadsheet.dashboard`` record whose
``spreadsheet_binary_data`` is a pre-built o-spreadsheet document
(``data/files/working_time_dashboard.json``). Depends on ``spreadsheet_dashboard``
and ``hr_attendance_late``; auto-installs whenever ``hr_attendance_late`` is present.

Credits
=======

* Polimex Holding Ltd. <https://polimex.co>


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i spreadsheet_dashboard_hr_attendance_late --stop-after-init
```

> **Auto-install**: Odoo installs it by itself only in an operation that installs `hr_attendance_late`. Its other dependencies (`spreadsheet_dashboard`) do not trigger it; Odoo installs them along with it. A database that already has `hr_attendance_late` does not get it by itself - not on an upgrade (`-u`), not on Update Apps List: install it once from Apps or with the command above.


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

- Module: `spreadsheet_dashboard_hr_attendance_late`
- Source digest: `sha256:a8a8028661cd307e9a5acbadc8ff2936e041b2824b42dae2fe7bba347cd13645`
- Generated at: `2027-01-02T00:08:11+00:00`
- Generator: `polimex_module_knowledge`
