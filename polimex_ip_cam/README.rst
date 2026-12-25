Polimex ANPR Module
===================

.. image:: https://img.shields.io/badge/maturity-Beta-yellow.png
   :target: https://odoo-community.org/page/development-status
   :alt: Beta
.. image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
   :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
   :alt: AGPL-3
.. image:: https://img.shields.io/badge/github-Polimex%20ANPR-lightgray.png?logo=github
   :target: https://github.com/polimex/polimex-rfid
   :alt: GitHub
.. image:: https://img.shields.io/badge/odoo-19.0-blue.svg
   :target: https://www.odoo.com
   :alt: Odoo 19.0

Overview
--------

The **Polimex ANPR** module for Odoo 19 provides a robust solution for managing IP cameras with Automatic Number Plate Recognition (ANPR) functionality. This module integrates with Hikvision cameras via the ISAPI protocol and offers seamless synchronization between camera settings and Odoo records.

Key features include:

- **Camera Management:** Store and update camera details (IP, port, credentials, brand, etc.), check connection status, and retrieve snapshots. Connection check also records the model, serial number and the short *sub-serial* (the identifier the camera reports as ``deviceUUID`` in ANPR events).
- **HTTP Host Configuration:** Configure and read the camera's HTTP host (event-notification) settings. The ``SubscribeEvent`` heartbeat is **clamped to the camera's advertised range** (read from the device capabilities) so an out-of-range value can no longer be rejected with *"Invalid XML Content"*; the host document is updated read-modify-write so fields the module does not manage (e.g. ``checkResponseEnabled``) are preserved.
- **Plate List Management:** Add and remove license plates in the camera's two hardware lists - **Whitelist** (allow) and **Blacklist** (deny). The transport is **capability-detected**: legacy cameras use ``/ISAPI/ITC/Entrance/VCL``; TCG/7-series firmware that dropped VCL uses the LP-audit API (JSON record upsert + JSON delete). See *Hikvision ISAPI Compatibility* below.
- **ANPR Event Handling:** The public webhook records plate detections as RFID events. A camera is known by the secret key its event address ends with, whatever address it sends from. A camera that has not used its key yet is known by its stored sub-serial (``deviceUUID``) or by its IP address, and the request source IP (honoured via ``proxy_mode`` behind a reverse proxy) is checked.
- **Clock Sync:** Heartbeats drive an automatic time-sync; the camera time zone is sent using Hikvision's POSIX/inverted sign convention to avoid an endless ``set_time`` loop.
  A camera that refuses to have its clock set (a wrong password is the
  usual reason) is asked again an hour later, not on every heartbeat; the
  refused request and the camera's answer are in the camera's commands.
- **RFID & ANPR Integration:** Link HR RFID cards (whose number is the license plate) to cameras; creating/removing a relation queues the matching add/remove command automatically.
- **Asynchronous Command Execution:** A dedicated command model queues and executes operations (retry + state tracking), serialising commands per camera.

Table of Contents
-----------------
.. contents::
   :local:
   :depth: 2

Installation
------------

