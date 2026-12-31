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
- **RFID & ANPR Integration:** Link HR RFID cards (whose number is the license plate) to cameras; whatever changes for a plate - its access, term, number or list, a card that is stopped, deleted or comes back - queues the matching command automatically.
- **Plates Always Arrive:** A plate change that did not reach its camera is sent again until it does, and the camera shows what it does not have yet. See *A camera that was off* below.
- **Asynchronous Command Execution:** A dedicated command model queues and executes operations (state tracking), one sender at a time for each camera's plates.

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
   - When what a camera has to hold changes, the module creates and executes a command (add_plate or
     remove_plate), once for each camera and plate, and only when the camera would be told something different.
   - A plate on the white list is in the camera only while its card is in use and its term is not over. A plate
     on both lists is refused. One put on the black list stays there while its card is archived, but leaves it
     when the access of the card to the camera ends.
   - A term with only an end is sent with the moment the card was made as its start. A start in the future with
     no end is sent to the newer cameras; the older ones (VCL) let such a plate in at once, as before.

4. **Command Processing:**

   - Commands are recorded in the ``cctv.camera.command`` model.
   - Each command includes type, request/response data, execution time, retry count (max 5), and state (new, in_progress, done, error, replaced).
   - Commands execute automatically upon creation. Only plate changes are sent again by themselves; the barrier,
     a snapshot and the rest happen once. *Restart sending* sends any of them again by hand.

5. **How long the pictures are kept:**

   - *Settings > RFID System > Camera pictures life*, or *Camera picture life time* on the *RFID* tab of the company:
     30 days unless you change it. See *The pictures of the events* below.

Usage
-----

- **Camera Management:** Manage cameras and view their statuses and snapshots from the standard Odoo views.
- **Plate List Synchronization:** When you link an RFID card to a camera, the module automatically updates the camera’s plate list.
- **Command Monitoring:** Use the provided form and tree views for camera commands to monitor, review, and re-execute commands.
- **More than one company:** What a camera reports about itself in the system events is seen only by the company of the camera. The reports of a camera with no company set are seen by every company, like the camera itself.

A camera that was off
~~~~~~~~~~~~~~~~~~~~~

A plate stopped while its camera was off keeps opening until the camera is told.
The scheduled action *IP cameras: send the plates that are waiting* takes care of
that every minute:

- A camera that does not answer is asked once, not once for every plate, and
  after 1 to 5 minutes again, for as long as it takes. The other cameras do not
  wait for it. So it is with a camera that says that it is busy or still starting.
- When the address of the camera cannot be used, nothing is asked and nothing counts
  as refused. The form of the camera says so; once the address is corrected the
  plates are sent by themselves.
- A camera that answers and refuses a plate is offered it again after 1, 4, 12 and
  24 hours. After the fifth refusal the command waits for a person. When it
  refuses several plates in a row the same way (a wrong password), the rest wait
  an hour.
- A list of plates the camera takes and gives no answer about does not hold the
  others: they go before it, and of them the removals first. When it is not
  answered a second time, it is sent in two halves.
- When a camera took a plate off in order to change it and then refused the new
  record or gave no answer, that plate is offered again after a minute, once.
- Only the newest change of a plate is sent; the older ones become *Replaced*.
  What is sent is always what holds at that moment, not what was once ordered.
- The form of the camera says how many plates it does not have yet, since when it
  does not answer or is not ready, and how many it refused too many times and are not sent by
  themselves any more. *Show Plates* lists the plates and what the camera answered.
  A manager presses *Send Now* instead of waiting; it sends all of them, those put
  off for an hour too.
- When changes do not get through for 30 minutes, the users who follow the camera
  get an activity *Plates Not Sent*, whether the camera is silent, refuses them or
  the sending itself fails. When no user who may open the camera follows it, the
  CCTV managers who may open it get it. With nobody to tell, it is written on the
  camera and in the server log, at most once a day.

An archived camera is not sent anything by the scheduled action.

*Reload Whitelist* sends all plates and takes off those that are not kept here. When
it could not read the whole list of the camera, it takes nothing off and says so:
reload again later, or, when the camera does not show its list at all, look at the
list in the camera itself.

**When upgrading from a version before 19.0.1.21.0:** commands that failed in the
past are not sent as they were. For their plates, for stopped cards and for terms
with one end only, each camera is sent what it has to hold today. For anything
older use *Reload Whitelist* on the camera.

The pictures of the events
~~~~~~~~~~~~~~~~~~~~~~~~~~

Every car that passes leaves an event with a picture. The pictures take nearly
all of the disk space the events need, so they are kept for a shorter time than
the events and at a moderate size:

- Each company says for how many days it keeps the pictures of its cameras. It
  is 30 days until somebody changes it. Every night the older pictures are
  deleted. The event stays, with its plate, time, confidence and camera; only its
  picture is empty.
- 0 keeps each picture as long as its event. A negative number is refused.
- A picture is deleted when both the time of the event and the day the picture
  came are that long ago. A camera whose clock went back does not lose the
  pictures of today.
- A camera that is moved to another company follows the days of the company it is
  in now.
- A camera with no company set keeps its pictures as long as the company that
  keeps them the longest, archived companies included. When one company has 0,
  they are not deleted at all.
- The pictures of the cameras of an archived company are not deleted.
- A picture with a long side over 1280 pixels is made smaller when it arrives,
  with the same proportions. A smaller one is kept as it came.
- When a picture arrives empty or damaged and cannot be read, the event is
  recorded without a picture. The log of the server names the camera, the plate
  and the time.

A file that a person attached to an event is not a picture of the camera and is
not deleted by this. The last picture on the form of the camera itself is not
touched either.

**When upgrading from a version without this setting:** the first night after
the update deletes all pictures older than 30 days. To keep them longer, change
the number of days right after the update, before the night. A deleted picture
does not come back.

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
identical refusals from the same camera and leaves the remaining plates for an
hour later, instead of repeating the same error for every plate.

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

