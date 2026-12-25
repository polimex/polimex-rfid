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
