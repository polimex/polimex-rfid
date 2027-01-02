---
id: spreadsheet_dashboard_hr_rfid_site_manager
title: Access Control Dashboard - Sites
module: spreadsheet_dashboard_hr_rfid_site_manager
module_version: 20.0.1.0.4
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Adds a Site filter to the access-control dashboards
last_updated: '2027-01-02'
source_digest: sha256:87ed0a8776609d44c00d6e098ed9aa8a7f9d25cae6110437ff3a45f2fe608c9e
depends:
- spreadsheet_dashboard_hr_rfid
- hr_rfid_site_manager
entities:
  primary: spreadsheet_dashboard_hr_rfid_site_manager
  related: []
keywords:
- adds
- dashboard
- dashboards
- filter
- manager
- rfid
- site
- spreadsheet
- spreadsheet_dashboard_hr_rfid_site_manager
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
  sha256: sha256:0807f704ba7a5fc8ef18b173c27173a2faa9c16e8ffb9865e47a9775d01e5eba
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:783c8dd67fdcf83a9d158e23b4fa3b1aa88e4b98e3d50b60883e4dee16e35cdd
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Access Control Dashboard - Sites - `spreadsheet_dashboard_hr_rfid_site_manager` v20.0.1.0.4

Adds a Site filter to the access-control dashboards

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `spreadsheet_dashboard_hr_rfid_site_manager`
- **Version**: `20.0.1.0.4`
- **Category**: Human Resources/Dashboard
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: yes
- **Installable**: yes
- **Depends on**: `spreadsheet_dashboard_hr_rfid`, `hr_rfid_site_manager`

### README (verbatim)

=================================
Access Control Dashboard - Sites
=================================

Bridge between the access-control dashboards and the Site Manager. When both
are installed, the *Access Control* and *Security and Devices* boards in the
Dashboards app gain an interactive **Site** filter, so every KPI and chart can
be narrowed to one physical site (office, plant, warehouse...).

Overview
========

* Adds a *Site* global filter next to Period / Company / Door on the
  Access Control board (access events carry the site of their door).
* Adds the same filter to the Security and Devices board. An event is at the
  site of its door; a fault without a door is at the site of the controller, or
  of the module when the controller has none.
* The filter finds the chosen site alone. To count a building together with its
  floors, change "is in" in the filter to "child of".

Configuration
=============

None. The module installs automatically when both ``spreadsheet_dashboard_hr_rfid``
and ``hr_rfid_site_manager`` are present. Assign doors to sites in Site Manager
and the filter is ready.

Usage
=====

#. Open the *Dashboards* application and choose *Access Control* or *Security
   and Devices* in the *Human Resources* section.
#. Choose a site in the *Site* filter at the top; the cards and the charts show
   the events of that site only.

Technical
=========

Replaces the two shipped ``spreadsheet.dashboard`` documents with site-enabled
variants (same boards + one extra global filter wired via the ``site_id`` of
the events). No models, no views.

Credits
=======

* Polimex Holding Ltd. <https://polimex.co>


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i spreadsheet_dashboard_hr_rfid_site_manager --stop-after-init
```

> **Auto-install**: Odoo installs it by itself only in an operation that installs one of `spreadsheet_dashboard_hr_rfid`, `hr_rfid_site_manager` while the rest of them are installed or installed in the same operation. A database that already has all of them does not get it by itself - not on an upgrade (`-u`), not on Update Apps List: install it once from Apps or with the command above.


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

- Module: `spreadsheet_dashboard_hr_rfid_site_manager`
- Source digest: `sha256:87ed0a8776609d44c00d6e098ed9aa8a7f9d25cae6110437ff3a45f2fe608c9e`
- Generated at: `2027-01-02T00:09:29+00:00`
- Generator: `polimex_module_knowledge`
