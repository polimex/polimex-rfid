---
id: refresh_mixin
title: Polimex Refresh Mixin
module: refresh_mixin
module_version: 20.0.1.6.6
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Refresh Mixin for Odoo models
last_updated: '2027-01-01'
source_digest: sha256:8abc9156feb6d920303cbcb529c33f9ce07c231dba164a5ee10926c0573164b0
depends:
- web
- bus
- web_hierarchy
entities:
  primary: refresh.mixin
  related:
  - ir.websocket
  - res.company
keywords:
- company
- mixin
- models
- odoo
- refresh
- res
- websocket
license: LGPL-3
author: Polimex Dev Team
category: Technical
installable: true
application: false
auto_install: false
counts:
  models: 3
  views: 1
  access_rules: 0
  record_rules: 0
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:4dcc16496ece05c0a7f2f369695ec31f32a2073724307f30fb63384a6fe9e0f7
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:bd62a1047a85e58467a10213c664c54e264fe14754cef8aa33efb9bff610507c
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Polimex Refresh Mixin - `refresh_mixin` v20.0.1.6.6

Refresh Mixin for Odoo models

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `refresh_mixin`
- **Version**: `20.0.1.6.6`
- **Category**: Technical
- **License**: LGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `web`, `bus`, `web_hierarchy`

### README (verbatim)

=====================
Polimex Refresh Mixin
=====================

What it is for
==============

A screen that is left open - the doors, the events, the alarms - shows what
happened without anybody pressing refresh. When a record is changed or
created, the open lists, kanban boards and hierarchies that show it reload by
themselves.

The module only carries the mechanism. Which screens refresh is decided by
the modules that use it, for example *RFID Refresh Views*.

Configuration
=============

The refresh is switched off until it is turned on for the company:

1. Open *Settings / Users & Companies / Companies* and choose the company.
2. Turn on *Real-time View Refresh* (group *Real-time Updates*; with *RFID
   Refresh Views* installed the switch stands among the RFID settings of the
   company).

A record that belongs to no company does not refresh anything.

Usage
=====

There is nothing to press. Keep the list or the board open; the filters and
the search stay as they are when it reloads. A list reloads when one of the
records it shows is changed, or when a new record is created in one of the
companies you work in. The records you have ticked stay ticked as long as they
are on the screen.

When you have chosen all records of the search with *Select all*, they stay chosen,
also those on the other pages. A new record that matches the search is then chosen
too, and the number above the list grows with it. After a new search nothing is
chosen.

*Delete*, *Archive* and *Export* go on with exactly the records that were ticked when
you chose them in the menu, also when the screen reloads before you have answered.
When all records of the search are chosen, they take everything the search finds at
the moment you confirm, also a record that came after you opened the question.

While you write in a row of a list or in a new card of a board, the screen does
not reload, so nothing you have written is lost. What the others changed is
shown as soon as you save or discard the row, or close the new card.

Deleting a record does not refresh the open screens.

Only employees who may read the records are told about a change. A portal user
or a visitor of the website is not.

Developer notes
===============

Server side, the model inherits ``refresh.mixin``:

* ``_refresh_on_write`` (default ``True``) and ``_refresh_on_create``
  (default ``False``) say which operations are announced;
* ``_refresh_ignore_fields`` names the fields whose change alone is not
  announced, such as the time of the last contact with a device;
* ``get_company_ids()`` is overridden when a record concerns several
  companies, or takes its company from another record;
* ``_get_refresh_payload_extra()`` adds data to the notice. Every internal
  user with read access to the model hears it, whatever the record rules and
  the company say: add flags, never names or other values.

The channel ``polimex.<model>`` is given only to an internal user with read
access to the model (``ir.websocket``); a module that inherits the mixin needs
no check of its own.

Every notice is a row in the bus table, so a model written every few seconds
announces its changes in batches, not one by one.

Client side, a view gets the refresh with ``js_class``:
``list_refresh_view``, ``kanban_refresh_view`` or ``hierarchy_refresh_view``.
Any other view calls the hook in the ``setup()`` of its controller:

.. code-block:: javascript

    import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

    useBusRefresh({
        resModel: this.props.resModel,
        model: this.model,
        minInterval: 5000,
        reload: (recordIds) => this.readPositions(recordIds),
    });

* ``model.load()`` must return a promise and work without arguments; the hook
  waits for a load that is already on its way.
* Without ``reload`` the hook calls ``model.load()`` when a changed record is
  among ``model.root.records``, or on every change with
  ``reloadOnAnyChange: true``.
* ``reload(recordIds)`` is called instead of ``model.load()``, with the ids of
  all records changed since the last call, shown or not. ``null`` means "read
  everything": a record was created, or the previous reload failed. The
  promise it returns must settle; when it calls ``model.load()``, it does so
  before any ``await``.
* ``minInterval`` is the least time in milliseconds between the starts of two
  reloads. A change that comes earlier waits and is not lost. Without it a
  screen reloads at most once in two seconds and waits up to one second more
  before each reload, a different time on every screen: many open screens hear
  the same change at once and must not all ask the server at once.

On a list or a board that refreshes meanwhile, the page turned to, the order
chosen, the groups or columns opened or folded and the card moved to another
column stay. The change is read once more after them.