1. **Dependencies:**

   - Odoo 19.0
   - HR RFID module
   - Python package: ``defusedxml`` (ships with Odoo's own ``requirements.txt``).

2. **Setup:**

   - Place the ``polimex_ip_cam`` folder into your Odoo addons path.
   - Update the module list in Odoo.
   - Install the **Polimex ANPR** module from the Apps menu.
   - (Optional) Load demo data from the provided demo files for testing.

Configuration
-------------

1. **Camera Configuration:**

   - Create a new camera record in the ``CCTV Camera`` model.
   - Fill in the camera's IP address, port, username, password, and brand (e.g., Hikvision).
   - Configure additional parameters such as HTTP host and integration type.

2. **HTTP Host Setup:**

   - Use the action methods to set and retrieve the camera's HTTP host configuration.
   - The configuration is stored in a field using a ``param=value`` format and is sent to the camera via ISAPI.

3. **Plate List Management:**

   - Link HR RFID cards with cameras via the ``cctv.camera.rfid.rel`` model.
   - When a relation is created or removed, the module automatically creates and executes a corresponding command
     (e.g., add_plate or remove_plate).

4. **Command Processing:**

   - Commands are recorded in the ``cctv.camera.command`` model.
   - Each command includes type, request/response data, execution time, retry count (max 5), and state (new, in_progress, done, error).
   - Commands execute automatically upon creation and can be re-executed manually if needed.

Usage
-----

- **Camera Management:** Manage cameras and view their statuses and snapshots from the standard Odoo views.
- **Plate List Synchronization:** When you link an RFID card to a camera, the module automatically updates the camera’s plate list.
- **Command Monitoring:** Use the provided form and tree views for camera commands to monitor, review, and re-execute commands.
- **More than one company:** What a camera reports about itself in the system events is seen only by the company of the camera. The reports of a camera with no company set are seen by every company, like the camera itself.

While data is being brought over from another system
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A data transfer says nothing to the cameras. No plate is added or removed on a
camera, no barrier is moved, and no readers or door are made up for a camera
that is being brought across - it arrives with the ones the other system had,
so its history keeps pointing at the right door.

The consequence is that each camera still holds the plate list it held before
the transfer. **Refresh each camera's list once the transfer has finished**
(Reload whitelist on the camera). The transfer says so on its own page as well.

The cameras keep watching and keep letting people through throughout: only the
writing of new lists is held back, and that is the point - a transfer of a few
hundred plates would otherwise fire a few hundred requests at cameras that are
guarding a live site.

Camera self-test
~~~~~~~~~~~~~~~~

Open a camera and press "Self-Test" (managers only). One run checks
everything this system uses from the camera and shows every problem first,
every detail below: who answers at the address (model, serial, firmware),
the picture, the clock difference, where the camera sends its recognitions,
how many plates it holds against how many are recorded here, and whether a
plate can be written to it. The write check uses one test plate (TEST0001)
that is added and removed again - a working camera is left exactly as it
was, and the barrier is deliberately never touched. When writing fails, the
test also tries a record shaped like your real data and names the exact
part the camera refuses, quoting the camera's own answer - send that report
to support. The report lives in the dialog - copy it if you need to keep it.
The clock check compares the camera's wall clock in its own time zone; the
zone offset the camera claims is ignored, because these firmwares misstate
it.

If a plate-list reload keeps failing, the queue stops itself after three
identical refusals from the same camera and marks the remaining commands
with one explanation, instead of repeating the same error for every plate.

API Details
-----------

The module talks to Hikvision cameras through the ``HikvisionCamera`` helper
(``helpers/camera_api.py``) over ISAPI with HTTP Digest auth:

- **Connection & Snapshot:** ``check_connection()`` (also stores ``serialNumber`` and ``subSerialNumber``) and ``get_snapshot()``.
- **HTTP Host Configuration:** ``set_http_host(config)`` / ``get_http_host()`` - heartbeat is clamped to ``get_http_host_capabilities()``; the document is updated read-modify-write.
- **Plate List Commands:** ``add_plate_to_list(plate_entries)`` / ``delete_plate_from_list(plate_entries)`` - routed by ``_uses_lp_audit_api()`` to the VCL or LP-audit implementation (see below).
- **Time Sync:** ``set_time_config(...)`` driven from the ANPR webhook on heartbeat drift.

Hikvision ISAPI Compatibility
-----------------------------

Hikvision changed the plate-list API across camera generations, so the module
detects the supported one per camera (probing ``/ISAPI/ITC/Entrance/VCL/capabilities``)
and routes accordingly. Both paths are exercised by the test suite; the
LP-audit contract below was verified live against a **DS-TCG406-E (firmware
V5.4.4)**.

**Legacy - VCL** (``/ISAPI/ITC/Entrance/VCL``, older cameras):

- Add: ``PUT`` ``<SetVCLData>`` with ``<singleVCLData>`` rows (``listType`` ``0`` whitelist / ``1`` blacklist).
- Delete: ``DELETE`` ``<VCLDelCond>`` by ``plateNum``.

**Current - LP-audit** (``/ISAPI/Traffic/channels/<n>/...``, TCG / 7-series
firmware that returns *notSupport* for VCL):

- Read: ``POST searchLPListAudit`` (XML ``<LPListAuditSearchDescription>``)
  returns the plates currently stored on the camera, paged.
- Add / update: ``PUT licensePlateAuditData/record?format=json`` with a JSON
  body ``{"LicensePlateInfoList": [{...}]}``. Each record carries
  ``LicensePlate``, ``listType`` (``allowList``/``blockList``), ``cardNo`` /
  ``cardID``, a ``createTime`` (validity start) / ``effectiveTime`` (validity
  end) window and ``operationType``/``operation``. Success is HTTP 200 with
  ``statusCode 1`` - any other status is a failure, so a plate the camera
  rejected is not marked done in Odoo. **Proven live on V5.5.0 (build
  260328, self-test on site, 2026-08-16):** this firmware REFUSES a record
  write onto a plate it already holds (badParameters / "Invalid XML
  Content"), while accepting a fresh plate - the write ladder therefore
  withdraws the exact plate and writes it again (the replace step) before
  degrading anything else. V5.4.4 merged by plate directly.
- Delete: ``PUT DelLicensePlateAuditData?format=json`` with
  ``{"deleteAllEnabled": false, "CompoundCond": {"plateColor": "", "licensePlate": "<plate>"}}``.

**Camera identification (NAT-proof):** ``action_set_http_host`` ends the
callback URL with a secret key made for the camera -
``/ipcam/anpr/event/<key>``. Every notification (ANPR event *and*
heartbeat, whose body carries no UUID) therefore arrives with the camera
identity in the path, which is stable even when the camera is behind NAT and
its source/body IPs do not match the stored address. The webhook resolves the
camera by this URL token first; when so identified, the token is the
authentication and the source-IP check (which cannot work behind NAT) is
skipped: a camera whose address changes goes on being accepted. Body-reported IP is never used for identification
(informational/debug only).

**Cameras set up before the keys** send to an address that ends with their
serial number and go on working without any change. The form of such a camera
says so to the manager, with the button *Set Push Server Information* that
gives it its key; *Check Connection* does the same, and says so when the camera
did not accept the address. Once the camera has sent
anything to the address with the key, its serial number alone is no longer
accepted: without the key a report counts only when it comes from the IP address
of the camera, whatever ``polimex_ip_cam.anpr_verify_source_ip`` says. The first
report refused for this reason is shown to the manager on the form of the camera,
with the same button: a camera that was reset sends to its old address again. The
message goes away when the camera uses its key. The key is
readable by the CCTV manager only and is written as ``***`` in *Server Setup* and
in the self-test report. The access log of the web server does contain the path
of every request, the key included - keep that log private.

**Travel direction:** read from ``<direction>`` inside the ``<ANPR>`` block
(``forward`` / ``reverse``) - forward books the In reader, reverse the Out
reader. The companion ``detectDir`` / ``carDirectionType`` are recorded in the
event description for diagnosis.

**Operational notes:**

- Behind a reverse proxy, enable Odoo ``proxy_mode = True`` and forward
  ``X-Forwarded-For`` so the IP fallback (legacy, no-token) still sees the
  camera's real source IP. With the key in the URL, identification no longer
  depends on the IP.
- ``server_setup`` accepts ``param=value`` lines that override the HTTP-host
  defaults (e.g. ``SubscribeEvent.heartbeat=30``); values are still clamped to
  the camera's advertised range.

For the full XML/JSON structures refer to the official Hikvision ISAPI guides
(the TCG ANPR integration guide for the LP-audit endpoints).

Contributing
------------

Contributions are welcome! Please follow the best practices outlined in the Odoo developer guidelines.
For detailed instructions on contributing, visit the
`Odoo Community Association contribution page <https://odoo-community.org/page/Contribute>`_.

Credits
-------

- **Polimex Dev Team**
- **Contributors:** (List your contributors here)
- Special thanks to the Odoo Community Association (OCA) for their best practice guidelines.

Bug Tracker
-----------

Bugs are tracked on the GitHub Issues page:
`https://github.com/polimex/polimex-rfid/issues <https://github.com/polimex/polimex-rfid/issues>`_

License
-------

This module is licensed under the AGPL-3 license. See the
`LICENSE <http://www.gnu.org/licenses/agpl-3.0-standalone.html>`_ file for details.

