---
id: polimex_ip_cam
title: IP Camera Management
module: polimex_ip_cam
module_version: 19.0.1.21.5
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Module for managing IP cameras via manufacturers integration integration
last_updated: '2027-01-01'
source_digest: sha256:9fe9005a6e166de00e697bbc5fa89bf42e7d0fd15a317e992c6d14dfb6611ab0
depends:
- hr_rfid
entities:
  primary: cctv.camera
  related:
  - cctv.camera.command
  - cctv.camera.diagnostic
  - cctv.camera.discovery.line
  - cctv.camera.discovery
  - cctv.camera.rfid.rel
  - hr.rfid.card
  - hr.rfid.command
  - hr.rfid.reader
  - hr.rfid.door
  - hr.rfid.card.door.rel
  - hr.rfid.event.system
  - hr.rfid.event.user
  - res.company
  - res.config.settings
keywords:
- cam
- camera
- cameras
- cctv
- command
- diagnostic
- discovery
- integration
- line
- managing
- manufacturers
- module
- polimex
license: AGPL-3
author: Polimex Dev Team
category: Hidden/Tools
installable: true
application: false
auto_install: false
counts:
  models: 15
  views: 20
  access_rules: 9
  record_rules: 7
  crons: 1
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:b2aa40ec21f6aed24b1f995b90eff4900dfb865c6e729a2535a5639d5478b153
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:226b8e453667a069cfa033859dcc1a27f377be4ba0a2a203af1aeceed439a1a1
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# IP Camera Management - `polimex_ip_cam` v19.0.1.21.5

