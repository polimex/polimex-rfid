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
* A reload that found no connection is tried again after 2, 4, 8 seconds and so
  on, up to once a minute, until the server answers. A view with its own
  ``reload`` asks for it with ``retriesLostConnection: true``.
* A view of your own where people write outside the rows of a list says so with
  ``isWriting: () => this.state.isWriting``, a function that reads a state of
  the component (``useState``), so that the end of the writing is noticed. A
  view with its own ``reload`` ignores by itself the answer of a reload that
  began before the writing.