While a row of a list is being edited the list does not refresh, and neither does
a board while a new card is written in a column, so nothing written is lost. The
change is shown as soon as the row is saved or discarded, or the new card closed.
A view of your own where people write tells it with ``isWriting``, a function
that reads a state of OWL (a proxy or a signal), so its end is noticed at once::

    useBusRefresh({
        resModel: this.props.resModel,
        model: this.model,
        isWriting: () => this.state.isWriting,
    });

The answer of a reload that began before the writing is dropped by itself only on
a list or a board. Any other view, and one with a ``reload`` of its own, ignores
such an answer itself.

A reload that finds no connection to the server is tried again by itself, at
growing intervals of up to a minute, so the screen catches up when the server is
back even if nothing else changes. A view that already does this on its own
passes ``retriesItself: true``.


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i refresh_mixin --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `ir.websocket` <a id='model-ir-websocket'></a>
Python class `IrWebsocket` in `models/ir_websocket.py:6`.  AbstractModel.  Inherits: `ir.websocket`.

### `refresh.mixin` <a id='model-refresh-mixin'></a>
Python class `RefreshMixin` in `models/refresh_mixin.py:11`.  AbstractModel.  Description: *Model Refresh Mixin*.

> A mixin for models that need to refresh dashboard views via bus notifications.

#### Notable methods

- **`get_company_id(self)`** - decorators: -
  - Get company_id for the record(s). Returns first company if multiple records.
- **`get_company_ids(self)`** - decorators: -
  - Every company that should receive the realtime refresh for these records. Defaults to the single company from :meth:`get_company_id`; override when a record concerns more than one company (e.g.…
  - touches: `res.company`
- **`send_notice(self, operation)`** - decorators: `@api.private`
  - Send bus notification for dashboard refresh.
  - effects: `log_debug`, `log_warn`, `sudo`
  - touches: `bus.bus`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``

### `res.company` <a id='model-res-company'></a>
Python class `Company` in `models/res_company.py:4`.  Model.  Inherits: `res.company`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `realtime_refresh` | Boolean | Real-time View Refresh |  | ✓ | Enable automatic refresh of views when data changes. • When enabled: Views automatically update when records change • Live updates: Users see changes immediately without manual page refresh • Performance: Uses browser notifications to update only when necessary • Use cases: Control rooms, monitoring, real-time dashboards Note: Requires modern browser with WebSocket support. |


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/ir_websocket.py`

- **`CHANNEL_PREFIX`** *(scalar)* = `'polimex.'`  - line 3


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `view_company_form_realtime_refresh` | `res.company` | - | base.view_company_form | `views/res_company_views.xml` |

#### Sample XPath operations

- In `view_company_form_realtime_refresh`:
  - `//group[@name='social_media'] [before]`



## Security <a id='security'></a>

This module does not declare any access rules, record rules or groups of its own. It relies entirely on permissions inherited from its dependencies.


## Data & Automation <a id='data'></a>

No XML data records or cron jobs are declared by this module.


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**JS files** (6): `static/src/js/chosen_records.js`, `static/src/js/hierarchy_refresh_view.js`, `static/src/js/kanban_refresh_view.js`, `static/src/js/list_refresh_view.js`, `static/src/js/selection_box.js`, `static/src/js/use_bus_refresh.js`


**Asset bundles extended in the manifest**: `web.assets_backend`, `web.assets_backend_lazy`, `web.assets_unit_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (4): `static/tests/bus_service_mock.js`, `static/tests/hierarchy_refresh_view.test.js`, `static/tests/record_refresh_views.test.js`, `static/tests/use_bus_refresh.test.js`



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

### From `git_log` (8)

#### Fix: [FIX] refresh_mixin 20.0.1.6.5: изтриване и експорт, поискани по ...

Commit `30f032d7b9` (2026-12-27): [FIX] refresh_mixin 20.0.1.6.5: изтриване и експорт, поискани по време на пренареждане, взимат отметнатите записи

#### Fix: [FIX] refresh_mixin 20.0.1.6.4: отметките и „избери всички“ остават ...

Commit `2cc9a8045f` (2026-12-27): [FIX] refresh_mixin 20.0.1.6.4: отметките и „избери всички“ остават верни, докато списъкът се опреснява сам

#### Fix: [FIX] refresh_mixin 20.0.1.6.3: опресняването не връща това, което ...

Commit `23af9cb55e` (2026-12-27): [FIX] refresh_mixin 20.0.1.6.3: опресняването не връща това, което човек прави в момента, и не трие написаното от него

#### Fix: [FIX] refresh_mixin 20.0.1.6.2: много отворени екрани не питат ...

Commit `ecc66cb177` (2026-12-26): [FIX] refresh_mixin 20.0.1.6.2: много отворени екрани не питат сървъра в един миг

#### Fix: [FIX] refresh layer: camera events never refreshed the realtime ...

Commit `139e5c19da` (2026-06-17): [FIX] refresh layer: camera events never refreshed the realtime dashboard

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [REF] refresh_mixin: shared useBusRefresh hook + race-condition fix

Commit `ff393adb84` (2026-05-01): [REF] refresh_mixin: shared useBusRefresh hook + race-condition fix

#### Fix: [FIX] refresh_mixin: Add missing res_company model and views

Commit `b44350f777` (2025-12-19): [FIX] refresh_mixin: Add missing res_company model and views


## Source provenance <a id='provenance'></a>

- Module: `refresh_mixin`
- Source digest: `sha256:8abc9156feb6d920303cbcb529c33f9ce07c231dba164a5ee10926c0573164b0`
- Generated at: `2027-01-01T23:07:01+00:00`
- Generator: `polimex_module_knowledge`