Module for managing IP cameras via manufacturers integration integration

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `polimex_ip_cam`
- **Version**: `19.0.1.21.5`
- **Category**: Hidden/Tools
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`

### README (verbatim)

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


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i polimex_ip_cam --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `cctv.camera` <a id='model-cctv-camera'></a>
Python class `CctvCamera` in `models/cctv_camera.py:66`.  Model.  Inherits: `mail.thread`, `mail.activity.mixin`, `balloon.mixin`.  Description: *CCTV Camera Management*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Camera name for easy identification |
| `active` | Boolean | Active |  | ✓ | Uncheck to archive the camera. Inactive cameras no longer receive commands or accept push events; existing plate-list records remain for history. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the camera. Cameras are isolated per company; record rules prevent users seeing devices outside their allowed companies. |
| `tz` | Selection | Timezone |  | ✓ | The timezone of the camera's location. The camera's on-screen clock (burned onto recordings) and the plate timestamps are set in this timezone; Odoo stores everything in UTC and converts. |
| `tz_offset` | Char | Timezone offset |  | - | UTC offset string derived from the timezone above. Sent to the camera when synchronising clocks. |
| `behind_nat` | Boolean | Behind NAT |  | ✓ | Camera is behind a NAT (Network Address Translation) router |
| `ip_address` | Char | IP Address | ✓ | ✓ | Camera IP address |
| `port` | Integer | Port |  | ✓ | Camera port (usually 80 or 8000) |
| `username` | Char | Username |  | ✓ | Camera access username |
| `password` | Char | Password |  | ✓ | Camera access password. Restricted to CCTV managers - it is the credential an attacker would need; do not expose it to plain CCTV users or in shared exports. |
| `brand` | Selection | Brand | ✓ | ✓ | Camera brand. 'ONVIF (generic)' is set by network discovery for a non-Hikvision device that answered ONVIF - it supports the standard ONVIF surface (video, device info) but not the Hikvision-specific ANPR/plate-list features. |
| `model` | Char | Model |  | ✓ | Camera model (obtained via ISAPI) |
| `serial_number` | Char | Serial Number |  | ✓ | Camera serial number |
| `sub_serial_number` | Char | Sub-Serial (Device UUID) |  | ✓ | Short device serial the camera reports as 'deviceUUID' in ANPR events (ISAPI subSerialNumber). A camera that has not used its own address yet is known by it; afterwards the key in the address says which camera sends. Filled automatically on Check Connection, or learned from the first event received from the camera's IP. |
| `event_secret` | Char | Event Key | ✓ | ✓ | The secret end of the address this camera sends its plates to. Made by the system, different for every camera. |
| `event_address_key` | Selection | Sends To |  | ✓ | Which address the camera used last. Once it has used the one with a key, its serial number alone is no longer accepted. |
| `old_address_refused_at` | Datetime | Refused Since |  | ✓ | When something sent with the serial number of this camera was first refused after the camera had used its address with a key. Cleared when the camera uses that address again. |
| `firmware` | Char | Firmware |  | ✓ | Camera firmware version |
| `description` | Text | Description |  | ✓ | Additional camera information |
| `server_setup` | Text | Server Setup |  | ✓ | Camera server setup configuration (param=value per line) |
| `entrance_setup` | Text | Entrance Setup |  | ✓ | Camera entrance setup configuration (param=value per line) |
| `snapshot` | Image | Snapshot |  | ✓ | Camera snapshot image (base64 encoded) |
| `integration_type` | Selection | Integration Type |  | ✓ | Type of integration logic used for this camera |
| `connection_status` | Selection | Connection Status |  | ✓ | Latest connection check result |
| `connection_message` | Char | Connection Details |  | - | Plain-language explanation of the latest connection status and what to do about it. |
| `last_seen` | Datetime | Last Seen Online |  | ✓ | When the camera last answered a connection check successfully. |
| `connection_error_detail` | Text | Technical Details |  | ✓ | Raw error returned by the last failed connection check (for support/diagnostics). |
| `last_heart_beat` | Datetime | Last Heartbeat |  | ✓ | Last successful received HeartBeat from the camera |
| `reader_ids` | Many2many → \`hr.rfid.reader\` | Reader |  | ✓ | RFID reader linked to this camera |
| `door_id` | One2many → \`hr.rfid.door\` | Door |  | ✓ | RFID doors whose readers are wired to this camera. Card assignments on these doors are mirrored to the camera's plate whitelist automatically. |
| `rfid_rel_ids` | One2many → \`cctv.camera.rfid.rel\` | RFID Card Relations |  | ✓ | Relations linking this camera with RFID cards and their list types |
| `rfid_card_ids` | Many2many → \`hr.rfid.card\` | RFID Cards |  | - | Flat view of every RFID card registered with this camera, across all list categories. Convenience field for searches and reports. |
| `rfid_whitelist_count` | Integer | Whitelist Count |  | ✓ | Live count of plates classified as Whitelist (auto-grant). Used by the smart button on the form. |
| `rfid_blacklist_count` | Integer | Blacklist Count |  | ✓ | Live count of plates classified as Blacklist (auto-deny). Used by the smart button on the form. |
| `plates_waiting_count` | Integer | Plates Not Sent Yet |  | - | Plates whose latest change has not reached the camera yet. Until then the camera goes by what it was told before. Computed from the Camera Commands that have a Waiting Since; it cannot be searched or summed. |
| `plates_stopped_count` | Integer | Plates Not Sent Any More |  | - | Of the Plates Not Sent Yet, those the camera refused too many times: they wait for Send Now. Computed from the Camera Commands without a Next Try; it cannot be searched or summed. |
| `plates_silent_since` | Datetime | Plates Not Answered Since |  | ✓ | Since when the camera does not answer when it is sent plates. Empty while it answers. |
| `plates_next_try` | Datetime | Plates Next Try |  | ✓ | A camera that does not answer, or cannot be asked, is not sent plates before this. |
| `plates_silence_told` | Boolean | Silence Told |  | ✓ | Somebody was already told that the camera does not answer when it is sent plates. Begins anew when it answers. |
| `plates_failing_since` | Datetime | Sending Plates Fails Since |  | ✓ | Since when an error in the program stops the sending of plates to this camera, or its address cannot be used. Empty while they are sent. |
| `plates_reason` | Char | Why Plates Are Not Sent |  | ✓ | What the camera answered instead of taking the plates because it is not ready, or why it could not be asked at all. Empty when it gives no answer, and when an error in the program stops the sending: that is in the server log. |
| `plates_nobody_told_on` | Datetime | Nobody Told On |  | ✓ | When it was last written on the camera that it does not take its plates and that there is nobody to tell. Empty once somebody was told. |
| `lp_record_shape` | Selection | Lp Record Shape | ✓ | ✓ | What a plate record sent to this camera may contain. Filled in automatically: when the camera refuses a detail (some firmware versions do), the record is retried without it and the accepted form is remembered here, so every later plate goes straight through. Entry and exit decisions are unaffected - they are taken by the lists in this system, not by these details. |

#### Notable methods

- **`_compute_tz_offset(self)`** - decorators: `@api.depends`
- **`_compute_connection_message(self)`** - decorators: `@api.depends`
- **`_compute_rfid_card_ids(self)`** - decorators: `@api.depends`
- **`_compute_list_counts(self)`** - decorators: `@api.depends`
- **`_compute_display_name(self)`** - decorators: `@api.depends`
- **`action_show_reader(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - effects: `sudo`
  - touches: `cctv.camera`, `hr.rfid.door`, `hr.rfid.reader`
- **`get_api(self)`** - decorators: -
- **`_new_event_secret(self)`** - decorators: `@api.model`
- **`_camera_of_event_address(self, key)`** - decorators: `@api.model`
  - The camera whose address ends with ``key``, or an empty recordset.
- **`_resolve_anpr_camera(self, device_uuid, src_ip, source_verify_on)`** - decorators: `@api.model`
  - Map an ANPR webhook event to its cctv.camera.
  - effects: `log_error`, `log_info`
- **`action_check_connection(self)`** - decorators: -
  - When the camera brand is hikvision, instantiate the HikvisionCamera API class and use it. Update the record's connection_status and, if available, update the camera's model and serial number. Also…
- **`action_get_http_host(self)`** - decorators: -
  - Retrieve the camera's HTTP host configuration, store it in server_setup as param=value lines, and display a user-friendly balloon message with bullet points.
  - effects: `message_post`
- **`action_set_http_host(self)`** - decorators: -
  - effects: `message_post`
- **`action_get_entrance_param(self)`** - decorators: -
  - Извлича entrance параметрите от камерата и ги записва във rec.entrance_setup във формат 'param=value'. При това вложената структура се представя с точкова нотация.
  - effects: `message_post`
- **`action_set_entrance_param(self)`** - decorators: -
  - Задава entrance параметрите на камерата чрез API, като прочита конфигурацията от rec.entrance_setup (форматирана като "param=value" на редове), възстановява вложената структура с unflatten_dict и…
  - effects: `message_post`
- **`action_get_snapshot(self)`** - decorators: -
  - Get a snapshot from the camera (base64 encoded) and store it in the snapshot field.
  - effects: `message_post`
- **`action_control_barrier(self, operation, gate_num)`** - decorators: -
  - Control the camera's barrier gate by sending an open/close command. :param operation: Стрингово описание на операцията(напр.'on', 'off', 'stop', 'locked') :param gate_num: Номер на бариерата
  - effects: `message_post`
- **`update_plate_in_list(self, plate_number, new_list_type)`** - decorators: -
  - Change the type in the list for a given registration number.
- **`notify_by_discuss(self, recipients, msg, attachments=None)`** - decorators: -
  - touches: `hr.rfid.notification`
- *9 more not listed*

### `cctv.camera.command` <a id='model-cctv-camera-command'></a>
Python class `CctvCameraCommand` in `models/cctv_camera_command.py:40`.  Model.  Inherits: `mail.thread`, `mail.activity.mixin`.  Description: *Camera Command for Execution*.  Default order: `create_date desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Command Reference |  | ✓ |  |
| `command_type` | Selection | Command Type | ✓ | ✓ | What the camera is asked to do: where to send its events (Set HTTP Host), take a picture, open or close the barrier, add or remove plates, or set its clock. Update List is not supported and is refused: the camera's plate list is kept in step on the camera itself. |
| `execution_time` | Datetime | Execution Time |  | ✓ | Timestamp the command was successfully delivered to the camera. Empty while the command is queued or has failed. |
| `request_data` | Text | Request Data |  | ✓ | Data sent to the camera as part of the command, e.g. in param=value per line format. |
| `response_data` | Text | Response Data |  | ✓ | What the camera answered, or why the command was not sent. |
| `plate_numbers` | Char | Plates |  | - | The plates this command adds or removes. Computed from the Request Data; it cannot be searched, the search box looks in the Request Data. |
| `plates_answer` | Text | Answer of the Camera |  | - | What the camera answered about the plates, or why they were not sent. Computed from the Response Data; it cannot be searched, the search box looks in the Response Data. |
| `camera_id` | Many2one → \`cctv.camera\` | Camera | ✓ | ✓ | Camera this command targets. If the camera is deleted, queued commands cascade-delete with it. |
| `retry_count` | Integer | Retry Count |  | ✓ | How many times the camera refused this command. After the last automatic try the command stays in Error state and must be re-sent manually. A camera that does not answer is not counted: the command waits for it. |
| `state` | Selection | State |  | ✓ | Lifecycle of the command - New: queued, not yet sent. In Progress: handler is currently delivering. Done: camera acknowledged. Error: delivery failed (see Response Data). Replaced: never sent, a newer command took its place. A plate that did not reach the camera is sent again by itself; use the Restart Sending server action to requeue any other Error command. |
| `waiting_since` | Datetime | Waiting Since |  | ✓ | Since when this change of the plate list is waiting to reach the camera. Empty once the camera has it or a newer command took its place. |
| `retry_on` | Datetime | Next Try |  | ✓ | When this command is sent again by itself. Empty when it is not: it is done, or the camera refused it too many times and it waits for Restart Sending. |
| `waiting_told` | Selection | Told Of |  | ✓ | For which reason somebody was already told that this change does not reach the camera: it does not answer about it or is not ready, it refuses it, or the sending itself fails. For another reason he is told again. Restart Sending begins anew. |
| `taken_off` | Boolean | Plate Taken Off |  | ✓ | The camera took the plate off in order to change it and did not take the new record, so a plate with access is not let in. Such a command is sent again a minute later, once. |
| `set_back` | Boolean | Set Back |  | ✓ | The last try of this command came to no end: the camera took it and gave no answer or was not ready, or it could not be sent. The other commands go before it, and a list of plates the camera does not answer about for a second time is sent in two halves. |

#### Notable methods

- **`_check_retry_count(self)`** - decorators: `@api.constrains`
  - effects: `raise:UserError`
- **`_compute_what_of_the_plates(self)`** - decorators: `@api.depends`
  - Of plates only: the answer to Get Snapshot is a whole picture.
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`queue_send(self, now=False)`** - decorators: -
  - Send the commands once this transaction is saved.
- **`_cron_send_waiting_plates(self)`** - decorators: `@api.model`
  - Every minute: the plates that have not reached their camera yet.
  - touches: `cctv.camera`, `ir.cron`
- **`_tell_of_long_waits(self)`** - decorators: `@api.model`
  - Tell somebody of the cameras whose plates do not get through, after what could be sent was sent. A mistake at one is that camera's only.
  - effects: `log_exception`, `sudo`
- **`_take_a_turn(self, camera, now=False)`** - decorators: `@api.model`
  - One turn of one camera: its waiting commands one after another.
  - effects: `log_info`, `log_warn`, `sudo`
  - touches: `ir.cron`
- **`_on_its_own(self, write)`** - decorators: `@api.model`
  - A short transaction that writes on a camera. When the camera reported itself at that very moment, once more, as Odoo does with a request.
  - touches: `ir.cron`
- **`_due_for(self, camera)`** - decorators: `@api.model`
- **`_send_next(self, camera, refusals, tried, among)`** - decorators: `@api.model`
  - Send the first of what is due for one camera.
  - effects: `with_context`
- **`_create_for_plates(self, camera, plates)`** - decorators: `@api.model`
  - Commands for one camera, as many plates in each as go together.
  - effects: `create`
- **`action_send_again(self)`** - decorators: -
  - Restart Sending: what the camera has not carried out goes now. A plate is sent as it stands today, not as it was once ordered.
- **`_settle_old_plate_commands(self)`** - decorators: `@api.model`
  - Once, at the upgrade: commands were sent a single time until now, and what failed was left behind.
  - effects: `with_context`
  - touches: `cctv.camera`
- **`_queue_time_sync(self, camera, time_config)`** - decorators: `@api.model`
  - Queue setting the camera's clock, unless that is already under way or the camera refused it a short while ago.
  - effects: `create`, `log_debug`
- **`action_execute(self)`** - decorators: -
  - Carry out the commands that are new. Plates are only put in line: they go in the turn of their camera, after this transaction is saved. Any other command is sent here and now, and is Done or Error…

### `cctv.camera.diagnostic` <a id='model-cctv-camera-diagnostic'></a>
Python class `CctvCameraDiagnostic` in `models/cctv_camera_diagnostic.py:5`.  TransientModel (wizard).  Description: *Camera Self-Test Report*.

> The result screen of the camera self-test.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera | ✓ | ✓ | The camera this self-test was run against. |
| `report` | Text | Report |  | ✓ | Every problem found first, then every detail the camera reported. Copy it if you need to keep or send it. |

### `cctv.camera.discovery.line` <a id='model-cctv-camera-discovery-line'></a>
Python class `CctvCameraDiscoveryLine` in `models/cctv_camera_discovery_wizard.py:22`.  TransientModel (wizard).  Description: *Discovered Camera*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `discovery_id` | Many2one → \`cctv.camera.discovery\` | Discovery |  | ✓ | Discovery run that found this camera. |
| `name` | Char | Camera Name |  | ✓ | Name the camera will be created with. Pre-filled from the model and address; edit it to something meaningful before adopting. |
| `ip_address` | Char | Ip Address |  | ✓ | Address the camera reported on the local segment. |
| `brand` | Selection | Brand |  | ✓ | Detected from the discovery reply (SADP/ONVIF). Generic ONVIF for non-Hikvision devices. |
| `model` | Char | Model |  | ✓ | Hardware model as reported by the device. |
| `serial_number` | Char | Serial Number |  | ✓ | Device serial number from the discovery reply. |
| `mac_address` | Char | Mac Address |  | ✓ | Hardware (MAC) address - stable identity across DHCP changes. |
| `http_port` | Char | Http Port |  | ✓ | HTTP/ISAPI port the device serves on (default 80). |
| `discovery_method` | Char | Discovery Method |  | ✓ | Which probe found it: SADP, ONVIF, or both. |
| `existing_camera_id` | Many2one → \`cctv.camera\` | Existing Camera |  | ✓ | The camera record this device already is, recognised by its serial number (or, failing that, its address). Filled in by the scan; such a device will not be added a second time. |
| `status` | Selection | Status |  | ✓ | Whether this device is already registered here. The scan recognises registered cameras by serial number, so the list doubles as a check that they are alive on the network. |
| `activated` | Boolean | Activated |  | ✓ | Hikvision cameras must be activated (password set) before use. Unchecked devices are still factory-default and need activation first. |

### `cctv.camera.discovery` <a id='model-cctv-camera-discovery'></a>
Python class `CctvCameraDiscovery` in `models/cctv_camera_discovery_wizard.py:68`.  TransientModel (wizard).  Description: *Camera Discovery*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `found_camera_ids` | One2many → \`cctv.camera.discovery.line\` | Discovered Cameras |  | ✓ | Cameras found on the local network. Remove the ones you do not want, then click Add Cameras. |

#### Notable methods

- **`action_create_cameras(self)`** - decorators: -
  - Create a cctv.camera per remaining line, then open the camera list filtered to what was just added. Connection details (sub-serial, firmware) are filled later by Check Connection.
  - effects: `log_info`, `log_warn`
  - touches: `cctv.camera`, `ir.actions.actions`

### `cctv.camera.rfid.rel` <a id='model-cctv-camera-rfid-rel'></a>
Python class `CctvCameraRfidRel` in `models/cctv_camera_rfid_rel.py:15`.  Model.  Description: *CCTV Camera - RFID Card Relation*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera | ✓ | ✓ | Camera to which this card relation belongs |
| `card_id` | Many2one → \`hr.rfid.card\` | RFID Card | ✓ | ✓ | Linked license plate or other vehicle identifier |
| `list_category` | Selection | List Category | ✓ | ✓ | The type of list this relation represents |

#### Notable methods

- **`_tell_the_cameras(self, told, rows)`** - decorators: `@api.model`
  - Tell each camera, once for each plate, what is different now.
  - effects: `sudo`
  - touches: `cctv.camera.command`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.card` <a id='model-hr-rfid-card'></a>
Python class `HrRfidCard` in `models/hr_rfid_card.py:6`.  Model.  Inherits: `hr.rfid.card`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_rel_ids` | One2many → \`cctv.camera.rfid.rel\` | Camera Relations |  | ✓ | List of cameras in which this card is included |
| `camera_count` | Integer | Camera Count |  | ✓ | Number of ANPR cameras this card (license plate) is registered with. Drives the Cameras smart button on the card form. |

#### Notable methods

- **`_compute_camera_count(self)`** - decorators: `@api.depends`
- **`write(self, vals)`** - decorators: -
  - A new term or number, a card that stops or comes back: each camera is told once, of what is different when all of it is done.
  - super-split (super `write`): pre=- · post=`with_context`
  - effects: `with_context`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.command` <a id='model-hr-rfid-command'></a>
Python class `HrRfidCommands` in `models/hr_rfid_command.py:5`.  Model.  Inherits: `hr.rfid.command`.

#### Notable methods

- **`add_card(self, door_id, ts_id, pin_code, card_id, alarm_right)`** - decorators: `@api.model`
  - calls `super() `add_card``
  - touches: `hr.rfid.card`, `hr.rfid.door`, `hr.rfid.time.schedule`
- **`remove_card(self, door_id, pin_code, card_number=None, card_id=None)`** - decorators: `@api.model`
  - calls `super() `remove_card``
  - touches: `hr.rfid.card`, `hr.rfid.door`

### `hr.rfid.reader` <a id='model-hr-rfid-reader'></a>
Python class `HrRfidReader` in `models/hr_rfid_ctrl_reader.py:4`.  Model.  Inherits: `hr.rfid.reader`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera |  | ✓ | ANPR camera assigned to this reader. When set, the door inherits the camera link and card assignments are mirrored to the camera's whitelist. |

### `hr.rfid.door` <a id='model-hr-rfid-door'></a>
Python class `HrRfidDoor` in `models/hr_rfid_door.py:4`.  Model.  Inherits: `hr.rfid.door`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera |  | ✓ | ANPR camera bound to this door's reader (inherited via the reader). When set, card-to-door assignments are mirrored to the camera's whitelist automatically. |

#### Notable methods

- **`compute_company_id(self)`** - decorators: `@api.depends`
  - calls `super() `compute_company_id``

### `hr.rfid.card.door.rel` <a id='model-hr-rfid-card-door-rel'></a>
Python class `HrRfidCardDoorRel` in `models/hr_rfid_door.py:28`.  Model.  Inherits: `hr.rfid.card.door.rel`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - effects: `sudo`
  - touches: `hr.rfid.card.door.rel`, `hr.rfid.door`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self, create_cmd=True)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.event.system` <a id='model-hr-rfid-event-system'></a>
Python class `HrRfidSystemEvent` in `models/hr_rfid_event_system.py:13`.  Model.  Inherits: `hr.rfid.event.system`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera |  | ✓ | Camera to use |
| `license_plate` | Char | License Plate |  | ✓ | The license plate recognized by the camera |
| `snapshot` | Image | Snapshot |  | ✓ | The picture the camera sent with this event. It is deleted after the days set in Camera picture life time of the company; the event stays. |
| `anpr_confidence` | Integer | Confidence Level |  | ✓ | The confidence level of the event |

### `hr.rfid.event.user` <a id='model-hr-rfid-event-user'></a>
Python class `HrRfidEventUser` in `models/hr_rfid_event_user.py:8`.  Model.  Inherits: `hr.rfid.event.user`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `camera_id` | Many2one → \`cctv.camera\` | Camera |  | ✓ | Camera to use |
| `license_plate` | Char | License Plate |  | ✓ | The license plate recognized by the camera |
| `snapshot` | Image | Snapshot |  | ✓ | The picture the camera sent with this event. It is deleted after the days set in Camera picture life time of the company; the event stays. |
| `anpr_confidence` | Integer | Confidence Level |  | ✓ | The confidence level of the event |

### `res.company` <a id='model-res-company'></a>
Python class `ResCompany` in `models/res_company.py:7`.  Model.  Inherits: `res.company`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_snapshot_lifetime` | Integer | Camera picture life time |  | ✓ | Number of days the pictures of camera events are kept. Then only the picture is deleted, the event stays. 0 or empty keeps each picture as long as its event. |

