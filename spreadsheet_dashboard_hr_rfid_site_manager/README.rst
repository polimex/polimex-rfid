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
