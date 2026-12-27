# Port to Odoo 20

Done on 25.12.2026, version 20.0.1.6.1. Core 20 does not refresh an open list,
board or hierarchy when somebody else changes a record; the module stays.

No data to migrate: the only stored field is `res.company.realtime_refresh`.

## What changed here

* The hook reads the state of its component from `useScope()` (OWL 3 has no
  `useComponent`) and uses `Promise.withResolvers()` (`Deferred` is gone).
* A change that comes during the first reading of a list is read after it. Core
  shows an empty list meanwhile, and the notice was taken for a record that is
  not on the screen.

## Taken from 19.0.1.6.3 (20.0.1.6.3, 27.12.2026)

Each was first shown on core 20 by a test that failed. Paths are under
`web/static/src/`.

* A page turned, an order chosen, a group opened or closed while the list
  refreshes stays. Core 20 still does these in `model.mutex` and
  `RelationalModel._updateConfig`, outside `keepLast`
  (`model/relational_model/dynamic_list.js:176`, `group.js:95`), so a reload
  that began earlier took them back.
* The forgotten answer of a reload does not fold or open groups. Core 20 writes
  `isFolded` into the shared `config.groups` as soon as the answer is here
  (`_postprocessReadGroup`, `model/relational_model/relational_model.js:567`).
* A list opened from the cache of core reads at every change until the server
  has answered. The same now holds for a page turned to without a connection:
  core 20 answers it from the cache too (`_getCacheParams`,
  `relational_model.js:348`), 19 had no such case.

Not in 19.0.1.6.3, found while porting (also shown first by a test that failed):

* All groups opened at once (Alt + click) stay open. Core 20 reads them in
  `_updateConfig` alone, outside the mutex
  (`model/relational_model/dynamic_group_list.js:415`), so the hook follows both.
* A change of a record in a group that is just being opened is shown. Core 20
  marks the group as open after its records are here, outside the mutex
  (`group.js:95`): the hook waits for that before it asks what is on the screen.
* A read that never ends does not hold back the reload once a search has brought
  other records.
* While a row of a list is being edited the reload is put off, and it is done as
  soon as the row is saved or discarded. Core 20 keeps what is not saved over a
  reload only for the single record of a form (`keepChanges`,
  `relational_model.js:401` and `:410`, `record.js:304`). For a list
  `model.load()` makes new records and has no such place, so the hook uses the
  sign core itself has for a row being edited: `editedRecord`
  (`dynamic_list.js:57`). The list controller reads it at every drawing
  (`views/list/list_controller.js:102`), which is how the hook learns that the
  row is closed.
* The same while a new card is written in a column of a board. Core 20 keeps the
  open card by the `id` of its group (`QuickCreateState`,
  `views/kanban/kanban_record_quick_create.js:38`), and a reload makes new
  groups. The board passes `isWriting`.

What core 20 does by itself, so it is not repeated here:

* It reads from the cache only at the first load or without a connection
  (`noCache`, `relational_model.js:356`): only such a read is followed here.
* The late answer of the first load does not overwrite a newer one: it is
  compared by `root.id` and `loadId` (`relational_model.js:375`, `:394`).
* `OfflinePlugin.checkConnection` tells whether the server is back
  (`core/offline/offline_plugin.js:181`). It does not read an open list again,
  so the hook still tries by itself.

Different from 19: the option for a view that tries again by itself is
`retriesItself: true`, and a view with its own `reload` is tried again without
asking. In 19 it asks for it with `retriesLostConnection: true`.

## What the modules that use it must know

The interface is the same: `refresh.mixin` with its four attributes and
methods, the channel `polimex.<model>`, the notices `record_changed` and
`record_created`, `useBusRefresh({...})` with the same options, and the
`js_class` names `list_refresh_view`, `kanban_refresh_view` and
`hierarchy_refresh_view`.

* `useBusRefresh` is called in `setup()` of a component, as before.
* `hr_rfid_refresh_views`: only its views and rights are to be ported; it calls
  no JavaScript of this module.
* `web_view_leaflet_map_refresh`: passes `model` and `reload` to the hook. Its
  own code has to leave `useExternalListener` (OWL 3).
* `gps_tracking_base`: inherits the mixin on the server only.
* A model of a consumer must have a read right in `ir.access`: without one
  nobody hears its notices.

## Tests

Without an installed model that inherits the mixin, `TestWhoHearsTheNotices` and
the tests of `write` and `create` run on the mixin itself. Run them again with the
first ported consumer.