#### Notable methods

- **`_check_event_snapshot_lifetime(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`

### `res.config.settings` <a id='model-res-config-settings'></a>
Python class `ResConfigSettings` in `models/res_config_settings.py:6`.  TransientModel (wizard).  Inherits: `res.config.settings`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_snapshot_lifetime` | Integer | *from company_id.event_snapshot_lifetime* |  | - |  |


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `controllers/anpr_controller.py`

- **`HEARTBEAT_CLOCK_DRIFT_TOLERANCE`** *(scalar)* = `300`  - line 16

### `helpers/camera_api.py`

- **`ISAPI_VER20_NS`** *(scalar)* = `'http://www.isapi.org/ver20/XMLSchema'`  - line 25
- **`DEFAULT_HEARTBEAT`** *(scalar)* = `30`  - line 32
- **`FALLBACK_MAX_HEARTBEAT`** *(scalar)* = `180`  - line 33
- **`LP_AUDIT_CHANNEL`** *(scalar)* = `1`  - line 41
- **`LP_RECORD_LISTTYPE`** *(collection)* = `{'0': 'allowList', '1': 'blockList'}`  - line 47
- **`LP_READ_TYPE_TO_CATEGORY`** *(collection)* = `{'whiteList': 'whitelist', 'blackList': 'blacklist'}`  - line 48
- **`LP_DEFAULT_START_TIME`** *(scalar)* = `'2000-01-01T00:00:00'`  - line 52
- **`LP_DEFAULT_END_TIME`** *(scalar)* = `'2099-12-31T23:59:59'`  - line 53
- **`LP_RECORD_SHAPES`** *(collection)* = `('full', 'no_card', 'no_times')`  - line 61
- **`VEHICLE_LOGO_MAP`** *(collection)* = `{1026: 'ALFAROMEO', 1027: 'ASTONMARTIN', 1028: 'AUDI', 1030: 'PORSCHE', 1031: 'BUICK', 1032: 'BJQICHE', 1033: 'BQZHIDAO', 1034: 'BQWEIWANG', 1035: 'BQYINXIANG', 1036: 'BENZ', 1037: 'BMW', 1038: 'BAOJUN', 1039: 'BAOLONG', 1040: 'BENTLEY', 10  # ...truncated`  - line 68

### `helpers/ipcam_discovery.py`

- **`SADP_GROUP`** *(scalar)* = `'239.255.255.250'`  - line 32
- **`SADP_PORT`** *(scalar)* = `37020`  - line 33
- **`WSD_GROUP`** *(scalar)* = `'239.255.255.250'`  - line 34
- **`WSD_PORT`** *(scalar)* = `3702`  - line 35
- **`MULTICAST_LISTEN`** *(scalar)* = `3`  - line 39
- **`SWEEP_LISTEN`** *(scalar)* = `3`  - line 40
- **`RECV_BUFFER`** *(scalar)* = `65535`  - line 41
- **`MULTICAST_TTL`** *(scalar)* = `2`  - line 42
- **`BRAND_HIKVISION`** *(scalar)* = `'hikvision'`  - line 45
- **`BRAND_ONVIF_GENERIC`** *(scalar)* = `'onvif_generic'`  - line 46

### `models/cctv_camera.py`

- **`BARRIER_GATE_IN_LIST`** *(scalar)* = `'1'`  - line 32
- **`EVENT_PATH`** *(scalar)* = `'/ipcam/anpr/event'`  - line 40
- **`OWN_EVENT_ADDRESS`** *(expression)* = `re.compile(re.escape(EVENT_PATH) + '(?:/[^/?#]*)?(?=[?#]|$)')`  - line 43
- **`KEY_NOT_SHOWN`** *(scalar)* = `'***'`  - line 44
- **`PLATE_SYNC_BATCH`** *(scalar)* = `50`  - line 52
- **`SILENCE_PAUSE_MIN`** *(expression)* = `timedelta(minutes=1)`  - line 56
- **`SILENCE_PAUSE_MAX`** *(expression)* = `timedelta(minutes=5)`  - line 57
- **`WAITING_IS_TOLD_AFTER`** *(expression)* = `timedelta(minutes=30)`  - line 59
- **`NOBODY_TOLD_IS_NOTED_EVERY`** *(expression)* = `timedelta(days=1)`  - line 61
- **`PLATES_WARNING`** *(scalar)* = `'polimex_ip_cam.mail_activity_plates_not_sent'`  - line 63

### `models/cctv_camera_command.py`

- **`PLATE_COMMANDS`** *(collection)* = `('add_plate', 'remove_plate')`  - line 22
- **`REFUSAL_PAUSES`** *(expression)* = `tuple((timedelta(hours=hours) for hours in (1, 4, 12, 24)))`  - line 25
- **`MAX_REFUSALS`** *(expression)* = `len(REFUSAL_PAUSES) + 1`  - line 26
- **`TAKEN_OFF_PAUSE`** *(expression)* = `timedelta(minutes=1)`  - line 29
- **`STARTING_TAKES`** *(expression)* = `timedelta(minutes=10)`  - line 32
- **`PLATE_COMMANDS_PER_TURN`** *(scalar)* = `50`  - line 34
- **`TURNS_AFTER_A_SAVE`** *(scalar)* = `20`  - line 36
- **`SENT_BY_THE_CALLER`** *(scalar)* = `'camera_commands_sent_by_the_caller'`  - line 38

### `models/cctv_camera_rfid_rel.py`

- **`LIST_TYPE_MAP`** *(collection)* = `{'whitelist': '0', 'blacklist': '1'}`  - line 6
- **`CARDS_TOLD_BY_THE_CALLER`** *(scalar)* = `'camera_cards_told_by_the_caller'`  - line 12

### `models/event_snapshots.py`

- **`SNAPSHOT_MAX_SIZE`** *(scalar)* = `1280`  - line 23
- **`SNAPSHOTS_PER_BATCH`** *(scalar)* = `1000`  - line 27
- **`BATCHES_PER_COMPANY`** *(scalar)* = `20`  - line 28
- **`LIFETIME_FIELD`** *(scalar)* = `'event_snapshot_lifetime'`  - line 31
- **`QUALITY_PARAMETER`** *(scalar)* = `'base.image_autoresize_quality'`  - line 35
- **`QUALITY_DEFAULT`** *(scalar)* = `80`  - line 36


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Install / uninstall hooks

- **(uninstall)** **`uninstall_hook(env)`** - `__init__.py:7`
  - Give the company rules of hr_rfid back as hr_rfid defines them: the ones of this module ask for the camera, a field that goes with the module.

### Public helpers

- **`IpcamController.parse_xml_to_dict(self, element)`** - `controllers/anpr_controller.py:36`
- **`IpcamController.validate_files(self, files)`** - `controllers/anpr_controller.py:75`
  - effects: `log_error`
- **`IpcamController.receive_anpr_event(self, camera_token=None, **kwargs)`** (`@route`) - `controllers/anpr_controller.py:88`
  - effects: `log_debug`, `log_error`, `log_info`, `log_warn`, `sudo`
  - touches: `cctv.camera`, `cctv.camera.command`
- **`BaseCamera.check_connection(self)`** - `helpers/camera_api.py:336`
- **`BaseCamera.set_http_host(self, host_ip, port_no, url_path)`** - `helpers/camera_api.py:339`
- **`BaseCamera.add_plate_to_list(self, plate_number, list_type)`** - `helpers/camera_api.py:342`
- **`BaseCamera.delete_plate_from_list(self, plate_number)`** - `helpers/camera_api.py:345`
- **`BaseCamera.barrier_gate_control(self, operation, gate_num)`** - `helpers/camera_api.py:348`
- **`BaseCamera.get_snapshot(self)`** - `helpers/camera_api.py:351`
- **`HikvisionCamera.check_connection(self)`** - `helpers/camera_api.py:383`
  - Проверява връзката към камерата и извлича основна информация за устройството.
  - effects: `http_get`, `log_debug`
- **`HikvisionCamera.get_http_host(self)`** - `helpers/camera_api.py:458`
  - Извлича текущата HTTP host конфигурация от камерата.
  - effects: `http_get`, `log_debug`, `log_error`
- **`HikvisionCamera.set_http_host(self, config)`** - `helpers/camera_api.py:517`
  - Конфигурира HTTP host настройките на камерата.
  - effects: `http_put`, `log_debug`, `log_error`, `log_warn`
- **`HikvisionCamera.get_http_host_capabilities(self)`** - `helpers/camera_api.py:681`
  - Read the allowed HTTP-host configuration ranges from the camera.
  - effects: `http_get`, `log_warn`
- **`HikvisionCamera.add_plate_to_list(self, plate_entries)`** - `helpers/camera_api.py:766`
  - Add/update one or more plates on the camera's white/black list.
- **`HikvisionCamera.delete_plate_from_list(self, plate_entries)`** - `helpers/camera_api.py:1053`
  - Remove one or more plates. Routes to the LP-audit JSON delete (DelLicensePlateAuditData) or the legacy VCL delete (VCLDelCond). Entry dict requires 'plateNum'.
- **`HikvisionCamera.search_lp_audit(self, max_results=50, position=0, search_id='0')`** - `helpers/camera_api.py:1126`
  - Read the plates currently stored on the camera's LP-audit list.
  - effects: `http_post`, `log_debug`, `log_error`
- **`HikvisionCamera.probe_vcl_capabilities(self)`** - `helpers/camera_api.py:1206`
  - SAFE read-only probe of the legacy VCL capabilities, kept verbatim.
  - effects: `http_get`
- **`HikvisionCamera.export_lp_list_xml(self)`** - `helpers/camera_api.py:1223`
  - SAFE read-only export of the plate list as the camera's own XML.
  - effects: `http_get`
- **`HikvisionCamera.barrier_gate_control(self, operation, gate_num)`** - `helpers/camera_api.py:1243`
  - Управлява бариерната врата чрез изпращане на команда към камерата.
  - effects: `http_put`, `log_debug`, `log_error`
- **`HikvisionCamera.get_snapshot(self)`** - `helpers/camera_api.py:1282`
  - Извлича снимка от камерата.
  - effects: `http_get`, `log_debug`, `log_error`
- **`HikvisionCamera.get_plate_list(self, list_type='whitelist')`** - `helpers/camera_api.py:1308`
- **`HikvisionCamera.set_time_config(self, time_config)`** - `helpers/camera_api.py:1312`
  - Задава конфигурация на времето на камерата чрез /ISAPI/System/time.
  - effects: `http_put`, `log_debug`, `log_error`
- **`HikvisionCamera.get_time_config(self)`** - `helpers/camera_api.py:1380`
  - Извлича конфигурацията на времето от камерата чрез /ISAPI/System/time.
  - effects: `http_get`, `log_error`
- **`HikvisionCamera.get_dst_config(self)`** - `helpers/camera_api.py:1411`
  - Прочита DST (Daylight Saving Time) настройките на камерата.
  - effects: `http_get`, `log_error`
- **`HikvisionCamera.set_dst_config(self, enable=False, mode='Offset', offset_minutes=60, start_time='2025-03-31T02:00:00', end_time='2025-10-30T03:00:00')`** - `helpers/camera_api.py:1488`
  - Активира/деактивира DST (Daylight Saving Time) в камерата.
  - effects: `http_put`, `log_debug`, `log_error`
- **`HikvisionCamera.get_entrance_param(self)`** - `helpers/camera_api.py:1556`
  - Извлича конфигурацията на Entrance параметрите. Използва GET заявка към: /ISAPI/ITC/Entrance/entranceParam Връща речник с парсирана информация.
  - effects: `http_get`, `log_error`
- **`HikvisionCamera.set_entrance_param(self, config)`** - `helpers/camera_api.py:1656`
  - Задава Entrance параметрите. Параметър config трябва да е речник със структура, съответстваща на EntranceParamList. Използва PUT заявка към: /ISAPI/ITC/Entrance/entranceParam
  - effects: `http_put`, `log_error`
- **`CameraDiscoverer.parse_sadp(cls, payload, src_ip=None)`** (`@classmethod`) - `helpers/ipcam_discovery.py:121`
  - Parse a SADP ProbeMatch into a normalised record, or None if the payload is not a SADP match. *payload* is bytes or str.
  - effects: `log_debug`
- **`CameraDiscoverer.parse_wsd(cls, payload, src_ip=None)`** (`@classmethod`) - `helpers/ipcam_discovery.py:148`
  - Parse an ONVIF WS-Discovery ProbeMatch into a normalised record, or None if not a match.
- **`CameraDiscoverer.discover_sadp(self)`** - `helpers/ipcam_discovery.py:250`
- **`CameraDiscoverer.discover_onvif(self)`** - `helpers/ipcam_discovery.py:253`
- **`CameraDiscoverer.discover(self)`** - `helpers/ipcam_discovery.py:256`
  - Run every transport and merge by IP (a device seen by SADP and ONVIF is one record). SADP is probed FIRST so its richer identity - Hikvision brand, serial, activation - wins the merge over the ONVIF reply (whose brand…
  - effects: `log_info`
- **`parse_untrusted_xml(data)`** - `helpers/safe_xml.py:40`
  - Safely parse untrusted XML and return an ``lxml.etree._Element``.
- **`parse_untrusted_xml_stdlib(data)`** - `helpers/safe_xml.py:52`
  - Safely parse untrusted XML and return a stdlib ``ElementTree.Element``.
- **`snapshot_to_keep(camera, picture, plate, moment)`** - `models/event_snapshots.py:39`
  - The picture a camera sent, as it is to be written on its event.
  - effects: `log_warn`
- **`delete_old_snapshots(events, time_field)`** - `models/event_snapshots.py:121`
  - Delete the pictures older than the company of their camera keeps them.
  - touches: `res.company`

### Private helpers

- **`_hikvision_timezone(iso_offset)`** - `controllers/anpr_controller.py:19`
  - Build a Hikvision <timeZone> string from an ISO offset.
- **`IpcamController._source_ip_verification_on(self)`** - `controllers/anpr_controller.py:44`
  - effects: `sudo`
  - touches: `ir.config_parameter`
- **`IpcamController._verify_camera_source(self, camera)`** - `controllers/anpr_controller.py:48`
  - Authenticate the webhook: the request must originate from the camera's configured IP.
  - effects: `log_warn`
- **`_ver20_tag(tag)`** - `helpers/camera_api.py:64`
  - Qualify a local tag name with the ISAPI ver20 namespace.
- **`BaseCamera.__init__(self, ip_address, port, username, password, timeout=5, tz=None, record_shape='full')`** - `helpers/camera_api.py:311`
- **`BaseCamera.__enter__(self)`** - `helpers/camera_api.py:328`
- **`HikvisionCamera._extract_error(self, response_text)`** - `helpers/camera_api.py:364`
  - Опитва се да извлече детайлите за грешката от XML отговора на камерата. Ако успее, връща низ с информация за statusCode, statusString и subStatusCode. В противен случай, връща оригиналния текст.
- **`HikvisionCamera._clamp_heartbeat(value, min_v, max_v)`** (`@staticmethod`) - `helpers/camera_api.py:624`
  - Clamp a desired heartbeat (seconds) into the camera's [min, max].
- **`HikvisionCamera._parse_heartbeat_capabilities(xml_text)`** (`@staticmethod`) - `helpers/camera_api.py:637`
  - Parse the httpHosts/capabilities document for the heartbeat range.
- **`HikvisionCamera._set_child(parent, tag, text)`** (`@staticmethod`) - `helpers/camera_api.py:662`
  - Upsert a ver20-namespaced child element under ``parent``.
- **`HikvisionCamera._get_or_create_child(parent, tag)`** (`@staticmethod`) - `helpers/camera_api.py:673`
  - Return the ver20-namespaced child ``tag``, creating it if absent.
- **`HikvisionCamera._fetch_current_http_host_tree(self)`** - `helpers/camera_api.py:707`
  - Return the camera's current httpHosts/1 document as an Element.
  - effects: `http_get`, `log_warn`
- **`HikvisionCamera._find_plate_list(self)`** - `helpers/camera_api.py:732`
  - Learn which plate list this camera has: the newer LP-audit API (Traffic channel) or the legacy VCL endpoint.
  - effects: `http_get`
- **`HikvisionCamera._uses_lp_audit_api(self)`** - `helpers/camera_api.py:762`
  - Whether this camera is known to have the newer plate list.
- **`HikvisionCamera._lp_time(self, value)`** - `helpers/camera_api.py:782`
  - A validity moment in the camera's own wall clock, no zone suffix.
- **`HikvisionCamera._lp_record_info(self, entry, shape='full')`** - `helpers/camera_api.py:807`
  - Build one LicensePlateInfoList element for the JSON record upsert, mirroring the field set the camera web UI sends. Optional fields are passed as empty strings (the firmware rejects a record with keys omitted); the…
- **`HikvisionCamera._request_failed(operation, exc, taken_off=False)`** (`@staticmethod`) - `helpers/camera_api.py:851`
  - The failure dict for a request that never got a whole answer.
  - effects: `log_error`, `log_warn`
- **`HikvisionCamera._not_ready(self, operation, response, taken_off=False)`** - `helpers/camera_api.py:895`
  - The failure dict when the camera says that it cannot do it NOW: it is still starting, or busy. That is no refusal of what it was asked.
  - effects: `log_warn`
- **`HikvisionCamera._lp_audit_json_ok(response)`** (`@staticmethod`) - `helpers/camera_api.py:915`
  - An LP-audit JSON endpoint reports success as HTTP 200 + statusCode 1. Returns True only when both hold.
- **`HikvisionCamera._lp_audit_add(self, plate_entries)`** - `helpers/camera_api.py:926`
  - JSON record upsert, walking the shape ladder when refused.
  - effects: `http_put`, `log_debug`, `log_error`, `log_info`, `log_warn`
- **`HikvisionCamera._vcl_add(self, plate_entries)`** - `helpers/camera_api.py:1006`
  - The older list. A failure says with ``taken_off`` that plates were withdrawn on the way.
  - effects: `http_put`, `log_debug`, `log_error`
- **`HikvisionCamera._lp_audit_delete(self, plate_entries)`** - `helpers/camera_api.py:1064`
  - effects: `http_put`, `log_debug`, `log_error`
- **`HikvisionCamera._vcl_delete(self, plate_entries)`** - `helpers/camera_api.py:1097`
  - effects: `http_delete`, `log_debug`, `log_error`
- **`HikvisionCamera._parse_lp_search(body)`** (`@staticmethod`) - `helpers/camera_api.py:1167`
  - Parse an LP-audit search response into (records, total_matches).
- **`CameraDiscoverer.__init__(self, timeout=MULTICAST_LISTEN)`** - `helpers/ipcam_discovery.py:57`
- **`CameraDiscoverer._record(ip, brand, model=None, serial=None, mac=None, http_port=None, onvif_url=None, activated=None, method=None)`** (`@staticmethod`) - `helpers/ipcam_discovery.py:64`
  - One discovered device, keyed to cctv.camera field names where they map directly (ip_address/brand/model/serial_number).
- **`CameraDiscoverer._sadp_probe()`** (`@staticmethod`) - `helpers/ipcam_discovery.py:84`
- **`CameraDiscoverer._wsd_probe()`** (`@staticmethod`) - `helpers/ipcam_discovery.py:93`
- **`CameraDiscoverer._local_text(root, name)`** (`@staticmethod`) - `helpers/ipcam_discovery.py:113`
  - Find the first element whose tag (namespace stripped) equals *name*.
- **`CameraDiscoverer._open_socket(self, bind_ip, bind_port, join_group=None)`** - `helpers/ipcam_discovery.py:184`
- **`CameraDiscoverer._collect(self, sock, parse, seen, deadline)`** - `helpers/ipcam_discovery.py:203`
  - Drain replies until *deadline*, parsing each into *seen* keyed by ip.
  - effects: `log_debug`
- **`CameraDiscoverer._discover(self, group, port, probe_bytes, parse)`** - `helpers/ipcam_discovery.py:222`
  - multicast probe + IGMP-proof unicast /24 sweep; returns records.
  - effects: `log_warn`
- **`_safe_parser()`** - `helpers/safe_xml.py:18`
  - Build a hardened lxml parser.
- **`_tz_get(self)`** - `models/cctv_camera.py:36`
- **`_log_without_picture(camera, plate, moment)`** - `models/event_snapshots.py:94`
  - effects: `log_warn`
- **`_quality(env)`** - `models/event_snapshots.py:105`
  - effects: `log_warn`, `sudo`
- **`_cutoff(company)`** - `models/event_snapshots.py:143`
  - The moment before which the pictures of this company go, or False.
  - effects: `with_context`
- **`_delete_of_company(events, time_field, company)`** - `models/event_snapshots.py:159`
  - touches: `ir.attachment`
- **`_old_snapshots(events, time_field, company, cutoff, last_id)`** - `models/event_snapshots.py:174`
  - The next pictures to go, by the files and not by the events: most events have lost theirs. The company is that of the camera: its events have no module.
  - effects: `sql`


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `view_cctv_camera_command_form` | `cctv.camera.command` | - |  | `views/cctv_camera_command_views.xml` |
| `view_cctv_camera_command_list` | `cctv.camera.command` | - |  | `views/cctv_camera_command_views.xml` |
| `view_cctv_camera_command_search` | `cctv.camera.command` | - |  | `views/cctv_camera_command_views.xml` |
| `cctv_camera_diagnostic_view_form` | `cctv.camera.diagnostic` | - |  | `views/cctv_camera_diagnostic.xml` |
| `view_cctv_camera_discovery_form` | `cctv.camera.discovery` | - |  | `views/cctv_camera_discovery_wizard.xml` |
| `cctv_camera_rfid_rel_view_tree` | `cctv.camera.rfid.rel` | - |  | `views/cctv_camera_rfid_rel.xml` |
| `view_cctv_camera_list` | `cctv.camera` | - |  | `views/cctv_camera_views.xml` |
| `view_cctv_camera_form` | `cctv.camera` | - |  | `views/cctv_camera_views.xml` |
| `view_cctv_camera_filter` | `cctv.camera` | - |  | `views/cctv_camera_views.xml` |
| `cctv_camera_view_kanban` | `cctv.camera` | - |  | `views/cctv_camera_views.xml` |
| `inherited_hr_rfid_card_view_form_cctv` | `hr.rfid.card` | - | hr_rfid.hr_rfid_card_view_form | `views/hr_rfid_card_views.xml` |
| `hr_rfid_door_view_form_camera` | `hr.rfid.door` | - | hr_rfid.hr_rfid_door_view_form | `views/hr_rfid_door.xml` |
| `hr_rfid_sys_ev_view_form_anpr_ext` | `hr.rfid.event.system` | - | hr_rfid.hr_rfid_sys_ev_view_form | `views/hr_rfid_event_system.xml` |
| `view_hr_rfid_sys_ev_list_anpr_ext` | `hr.rfid.event.system` | - | hr_rfid.hr_rfid_sys_ev_view_list | `views/hr_rfid_event_system.xml` |
| `view_hr_rfid_user_ev_form_anpr_ext` | `hr.rfid.event.user` | - | hr_rfid.hr_rfid_user_ev_view_form | `views/hr_rfid_event_user.xml` |
| `view_hr_rfid_user_ev_list_anpr_ext` | `hr.rfid.event.user` | - | hr_rfid.hr_rfid_user_ev_view_list | `views/hr_rfid_event_user.xml` |
| `hr_rfid_reader_view_list` | `hr.rfid.reader` | - | hr_rfid.hr_rfid_reader_view_list | `views/hr_rfid_reader.xml` |
| `hr_rfid_reader_view_form_camera` | `hr.rfid.reader` | - | hr_rfid.hr_rfid_reader_view_form | `views/hr_rfid_reader.xml` |
| `res_company_view_form` | `res.company` | - | hr_rfid.rfid_form_inherit_res_company | `views/res_company.xml` |
| `res_config_settings_view_form` | `res.config.settings` | - | hr_rfid.res_config_settings_view_form | `views/res_config_settings_views.xml` |

#### Sample XPath operations

- In `inherited_hr_rfid_card_view_form_cctv`:
  - `//div[@name='button_box'] [inside]`

- In `hr_rfid_door_view_form_camera`:
  - `//field[@name='controller_id'] [after]`
  - `//field[@name='card_type'] [attributes]`
  - `//field[@name='controller_id'] [attributes]`
  - `//field[@name='apb_mode'] [attributes]`
  - `//field[@name='lock_time'] [attributes]`

- In `hr_rfid_sys_ev_view_form_anpr_ext`:
  - `//field[@name='webstack_id'] [after]`
  - `//div[@name='button_box'] [after]`
  - `//field[@name='controller_id'] [attributes]`
  - `//field[@name='webstack_id'] [attributes]`

- In `view_hr_rfid_sys_ev_list_anpr_ext`:
  - `//list [inside]`

- In `view_hr_rfid_user_ev_form_anpr_ext`:
  - `//group[@id='card_data'] [inside]`
  - `//div[@name='button_box'] [after]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_cctv_user`, `group_cctv_manager`


### Access rights (ir.model.access; v20: ir.access rows with a group)

| CSV id | Model | Group | R | W | C | D |
|---|---|---|---|---|---|---|

| `access_cctv_camera_user` | `model_cctv_camera` | `polimex_ip_cam.group_cctv_user` | ✓ |  |  |  |

| `access_cctv_camera_manager` | `model_cctv_camera` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_cctv_camera_rfid_rel_user` | `model_cctv_camera_rfid_rel` | `polimex_ip_cam.group_cctv_user` | ✓ |  |  |  |

| `access_cctv_camera_rfid_rel_manager` | `model_cctv_camera_rfid_rel` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_cctv_camera_command_user` | `model_cctv_camera_command` | `polimex_ip_cam.group_cctv_user` | ✓ |  |  |  |

| `access_cctv_camera_command_manager` | `model_cctv_camera_command` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ |  | ✓ |

| `access_cctv_camera_discovery_manager` | `model_cctv_camera_discovery` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_cctv_camera_discovery_line_manager` | `model_cctv_camera_discovery_line` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_cctv_camera_diagnostic_manager` | `model_cctv_camera_diagnostic` | `polimex_ip_cam.group_cctv_manager` | ✓ | ✓ | ✓ | ✓ |


### Record rules (ir.rule)

- **`ir_rule_cctv_camera_multi_company`** on `model_cctv_camera` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids + [False])]`
- **`hr_rfid.ir_rule_hr_rfid_reader_multi_company`** on `model_hr_rfid_reader` - perms=`R`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                '&', ('controller_id', '=', False), ('barcode_webstack_id', '=', False),
                ('webstack_id.company_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids),
                ('webstack_id.shared_company_ids', 'in', company_ids),
                ('barcode_webstack_id.company_id', '=', False),
                ('barcode_webstack_id.company_id', 'in', company_ids),
                ('barcode_webstack_id.shared_company_ids', 'in', company_ids)
            ]`
