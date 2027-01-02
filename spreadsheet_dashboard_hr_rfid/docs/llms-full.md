---
id: spreadsheet_dashboard_hr_rfid
title: Access Control Dashboard
module: spreadsheet_dashboard_hr_rfid
module_version: 20.0.1.0.6
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Ready-made Dashboards KPI board for RFID access control
last_updated: '2027-01-02'
source_digest: sha256:b6105af7a97bed84aaa60cafae2c14afaab08d7d07e60b647de9bdcde13a1a06
depends:
- spreadsheet_dashboard
- hr_rfid
entities:
  primary: spreadsheet_dashboard_hr_rfid
  related: []
keywords:
- access
- board
- control
- dashboard
- dashboards
- rfid
- spreadsheet
- spreadsheet_dashboard_hr_rfid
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
  sha256: sha256:77e834960bee45604b6933bd43e0f0e97263ab890dd14d7485b29be112484b78
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:89945a1382d78c3f67a309eb5ab9fa91984c00f9b7a157d3aebc0292b448ae85
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Access Control Dashboard - `spreadsheet_dashboard_hr_rfid` v20.0.1.0.6

Ready-made Dashboards KPI board for RFID access control

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `spreadsheet_dashboard_hr_rfid`
- **Version**: `20.0.1.0.6`
- **Category**: Human Resources/Dashboard
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: yes
- **Installable**: yes
- **Depends on**: `spreadsheet_dashboard`, `hr_rfid`

### README (verbatim)

========================
Access Control Dashboard
========================

Adds a ready-made **Access Control** board to the standard Odoo *Dashboards*
application, under the *Human Resources* section. No configuration is needed:
install the module and the board appears for RFID access-control officers.

Overview
========

The board surfaces the most important access-control KPIs from the RFID event
log (``hr.rfid.event.user``):

* **Total Events** - all access events in the period
* **Denied** - blocked attempts (invalid rights, time schedule, anti-passback)
* **Unique People** - distinct employees and visitors seen
* **Grant Rate** - granted vs. total access attempts
* Charts: events by action, busiest doors, daily access trend, access share by door

Every card and chart is driven by three interactive filters shown at the top of
the board: **Period**, **Company** and **Door**.

Configuration
=============

None. The dashboard is published on install and is visible to members of the
*RFID Access Control / Officer* group.

Usage
=====

#. Open the *Dashboards* application. The *Human Resources* section has two
   boards: *Access Control* (who passes and who is refused) and *Security and
   Devices* (forced and held doors, fire and duress, faults of the devices).
#. A board opens on the last 30 days. Choose another period at the top; the
   cards and the charts follow it.
#. Choose a company, and a door or a controller, to see only its events.

Technical
=========

This is a thin bridge module: it ships a single ``spreadsheet.dashboard`` record
whose ``spreadsheet_binary_data`` is a pre-built o-spreadsheet document
(``data/files/access_control_dashboard.json``). It depends on the core
``spreadsheet_dashboard`` app and on ``hr_rfid``; it auto-installs whenever
``hr_rfid`` is present.

Credits
=======

* Polimex Holding Ltd. <https://polimex.co>


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i spreadsheet_dashboard_hr_rfid --stop-after-init
```

> **Auto-install**: Odoo installs it by itself only in an operation that installs `hr_rfid`. Its other dependencies (`spreadsheet_dashboard`) do not trigger it; Odoo installs them along with it. A database that already has `hr_rfid` does not get it by itself - not on an upgrade (`-u`), not on Update Apps List: install it once from Apps or with the command above.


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

- `spreadsheet.dashboard`: 2 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (1): `static/tests/tours/rfid_dashboards_tour.js`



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

- Module: `spreadsheet_dashboard_hr_rfid`
- Source digest: `sha256:b6105af7a97bed84aaa60cafae2c14afaab08d7d07e60b647de9bdcde13a1a06`
- Generated at: `2027-01-02T00:09:35+00:00`
- Generator: `polimex_module_knowledge`
