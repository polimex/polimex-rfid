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

## Taken from 19.0.1.6.4 (20.0.1.6.4, 27.12.2026)

Each was first shown on core 20 by a test that failed.

* What is ticked stays ticked. A reload makes new records and core copies only
  the settings of the list, not `selected`
  (`RelationalModel._createRoot`, `Record.setup`). The hook ticks them again in
  `_createRoot`: `model.load()` ends only after `onRootLoaded`, where a board
  with a progress bar waits for `read_progress_bar` (`useProgressBar`).
* The box with the number of the ticked records reads the records of now. Core 20
  still keeps the ones it was opened with (`SelectionBox.setup`), so its number
  was old and "Unselect All" did nothing. Only the two views of the module get
  their own box (`static components`), as the views of Documents (Enterprise) do;
  every other screen keeps the one of core.
* A range (Shift) begins at the record ticked last. Core 20 looks for the old
  record: a board stops with an error (`KanbanRenderer.toggleRangeSelection`
  reads `records[-1]`), a list ticks one row only
  (`ListRenderer.toggleRecordSelection`).

Not needed on 20, so left out:

* The check of `model.isReady`: a view whose first load failed has nothing ticked.
* "Read everything" when only the count of the chosen records fails for lack of a
  connection: the next try reads whatever is shown (`shownMayBeCached`).

The unsaved row, the new card and the group just being opened came from here and
are in 20.0.1.6.3; 19.0.1.6.4 adds no case to them.

What core 20 does by itself, so it is not repeated here:

* It hides the search bar while something is ticked
  (`views/list/list_controller.xml:31`, `views/kanban/kanban_controller.xml:77`).
  The search panel on the left stays; a search from it begins with nothing ticked.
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

## Found here first, in 19 since 19.0.1.6.5

Found by the review of 20.0.1.6.4 (27.12.2026), each shown first by a test that
failed on 20. 19.0.1.6.5 has them all; the lines are of 19.0.1.6.4. It also found one
more, taken back with 20.0.1.6.5: sorting puts new records in the same list
(`DynamicRecordList._setData`), so *Delete* and *Export* asked for while the rows were
being sorted took nothing, or the whole search. `chosen_records.js` keeps the ticked
records themselves, not only the list.

* "Unselect All" while the chosen records are counted again waits for the number,
  and does not work while the count fails. Core asks for the number before it
  unselects (`DynamicGroupList.selectDomain`). Now the number of before stays until
  the new one is here, and the count is outside the mutex.
  19: `use_bus_refresh.js:388-391`, the same.
* The late count chose all records again after the user had unselected them.
  19: `use_bus_refresh.js:390`, the same.
* A range (Shift) began at the record clicked last also after a search or on another
  page, where it is read anew. Now, as in core, only the clicked one is ticked there.
  19: `list_refresh_view.js:20`, `kanban_refresh_view.js:39`, the same.
* *Delete* and *Export* asked in a dialog, and a refresh behind it changed what they
  were done with: a ticked record that had left the screen was not deleted, and when
  none was left the export took the whole search. `chosen_records.js` keeps the
  records of the moment they were chosen, as core does for *Archive*.
  19: `list_refresh_view.js:7-12`, `kanban_refresh_view.js:8-19` leave both to core,
  and core 19 reads the records late too (`useDeleteRecords` and
  `useExportRecords`, `web/static/src/views/view_hook.js`).
* The box was changed for every screen (`patch(SelectionBox.prototype)`).
  19: `selection_box.js:13`, the same.
* *Delete* or *Archive* confirmed while the connection is lost, after a refresh
  behind the question: core 20 schedules it and unselects the records it was asked
  for (`DynamicList._unselectAll`), and those on the screen stayed ticked. Now both
  are unselected. 19 does not have this fault: its core schedules nothing
  (`dynamic_list.js`), and the person gets the error of the lost connection.

Already right in 19:

* A search made while the chosen records are counted begins with nothing chosen
  (`rootWithTicks` is emptied in `_createRoot`, `use_bus_refresh.js:264-267`).
* A page left open does not gather the records of every refresh: 19 keeps the place
  of the record clicked last as text (`placeOf`, `use_bus_refresh.js:47`). Here one
  record is kept for each screen (`lastTicked`).
* After a count that failed the next choice of all is counted again: 19 begins with
  no number (`keepTicked`, `use_bus_refresh.js:64-68`). Here the number of before the
  refresh is shown meanwhile and forgotten once the records are unselected.
* After "Unselect All" a range begins at the record clicked last while it is on the
  screen, with or without a refresh in between, as in core
  (`list_refresh_view.js:20`, `kanban_refresh_view.js:39`).

Left as in core, on 19 too: when all records of the search are chosen, *Delete*,
*Archive* and *Export* take what the search finds when the person confirms
(`DynamicList.getResIds`, `useExportRecords`), so a record that came behind the
question is taken too. The box shows the search then ("All 3 selected"), not a list
of records. Records ticked one by one are taken exactly as they were ticked.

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