- **`hr_rfid.ir_rule_hr_rfid_reader_multi_company_write`** on `model_hr_rfid_reader` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                '&', ('controller_id', '=', False), ('barcode_webstack_id', '=', False),
                ('webstack_id.company_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids),
                ('barcode_webstack_id.company_id', '=', False),
                ('barcode_webstack_id.company_id', 'in', company_ids)
            ]`
- **`hr_rfid.ir_rule_hr_rfid_event_system_multi_company`** on `model_hr_rfid_event_system` - perms=`R`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                '&', ('camera_id', '!=', False), ('camera_id.company_id', '=', False),
                '&', '&', ('controller_id', '=', False), ('webstack_id', '=', False),
                '&', ('camera_id', '=', False),
                '!', ('door_id.reader_ids.barcode_webstack_id', '!=', False),
                '&', ('controller_id', '=', False),
                '|', ('webstack_id.company_id', 'in', company_ids + [False]),
                '&', ('webstack_id.shared_company_ids', 'in', company_ids),
                '!', ('door_id.reader_ids.barcode_webstack_id', '!=', False),
                ('controller_id.webstack_id.company_id', '=', False),
                ('controller_id.webstack_id.company_id', 'in', company_ids),
                ('controller_id.webstack_id.shared_company_ids', 'in', company_ids),
                ('door_id.reader_ids.barcode_webstack_id.company_id', 'in', company_ids)
            ]`
- **`hr_rfid.ir_rule_hr_rfid_event_system_multi_company_write`** on `model_hr_rfid_event_system` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                '&', ('camera_id', '!=', False), ('camera_id.company_id', '=', False),
                '&', '&', ('controller_id', '=', False), ('webstack_id', '=', False),
                '&', ('camera_id', '=', False),
                '!', ('door_id.reader_ids.barcode_webstack_id', '!=', False),
                '&', ('controller_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids + [False]),
                ('controller_id.webstack_id.company_id', '=', False),
                ('controller_id.webstack_id.company_id', 'in', company_ids),
                ('door_id.reader_ids.barcode_webstack_id.company_id', 'in', company_ids)
            ]`
- **`hr_rfid.ir_rule_hr_rfid_event_user_multi_company`** on `model_hr_rfid_event_user` - perms=`R`, groups=`global`, domain=`[
                '|', '|',
                '|', ('employee_id.company_id', 'in', company_ids),
                ('employee_id.company_id', '=', False),
                ('contact_id.company_id', 'in', company_ids),
                '&', ('employee_id', '=', False),
                '&', '|', ('contact_id', '=', False), ('contact_id.company_id', '=', False),
                '|', '|', '|', '|', '|', '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                ('camera_id.company_id', '=', False),
                ('reader_id.camera_id.company_id', 'in', company_ids),
                ('reader_id.camera_id.company_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', 'in', company_ids),
                ('reader_id.controller_id.webstack_id.shared_company_ids', 'in', company_ids),
                '&', ('reader_id', '=', False), ('camera_id', '=', False),
                '&', '&', ('reader_id.controller_id', '=', False),
                ('reader_id.camera_id', '=', False),
                ('reader_id.barcode_webstack_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', '=', False),
                ('reader_id.barcode_webstack_id.company_id', 'in', company_ids),
                ('reader_id.barcode_webstack_id.company_id', '=', False)
            ]`
- **`hr_rfid.ir_rule_hr_rfid_event_user_multi_company_write`** on `model_hr_rfid_event_user` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|',
                ('employee_id.company_id', 'in', company_ids),
                ('contact_id.company_id', 'in', company_ids),
                '&', ('employee_id', '=', False),
                '&', '|', ('contact_id', '=', False), ('contact_id.company_id', '=', False),
                '|', '|', '|', '|', '|', '|', '|', '|', '|',
                ('camera_id.company_id', 'in', company_ids),
                ('camera_id.company_id', '=', False),
                ('reader_id.camera_id.company_id', 'in', company_ids),
                ('reader_id.camera_id.company_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', 'in', company_ids),
                '&', ('reader_id', '=', False), ('camera_id', '=', False),
                '&', '&', ('reader_id.controller_id', '=', False),
                ('reader_id.camera_id', '=', False),
                ('reader_id.barcode_webstack_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', '=', False),
                ('reader_id.barcode_webstack_id.company_id', 'in', company_ids),
                ('reader_id.barcode_webstack_id.company_id', '=', False)
            ]`


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Cron jobs

- **`ir_cron_send_waiting_plates`** (IP cameras: send the plates that are waiting) on `model_cctv_camera_command`, runs every 1 minutes, active=True

### Data records summary

- `ir.actions.act_window`: 6 record(s)
- `hr.rfid.card`: 4 record(s)
- `cctv.camera`: 3 record(s)
- `cctv.camera.rfid.rel`: 3 record(s)
- `ir.actions.server`: 3 record(s)
- `cctv.camera.command`: 2 record(s)
- `ir.cron`: 1 record(s)
- `mail.activity.type`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (4): `static/tests/tours/ipcam_address_tours.js`, `static/tests/tours/ipcam_discovery_tour.js`, `static/tests/tours/ipcam_picture_term_tours.js`, `static/tests/tours/ipcam_waiting_plates_tours.js`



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

### Curated (docs/faq.md)

##### Plate-record write ladder (self-healing)

`HikvisionCamera._lp_audit_add` normalises validity times at the wire
boundary (`_lp_time`: UTC / 'Z'-suffixed values are converted to the
camera's own zone and sent without a suffix - the live-validated format)
and, when the firmware refuses a record as `badParameters`, retries it down
the `LP_RECORD_SHAPES` ladder: `full` -> `no_card` (linked card number
blanked) -> `no_times` (permanent window). The accepted shape is returned
as `shape_used`; the command executor persists it to
`cctv.camera.lp_record_shape` and posts one chatter note, so every later
record starts at the shape this camera speaks. The degradation is safe by
construction: entry/exit decisions are taken by the Odoo lists on each
event, not by the camera-side record details.
##### Silence during a data transfer

`hr_rfid_odoo_import` carries `no_hardware_commands=True` in its
`IMPORT_CONTEXT` for every write it makes. This module honours it in FOUR
places, and all four are needed:

| Where | Without the guard |
|---|---|
| `cctv.camera.rfid.rel.create` | every plate brought across queues an `add_plate` at the camera - a few hundred HTTP requests at cameras that are guarding a live site |
| `cctv.camera.rfid.rel.unlink` | the same, as `remove_plate` |
| `cctv.camera.create` | two readers and a door are manufactured here, while the transfer also brings the source's own - two sets in the target and no way to tell which one the historical events belong to |
| `cctv.camera.command.create` | see below |

The guard on the COMMAND itself is not belt-and-braces. `queue_send` registers
a **postcommit** hook, and a postcommit hook SURVIVES a savepoint rollback:
`rollback()` calls `cr.clear()` (`odoo/sql_db.py`), and `clear()` drops only
the PREcommit callbacks. Guarding just the callers would still let a phase that
was rolled back fire at the hardware.

`hr.rfid.card.door.rel._mirrors_to_camera()` is the fifth guard, on the mirror
that pushes card-to-door changes into a camera's plate list. It is switched off
under the same context for a second reason as well as the traffic: the mirror
CREATES `cctv.camera.rfid.rel` rows of its own, which carry no source id, and
those collide with the ones the transfer brings across - afterwards nobody can
say which link is the real one.

This is `hr_rfid`'s own convention (`hr_rfid_door.py`), and **any new write in
an importer must carry the context**. The site phase originally did not, and
its access-group cascade reached live cameras through three separate paths.

Consequence, stated in both guides: after a transfer each camera still holds
the plate list it held before, and the operator has to reload them.

Tests: `tests/test_import_guards.py` - no commands during a transfer, none on
removal either, no manufactured readers, no invented card-camera links, and the
reverse: ordinary use still sends its commands unchanged.

##### Duplicating a camera

- The copy is for another device: it takes the settings (address, user, time
  zone, integration), and gets readers and a door of its own. Change its IP
  address, then press the connection check - the serial number is read then.
- Not copied: what was read from the first device (model, firmware, serial
  numbers, snapshot), the connection status, the last contact, the readers and
  the plate lists. Before 19.0.1.21.7 the copy kept the serial
  numbers and the readers of the first camera: the reports of a camera known by
  its serial number were refused with "ANPR identity matched 2 cameras" in the
  log, and the copy could write its passages on the readers of the first one. The
  update takes the readers and the serial numbers of the first one away from
  such a copy; the connection check, pressed on the copy, reads its own number.

##### The self-test record (`cctv.camera.diagnostic`)

TransientModel holding the result of `cctv.camera.action_camera_diagnostics`
(the "Self-Test" button, `group_cctv_manager` only). The action runs the full
map of what the module uses from the camera - identity (`check_connection`,
serial compared against the record), snapshot, clock (read-only drift check
anchored in `camera.tz`), event destination (`get_http_host`), plate list
read (`search_lp_audit`, count vs `rfid_rel_ids`), the list schema as the
camera itself speaks it (`probe_vcl_capabilities` + `export_lp_list_xml` -
the export is written in exactly the schema the firmware's import accepts),
and one write round-trip with `DIAG_TEST_PLATE` ('TEST0001', added then
removed). When the minimal record passes but a record shaped like the real
data fails, the test bisects the shape (linked card number, 'Z'-suffixed
validity times, no times) and the report names the refused part, quoting the
camera verbatim. The clock check mirrors the heartbeat canon: the offset the
camera claims is dropped (the inverted Hikvision convention misstates it)
and the wall clock is compared in the camera's own zone, against the same
HEARTBEAT_CLOCK_DRIFT_TOLERANCE. The barrier is deliberately never
exercised. The report lives in the dialog only - the chatter is for
conversation, not for logs. Fields: `camera_id` (M2O `cctv.camera`),
`report` (Text).
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `code_comments` (1)

#### TODO: - set a default image

**TODO** in `models/cctv_camera.py:170`

> - set a default image

### From `git_log` (17)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [FIX] revert malformed manual bg.po appends (broke web translation ...

Commit `fdb5eabb0c` (2026-06-24): [FIX] revert malformed manual bg.po appends (broke web translation loading)

#### Fix: [IMP] polimex_ip_cam: fix set_time loop + clear camera connection health

Commit `da1fcd71ba` (2026-06-24): [IMP] polimex_ip_cam: fix set_time loop + clear camera connection health

#### Fix: [FIX] polimex_ip_cam: ANPR access decision from Odoo lists, not ...

Commit `ec459a58c3` (2026-06-18): [FIX] polimex_ip_cam: ANPR access decision from Odoo lists, not barrierGateCtrlType

#### Fix: [FIX] refresh layer: camera events never refreshed the realtime ...

Commit `139e5c19da` (2026-06-17): [FIX] refresh layer: camera events never refreshed the realtime dashboard

#### Fix: [IMP] polimex_ip_cam: NAT-proof camera identity + travel-direction fix

Commit `102d541b07` (2026-06-16): [IMP] polimex_ip_cam: NAT-proof camera identity + travel-direction fix

#### Fix: [FIX] polimex_ip_cam: plate-list write via capability-detected ...

Commit `616206886c` (2026-06-16): [FIX] polimex_ip_cam: plate-list write via capability-detected LP-audit API

#### Fix: [FIX] polimex_ip_cam: ANPR event identity, Hikvision timezone loop ...

Commit `4d7c8a07b8` (2026-06-15): [FIX] polimex_ip_cam: ANPR event identity, Hikvision timezone loop, search filter

#### Fix: [FIX] polimex_ip_cam: clamp ANPR HTTP-host heartbeat to camera ...

Commit `412c21eb62` (2026-06-15): [FIX] polimex_ip_cam: clamp ANPR HTTP-host heartbeat to camera capabilities

#### Fix: [FIX] ip_cam/elections: authenticate ANPR webhook & lock public ...

Commit `887641ab5a` (2026-06-12): [FIX] ip_cam/elections: authenticate ANPR webhook & lock public vote-close

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [FIX] polimex_ip_cam: Odoo 19 view inheritance (tree→list)

Commit `b5a41cb222` (2026-04-20): [FIX] polimex_ip_cam: Odoo 19 view inheritance (tree→list)

#### Fix: [FIX] all: Replace deprecated self._context with self.env.context

Commit `c2b001ba20` (2026-02-16): [FIX] all: Replace deprecated self._context with self.env.context

#### Fix: Fix create loop argument

Commit `9902b01b32` (2025-05-21): Fix create loop argument

#### Fix: Fix camera bug for unknown plate number handling

Commit `f30b193421` (2025-05-01): Fix camera bug for unknown plate number handling

#### Fix: Fix typo in hr_rfid_event_system.xml and update dependencies in ...

Commit `8b3982b342` (2025-04-23): Fix typo in hr_rfid_event_system.xml and update dependencies in __manifest__.py

#### Fix: Fix typo in method name for danger balloon notification

Commit `5613cc9c06` (2025-03-28): Fix typo in method name for danger balloon notification


## Source provenance <a id='provenance'></a>

- Module: `polimex_ip_cam`
- Source digest: `sha256:9fe9005a6e166de00e697bbc5fa89bf42e7d0fd15a317e992c6d14dfb6611ab0`
- Generated at: `2027-01-01T17:34:26+00:00`
- Generator: `polimex_module_knowledge`
