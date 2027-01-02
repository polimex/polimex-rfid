---
id: hr_rfid
title: RFID Access Control
module: hr_rfid
module_version: 19.0.2.38.39
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Manage employee access control
last_updated: '2027-01-01'
source_digest: sha256:68a36414c766b55aba3963446ec6e8c1ca27102bf09a1ae640db35195e5146bc
depends:
- hr
- contacts
- digest
- onboarding
- polimex_ws
- web_hierarchy
entities:
  primary: hr.rfid.ctrl
  related:
  - balloon.mixin
  - hr.rfid.command.right.mixin
  - digest.digest
  - hr.department
  - hr.department.acc.grs
  - hr.department.def.acc.gr
  - hr.department.mass.wiz
  - hr.department.add.def.acc.grs
  - hr.employee
  - hr.rfid.access.group
  - hr.rfid.access.group.door.rel
  - hr.rfid.access.group.rel
  - hr.rfid.access.group.employee.rel
  - hr.rfid.access.group.contact.rel
keywords:
- access
- balloon
- command
- control
- ctrl
- department
- digest
- employee
- manage
- mixin
- rfid
- right
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: true
auto_install: false
counts:
  models: 72
  views: 110
  access_rules: 85
  record_rules: 46
  crons: 11
  images: 8
images:
- path: static/description/icon.png
  sha256: sha256:0b4f1e53181a676247455c871a512f81227aa149aa1175ab238ac45ac3a006c4
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:91f6eb8f61d4dc5bf5712a0ebcefcf7c5f8d27550d13ab55b9d7a7059b373a64
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/how_to_fold_1.png
  sha256: sha256:d60b57818cd7c22cc78a51b7dd30f149bdd24e7f6cbbf5827dfc3fe80fd58673
  alt: How To Fold 1
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/how_to_fold_2.png
  sha256: sha256:66492a31ce494cf01c5d0767e3bfa7eff37c93b8a5ac68b9874108721eb76ff2
  alt: How To Fold 2
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/how_to_fold_3.png
  sha256: sha256:29798e669745e3b29b3b145402e271801ea22d0cb956191dc522fb7689d25d94
  alt: How To Fold 3
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/how_to_fold_4.png
  sha256: sha256:04d0b5f5785fa141bc900fd414ea3223201fcaf11f567b47e6227c62b712093d
  alt: How To Fold 4
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/report_foldable_badge_background.png
  sha256: sha256:67c28f16a3c53303dff5e5f38a4c0a7bec2f18ec4db95b07f3a1a517bacc5696
  alt: Report Foldable Badge Background
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/src/img/report_full_page_ticket_background.png
  sha256: sha256:9babcc149f8f693eaa3ee62cf8f891eb880a6d48f45f0f562779580af7cd47ae
  alt: Report Full Page Ticket Background
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Access Control - `hr_rfid` v19.0.2.38.39

Manage employee access control

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_rfid`
- **Version**: `19.0.2.38.39`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: yes
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr`, `contacts`, `digest`, `onboarding`, `polimex_ws`, `web_hierarchy`

### README (verbatim)

#### HR RFID Access Control

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-19.0.2.2.1-green.svg)](https://apps.odoo.com)

The main RFID Access Control module for Odoo, providing comprehensive hardware integration and access management capabilities.

##### 🎯 Overview

HR RFID is the core module of the Polimex RFID Suite, offering enterprise-grade access control management integrated with Odoo's HR system. It supports various RFID controllers and provides real-time monitoring, advanced access rules, and comprehensive reporting.

##### ✨ Key Features

###### Hardware Management
- **Multi-Controller Support**: iCON50, iCON110, iCON115, iCON130, iCON180
- **Webstack Communication**: HTTP-based controller management
- **Real-time Events**: Live event processing and monitoring
- **Hardware Discovery**: Automatic detection of controllers on network
- **Inputs and Outputs of the Module**: A 100.1 module with firmware that supports it tells Odoo the state of its own inputs and outputs - the ones on the module, not on its controllers. The form of the module shows them with the time they were reported, and every change is a line of its own in the system events of the module, with the moment it happened. Inputs and outputs of devices connected to a module that supports it are shown after its own, under the numbers they have on the page of the module; when such a device stops answering, they say "no answer", and the system events say when it stopped and when it is back. A module that does not report them works as before and shows nothing
- **Condition of the Module**: A 100.1 module with firmware that supports it says since when it runs, why it last started (power switched on, a fault in the program, supply voltage too low), how many times it has started since its power was switched on and which exact firmware it has. The form of the module shows it under **Module Condition**, whether the module reports in real time or the classic way. When the module restarted by itself because it had stopped asking its controllers, or went back to its previous firmware by itself, this is a line in its system events with the moment it happened. A module that does not say it works as before and shows nothing

###### Access Control
- **Access Groups**: Define who can access which doors
- **Time Schedules**: Configure access based on time periods
- **Zone Management**: Group doors into logical zones
- **Emergency Groups**: Special access during emergencies
- **Anti-passback**: Prevent card sharing and enforce area occupancy. The doors follow their zone: a door added to a zone with anti-passback refuses a second entry like the others, and one taken out, or whose zone is deleted, stops refusing it unless another such zone still holds it

###### Card Management
- **Multiple Card Types**: RFID, Barcode, PIN support
- **Card Lifecycle**: Issue, activate, deactivate, expire. The working cards of a person stop when the person is archived and come back with them; a card stopped by hand stays stopped until it is switched on or given new dates. A lost card is reported with **Report Lost** on its form: it stops at once and stays off - the end of a leave, new dates, a sale at the till or the person coming back do not switch it on. When it is back, **Card Found** makes it do what it would do had it not been lost: it works, or, when somebody had stopped it, its period is over or its owner is on leave, it stays off and its history says why. The filter **Lost** in the list of cards shows the cards reported lost. A card with a later start begins to work at that moment, with or without an end date; one that should not start after all is archived from the list of cards (filter **Archived**). A card or an access that cannot be switched when its time comes does not hold the others, and the reason is written in the history of the card or the person. After the upgrade to 19.0.2.38.5 the switched off cards with no end date whose start has passed count as stopped by hand: one that should have started by itself is switched on from its form
- **Temporary Access**: An access group given until a date ends on that date. Moving the person to another department or applying the department's default group keeps the date, and whose access has already expired is shown after the default group is applied to everyone; the bulk change of access groups sets the date chosen there, and left empty it makes the access permanent
- **Planned change of department**: When a new department is entered ahead in the employee's history, the access follows on the day it takes effect, normally within a minute after the employee is shown in the new department: what the new department does not allow is taken away and its default access group is given, the same as when the department is changed by hand. If the change is refused for somebody, that person keeps the old access, the reason is written in their history, and the others go on. An upgrade changes nobody's access: where a planned change had already taken effect before the upgrade that brought this, the access was never moved and is not moved now either. Check those people by hand: on the form of the employee, **History** shows since when each department holds; under **RFID Info**, **Access Groups**, remove the groups of the old department and add the default access group of the new one
- **Bulk Operations**: Import/export card data
- **Card Templates**: Predefined card configurations

###### Security Features
- **Duress PIN**: Silent alarm triggering
- **Alarm Management**: Door forced, door open too long
- **Audit Trail**: Complete event logging
- **Modules without a Password**: A module that says it has no password shows a warning on its form, and the filter **Without a Password** in the list of modules finds all of them. Nothing is blocked; the warning goes away after the password is set and the module reports again. A module with older firmware does not say it, so no warning does not mean that it has one
- **Roles**: A viewer watches, an officer gives access, a manager sets the hardware up. A viewer opens the events and, from them, the controllers and the doors, without the zones and the commands. When the outputs of a controller work is seen by all three and changed only by a manager of the company the module belongs to
- **Commands**: To open or close a door, to arm or disarm an alarm line and to start or stop an emergency from Odoo a user needs the technical right that shows the buttons: "View the door open/close buttons", "View the door arm/disarm buttons", "View the Emergency On/Off buttons". Without it the command is refused, also when it comes from another program with the same login, when it is written straight into the list of commands, and when an old one is sent again. The hotel buttons "do not disturb" and "clean" of a door need the right to open and close it, and an I/O table that switches the alarm lines needs the right to arm. Setting an alarm line up, erasing or loading the cards of a controller and changing its hours need no such right, but only who may change the controller does them. What the hardware reports itself, a fire input for example, needs no right
- **Multi-Company**: Data isolation between companies. The passage of a person of no company is seen by the company the door belongs to and by those its module is shared with (at a barcode reader: only by the company of the module). A user changes only the passages their own company may see; a company a module is only shared with does not change what an unknown card left at it

###### Integration
- **HR Integration**: Link cards to employees
- **Partner Integration**: Visitor and contractor management
- **Event Webhooks**: External system notifications
- **REST API**: For third-party integrations

##### 📋 Requirements

- Odoo 18.0+
- Python 3.8+
- PostgreSQL 12+
- Compatible RFID hardware

###### Python Dependencies
```
- Standard Odoo dependencies
```

###### Odoo Dependencies
- `base`
- `mail`
- `hr`
- `digest`

##### 🛠️ Installation

1. Copy the module to your Odoo addons directory:
```bash
cp -r hr_rfid /path/to/odoo/addons/
```

2. Update the module list:
```bash
./odoo-bin -d your_database -u hr_rfid
```

3. Install via Odoo Apps interface or command line:
```bash
./odoo-bin -d your_database -i hr_rfid
```

##### 🔧 Configuration

###### Initial Setup

1. **System Parameters**
   - Navigate to Settings → Technical → System Parameters
   - Configure `hr_rfid.*` parameters as needed

2. **Webstack Configuration**
   - Go to RFID → Configuration → Webstacks
   - Add your webstack with IP and port
   - Test connection using the "Test" button
   - On the module's own page (in English, at its local IP address) set: Device Manager > Scan > Start; then in Setup > Services: SDK sends events, RPC JSON format (Odoo), HTTP Server Push URL = the address of your Odoo followed by `/hr/rfid/event`, HTTP Port when it is not the usual one, HeartBeat Time 60; then Save settings. The window **Add Module** shows the same list
   - When Odoo runs on the same local network, **Module Discovery** (Hardware Manager menu) lists the modules that are not in Odoo yet. Remove the ones you do not want and choose what **Process** does with the rest: **Add as Active and read all information** sets each module up for this Odoo and reads its controllers; **Add as Inactive only** writes it down and sends nothing to it, for a site that is not ready yet
   - Show a card at every controller: it appears in Odoo with its first event
   - A module has a secure key of its own for the real-time connection and works in real time only after a person approves it, once. Add the module with its serial number (**Add Module**); when it calls, its form says that it waits for approval and shows a **Check Code**. Open the page of the module itself, compare the serial number and the code, and press **Approve**. The filter **Waiting for Approval** in the list of modules shows every module that waits. Until the approval no command goes to it in real time

3. **Controller Setup**
   - Controllers will auto-appear after webstack connection
   - Configure each controller's settings
   - Map readers to doors
   - A controller that already checks anti-passback (entry, then exit, never twice the same way) shows it on its doors as soon as it is added: **APB Mode** is on for the door whose pair of readers the controller checks
   - A hotel controller cannot carry out anti-passback: the reader in the room never marks the guest as out, so after the first entry the card would be refused for good. **APB Mode** is not shown on its doors, and a zone with anti-passback leaves them out and names them. Where it is already on, it is shown so that it can be switched off

4. **Access Groups**
   - Create access groups under RFID → Access Groups
   - Define time schedules if needed. For other hours on public holidays: fill in the Holiday rows (button "Details"), then switch on "Own Hours on Public Holidays" in the schedule
   - Assign doors to groups

5. **Doors opened with a barcode or QR code** (only for a module with a barcode reader)
   - Add the module under **RFID System → Hardware Manager → Modules**, with its
     serial number and key
   - On the module's own settings page, set the port of the reader to barcode, turn
     on checking the codes in the cloud and enter the address of your Odoo with the
     path `hr/rfid/barcode`. **Setup module for this odoo** leaves a port given to
     another device (a reader, a cash register, a terminal) as it is
   - Scan any code once. The module's readers and one door for them appear on the
     **Barcode** page of the module. Reader 1 is the way in, reader 2 the way out
   - Rename the door, and add it to the access groups of the people who may pass.
     Until then every code is refused. A company the module is shared with adds
     the door to its own access groups the same way
   - Give people a barcode card: **Generate**, next to **New Barcode card**, on the
     employee or the contact, then print or send the badge

###### Hardware Setup

###### Network Configuration
```
Webstack Default Port: 80
Controller Communication: HTTP
Event Endpoint: /hr/rfid/event
```

###### Controller Types
- **iCON50**: 1 door, 1 readers
- **iCON110**: 1-2 door, 2 readers, IO support
- **iCON115**: 1-2 door, 2 readers, IO support, alarm support
- **iCON130**: 2-4 doors, 4 readers, IO support
- **turnstile**: 1 doors, 4 readers, IO support with specific turnstile features
- **iCON180**: 2-4 doors, 4 readers, IO support, alarm support
- **Relay**: up to 1000 relays on expansion boards, 2 readers, IO support with relays for elevator control and etc.
- **Fire**: IO support with fire alarm control panel with 4 analog fire line inputs
- **iTemp**: up to 90 temperature sensors, IO support with temperature monitoring

###### Inputs: Normally Open or Normally Closed

The controller's form, page **Setup**, lists its inputs with a switch
**Mask (NC/NO)** each:

- **Checked** (as from the factory): the input is active when its contact
  closes - for a normally open (NO) button or sensor.
- **Unchecked**: the input is active when its contact opens or when nothing is
  connected - for a normally closed (NC) one.

One of the inputs is for the fire panel. Unchecked, with nothing connected to
it, the doors open and stay open; the form warns when it is set so (iCON115 and
iCON130 with firmware 7.46 or newer, the turnstile and iCON180 with 7.47 or
newer).

All inputs are written together, so nothing is sent before the controller has
said how they are set. A change made earlier waits for its answer, and the form
says so.

##### 📖 Usage

###### Managing Cards

1. **Issue New Card**
   - Go to RFID → Cards → Create
   - Enter card number (or scan)
   - Assign to employee/partner
   - Select access groups

2. **Bulk Import**
   - RFID → Cards → Import
   - Use Excel template provided
   - Map columns and import

###### Other Hours on Public Holidays

1. Open the time schedule, press "Details" and fill in the Holiday rows, for
   example 10:00 - 14:00.
2. Switch on "Own Hours on Public Holidays" in the schedule.

The days are the public holidays of the company, the same ones the Time Off app
and the working hours use; the button "Public Holidays" in the schedule opens
them. They go to the controllers by themselves, once a day and when the list is
changed: the nearest 32 days, up to a year ahead.

While the switch is off, a public holiday is a day like any other, whatever the
Holiday rows say. A Holiday row without hours lets nobody in on these days, and
the schedule warns about it. The hours on public holidays do not apply on an
iCON50: it does not keep them, and the schedule names such controllers.

Public holidays are entered by an administrator or a Time Off officer.

###### Monitoring Access

1. **Live Events**
   - RFID → Events → User Events
   - Real-time event stream
   - Filter by door, person, or time
   - Type part of a person's, contact's or door's name, or an action as it
     reads in the list (e.g. "Card Denied"), in the search box and press Enter

2. **Door Status**
   - RFID → Doors
   - View current door states
   - Remote open/close doors
   - On an alarm line or an alarm group, **Disarm** and **Arm** do what they say.
     A group switches its own lines and those of all groups under it; a group
     that is partly armed, or has groups under it, offers both

3. **Zone Notifications**
   - On a zone, the **Notifications** tab: each row picks an action (for
     example "Card Denied" or "Card Granted") and who is told, in the chat or
     by e-mail, when it happens at a door of the zone
   - A refused card is told like any other action; only a granted passage
     moves people in or out of the zone
   - A card that asks Odoo is told as "Request Instructions" (User Event) when
     it is known, and as "Cloud Card Request" (System Event) when it is not. A
     row that asks for one of them is not told of the other; the rows made
     before version 19.0.2.38.12 ask for both after the update

4. **Work Codes**
   - **RFID System → Access Control → Work codes**: a four-digit code and what it
     means - "Coming to work", "Going to a break" or "End last action"
   - At a reader set to **Card and Workcode**, the code typed after the card
     says whether the person comes in or goes out of the zone, whatever the
     reader's type; "End last action" ends what the person's last code of the
     previous 12 hours began. The attendance and its rebuild follow the code
   - Each company has its own codes: two companies may use the same number, and
     at a shared module the code of the card's own company is taken

5. **How long events are kept**
   - **Settings → RFID Events life**: the number of days. Every night, events
     older than that are removed, together with their messages and the files
     attached to them - the snapshot a camera took of a passage is one. A
     shorter life frees place on the disk at the next nightly clean-up
   - **0** or an empty field keeps all events; a negative number is refused
   - Files and messages left by events removed in the past are found and
     removed by the same nightly clean-up, a thousand at a time

6. **Turnstiles count only real passages**
   - A turnstile tells whether its arms really turned after it accepted a
     card. A card that was accepted while nobody went through is shown as
     "Card Granted (no entry)": it is not a passage, so it gives no
     attendance, moves nobody into or out of a zone and uses up no visit
   - **Reports the arms turned** on the controller's **Setup** tab is ticked
     by itself the first time the turnstile reports a turn. Until then every
     accepted card counts as a passage, and once a day the system events say
     that this turnstile does not report its arms - check the wiring of the
     limit switch of the arms
   - When you replace the turnstile or its limit switch broke, untick
     **Reports the arms turned**: every accepted card counts as a passage
     again until the next real turn ticks it

7. **Barcode and QR codes at a door**
   - A door can open with a code printed on a badge or a ticket, or shown on a
     phone. The code is a card like any other: the same access groups, time
     schedules, expiry and number of visits decide whether it opens
   - **RFID System → Events → Barcode scans** lists every code scanned: when, at
     which door, whose it was, whether it was let in and, if not, why. The
     filters **Refused**, **Not opened** and **Not confirmed** find the ones to
     look into
   - A passage counts for attendance, zones and visits only after the module
     says that the door opened. "Not opened" means the approval came too late or
     the module could not carry it out - then a system event says so;
     "Not confirmed" means the module did not say within a minute. Neither is a
     passage: ask the person to scan again
   - A module that was out of touch sends its old scans when it is back. They
     are recorded with their own time and open nothing
   - Keep the clock of the module right. When it is more than five minutes behind,
     its scans count as old ones and open nothing; a system event says so
   - When the module checks fiscal receipts itself, its **Barcode** page says so.
     A receipt it let in is recorded as a passage without a person
   - **RFID System → Configuration → Barcode validators** says which codes are
     checked and in what order. The first validator that knows the code decides.
     The number in **Order** sets the order, the smallest first; one that is
     switched off stays in the list. A manager changes the validators of his own
     company. The one for access cards works for every company, so only the
     system administrator can change it; he can also drag the rows
   - The **Code pattern** of a validator says exactly which characters may repeat,
     for example `T[0-9]+` or `[^-]+-[^-]+-[0-9]+`. A pattern such as `.+-.+-[0-9]+`,
     which could take too long to compare, is not saved; `.{1,9}-.{1,9}-[0-9]+`,
     with a limit on how many, is
   - The door opens only when a code is shown at it. The buttons that lock, unlock
     and arm a door do nothing here and say so: to let somebody in, give them a
     barcode card with access to the door
   - The company a module is shared with sees the door and the scans of its own
     people. The scans of the other company's people, and the codes nobody is
     known for, are seen only by the company the module belongs to
   - Which module a barcode reader belongs to and which door it opens is set by the
     system, not by hand. A person who sees only his own department sees only the
     scans of its employees
   - When a module is replaced, choose **Get controllers from ...** in the Actions
     menu of the new one. The barcode readers and their door move with their
     access groups and history, so everybody passes as before. If the new module
     already has a barcode door with access groups of its own, tick **Replace
     Existing** to give its place to the old door
   - Deleting a module, or its last barcode reader, deletes the door too

###### Reports

- Access logs by person
- Door usage statistics
- Failed access attempts
- Alarm history

##### 🔌 API Reference

###### Event Processing
```python
#### Event endpoint: /hr/rfid/event
POST /hr/rfid/event
{
    "controller_id": "ctrl_serial",
    "event_type": "card_read",
    "reader_id": 1,
    "card_number": "1234567890",
    "timestamp": "2024-01-01 12:00:00"
}
```

###### Remote Commands
```python
#### Open door remotely
door.remote_open(user_id)

#### Add card to controller
card.add_to_controllers()

#### Emergency open all doors
access_group.emergency_open()
```

###### Messages on a Screen Next to a Door

A module that says it has a screen gets a record (`hr.rfid.screen`), and a person chooses the readers it stands next to. What the screen shows is decided by a module on top of this one; without such a module nothing is sent. That module overrides, on `hr.rfid.webstack`, `_screens_are_welcome()` to return True, and `_screen_say_after_event(screen, event)` to return nothing or a dict with `text`, `kind`, `show_s` (3 to 60 seconds) and `lang`; it is called right after a card is used at one of the readers, and an error in it never changes what is recorded. A text longer than `screen.text_max` bytes is refused and not cut: `screen._text_that_fits(compose, variable)` shortens only the variable part, such as the name of a door. A message without a passage is sent with `screen._say(...)`. When a message has ended, `_on_ended()` is called on its record (`hr.rfid.screen.message`), with what became of it in `state`; the text is already deleted then. It is called once: an error in it is logged and told in the system events of the module, and the message stays ended. When the last card came too late for a message, `why_empty` on the screen says so until a card comes in time. A card at a vending machine is not asked about.

##### 🐛 Troubleshooting

###### Common Issues

1. **Webstack not connecting**
   - Check network connectivity
   - Verify firewall rules
   - Confirm webstack service is running

2. **Cards not working**
   - Verify card is active
   - Check access group assignments
   - Confirm time schedules
   - A controller in external database mode asks the system about every card and gets the same answer the written rights give: a card is stopped after its access in the group expires, before it starts, when its visits are used up, when it is not of the door's card type, and outside the door's time schedule (at the controller's local time)

3. **Events not appearing**
   - Check controller online status
   - Verify event processing cron job
   - Review system logs

###### Messages you may see

- **"Unknown code"** in a barcode scan ("Could not find the card" in the system events) - no card in the company of the module, or in the companies the module is shared with, has this code. The code as it was read is in the scan; if it has characters in front that the badge does not, the reader adds them - set the same prefix on the module. While the clock of the module is not set, older module software sends the code with its prefix, so it is not recognised: set the clock of the module or update its software.
- **"The card does not open this door now"** in a barcode scan - the card is known, but its holder has no access to the door at this moment. Check that the door is in an access group of the person, the time schedule, the expiry and the visits left.
- **"The barcode requests of this module from the address ... are refused for 10 minutes: 10 wrong keys in a row."** in a module's system events - ten requests with a wrong key came for this module from one address within ten minutes, so everything from that address is refused until ten minutes after the last one. Compare the address with the one of the module. If it is the module (it was replaced or reset), enter the same key in the module and in its record in Odoo. If it is not, somebody is trying keys; the module itself works on.
- **"Nobody was let in for a scan more than 5 minutes old."** in a module's system events - the clock of the module is behind, or an old request came again. Compare the time on the module's own page with yours and set it; while it is behind, no code opens the door.
- **"Comparing a code with the pattern ... could take too long"** when a barcode validator is saved - say exactly which characters may repeat: `[^-]+-[^-]+-[0-9]+` and not `.+-.+-[0-9]+`, or how many at most (`{1,9}` in place of `+` or `*`), and put no repeated part inside another one.
- **"How long comparing a code with the pattern ... could take cannot be told in advance"** when a barcode validator is saved - the pattern uses something that cannot be checked: a condition on a group, settings of one group such as `(?i:...)`, or looking ahead or behind inside a part that repeats. To take capital and small letters alike, begin the whole pattern with `(?i)`.
- **"The barcode module could not read the answer of Odoo"** in a module's system events - the door did not open for that scan. Check that the address set in the module leads straight to Odoo and not to another page.
- **"A barcode request of this module was refused: it shows no key of its own (0000 or none)."** in a module's system events - the module still has the factory key or none. Set a key on the module's own settings page and enter the same key in the module's record in Odoo.
- **"The barcode module could not carry out an answer of Odoo (result ...)"** in a module's system events - the module got the answer and could not act on it, so the door stayed shut. If it happens again, update the firmware of the module.
- **"Some of what the barcode module sent could not be read and is not recorded."** in a module's system events - the other scans of the same request are recorded. Update the firmware of the module.
- **"A barcode request of this module could not be handled, and nobody was let in for it."** in a module's system events - an error on our side while the scan was handled. It is tried again by itself up to three times; a second event says when that did not help either. With developer mode on, a manager finds the request, marked "Failed", in **RFID System → Events → Barcode exchange** and presses **Handle again** (the text of the request, with the codes in it, is shown only to the system administrator): the scan is recorded, the door is not opened, and a message says whether it went well.
- **"The door ... takes time schedules numbered 0 to 3 for a card"** - iCON130 and iCON180 (hotel too) hold time schedules 0-3 for a card and refuse the whole card write above that, so the door would never open for the group's cards. Choose a schedule numbered 3 or lower for such a door; iCON110 takes 0-15, iCON115 and the turnstile 0-8.
- **"The door ... takes time schedules numbered 0 to 8 for a card"** - iCON115 (hotel too) and the turnstile accept schedules 9-15 but do not keep their hours: on an iCON115 one that has started never ends, so the card would be let in at any hour. Choose a schedule numbered 8 or lower. An access group that already has such a schedule stays as it is until you change it; check these groups and give them a lower number.
- **Dual Person Mode is not on the form of a relay iCON115** - it needs controller firmware 7.52 or newer. Update the firmware, then read the controller again.
- **"The door ... is on a ... controller with firmware 7.44, which reads a card's time schedule right only for numbers 0 to 3"** (or firmware 7.46) - an iCON115 with one of these two firmware versions takes a schedule numbered above 3 and then lets the card in at hours the schedule does not allow. Choose a schedule numbered 3 or lower for the doors of such a controller, until its firmware is updated.
- **"This controller has firmware 7.44, which reads the time schedule of a card wrongly"** (or firmware 7.46), in the system events of an iCON115 - the access groups named there were set up before Odoo began to refuse such schedules, and their cards may open the doors at any hour. Nothing was changed by itself. In each of the groups give the doors of this controller one and the same schedule, numbered 0 to 3; two groups that one person has must also have the same one. It is written when Odoo is updated, when a controller comes with such a firmware, and after an import from another Odoo or from the controllers.
- **"The doors ... and ... are on one ... controller with firmware ..., which checks a card at both doors against the time schedule of the first one"** - the same two firmware versions of the iCON115 check a card at the second door by the hours of the first. Give the two doors of the controller the same time schedule, in every access group one person has.
- **"Card ... was not written to the controller: its time schedule is number ..."** in a controller's system events - the controller refused the card because of its schedule (an access group set up before the check existed). Give the door a schedule in the controller's range in the access group and reload the cards.
- **"No answer came to "..." for card ... after N attempts, so it may not have been carried out"** in a controller's system events - a change of that card's access was handed to the module and no answer came back, so it is not known whether the controller took it. Check that the module is in touch and that the controller answers it (the line, the controller's address, its power). The command is in Events > Commands as "Command Execution Unsuccessful" with the error "No response from the Module" or "No Response from controller".
- **"No answer came to "...", so it may not have been carried out. It is not sent again, because it was meant for that moment"** in a controller's system events - a door opened or closed from the screen (the door's buttons, or "Open / close doors") got no answer. It is never handed over again later, so the door cannot open after the person has gone; look at the door to see whether it opened, and check that the module is in touch and that the controller answers it. On a module Odoo reaches directly, a failed hand-over ends the same way at once. A door set to stay unlocked or locked is a state, not a moment, and is sent until the controller takes it.
- **""..." was not sent: the module did not take it within 60 seconds"** in a controller's system events - a door opened or closed from the screen waits for a module that only calls in (behind NAT, or with its real-time connection down). A module in touch calls in every few seconds; when the command has not gone out within a minute it is closed and the door is left as it is, so it cannot open whenever the module comes back. The command is in Events > Commands as "Command Execution Unsuccessful" with the error "Not Sent to the Module in Time". Check that the module is in touch and press the button again; if many other commands are waiting for the same module (a large change of access), press it again once they have gone out.
- **A command that reads from a controller ended with the error "Answer Came Without Its Data", and the same command follows it** - a module in real time answers a command it gets a second time from memory, and a long answer (the whole IO table) is not kept there. What Odoo knew about the controller stays as it was, and the data is read again by the new command, up to five times. Nothing to do, unless the last one ended the same way too: then ask for the reading again from the controller's Actions menu.
- **"The answers to "..." came damaged in N attempts"** in a controller's system events - the controller answers, but what arrives is spoiled on the way: a loose or too long cable, noise, a bad termination. The command is sent again by itself, up to five times, and only then closed as unsuccessful with the error "Bad CRC from Controller". Check the cable between the module and the controller, then send the command again from Events > Commands. A door opened or closed from the screen is not sent a second time; look at the door.
- **"The module is writing firmware to one of its controllers..." or "A program is connected to the controllers through the module..."** in a controller's system events - the module uses its line to the controllers for something else and takes no commands meanwhile. Nothing is lost and there is nothing to do: changes of cards and settings stay "Command Waiting for Webstack Communication" and are offered to the module again about every minute until it takes them ("Commands Rest Until" of the module holds the moment). The line is written once for the whole time. A door opened or closed from the screen in that time is not carried out later; its line says so - press the button again once the line is free.
- **"No answer came to "..."" for the clock or the status reading** in a controller's system events - the controller stopped answering its routine upkeep. The line is written once, when the silence starts, not at every clock setting after it.
- **A command has been waiting for weeks** - a change made while a module is out of touch is not lost: a card taken away or a new schedule waits, however long, and goes to the controller when the module reports again. Until then the controller works with what it had. When the module is replaced with the wizard, the new one gets them. An emergency switched on or off waits in the same way. All other commands are removed after 14 days.
- **Saving the IO table of an iCON180 leaves its alarm lines as they are.** In the rows "On Delay" and "Off Delay" only Out1 - Out4, the delays to leave and to enter, are saved: the controller keeps the state of its alarm lines in Out5 - Out8. Odoo reads the two rows first; if the controller does not answer, they are not changed, its system events say so and the table shows the old delays - save it again. On a hotel RF189 only this table says which alarm lines the controller watches, with Out8 of the row "On Delay": add 1 for line 1, 2 for line 2, 4 for line 3 and 8 for line 4 (5 = lines 1 and 3, 0 = none). Left as it was when the table was opened, the lines stay as they are. A change starts to work after the power of the controller is switched off and on again. The table shows it once the controller has taken it; if it does not, its system events say "The alarm lines were not switched" - set Out8 again and save.
- **A door can be opened for up to 255 seconds.** Open / close doors refuses a longer time: the controllers cannot count more. On iCON50, iCON110 and iCON111 98 and 99 seconds are given as 97: these two numbers mean something else to them.
- **"Not sent again" when a command is sent again** - something newer was asked about the same card or setting (the card was taken away after it was given). Sending the old command would bring the old state back. If the newer command has failed, send that one again.

- **A command stays "Command Processing"** - it is out with the module, which has a short time to answer. Without an answer it is handed over again with the module's next reports and closed as unsuccessful after its attempts; the commands behind it then go out. The clock and the status reading are tried once only - their schedule repeats them - so a controller that does not answer them does not hold up changes of access. The answer to a card shown at a door that asks the server, and the credit for a vending machine, are also given once and never later.
- **"A card was used at a controller that has not described itself yet"** in a controller's system events - the controller is known only by its number and has not answered what it is, so it has no readers yet. A 100.1 module keeps the passage and sends it again once the controller is described; the report is also kept in the event. If the controller never answers, its passages are noted and accepted so that the module's other reports are not held back; ask it again with "Reload Controller Information" in the Actions menu of the controller.
- **"A vending machine asked how much credit a card has, and the vending add-on is not installed here"** - the site has a vending controller but not the vending add-on (`hr_rfid_vending`); the request is logged and the machine gets no credit. With the add-on installed, a machine is served over the classic connection and in real time alike.
- **"The number "..." is longer than the 10 characters a card number holds. Nothing was saved."** or **"Card number must be exactly 10 digits"** - a card number has 10 digits (a 4-byte number, as "5 digits + 5 digits" or as one 10-digit number). A longer number, such as a 7-byte card number written as one decimal number, is refused when it is imported or sent through the API; it is never cut to fit. A number plate is checked after its spaces and dashes are dropped.
- **Old passages arriving** - a module that was out of touch sends its stored passages when it is back, with their own dates. Each is recorded and counts for attendance on its own day. A passage that is more than 10 minutes old when it arrives, and comes after a newer one of the same person, does not change who is shown inside a zone, and does not change the anti-passback state of their card. A passage stamped later than the server's own time (a controller with its clock ahead) is not counted as the newer one. The hour of a passage is read by the clock of its own day, also when the clocks changed since. Of the hour that comes twice in autumn the second is taken only for a passage reported within the hour (a clock of a controller up to 5 minutes ahead is allowed for); one reported later is taken for the first, as nobody had moved the clock of a controller that was out of touch.
- **"The controller cannot be switched to emergency from here..."** in a controller's system events, and **"Not all doors are open"** when an emergency group is switched on - a relay controller takes an emergency from Odoo with firmware 7.47 or newer. An older one keeps its doors as they are: open them on site, or have its firmware updated. An iCON50 takes none with any firmware and has no input for a fire alarm: its door is always opened on site.
- **"The emergency signal changed. The controller is asked whether it ended; the doors stay open until it answers."** in a controller's system events - a relay controller for two readers reports the end of an emergency in the same words as its start. Odoo reads its state and switches the group off only when the controller says that the signal is gone. While it does not answer, it is asked again every few minutes.
- **The cards are written again after a change of the mode of a controller** - a controller keeps the rights of a card by reader, and in another mode the same reader belongs to another door. Once the controller confirms the new mode, its cards are erased and then written for its doors as they are now, a portion at a time; until they are written, a card may not open. A line above the form of the controller says so while it lasts. Another change of the mode meanwhile starts from the beginning. Neither this nor **Reload cards** erases the passages the controller still keeps.
- **"The controller holds ... cards and should hold ..."** in a controller's system events - once a day, and after its cards are reloaded, a controller with doors is asked how many cards it holds, and the answer is compared with the cards that have access to its doors. Fewer cards: somebody with access may stay outside. More cards: the controller still holds a card without access, and it may open a door. Press **Reload cards** in the Actions menu of the controller. The same difference is said once. The "Current status" tab shows how many cards it holds, when they were counted and the difference. Nothing is compared while cards are still on their way to the controller, and a module that is out of touch is not asked. The count cannot tell one card from another: as many missing as left over are not noticed.
- **"The old cards were not erased from the controller, so they may still open its doors"** in a controller's system events - the controller did not confirm that its cards are gone. They are erased after a change of its mode, by **Reload cards**, and when a new controller is read for the first time. After a change of the mode the cards are not written over the old ones, because the old rights may open doors nobody was given; in the other two cases the cards already queued still go out and are added to them. Check the connection and press **Reload cards** in the Actions menu of the controller; the warning on its form goes away when the cards are erased.
- **"The emergency was not switched on"** or **"The emergency was not switched off: the controller did not confirm it"** in a controller's system events - the controller refused the command or did not answer it. Go to its doors first: they may still be locked, or still be open. An emergency goes to the module before everything that waits for it, cards included, and is tried several times. Until the controller answers, "Waiting for an Answer" is shown on it and its group has both buttons, to switch the emergency on and off.
- **"The controller has not confirmed the emergency yet"** or **"The controller has not confirmed the end of the emergency yet"** in a controller's system events - a minute has passed and the module has no connection, or its line to the controllers is in use by a program. Go to the doors: they may still be locked, or still be open. It is said once; the command keeps its place in the queue and goes out by itself, however late, so if the emergency is over by then, switch it off in Odoo too.
- **"The command waits"**, **"Check on the spot: the command may not have been carried out"** or **"The command was not carried out"** after the siren is switched on the form of a controller - the message names the controller. It waits: the module only calls in, and takes the command when it does. Check on the spot: no clear answer came, so it may have been switched. Not carried out: the controller or the module refused it, the reason is in the brackets, and the form keeps showing the old state.
- **"Not all doors are closed"** when an emergency group is switched off - the fire alarm connected to the listed controllers is still on, and it keeps their doors open. They are asked again at once. When the alarm on site is over and the group is still in emergency, switch it off again. The system events of such a controller say **"The emergency was not switched off: the fire alarm connected to the controller was still on..."**. A turnstile and older firmware never report that their fire alarm is over, so they are told to close with the group; if the alarm is still on, they open again by themselves.
- **"Card Denied Interlock"** - the card has the right, but another door of the same controller was open (**Interlocking Mode**). Close that door and show the card again. **"Card Denied APB"** is a second entry without an exit. They are notified of separately; when the module was updated, every notification for the one got one for the other beside it.
- **"The controller was recognised: ..., it is not managed from Odoo"** - a fire, temperature, power or input-output controller on the same line. It is shown by its type and serial number, with no doors, and nothing is sent to it. **"Another device answers at the address of this controller"** - such a controller was put at the address of one with doors: check the addresses on the line.
- **"Fire Alarm", "Fire Panel Fault", "Fire Line Changed", "Fire Panel Power Supply"** and **"Fire Panel Command"** in the system events - what the Polimex fire panel on the same line reports: a fire and its line, a broken line or one in short circuit, the mains, the battery and the 24 V supply, and what was switched by a command. Each change is a row of its own, and only **Fire Alarm** means a fire. The panel is not managed from Odoo: a fire is confirmed and muted at the panel, and no notification goes out from an access zone, because the panel has no doors.
- **"It is not known yet what controller sent this report. If it is a fire panel, it may be a fire: look at the panel."** - the report came before the controller said what it is, or after another device answered at its address. Odoo asks the controller and reads the report again when it answers: the row becomes a fire alarm, or says that it is not a fire panel. If the row stays so, the controller does not answer: check its line and address, then press **Reload Controller Information**.
- **A controller with a wrong clock** - a controller that keeps the cards itself lets people in as usual, and their passages are written in its system events as "invalid date or time". One that asks Odoo about every card is answered as usual, the request is written with the time of the server, and once a day a line says that the clock is wrong. Odoo sets the clock of every controller every three hours by itself; when the lines go on after that, the clock of the controller has to be looked at on site.
- **"Output ... of the controller works by time schedule number ..., and there is none with this number in Odoo"** in a controller's system events - the schedule was set before the controller came to Odoo, and what the form shows for this output is not what the controller does. Create the schedule and choose it for the output in the form of the controller, or choose another one: the choice is written to the controller.
- **"Nothing was switched"** when an alarm group is armed or disarmed - there are no alarm lines in it and in the groups under it. Add lines to it first.
- **"A controller with serial number ... answered on this module, and one of the same type and serial number is registered as ..."** in a module's system events - a controller turned up by itself on a module while the same type and serial number is on record under another module of the company. That is how a controller looks when its module was replaced, and setting it up as a new one would erase the cards in it, so it was not added. If this module replaces the other one, use **Get controllers from ...** in the Actions menu of this module. Two different controllers may carry one serial number - the system holds it unique only within a module - and both are kept when they come with their serial numbers on record, from a transfer or a survey of the hardware.
- **A module that is not accepted keeps its passages** - a module is not accepted when nobody has registered it here, when it is switched off (archived), or when the key it shows is not the one on record. An older 10.3 module in that position is refused in a way it understands (the access log shows its reports answered with 403): it keeps every passage in the controller and offers it again about every ten seconds, so nothing is lost while the module waits to be registered or switched on - the passages come in as soon as it is accepted. A controller holds a limited number of events, so do not leave a working site unaccepted for long. A 100.1 module is told the same in its reply. A module nobody registered leaves only a line in the server log; a switched-off module and a wrong key are written in the module's system events, in the language of its company. The module repeats its report, so the same refusal is one row with a count while it goes on; the filters for today, this week and last week show the row in every period it went on in, and the list puts on top what happened last.
- **A passage that could not be processed** - when the system fails to process a passage a module reports, the module is told to keep it and send it again; a passing fault loses no passage. The failure is written in the module's system events with the report as it came. An older 10.3 module holds back the controller's other passages while it repeats one, so after five refusals the passage is accepted and stays only in that system event. A controller's question about a card (may it pass, how much credit it has) is never asked again later: its answer is for the person standing there.
- **"The module was not restarted: Odoo cannot restart this type of module"** - **Reboot** works with 10.3, 100.1 and 100.2 modules. Nothing was sent to the module; restart it from its own page.
- **"The module is new and works only after it gets an administrator password"** - a new module with recent firmware refuses everything until its password is set. Open the module's own page at its address, set the password there, then write the same password in **Module Password** on the module's form in Odoo and press the button again. The form shows the password only while **Behind NAT** is off. A module added with **Add Module** or found by **Module Discovery** stays in Odoo meanwhile and its form opens for the password. Modules that already work are not affected by an update.
- **"This module has no password"** (or none for its settings, or for commands) on a module's form - the module itself says so. Anybody who reaches it on the network can work with it. Set the password on the module's own page; if Odoo reaches the module at its address, write the same password in **Module Password** on its form. The warning goes away when the module reports again.
- **"Input 2 closed. Changes before it that did not reach Odoo: ..."** in a module's system events - the module could not send its changes for so long (no connection) that it had to drop the oldest ones. The state on the form is right; the dropped changes are not written anywhere. **Changes Not Received** on the form counts them since the module was last started. **"Changes that did not reach Odoo: ..."** is the same, said when the module reports only its state, without a new change.
- **"Input 2 closed. The module did not say when it happened, so the time is when Odoo received it"** in a module's system events - the clock of the module was not set. The change itself is right; it may have happened earlier than the time shown.
- **"The module reported a change of its inputs or outputs that Odoo could not read."** in a module's system events - the report is kept there as it came, and the module does not send it again. Send it to the supplier of the module.
- **Another program no longer reaches the controllers through the module** - a module has a direct bridge to its controllers (port 5000, unless another one is set on it) for other programs. It has no password, so anybody on the same network can send commands to the controllers. Odoo does not use it: **Setup module for this odoo** and **Module Discovery** leave the bridge and its port as they are set on the module's own page. Only a module whose firmware does not tell Odoo about its bridge gets it switched on by the set up, as before; switch it off on its page afterwards if nobody needs it. If a program of yours needs the bridge, switch it on there; otherwise keep it off.
- **"Some modules were added, but are not set up yet"** after **Module Discovery** - the other modules are set up. The message names the ones that want a password and says why each of the others was not set up. Put each right as it says, then press **Read controllers** and **Setup module for this odoo** on its form. **"No controllers were found"** - the modules it names are set up, but have not found any controller yet: on the module's own page choose Device Manager > Scan > Start, then press **Read controllers** on its form in Odoo.
- **"This module has no serial number yet"**, or **"Some modules were not added"** after **Module Discovery** - a 100.2 module gets its serial number at the factory, once and for good. Without it the module works on its own, but sends nothing to Odoo, so it is not added. Contact the supplier of the module; when it has its number, add it as any other module.
- **"The module refused the password: Unauthorized(401)"** - the module asks for a password and the one in **Module Password** is empty or wrong. Write the password that is set on the module's own page; the form shows the field only while **Behind NAT** is off. The user is chosen by Odoo: `sdk` for reading and commands, `admin` for the settings. If the two have different passwords on the module, make them the same on its page.
- **"The module is set up, but it wants a password for the commands, and the one in Odoo is not that of user sdk"** after **Setup module for this odoo** - the module reports to Odoo, but refuses to read its controllers and to open a door from Odoo. Write the same password for users `admin` and `sdk` on the page of the module and in **Module Password** on its form in Odoo, then press **Read controllers**. A module behind NAT does not need this password: it takes its commands with the answers to its own reports.
- **"The door was not opened"** (or closed) - the module or the controller refused the command, and the message says why; the door stayed as it was. **"Check the door: it may not be opened"** - no good answer came in time, so it is not known whether the door moved: look at it before you press again. With several doors chosen, the message names each door whose command failed.
- **"The module was not restarted: its type is not known yet"** - the module added itself by its first report, which does not say its type. If Odoo can reach the module at its address, switch off **Behind NAT** on its form, press **Test module connection** and then **Reboot** again. If the connection test fails, switch **Behind NAT** on again - the commands to the doors go through it - and restart the module from its own page.
- **Enable real-time is not on the form** - the real-time connection exists on iCON1XX 100.1 and 100.2 modules. A 10.3 module works the classic way only: it reports in and takes its commands in the reply. On a module that waits for approval, press **Approve**: that turns the real-time connection on.
- **"This module is waiting for approval"** - the module sent its secure key for the real-time connection. Approve it only if the page of the module shows the same serial number and check code. An RFID officer or manager can approve.
- **"Different keys came for this serial number"** - expected right after the module was reset or replaced. If nobody did that, another device is using its serial number: do not approve, and look for it on the network. **New Key** throws away what came, and the module sends its key again.
- **"A device with this serial number calls in real time without the approved key and is not let in"** - the module was reset or replaced, or another device uses its serial number. In the first case press **New Key** and approve the key it sends; in the second find the other device on the network.
- **"The module calls in real time over an unprotected connection, so its key was not taken"** - the secure key is taken only over https. Set in the module an address of Odoo that starts with https. If it already does, Odoo does not know that the connection is protected: the administrator of the server turns on `proxy_mode` in the configuration file of Odoo.
- **"The firmware of this module does not match this Odoo"** - the two speak different versions of the real-time protocol. Update the firmware of the module; if it is the newest one, update Odoo. Until then the module goes on reporting the classic way.
- **"The module did not take the new address of the real-time connection"** - a module that reports over plain http remembers the first server its real-time connection was given and refuses another one, or the same one without encryption: on such a line anybody could send it elsewhere. It goes on working with the address it had, or the classic way if that one no longer answers. It happens after the address of Odoo was changed. The message shows the new address. If it is right, press **Setup module for this odoo**; for a module Odoo cannot reach, save the address for events on the module's own page. If it is wrong, change nothing on the module and correct `web.base.url` in the system parameters (or `hr_rfid.ws_base_url`, if you have set it): Odoo writes the first one anew when an administrator signs in at another address. The message goes away after the next reports of the module.
- **New Key** - for a module that was reset to factory settings or replaced under the same serial number. The module is without a real-time connection until its new key comes and is approved.

###### Debug Mode

Enable debug logging:
```python
#### In configuration
log_level = debug
log_handler = hr_rfid:DEBUG
```

##### 🤝 Contributing

1. Fork the repository
2. Create your feature branch
3. Commit your changes
4. Push to the branch
5. Create a Pull Request

##### 📄 License

This module is licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

##### 👥 Credits

###### Authors
- Polimex Dev Team

###### Contributors
- See [contributors](https://github.com/polimex/odoo-apps/contributors)

###### Maintainer
- [Polimex](https://polimex.co)

##### 🌐 Links

- [Documentation](https://polimex.co/docs/rfid)
- [Issue Tracker](https://github.com/polimex/odoo-apps/issues)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_rfid/)

---

For more information, visit [polimex.co](https://polimex.co)


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_rfid --stop-after-init
```

> **Application**: this module will appear as a top-level app in the Apps menu.


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `balloon.mixin` <a id='model-balloon-mixin'></a>
Python class `AliasMixin` in `models/balloon_mixin.py:4`.  AbstractModel.  Description: *Balloon Messages Mixin*.

> A mixin for models that need to return balloon msg in backend.

#### Notable methods

- **`balloon_success(self, title, message, links=None, sticky=False)`** - decorators: `@api.model`
- **`balloon_success_sticky(self, title, message, links=None)`** - decorators: `@api.model`
- **`balloon_warning(self, title, message, links=None, sticky=False)`** - decorators: `@api.model`
- **`balloon_warning_sticky(self, title, message, links=None)`** - decorators: `@api.model`
- **`balloon_danger(self, title, message, links=None, sticky=False)`** - decorators: `@api.model`
- **`balloon_danger_sticky(self, title, message, links=None)`** - decorators: `@api.model`
- **`balloon(self, title, message, links=None, type='success', sticky=False)`** - decorators: `@api.model`
  - Return action for message in balloon. Required: title, message Optional: links like: [{'label': cmd_id.name, 'model': 'hr.rfid.command', 'res_id': cmd.id, 'action': 'hr_rfid.hr_rfid_command_action'…

### `hr.rfid.command.right.mixin` <a id='model-hr-rfid-command-right-mixin'></a>
Python class `CommandRightMixin` in `models/command_right_mixin.py:9`.  AbstractModel.  Description: *Right to command doors, alarm lines and emergencies*.

> For the objects a person commands: doors, alarm lines, emergencies.

### `digest.digest` <a id='model-digest-digest'></a>
Python class `Digest` in `models/digest.py:10`.  Model.  Inherits: `digest.digest`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `kpi_hr_rfid_denied` | Boolean | Denied Events |  | ✓ | Include a 'Count of denied card swipes' KPI in the digest email - covers card-not-recognised, wrong-time-schedule, anti-passback, and similar refusals. |
| `kpi_hr_rfid_granted` | Boolean | Granted Events |  | ✓ | Include a 'Count of granted accesses' KPI in the digest email - covers normal and emergency-mode allowed swipes. |
| `kpi_hr_rfid_system` | Boolean | System Events |  | ✓ | Include a 'Count of system events' KPI (controller power loss, tamper, etc.) in the digest email. |
| `kpi_hr_rfid_command` | Boolean | Commands executed |  | ✓ | Include a 'Count of commands sent to controllers' KPI in the digest email - useful for sanity-checking command queue depth. |
| `kpi_hr_rfid_card` | Boolean | Active cards |  | ✓ | Include a 'Count of cards created this period' KPI in the digest email. |
| `kpi_hr_rfid_denied_value` | Integer | Kpi Hr Rfid Denied Value |  | - | Live count of denied access events during the digest window. |
| `kpi_hr_rfid_granted_value` | Integer | Kpi Hr Rfid Granted Value |  | - | Live count of granted access events during the digest window. |
| `kpi_hr_rfid_system_value` | Integer | Kpi Hr Rfid System Value |  | - | Live count of system events during the digest window. |
| `kpi_hr_rfid_command_value` | Integer | Kpi Hr Rfid Command Value |  | - | Live count of commands executed against controllers during the digest window. |
| `kpi_hr_rfid_card_value` | Integer | Kpi Hr Rfid Card Value |  | - | Live count of new cards created during the digest window. |

### `hr.department` <a id='model-hr-department'></a>
Python class `HrDepartment` in `models/hr_department.py:9`.  Model.  Inherits: `hr.department`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `hr_rfid_default_access_group` | Many2one → \`hr.rfid.access.group\` | Default Access Group |  | ✓ | New employees in this department will automatically receive this access group. This ensures they have the basic door access needed for their work area from day one. |
| `hr_rfid_allowed_access_groups` | Many2many → \`hr.rfid.access.group\` | Available Access Groups |  | ✓ | Define which access groups can be assigned to employees in this department. This helps maintain security by limiting access options to relevant areas only. For example, IT department can access server rooms, while HR can access personnel files. |

#### Notable methods

- **`_check_hr_rfid_default_access_group(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
  - touches: `hr.rfid.access.group.employee.rel`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.department.acc.grs` <a id='model-hr-department-acc-grs'></a>
Python class `HrDepartmentAccGrWizard` in `models/hr_department.py:97`.  TransientModel (wizard).  Description: *Department Access Group Configuration*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `dep_id` | Many2one → \`hr.department\` | Department | ✓ | ✓ | Department this wizard run targets. Set automatically from the selected record(s); read-only for the user. |
| `acc_grs` | Many2many → \`hr.rfid.access.group\` | Department Access Groups |  | ✓ | Select all access groups that should be available for employees in this department. Only these groups can be assigned to department members. |

#### Notable methods

- **`add_acc_grs(self)`** - decorators: -

### `hr.department.def.acc.gr` <a id='model-hr-department-def-acc-gr'></a>
Python class `HrDepartmentDefAccGrWizard` in `models/hr_department.py:128`.  TransientModel (wizard).  Inherits: `balloon.mixin`.  Description: *Set Department Default Access Group*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `dep_id` | Many2one → \`hr.department\` | Department | ✓ | ✓ | Department this wizard run targets. Set automatically from the selected record(s); read-only for the user. |
| `def_acc_gr` | Many2one → \`hr.rfid.access.group\` | New Default Access Group | ✓ | ✓ | Choose the access group that new employees will automatically receive. This should include the basic areas they need to access for their daily work. |

#### Notable methods

- **`change_default_access_group(self)`** - decorators: -
- **`change_and_apply_def_acc_gr(self)`** - decorators: -

### `hr.department.mass.wiz` <a id='model-hr-department-mass-wiz'></a>
Python class `HrDepartmentMassAccGrsWiz` in `models/hr_department.py:182`.  TransientModel (wizard).  Description: *Bulk Access Group Management for Department*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `dep_id` | Many2one → \`hr.department\` | Department | ✓ | ✓ | Department this wizard run targets. Set automatically from the selected record(s); read-only for the user. |
| `acc_gr_ids` | Many2many → \`hr.rfid.access.group\` | Access Groups |  | ✓ | Select one or more access groups to add or remove from department employees. This is useful for granting temporary access or updating permissions in bulk. |
| `expiration` | Datetime | Access Expiration |  | ✓ | Set an expiration date for these access rights (optional). Perfect for temporary projects, visitor access, or time-limited assignments. Leave empty for permanent access. |
| `exclude_ids` | Many2many → \`hr.employee\` | Exclude Employees |  | ✓ | Select specific employees who should NOT receive these access changes. Useful when updating an entire department except for a few individuals. |

#### Notable methods

- **`add_acc_grs(self)`** - decorators: -
- **`remove_acc_grs(self)`** - decorators: -

### `hr.department.add.def.acc.grs` <a id='model-hr-department-add-def-acc-grs'></a>
Python class `HrDepartmentAddDefAccGrWizard` in `models/hr_department.py:240`.  TransientModel (wizard).  Description: *Add and Set Default Access Group*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `dep_id` | Many2one → \`hr.department\` | Department | ✓ | ✓ | Department this wizard run targets. Set automatically from the selected record(s); read-only for the user. |
| `acc_gr` | Many2one → \`hr.rfid.access.group\` | New Access Group | ✓ | ✓ | This access group will be added to the department's available groups AND set as the default for new employees. Existing employees without access groups will also receive this group. |

#### Notable methods

- **`add_and_set_default_access_group(self)`** - decorators: -

### `hr.employee` <a id='model-hr-employee'></a>
Python class `HrEmployee` in `models/hr_employee.py:12`.  Model.  Inherits: `hr.employee`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `hr_rfid_pin_code` | Char | User pin code |  | ✓ | 4-digit PIN code for secure door access. Used in combination with RFID cards for two-factor authentication. Default '0000' means no PIN required. The PIN must be entered on door readers when accessing restricted areas. |
| `hr_rfid_access_group_ids` | One2many → \`hr.rfid.access.group.employee.rel\` | Access Groups |  | ✓ | RFID access groups determine which doors and areas this employee can access. Access groups define time schedules, door permissions, and security policies. Groups can have expiration dates and are automatically synchronized with the employee's department. |
| `hr_rfid_access_department_id` | Many2one → \`hr.department\` | Access Follows Department |  | ✓ | The department the access groups of this employee were last matched to. When a change of department planned ahead takes effect, this one is still the old department until the access groups are changed, normally within a minute. |
| `hr_rfid_card_ids` | One2many → \`hr.rfid.card\` | RFID Card |  | ✓ | RFID cards assigned to this employee for access control. Multiple cards can be assigned (e.g., main card, backup card, temporary card). Cards can be activated/deactivated, have expiration dates, and support different card types (RFID, Barcode). Inactive cards are shown but won't grant access. |
| `hr_rfid_event_ids` | One2many → \`hr.rfid.event.user\` | RFID Events |  | ✓ | Access events log for this employee including door entries/exits, access denials, and system events. Shows complete history of RFID card usage with timestamps, door information, and event status. Useful for security auditing and troubleshooting access issues. |
| `in_zone_ids` | Many2many → \`hr.rfid.zone\` | Current Zones |  | - | Security zones where this employee is currently present. Automatically updated based on entry/exit events through RFID controlled doors. Used for tracking employee location and zone-based access control. |
| `employee_event_count` | Integer | Event Count |  | - | Total number of RFID events recorded for this employee. Click to view detailed event history. |
| `employee_doors_count` | Integer | Accessible Doors Count |  | - | Number of doors this employee can access based on their assigned access groups. Click to view the complete list of accessible doors. |

#### Notable methods

- **`button_employee_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_doors_list(self)`** - decorators: -
  - effects: `i18n`
- **`add_acc_gr(self, access_groups, expiration=None)`** - decorators: -
  - Add access groups to employees with optional expiration date.
  - touches: `hr.rfid.access.group.employee.rel`
- **`remove_acc_gr(self, access_groups)`** - decorators: -
  - Remove access groups from employees.
  - touches: `hr.rfid.access.group.employee.rel`
- **`get_doors(self, excluding_acc_grs=None, including_acc_grs=None)`** - decorators: -
  - Get all doors accessible by the employee based on their access groups.
  - touches: `hr.rfid.access.group`
- **`check_for_ts_inconsistencies_when_adding(self, new_acc_grs)`** - decorators: -
  - touches: `hr.rfid.access.group.door.rel`
- **`check_for_ts_inconsistencies(self)`** - decorators: -
  - touches: `hr.rfid.access.group.door.rel`
- **`check_access_group(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.access.group`, `hr.rfid.door`
- **`_check_pin_code(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`generate_random_barcode_card(self)`** - decorators: -
  - Generate a new random barcode card for the employee.
  - effects: `write`
  - touches: `hr.rfid.card`
- **`_follow_planned_departments(self)`** - decorators: `@api.model`
  - Every minute: the access of those whose department changed by date.
  - touches: `hr.version`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - super-split (super `create`): pre=- · post=`sudo`
  - effects: `sudo`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
  - effects: `with_context`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`log_person_out(self)`** - decorators: `@api.private`
  - End the sessions of the person in Odoo, as "Log out from all devices" of the user does.

### `hr.rfid.access.group` <a id='model-hr-rfid-access-group'></a>
Python class `HrRfidAccessGroup` in `models/hr_rfid_access_group.py:20`.  Model.  Inherits: `mail.thread`.  Description: *Access Group*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | ✓ | A descriptive name for this access group. This helps you identify and organize different access permissions across your organization. For example: "Office Hours Access", "24/7 Security Access", or "Warehouse Weekend Access". |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company this access group belongs to. In multi-company environments, access groups are separated by company for security. Users from one company cannot use access groups from another company. |
| `delay_between_events` | Integer | Delay Between Events |  | ✓ | Anti-passback feature: Sets the minimum time (in seconds) that must pass between card uses on any door in this group. This prevents rapid re-entry and card sharing. For example, setting 60 means users must wait at least 1 minute before using their card again. Set to 0 to disable this feature. Note: This only works with controllers that have External DB enabled. |
| `employee_ids` | One2many → \`hr.rfid.access.group.employee.rel\` | Users |  | ✓ | Employees who are directly assigned to this access group. Each employee can have multiple access groups with different activation dates and expiration times. Access rights are automatically synchronized with the employee's RFID cards. |
| `contact_ids` | One2many → \`hr.rfid.access.group.contact.rel\` | Contacts |  | ✓ | External contacts (visitors, contractors, service providers) who are assigned to this access group. Like employees, contacts can have time-limited access with specific activation and expiration dates. Perfect for managing temporary access for non-employees. |
| `door_ids` | One2many → \`hr.rfid.access.group.door.rel\` | Doors |  | ✓ | The physical doors that members of this access group can open. Each door can have its own time schedule (e.g., business hours only) and alarm rights. Use the "Add Doors" button to assign doors to this group. |
| `default_department_ids` | One2many → \`hr.department\` | Department (Default) |  | ✓ | Departments where this access group is automatically assigned to all employees. When a new employee joins these departments, they automatically receive this access group. This is useful for standard access rights like "All employees can access main entrance during office hours". |
| `department_ids` | Many2many → \`hr.department\` | Departments |  | ✓ | Departments that can optionally use this access group. While not automatically assigned, employees in these departments can be manually given this access group. Useful for special permissions like "IT department can optionally have server room access". |
| `inherited_ids` | Many2many → \`hr.rfid.access.group\` | Inherited access groups |  | ✓ | Other access groups whose permissions are included in this group. This creates a hierarchy where this group automatically includes all doors from inherited groups. For example, "Manager Access" might inherit from "Employee Access" to include all employee doors plus additional manager-only doors. |
| `inheritor_ids` | Many2many → \`hr.rfid.access.group\` | Inheritors |  | ✓ | Access groups that inherit permissions from this group. Changes to this group's doors will automatically affect all inheritor groups. This shows which higher-level groups depend on this one. |
| `all_door_ids` | Many2many → \`hr.rfid.access.group.door.rel\` | All doors |  | - | Complete list of doors accessible with this group, including both directly assigned doors and doors inherited from other access groups. This gives you a full overview of what areas users in this group can access. |
| `all_employee_ids` | Many2many → \`hr.rfid.access.group.employee.rel\` | All employees |  | - | Complete list of employees who have access to this group's doors, including both directly assigned employees and those who have this access through inheritor groups. This helps you see everyone who would be affected by changes to this group. |
| `all_contact_ids` | Many2many → \`hr.rfid.access.group.contact.rel\` | All contacts |  | - | Complete list of external contacts who have access to this group's doors, including both directly assigned contacts and those who have this access through inheritor groups. Useful for auditing who has access to specific areas. |
| `door_count` | Integer | Number of Doors |  | - | How many doors the group opens in all: its own and those of the groups it inherits, e.g. 3 own + 5 inherited = 8. |
| `employee_count` | Integer | Number of Employees |  | - | How many employees are given this group directly, e.g. 12. |
| `contact_count` | Integer | Number of Contacts |  | - | How many contacts (visitors, contractors) are given this group directly, e.g. 4. |

#### Notable methods

- **`access_group_generate_name(self)`** - decorators: -
  - touches: `hr.rfid.access.group`
- **`_compute_card_counts(self)`** - decorators: `@api.depends`
- **`_check_the_doors_of(self, person)`** - decorators: `@api.model`
  - Object to a door this one person holds through two access groups.
  - effects: `log_error`, `raise:ValidationError`, `sudo`
  - touches: `ir.config_parameter`
- **`check_doors(self)`** - decorators: -
  - Look at everybody in these groups: who holds a door twice.
- **`add_doors(self, door_ids, time_schedule=None, alarm_rights=False)`** - decorators: -
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.access.group.door.rel`, `hr.rfid.time.schedule`
- **`del_doors(self, door_ids)`** - decorators: -
  - touches: `hr.rfid.access.group.door.rel`
- **`get_all_doors(self)`** - decorators: -
- **`get_all_employees(self)`** - decorators: -
- **`get_all_contacts(self)`** - decorators: -
- **`door_ids_constrains(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.door`
- **`_compute_all_doors(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.access.group`, `hr.rfid.access.group.door.rel`
- **`_compute_all_employees(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.access.group`, `hr.rfid.access.group.employee.rel`
- **`_compute_all_contacts(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.access.group`, `hr.rfid.access.group.contact.rel`
- **`_check_all_doors_rec(self, door_ids, checked_ids, acc_gr)`** - decorators: `@api.model`
  - touches: `hr.rfid.access.group`
- **`_check_all_employees_rec(self, emp_ids, checked_ids, acc_gr)`** - decorators: `@api.model`
  - touches: `hr.rfid.access.group`
- **`_check_all_contacts_rec(self, contact_ids, checked_ids, acc_gr)`** - decorators: `@api.model`
  - touches: `hr.rfid.access.group`
- **`check_for_ts_inconsistencies(self)`** - decorators: -
  - touches: `hr.rfid.access.group`, `hr.rfid.access.group.door.rel`
- **`_check_inherited_ids(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.access.group`
- **`_check_inherited_ids_rec(self, acc_gr, visited_groups, group_order, orig_id=None)`** - decorators: `@api.model`
  - touches: `hr.rfid.access.group`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
  - touches: `hr.rfid.access.group`
- *1 more not listed*

### `hr.rfid.access.group.door.rel` <a id='model-hr-rfid-access-group-door-rel'></a>
Python class `HrRfidAccessGroupDoorRel` in `models/hr_rfid_access_group.py:492`.  Model.  Description: *Relation between access groups and doors*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `access_group_id` | Many2one → \`hr.rfid.access.group\` | Access Group | ✓ | ✓ | The access group that defines which doors can be accessed. This links doors to users through a flexible permission system. |
| `door_id` | Many2one → \`hr.rfid.door\` | Door | ✓ | ✓ | The physical door or access point that members of this access group can open. Each door is connected to an RFID controller. |
| `card_type` | Many2one → \`hr.rfid.card.type\` | *from door_id.card_type* |  | - | The type of RFID card required for this door (automatically determined by the door configuration). Different doors may require different card technologies. |
| `time_schedule_id` | Many2one → \`hr.rfid.time.schedule\` | Time schedule | ✓ | ✓ | Defines when this door can be accessed by this group. For example: "Monday-Friday 8AM-6PM" or "24/7 Access". Different doors in the same group can have different schedules. |
| `alarm_rights` | Boolean | Alarm Rights | ✓ | ✓ | Allow users in this group to arm/disarm the door's alarm system. This is typically given to security personnel or managers who need to activate/deactivate security systems. |

#### Notable methods

- **`_check_shared_module_grant(self)`** - decorators: `@api.constrains`
  - A company the module is shared with may include its doors in its own access groups, but only with the unrestricted schedule: the controller's schedule slots belong to the owner company, and writing a…
  - effects: `raise:ValidationError`
- **`_check_schedule_fits_the_controller(self)`** - decorators: `@api.constrains`
  - A schedule the controller cannot hold is refused here, not at the door.
  - effects: `raise:ValidationError`
- **`_refuse_two_schedules_on_one_reader(self, rel, other)`** - decorators: `@api.model`
  - Two doors of a controller that checks both against one schedule.
  - effects: `raise:ValidationError`
- **`check_for_ts_inconsistencies(self, rels1, rels2)`** - decorators: `@api.model`
  - effects: `raise:ValidationError`
- **`create(self, vals)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - touches: `hr.rfid.card.door.rel`
- **`write(self, vals)`** - decorators: -
  - effects: `raise:ValidationError`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
  - touches: `hr.rfid.card.door.rel`

### `hr.rfid.access.group.rel` <a id='model-hr-rfid-access-group-rel'></a>
Python class `HrRfidAccessGroupRelations` in `models/hr_rfid_access_group.py:747`.  AbstractModel.  Description: *Relation between access groups and employees*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `state` | Boolean | Active |  | ✓ | Indicates if this access group assignment is currently active. Automatically calculated based on activation date, expiration date, and visit limits. |
| `internal_state` | Boolean | Internal State |  | ✓ | Internal field used to track state changes and trigger card updates. This is managed automatically by the system. |
| `access_group_id` | Many2one → \`hr.rfid.access.group\` | Access Group | ✓ | ✓ | The access group that provides door permissions to the employee or contact. Multiple groups can be assigned with different time periods. |
| `activate_on` | Datetime | Activation Date |  | ✓ | The date and time when this access group becomes active for the user. Access will not be granted before this date. Useful for scheduling future access or managing new employee start dates. |
| `expiration` | Datetime | Expiration Date |  | ✓ | The date and time when this access group expires and access is revoked. Leave empty for permanent access. Perfect for temporary employees, contractors, or time-limited projects. |
| `visits_counting` | Boolean | Enable Visit Counting |  | ✓ | Enable visit counting to limit the number of times this access can be used. Useful for single-use passes, limited service visits, or pay-per-entry scenarios. |
| `permitted_visits` | Integer | Permitted Visits |  | ✓ | Maximum number of visits allowed with this access group. After reaching this limit, access is automatically revoked. Set to 0 to allow unlimited visits. Example: Set to 10 for a 10-visit gym pass. |
| `visits_counter` | Integer | Visit Counter |  | ✓ | Current number of visits used. When this reaches the permitted visits limit, access is automatically disabled. This counter increases each time the user enters through any door in this group. |

#### Notable methods

- **`active_for_visits(self)`** - decorators: -
  - Whether every relation in ``self`` still grants access from the visits standpoint: no limit of visits, or visits remaining (``visits_counter < permitted_visits``).
- **`inc_visits(self)`** - decorators: -
- **`_compute_state(self)`** - decorators: `@api.depends`
- **`_gives_access(self, vals)`** - decorators: `@api.model`
  - Whether these values may let the person in, so that all their groups are checked. The end of an access and a counted visit let nobody in: refused, they would keep the doors open.
- **`_check_expirations(self)`** - decorators: `@api.model`
  - Every minute: the accesses that end, then those that begin.
- **`_visits_left_domain(self)`** - decorators: `@api.model`
  - Those whose visits are not used up (active_for_visits), asked of the database: a gym keeps years of used passes with no end date, and all of them were read every minute only to be left as they are.
- **`filter_by_door(self, door_id, active_only=True)`** - decorators: -
  - The memberships that give ``door_id``, inherited doors included: a pass through a door that comes from an inherited group is still a visit of the membership that gave it.
- **`ag_ready(self)`** - decorators: -
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``

### `hr.rfid.access.group.employee.rel` <a id='model-hr-rfid-access-group-employee-rel'></a>
Python class `HrRfidAccessGroupEmployeeRel` in `models/hr_rfid_access_group.py:938`.  Model.  Inherits: `hr.rfid.access.group.rel`.  Description: *Relation between access groups and employees*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `employee_id` | Many2one → \`hr.employee\` | Employee | ✓ | ✓ | The employee who is assigned to this access group. Access rights are synchronized with all active RFID cards belonging to this employee. |

#### Notable methods

- **`_check_constrains_contacts(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`raise:ValidationError` · post=-
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.card.door.rel`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.access.group.contact.rel` <a id='model-hr-rfid-access-group-contact-rel'></a>
Python class `HrRfidAccessGroupContactRel` in `models/hr_rfid_access_group.py:1026`.  Model.  Inherits: `hr.rfid.access.group.rel`.  Description: *Relation between access groups and contacts*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `contact_id` | Many2one → \`res.partner\` | Contact | ✓ | ✓ | The external contact (visitor, contractor, service provider) who is assigned to this access group. Access rights are synchronized with all active RFID cards belonging to this contact. |

#### Notable methods

- **`_check_constrains_contacts(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`raise:ValidationError` · post=-
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.card.door.rel`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.access.group.wizard` <a id='model-hr-rfid-access-group-wizard'></a>
Python class `HrRfidAccessGroupWizard` in `models/hr_rfid_access_group.py:1116`.  TransientModel (wizard).  Description: *Add or remove doors to the access group*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `acc_gr_id` | Many2one → \`hr.rfid.access.group\` | Access Group | ✓ | ✓ | The access group you are currently configuring. This field is automatically set based on the group you are editing. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors | ✓ | ✓ | Select the doors you want to add to this access group. You can select multiple doors at once. Each door will be assigned with the time schedule and alarm rights specified below. |
| `acc_gr_doors` | Many2many → \`hr.rfid.door\` | All access group doors |  | ✓ | This field stores the current doors in the access group, used internally to filter available doors. |
| `time_schedule_id` | Many2one → \`hr.rfid.time.schedule\` | Time Schedule | ✓ | ✓ | Select when these doors can be accessed. This schedule will apply to all selected doors. Common schedules include "Business Hours", "24/7 Access", or custom schedules for specific needs. |
| `alarm_rights` | Boolean | Grant Alarm Rights | ✓ | ✓ | Enable this to allow users to arm/disarm the alarm system on these doors. Typically given to security staff, managers, or the last person leaving the building. |

#### Notable methods

- **`add_doors(self)`** - decorators: -
- **`del_doors(self)`** - decorators: -

### `hr.rfid.access.group.tree` <a id='model-hr-rfid-access-group-tree'></a>
Python class `HrRfidAccessGroupTree` in `models/hr_rfid_access_group_tree.py:4`.  Model.  Description: *Access Group Inheritance*.  Default order: `name, id`.

> The inheritance of the access groups, laid out as a tree to look at.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `group_id` | Many2one → \`hr.rfid.access.group\` | Access Group |  | ✓ | The access group shown at this place of the tree. A group that inherits several groups appears once under each of them. |
| `name` | Char | Name |  | ✓ | The name of the access group, e.g. "Office Staff". |
| `parent_id` | Many2one → \`hr.rfid.access.group.tree\` | Inherits From |  | ✓ | The group above this one: this group opens all of its doors and adds its own. Empty for a group that inherits nothing. |
| `child_ids` | One2many → \`hr.rfid.access.group.tree\` | Inherited By |  | ✓ | The groups that build on this one: each of them opens the doors of this group as well as its own. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company the access group belongs to. |
| `in_inheritance` | Boolean | Takes Part In Inheritance |  | ✓ | Set when the group inherits another group or is inherited by one. A group that stands alone has nothing to show in the tree and is left out of it unless the filter is removed. |
| `own_door_count` | Integer | Own Doors |  | - | How many doors are listed in this group itself, e.g. 3. |
| `door_count` | Integer | Doors |  | - | How many doors the group opens in all: its own and those of the groups it inherits, e.g. 3 own + 5 inherited = 8. |
| `employee_count` | Integer | Employees |  | - | How many employees are given this group directly, e.g. 12. |
| `contact_count` | Integer | Contacts |  | - | How many contacts (visitors, contractors) are given this group directly, e.g. 4. |
| `place_count` | Integer | Places In The Tree |  | - | In how many places of the tree this group stands. More than 1 means it inherits several groups and is shown under each of them. |

#### Notable methods

- **`_compute_counts(self)`** - decorators: `@api.depends`
- **`init(self)`** - decorators: -
  - effects: `sql`
- **`action_open_group(self)`** - decorators: -
  - Open the access group that stands at this place.

### `hr.rfid.barcode.auth.fail` <a id='model-hr-rfid-barcode-auth-fail'></a>
Python class `HrRfidBarcodeAuthFail` in `models/hr_rfid_barcode_auth_fail.py:56`.  TransientModel (wizard).  Description: *Barcode Authentication Failure*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `serial` | Char | Serial | ✓ | ✓ | The serial the request gave. |
| `ip` | Char | Address | ✓ | ✓ | The address the request came from; of an IPv6 address, its network. |

#### Notable methods

- **`_bc_is_locked(self, serial, ip)`** - decorators: `@api.model`
  - Whether this serial has used up its wrong keys from this address: the last ten came within the window, and the window since the last one is not over.
  - effects: `sudo`
- **`_bc_record_failure(self, serial, ip, webstack=None)`** - decorators: `@api.model`
  - Count one wrong key of ``serial``; tell the module's owner once, when the serial becomes locked for this address (``webstack`` is the module when it exists).
  - effects: `log_warn`, `sudo`

### `hr.rfid.barcode.exchange` <a id='model-hr-rfid-barcode-exchange'></a>
Python class `HrRfidBarcodeExchange` in `models/hr_rfid_barcode_exchange.py:74`.  Model.  Inherits: `balloon.mixin`.  Description: *Barcode Exchange*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module | ✓ | ✓ | The module that sent the request. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company the module belongs to. |
| `received_at` | Datetime | Received at | ✓ | ✓ | When the request reached us. |
| `kind` | Selection | Kind | ✓ | ✓ | What the request carried: a scan somebody is waiting for, old scans from the memory of the module, or the module reporting how it carried out our answers. Other: an error the module reported, or a request that is not handled yet. |
| `body` | Text | Request |  | ✓ | The request exactly as the module sent it, with its key left out. It holds the codes of everybody who scanned, also of the companies the module is shared with, so only the system administrator sees it. |
| `body_is_latin1` | Boolean | Not UTF-8 |  | ✓ | The module sent characters that are not UTF-8 text; they were read as Latin-1. |
| `reply` | Text | Reply |  | ✓ | What the module was answered. |
| `state` | Selection | State | ✓ | ✓ | Handled: the scans in it are recorded; the ones that could not be read, if any, are counted under Error. Failed: handling stopped with an error; the request is kept and can be handled again. |
| `error` | Text | Error |  | ✓ | What went wrong when the request was handled. The technical details are in the server log. |
| `attempts` | Integer | Attempts |  | ✓ | How many times handling this request was tried again after it failed. |
| `scan_ids` | One2many → \`hr.rfid.barcode.scan\` | Scans |  | ✓ | The scans this request carried. |

#### Notable methods

- **`action_reprocess(self)`** - decorators: -
  - Handle a failed request again. The module was answered long ago, so its scans are recorded as history and no answer is given to them.
  - effects: `raise:AccessError`, `sudo`
- **`_cron_reprocess_failed(self)`** - decorators: `@api.model`
  - Handle the failed requests again, each one kept as soon as it is done: a conflict or the end of the time takes back none of the others.
  - effects: `log_warn`
  - touches: `ir.cron`

### `hr.rfid.barcode.scan` <a id='model-hr-rfid-barcode-scan'></a>
Python class `HrRfidBarcodeScan` in `models/hr_rfid_barcode_scan.py:62`.  Model.  Description: *Barcode Scan*.  Default order: `scanned_at desc, id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `exchange_id` | Many2one → \`hr.rfid.barcode.exchange\` | Exchange | ✓ | ✓ | The request of the module this scan came in. |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module | ✓ | ✓ | The module whose barcode reader scanned the code. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company the module belongs to. |
| `reader_id` | Many2one → \`hr.rfid.reader\` | Reader | ✓ | ✓ | The barcode reader that scanned the code. |
| `door_id` | Many2one → \`hr.rfid.door\` | Door |  | ✓ | The door the barcode reader belongs to. |
| `scanned_at` | Datetime | Scanned at | ✓ | ✓ | When the code was scanned, by the clock of the module. When the module clock is not set it is the time the request reached us. |
| `code` | Char | Code |  | ✓ | What the reader read, without the prefix and suffix the module cuts off. |
| `raw_code` | Char | Code as read |  | ✓ | What the reader read, with the prefix and suffix, when the module cut something off. |
| `fw_type` | Selection | Module said |  | ✓ | What the module itself made of the code when it read it. A code it could not check on its own is asked of Odoo. |
| `code_kind` | Selection | Kind of code |  | ✓ | How the module recognised the code: as a barcode or as a card number. |
| `is_quick` | Boolean | Asked at the reader |  | ✓ | Yes when the person was waiting at the reader for the answer. No when the module reports an old scan from its memory: it is only recorded and never opens a door. |
| `validator_id` | Many2one → \`hr.rfid.barcode.validator\` | Checked by |  | ✓ | The validator that recognised the code and decided. |
| `verdict` | Selection | Decision |  | ✓ | What Odoo told the module to do. Empty for a scan that only reports history. |
| `reason` | Selection | Reason |  | ✓ | Why the code was refused. Unknown code: no validator recognised it. No holder: the card is given to nobody. Does not open this door now: check the access groups of the person, the time schedule, the expiry and the visits left. Empty for a code that was let in and for an old scan. |
| `state` | Selection | State | ✓ | ✓ | Waiting for the module: Odoo has answered and waits to hear that the module carried it out. Confirmed: the module carried the answer out. Not opened: the answer was to open, but the door stayed shut: the answer reached the reader too late, or the module could not carry it out (see the module result). Not confirmed: the module never reported back; the door may or may not have opened. History: an old scan from the memory of the module, recorded only. |
| `decided_at` | Datetime | Decided at |  | ✓ | When Odoo gave its answer. |
| `result_code` | Integer | Module result |  | ✓ | The result the module reported for the answer: 0 carried out, 11 too late. Any other number: the module could not carry out the answer. |
| `card_id` | Many2one → \`hr.rfid.card\` | Card |  | ✓ | The access card the code stands for. |
| `employee_id` | Many2one → \`hr.employee\` | Employee |  | ✓ | The employee the code belongs to. |
| `contact_id` | Many2one → \`res.partner\` | Contact |  | ✓ | The contact the code belongs to. |
| `event_id` | Many2one → \`hr.rfid.event.user\` | Event |  | ✓ | The access event written for this scan: the request for instructions when the code was let in, the refusal when it was refused, the recorded pass of an old scan. |
| `pass_event_id` | Many2one → \`hr.rfid.event.user\` | Pass event |  | ✓ | The pass written when the module confirmed that the door opened. This is the one attendance and visits count. |
| `system_event_id` | Many2one → \`hr.rfid.event.system\` | System event |  | ✓ | The system event written when the code was not known, the clock of the module was not set, or the module could not carry out the answer. |

#### Notable methods

- **`_bc_module_time(self, timestamp, received_at)`** - decorators: `@api.model`
  - The moment of a scan from the module's Unix seconds; the time its request reached us when its clock is not set.
- **`_bc_apply_result(self, webstack, result)`** - decorators: `@api.model`
  - The module reports how it carried out an answer of ours.
  - effects: `log_error`, `log_warn`
- **`_bc_expire(self, webstack=None)`** - decorators: `@api.model`
  - A verdict nobody confirmed within the wait becomes unconfirmed: the door may or may not have opened, so no pass is written for it.
- **`_cron_expire_unconfirmed(self)`** - decorators: `@api.model`

### `hr.rfid.barcode.validator` <a id='model-hr-rfid-barcode-validator'></a>
Python class `HrRfidBarcodeValidator` in `models/hr_rfid_barcode_validator.py:56`.  Model.  Description: *Barcode Validator*.  Default order: `sequence, id`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | What this validator checks, for example "Access cards". |
| `sequence` | Integer | Sequence |  | ✓ | The validators are tried in this order; the first one that recognises the scanned code decides. The smaller number is tried first. |
| `active` | Boolean | Active |  | ✓ | Switch off to stop checking this kind of code without deleting the validator. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The validator checks codes scanned on the modules of this company (and the companies they are shared with). A validator with no company checks the codes of every company; only the system administrator can add or change one. |
| `can_be_changed` | Boolean | Can Be Changed |  | - | Whether you may change this validator. One with no company decides for every company, so only the system administrator may. Computed from the company and from who is asking. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors |  | ✓ | The barcode doors this validator checks. Leave empty to check the codes scanned at every barcode door. |
| `pattern` | Char | Code pattern |  | ✓ | A regular expression the whole scanned code must match for this validator to look at it, for example [0-9A-F]{8}. Leave empty to let the validator look at every code. With a pattern, codes longer than 1024 characters are not looked at. |
| `validator_type` | Selection | Kind of code | ✓ | ✓ | What the code stands for. Access card: the 8 characters printed on a barcode or QR card, checked against the access rights of its holder. |

#### Notable methods

- **`_compute_can_be_changed(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_check_pattern(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`_bc_decide(self, scan)`** - decorators: `@api.model`
  - Ask the validators, in order, about the scan.
  - effects: `log_warn`
- **`_bc_find_card(self, webstack, code, door=None)`** - decorators: `@api.model`
  - The access card a scanned code stands for, or an empty record.
  - touches: `hr.rfid.card`

### `hr.rfid.card` <a id='model-hr-rfid-card'></a>
Python class `HrRfidCard` in `models/hr_rfid_card.py:21`.  Model.  Inherits: `mail.thread`.  Description: *Card*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | Display name of the card - shows either the card reference or card number |
| `internal_number` | Char | Internal Number |  | ✓ | Internal representation of the card number used by the system. This is automatically calculated based on the card input type. |
| `number` | Char | Card Number | ✓ | ✓ | The unique 10-digit number printed on or associated with the RFID card. This is what the card readers recognize. Example: 0012345678 |
| `card_input_type` | Selection | Card Input Type |  | ✓ | Technical format of how the card number is encoded. Wiegand 34 bit (5d+5d) splits the number into two 5-digit parts, while Wiegand 34 bit (10d) uses a single 10-digit format. This must match your card reader configuration. |
| `card_reference` | Char | Card reference |  | ✓ | A friendly name or ID for this card, such as a badge number printed on the physical card (e.g., "Badge #37" or "Visitor Pass 5"). This makes it easier to identify cards without using the technical card number. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company this card belongs to. Cards are isolated between companies for security. |
| `card_type` | Many2one → \`hr.rfid.card.type\` | Card type |  | ✓ | Defines what kind of card this is (e.g., Employee Card, Visitor Card, Service Card). Doors must be configured to accept this card type for the card to work. Different card types can have different access privileges. |
| `employee_id` | Many2one → \`hr.employee\` | Card Owner (Employee) |  | ✓ | The employee who owns this card. Each card must have either an employee or a contact as owner, but not both. The card will inherit access rights from the employee's access groups. |
| `contact_id` | Many2one → \`res.partner\` | Card Owner (Partner) |  | ✓ | The external contact (visitor, contractor, supplier) who owns this card. Each card must have either an employee or a contact as owner, but not both. The card will inherit access rights from the contact's access groups. |
| `activate_on` | Datetime | Activate on |  | ✓ | The date and time when this card becomes active and can be used. Perfect for temporary access or scheduled start dates. For example, set this to Monday 8:00 AM for a new employee starting that day. |
| `deactivate_on` | Datetime | Deactivate on |  | ✓ | The date and time when this card will automatically expire and stop working. Useful for temporary visitors, contractors with end dates, or trial periods. Leave empty for cards that should not expire. |
| `active` | Boolean | Active |  | ✓ | Controls whether this card is currently enabled. Inactive cards will not open any doors, even if they have access rights. Use this to temporarily disable a card without deleting it (e.g., during employee leave). |
| `stopped_by` | Selection | Stopped By |  | ✓ | Why a card that was working no longer works. By hand: somebody stopped it, and it works again only when switched on or given new dates. With its owner: the person was archived, and it works again when the person is restored. Empty when the card works, waits for its dates, or is off only because it is lost. |
| `lost` | Boolean | Lost |  | ✓ | The card was reported lost. It stays off whatever happens to its dates, its owner or a leave, until somebody presses "Card Found"; then it does what it would do had it not been lost. |
| `waits_for_start` | Boolean | Waits For Start |  | - | Set on the form while the card has to wait: its start is ahead, or its holder may not use it yet. It tells such a card from one that somebody stopped, also when the start comes before the form is saved. |
| `cloud_card` | Boolean | Cloud Card | ✓ | ✓ | Cloud cards are managed centrally by the system and work with online controllers. Non-cloud cards are for offline/standalone controllers with their own database. Most cards should be cloud cards unless you have specific offline requirements. |
| `door_rel_ids` | One2many → \`hr.rfid.card.door.rel\` | Door list |  | ✓ | Technical field linking this card to doors. The actual door access is determined by the card owner's access groups, not by direct card-to-door relationships. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors |  | - | List of all doors this card currently has access to, based on the owner's access groups and the card's active status. This is automatically calculated. |
| `door_count` | Integer | Door Count |  | - | Total number of doors this card can open. Shown as a statistic on the card form. |
| `pin_code` | Char | Pin Code |  | - | The PIN code associated with this card's owner. Used for doors that require both card and PIN for extra security. |
| `barcode_number` | Char | Barcode Number |  | - | Hexadecimal representation of the card number, used for barcode printing and scanning. |
| `is_barcode` | Boolean | Is Barcode |  | - | Indicates if this card is configured as a barcode card type. |

#### Notable methods

- **`_compute_internal_number(self)`** - decorators: `@api.depends`
- **`get_import_templates(self)`** - decorators: `@api.model`
- **`get_owner(self, event_dict=None)`** - decorators: -
  - effects: `log_warn`
- **`get_potential_access_doors(self, access_groups=None)`** - decorators: -
  - Returns a list of tuples (door, time_schedule, alarm_rights) the card potentially has access to
  - effects: `sudo`
- **`door_compatible(self, door_id)`** - decorators: -
- **`card_ready(self)`** - decorators: -
- **`_with_number(self, number, company)`** - decorators: `@api.model`
  - The card with this number that a company may give to its customers.
  - effects: `with_context`
- **`_compute_pin_code(self)`** - decorators: `@api.depends`
  - effects: `sudo`
- **`_compute_barcode_number(self)`** - decorators: `@api.depends`
- **`_check_user(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_number_as_kept(self, number, card_type)`** - decorators: `@api.model`
  - The number in the form the card keeps it, or a refusal - BEFORE the ORM takes it.
  - effects: `raise:ValidationError`
- **`_check_number(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_shared_module_collisions(self)`** - decorators: `@api.constrains`
- **`_compute_card_name(self)`** - decorators: `@api.depends`
- **`_compute_door_ids(self)`** - decorators: `@api.depends`
- **`create(self, vals)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.card`, `hr.rfid.card.door.rel`, `hr.rfid.card.type`
- **`action_report_lost(self)`** - decorators: -
  - The card stops at once and stays off until it is found. What stopped it before, if anything did, is kept: found, it is stopped as it was.
- **`action_found(self)`** - decorators: -
  - The card is here again and does what it would do had it not been lost: it works, or it waits, or it stays stopped.
  - effects: `sudo`
- **`action_unarchive(self)`** - decorators: -
  - super-split (super `action_unarchive`): pre=`raise:UserError` · post=-
  - effects: `raise:UserError`
- **`action_archive(self)`** - decorators: -
  - Core archives the cards that are on. One that waits for its start is off already, and without this it would begin to open at its start.
  - calls `super() `action_archive``
- *8 more not listed*

### `hr.rfid.card.type` <a id='model-hr-rfid-card-type'></a>
Python class `HrRfidCardType` in `models/hr_rfid_card.py:883`.  Model.  Inherits: `mail.thread`.  Description: *Card Type*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Type Name | ✓ | ✓ | Name for this card type (e.g., "Employee Card", "Visitor Pass", "Contractor Badge"). This helps categorize cards and control which doors they can access. |
| `card_ids` | One2many → \`hr.rfid.card\` | Cards |  | ✓ | All RFID cards that belong to this card type. You can see which cards are using this type and manage them from here. |
| `door_ids` | One2many → \`hr.rfid.door\` | Doors |  | ✓ | Doors that are configured to accept this card type. Only cards of this type will be able to open these doors (assuming the card owner has proper access rights). |

#### Notable methods

- **`check_and_fix_card_numer(self, number)`** - decorators: -
  - effects: `raise:UserError`
- **`list_cards_from_this_type(self)`** - decorators: -

### `hr.rfid.command` <a id='model-hr-rfid-command'></a>
Python class `HrRfidCommands` in `models/hr_rfid_command.py:35`.  Model.  Inherits: `balloon.mixin`.  Description: *Command to controller*.  Default order: `create_date desc, id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | User-friendly name combining command code and description |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module | ✓ | ✓ | The communication module (webstack) that connects to the physical controller. This module acts as a bridge between the system and the RFID hardware. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | The physical RFID controller device that manages card readers and access control. This is the hardware unit installed at doors or access points. |
| `cmd` | Selection | Command | ✓ | ✓ | The type of operation to perform on the controller. Commands starting with "F" read data from the controller, "D" commands write/modify data, and "B" commands handle special operations like alarms or status checks. |
| `cmd_data` | Char | Command data |  | ✓ | Additional parameters or values sent with the command. This might include card numbers, time settings, or configuration values depending on the command type. |
| `status` | Selection | Status |  | ✓ | Current execution state of the command: • Wait: Command is queued and waiting to be sent • Process: Command is being executed by the controller • Success: Command completed successfully • Failure: Command failed (check Error field for details) |
| `error` | Selection | Error |  | ✓ | Detailed error information when a command fails. Common errors include: • Communication errors (module not responding) • Hardware errors (card reader issues) • Configuration errors (invalid parameters) • Controller busy (another operation in progress) |
| `create_date` | Datetime | Create Date |  | ✓ |  |
| `ex_timestamp` | Datetime | Execution Time |  | ✓ | The exact date and time when the controller completed processing this command and sent back a response. Empty if the command hasn't been executed yet. |
| `request` | Char | Request |  | ✓ | Technical details: The raw JSON data sent to the module. This is mainly used for troubleshooting communication issues. |
| `response` | Char | Response |  | ✓ | Technical details: The raw JSON response received from the module. Contains the result data or error information from the controller. |
| `card_number` | Char | Card |  | ✓ | The RFID card number this command is related to. For example, when adding or removing access rights for a specific card. |
| `retries` | Integer | Command retries |  | ✓ | Number of times the system has attempted to resend this command after failures. Commands are automatically retried when communication issues occur. |
| `asked_at` | Datetime | Asked At |  | ✓ | When the command was last asked for: when it was created, when the same button was pressed again while it was still waiting, or when it was marked to be sent again. A door opened or closed from the screen that has not gone out within a minute of this is closed and is not sent later. |
| `sent_at` | Datetime | Sent At |  | ✓ | When the command was last handed to the module. A command that gets no answer shortly after that is handed over again, or closed as failed. |
| `sent_on_channel` | Boolean | Sent in Real Time |  | ✓ | Set when the command was last handed to the module over its real-time connection. The module knows such a command by its number, so it can be handed over again right after a reconnect without being carried out twice. A command handed over in the reply to a report of the module has no number the module knows. |
| `delay_told_at` | Datetime | Delay Reported |  | ✓ | When the system events of the controller said that this emergency has not been confirmed yet. It is said once each time the emergency is asked for. |
| `alarm_delays_asked` | Char | Alarm Delays to Write |  | ✓ | Set on a command that reads the row "On Delay" or "Off Delay" of the IO table: the new delays, written once the controller has told which alarm lines are on. Empty when the row is only read. |
| `single_attempt` | Boolean | Sent Once |  | ✓ | Set on a command that is handed to the module only once: an answer to something the controller asked at that moment (may this card open the door, how much credit does it have), a door opened or closed from the screen, or routine upkeep that its schedule repeats anyway. Left without an answer, it is closed as failed instead of being sent again later. |
| `pin_code` | Char | Pin Code (debug info) |  | ✓ | PIN code associated with the card for this command. Used for debugging purposes. |
| `ts_code` | Char | TS Code (debug info) |  | ✓ | Time Schedule code that defines when the card has access. Used for debugging purposes. |
| `rights_data` | Char | Rights Data (debug info) |  | ✓ | Binary representation of access rights being granted. Used for debugging purposes. |
| `rights_mask` | Char | Rights Mask (debug info) |  | ✓ | Binary mask indicating which access rights are being modified. Used for debugging purposes. |
| `alarm_right` | Boolean | Alarm Data (debug info) |  | ✓ | Indicates if this command includes alarm-related access rights. Used for debugging purposes. |

#### Notable methods

- **`_compute_cmd_name(self)`** - decorators: `@api.depends`
- **`resend_action(self)`** - decorators: -
  - effects: `sudo`
- **`read_controller_information_cmd(self, controller)`** - decorators: `@api.private`, `@api.model`
- **`read_cards_cmd(self, controller, position=0, count=0)`** - decorators: `@api.private`, `@api.model`
- **`read_readers_mode_cmd(self, controller)`** - decorators: `@api.private`, `@api.model`
  - effects: `create`
- **`read_anti_pass_back_mode_cmd(self, controller)`** - decorators: `@api.private`, `@api.model`
  - effects: `create`
- **`_system_init(self, controller, data)`** - decorators: `@api.model`
  - Data = 1, 2, 3, 4 ..type of system event operation
  - effects: `create`
- **`delete_all_cards_cmd(self, controller)`** - decorators: `@api.private`, `@api.model`
- **`delete_all_events_cmd(self, controller)`** - decorators: `@api.private`, `@api.model`
- **`create_d1_cmd(self, ws_id, ctrl_id, card_num, pin_code, ts_code, rights_data, rights_mask, alarm_right)`** - decorators: `@api.private`, `@api.model`
  - effects: `create`
- **`_create_d1_cmd_relay(self, ws_id, ctrl_id, card_num, rights_data, rights_mask)`** - decorators: `@api.model`
  - effects: `create`
- **`add_remove_card(self, card_number, ctrl_id, pin_code, ts_code, rights_data, rights_mask, alarm_right)`** - decorators: `@api.private`, `@api.model`
  - touches: `hr.rfid.ctrl`
- **`_add_remove_card_relay(self, card_number, ctrl_id, rights_data, rights_mask)`** - decorators: `@api.model`
  - touches: `hr.rfid.ctrl`
- **`_queue_card_change(self, ctrl, card_number, rights_data, rights_mask, alarm_right=False, pin_code=None, ts_code=None)`** - decorators: `@api.model`
  - Queue a change of what a card may do at a controller.
- **`add_card(self, door_id, ts_id, pin_code, card_id, alarm_right)`** - decorators: `@api.private`, `@api.model`
  - touches: `hr.rfid.card`, `hr.rfid.door`, `hr.rfid.time.schedule`
- **`_add_card_to_relay(self, door_id, card_id)`** - decorators: `@api.model`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.card`, `hr.rfid.door`
- **`remove_card(self, door_id, pin_code, card_number=None, card_id=None)`** - decorators: `@api.private`, `@api.model`
  - touches: `hr.rfid.card`, `hr.rfid.door`
- **`_remove_card_from_relay(self, door_id, card_number)`** - decorators: `@api.model`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.door`
- **`change_apb_flag(self, door, card, can_exit=True)`** - decorators: `@api.private`, `@api.model`
  - effects: `sudo`
  - touches: `hr.rfid.card.door.rel`
- **`_next_waiting(self, webstack)`** - decorators: `@api.model`
  - The next command to hand to this module: the oldest one that waits.
- *23 more not listed*

### `hr.rfid.command` <a id='model-hr-rfid-command'></a>
Python class `HrRfidCommandWs` in `models/hr_rfid_command_ws.py:34`.  Model.  Inherits: `hr.rfid.command`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`_ws_republish_cron(self)`** - decorators: `@api.model`
  - Re-publish commands stuck in Process on real-time-online modules.
  - effects: `log_warn`, `sudo`
  - touches: `hr.rfid.webstack`

### `hr.rfid.ctrl.output.ts` <a id='model-hr-rfid-ctrl-output-ts'></a>
Python class `HrRfidControllerOutputTS` in `models/hr_rfid_ctrl.py:20`.  Model.  Description: *Output TS for Controllers*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `output_number` | Integer | Output number | ✓ | ✓ | Physical output number on the controller (1, 2, 3, etc.). Each output can control different devices like door locks, alarms, or lights. |
| `time_schedule_id` | Many2one → \`hr.rfid.time.schedule\` | Time Schedule | ✓ | ✓ | Time schedule that controls when this output will be active. The output will automatically turn on/off based on the schedule. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | Controller that owns this output-to-time-schedule binding. Cascade on delete - the row disappears with its controller. |
| `output_count` | Integer | Output Count |  | - | How many outputs of the controller can follow a time schedule: at most the first eight. Computed from the controller, not stored. Used to validate that output_number stays in range. |
| `max_ts` | Integer | *from controller_id.time_schedules* |  | - | Highest time-schedule slot the controller supports. Used to validate that the assigned schedule fits the controller's capacity. |
| `time_schedule_number` | Integer | *from time_schedule_id.number* |  | - | Numeric slot of the linked time schedule, shown for quick reference in lists. |

#### Notable methods

- **`_compute_output_count(self)`** - decorators: `@api.depends`
- **`_constrains_output_number_ts(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_compute_display_name(self)`** - decorators: `@api.depends`

### `hr.rfid.ctrl.input.mask` <a id='model-hr-rfid-ctrl-input-mask'></a>
Python class `HrRfidCtrlInputMask` in `models/hr_rfid_ctrl.py:87`.  Model.  Description: *Input Mask for Controllers*.  Default order: `i_number`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `i_number` | Integer | Number | ✓ | ✓ | Physical input number on the controller. Each input can monitor different sensors or switches. |
| `i_mask` | Boolean | Mask (NC/NO) | ✓ | ✓ | Checked (as from the factory): the input is active when its contact closes - for a normally open (NO) button or sensor. Unchecked: the input is active when its contact opens or nothing is connected - for a normally closed (NC) one. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | Controller that owns this input-mask row. Cascade on delete - the row disappears with its controller. |
| `input_count` | Integer | *from controller_id.inputs* |  | - | Total number of physical inputs on the controller - used to display only the masks the hardware actually has. |
| `waits_to_be_sent` | Boolean | Waits To Be Sent |  | ✓ | Changed before the controller had said how its inputs are set: sent as soon as it answers. |

#### Notable methods

- **`_generate_input_masks(self, ctrl_id, masks)`** - decorators: `@api.model`
  - effects: `sudo`
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=- · post=`with_context`
  - effects: `with_context`

### `hr.rfid.ctrl` <a id='model-hr-rfid-ctrl'></a>
Python class `HrRfidController` in `models/hr_rfid_ctrl.py:152`.  Model.  Inherits: `mail.thread`, `balloon.mixin`, `hr.rfid.command.right.mixin`.  Description: *Controller*.  Default order: `webstack_id, ctrl_id`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | A descriptive name for this controller (e.g., "Main Entrance Controller", "2nd Floor Access Control"). This helps identify the controller quickly in lists and reports. |
| `ctrl_id` | Integer | ID behind IP Module |  | ✓ | Unique identifier for this controller when multiple controllers are connected to the same IP module. Usually 0-7 for RS485 connections. This allows up to 8 controllers per IP module. |
| `hw_version` | Selection | Hardware Type |  | ✓ | Hardware model of the controller. Different models support different features: door access control, alarm systems, relay control, temperature monitoring, turnstiles, or vending machines. |
| `serial_number` | Char | Serial |  | ✓ | Factory-assigned unique serial number. This 4-character code is used for hardware identification and warranty tracking. |
| `sw_version` | Char | Version |  | ✓ | Firmware version running on the controller. Format: X.YZ where X is major version, Y is minor version, Z is patch. Higher versions may support additional features. |
| `inputs` | Integer | Inputs |  | ✓ | Number of physical input connections available on this controller. Inputs are used to connect sensors, buttons, switches, or alarm detectors. |
| `inputs_mask` | Integer | Inputs Mask |  | ✓ | Binary mask that defines the type of each input (NC/NO). Each bit represents one input: 1 = active when closed (NO contact), 0 = active when open (NC contact). |
| `input_mask_ids` | One2many → \`hr.rfid.ctrl.input.mask\` | Input Masks |  | ✓ | Per-input NC/NO configuration. One row per physical input. Toggling a row sends a write_input_masks command to the controller. |
| `inputs_known` | Boolean | Inputs Known |  | ✓ | The controller has said how its inputs are set. Until then a change of an input waits for its answer: all inputs are written together, and one written without knowing it could open the doors. |
| `another_one_answers` | Boolean | Another One Answers |  | ✓ | At the address of this controller answered another device: one that is registered on another module, or one that is not managed from Odoo. Until this one answers again, it is asked who it is instead of how its inputs are set, and no inputs are written. |
| `not_managed` | Boolean | Not Managed |  | ✓ | The controller said it is of a type that is not managed from Odoo (fire, temperature, power or input-output). It has no doors here, and only the question what it is goes to it. |
| `not_managed_type` | Char | Not Managed Type |  | ✓ | The number of the type said by the device at this address that is not managed from Odoo. Its events are read by it. Empty for a controller that is managed. |
| `leaves_a_door_closed` | Boolean | Leaves a Door Closed |  | - | The I/O table still has the old factory rows of an iCON130 with two or three doors: the last door does not open with the emergency input and the duress code. Computed from the I/O table, not stored. |
| `door_correction_waits` | Boolean | Correction on Its Way |  | - | The rows that open the last door in an emergency were sent and the controller has not confirmed them yet. Computed from the commands of the controller, not stored. |
| `keeps_output_schedules` | Boolean | Keeps Output Schedules |  | - | The controller can switch its outputs by time schedules. Computed from its type, not stored. |
| `relay_output_mask_waits` | Boolean | Relay Output Mask Waits |  | ✓ | The relay output setting was changed before the controller had said how its inputs are set: sent as soon as it answers. |
| `emergency_input` | Integer | Emergency Input |  | - | The number of the input the fire panel is connected to on this controller; 0 when the model has none or its firmware does not turn that input over. |
| `emergency_input_when_open` | Boolean | Emergency Input When Open |  | - | The emergency input is set to be active when its contact opens: with nothing connected to it, the doors open and stay open. |
| `input_states` | Integer | Input States |  | ✓ | Current state of all inputs as a binary value. Each bit represents one input: 1 = Active/Triggered, 0 = Inactive. Used to monitor real-time sensor states. |
| `outputs` | Integer | Outputs |  | ✓ | Number of physical output connections (relays) available on this controller. Outputs control devices like door locks, alarms, lights, or other equipment. |
| `output_states` | Integer | Output States |  | ✓ | Current state of all outputs as a binary value. Each bit represents one output: 1 = On/Active, 0 = Off/Inactive. Shows which devices are currently activated. |
| `output_ts_ids` | One2many → \`hr.rfid.ctrl.output.ts\` | Output's Time schedules |  | ✓ | Control the Output's Time schedules of the controller. You can add PLC-like logic for all controller's outputs. Choose the output number and the Time Schedule code. The relay will open working hours and closed in non-working hours |
| `relay_output_mask` | Boolean | Relay Output Mask |  | ✓ | Relay output configuration for relay controllers. When enabled, relay outputs operate in Normally Closed (NC) mode - they are closed when inactive. When disabled, they operate in Normally Open (NO) mode - they are open when inactive. |
| `readers` | Integer | Readers |  | ✓ | Number of RFID card readers that can be connected to this controller. Each reader can scan access cards at different locations (e.g., entry/exit points). |
| `time_schedules` | Integer | Time Schedules |  | ✓ | Maximum number of time schedules this controller can store. Time schedules define when access is allowed, when outputs activate, or when certain rules apply. |
| `io_table_lines` | Integer | IO Table Lines |  | ✓ | Number of programmable logic lines in the I/O table. Each line can contain rules that link inputs to outputs, creating automated responses (e.g., "if door sensor triggered, activate alarm"). |
| `alarm_lines` | Integer | Alarm Lines |  | ✓ | Number of dedicated alarm zone inputs on this controller. Each zone can monitor different areas or sensors for security purposes. |
| `alarm_line_states` | Char | Alarm Line States |  | ✓ | Real-time status of each alarm zone as hexadecimal values. Shows if zones are armed/disarmed, triggered, normal, or in fault condition. |
| `alarm_lines_setup` | Char | Alarm Lines Setup |  | ✓ | Configuration data for alarm zones in hexadecimal format. Defines which zones are enabled, their AC/DC monitoring settings, and sensor event reporting. |
| `alarm_sensor_events` | Boolean | Alarm Sensor Events |  | ✓ | When enabled, the controller reports all sensor state changes as events, even when the alarm is disarmed. Useful for monitoring sensor activity for maintenance or security analysis. |
| `siren_state` | Boolean | Siren State |  | - | Current state of the alarm siren. True = Siren is active/sounding, False = Siren is silent. Automatically controlled by alarm triggers. |
| `emergency_group_id` | Many2one → \`hr.rfid.ctrl.emergency.group\` | Emergency Group |  | ✓ | Emergency group this controller belongs to. When any controller in the group enters emergency mode, all controllers in the group will also activate emergency mode. |
| `emergency_state` | Selection | Emergency State |  | - | Emergency mode status: - No Emergency: Normal operation - Group Emergency: Activated by software/group trigger, all doors unlock - Hardware Emergency: Activated by physical emergency button, cannot be overridden remotely |
| `emergency_asked_from` | Integer | Emergency Being Checked |  | ✓ | Set while the controller is being asked whether its hardware emergency still lasts: the number of the first status reading that can tell. 0 when there is nothing to ask. |
| `emergency_not_confirmed` | Boolean | Waiting for an Answer |  | ✓ | The emergency was switched on or off from Odoo and the controller has not confirmed it yet. Until it does, its doors may be other than what is shown. |
| `cards_rewrite` | Selection | Renewal of the Cards |  | ✓ | After a change of the mode all cards are erased from the controller and then written again for the doors as they are now. "Reload cards" and the first reading of a new controller erase them too: when the controller does not confirm it, that is shown here. Empty when there is nothing to renew. |
| `cards_written_to` | Integer | Cards Renewed To |  | ✓ | The last card written so far, while all cards are being written again. |
| `mode` | Integer | Controller Mode |  | ✓ | Operating mode that defines how many doors/devices this controller manages and how they are configured. Different hardware models support different modes. |
| `mode_selection` | Selection | Controller mode | ✓ | - | Door control mode for standard access controllers. One door mode uses all resources for a single door, two door mode splits resources between two doors. |
| `mode_selection_4` | Selection | Doors mode | ✓ | - | Door control mode for advanced access controllers that support up to 4 doors. Each door can have independent access rules and schedules. |
| `mode_selection_31` | Selection | Relays mode | ✓ | - | Relay configuration mode: - 1 x 32: Single bank of 32 relays - 2 x 16: Two independent banks of 16 relays each - Expansion boards: relay expansion boards connected to the controller, up to 1000 relays in total |
| `external_db` | Boolean | External DB |  | ✓ | External database mode. When on, the controller does not keep the card list in its own memory - on every card it asks the server in real time whether to allow or deny access. Use it for large installations where access is managed centrally. |
| `turnstile_reports_passage` | Boolean | Reports the arms turned |  | ✓ | Ticked by itself the first time this turnstile reports that its arms really turned after an accepted card. While ticked, a card that is accepted but nobody passes is recorded as "Card Granted (no entry)" and is not counted as a passage. While unticked, every accepted card counts as a passage. Untick it when you replace the turnstile or its limit switch broke: it is ticked again by the next real turn of the arms. |
| `turnstile_no_turn_reported_at` | Datetime | Last told it does not report the arms |  | ✓ | When the system events last said that this turnstile does not report whether its arms turned. It is said at most once a day. |
| `relay_time_factor` | Selection | Relay Time Factor |  | ✓ | Time unit for relay activation duration. When set to "1 second", relay timers count in seconds. When set to "0.1 seconds", timers count in deciseconds for more precise control. |
| `dual_person_mode` | Boolean | Dual Person Mode |  | ✓ | Two authorized persons must badge within a short time for the door to open, for high-security areas like server rooms or vaults. Available on iCON130 (firmware 7.36 or newer) and on the relay iCON115 (firmware 7.52 or newer). |
| `can_dual_person_mode` | Boolean | Can Ask for Two Persons |  | - | The model and the firmware of this controller can open a door only for two persons together. Computed from the two; Dual Person Mode is offered only then. |
| `interlocking_mode` | Boolean | Interlocking Mode |  | ✓ | Interlocking (mantrap): only one of the controller's doors may be open at a time - a second door stays locked until the first one is closed. Available on iCON115 and iCON130 (firmware V7.44 or newer). On legacy iCON50 firmware the same setting controlled the now-removed Master Card mode. |
| `refused_event_key` | Char | Event Being Refused |  | ✓ | The event of this controller whose handling failed here and which its module was told to keep and send again: its place in the controller memory and the controller's own date and time of it. Empty when no event is being refused. |
| `refused_event_count` | Integer | Times Refused |  | ✓ | How many times in a row the module was told to keep that event. After the limit the event is accepted and written down in the system events as failed, so that the controller's other events can come. |
| `max_cards_count` | Integer | Maximum Cards |  | ✓ | Maximum number of access cards this controller can store in its internal memory. Depends on the controller model and memory capacity. External DB mode bypasses this limit. |
| `cards_count` | Integer | Cards Count |  | ✓ | Current number of access cards stored in the controller's memory. When this approaches the maximum, consider enabling external DB mode or removing unused cards. |
| `cards_counted_at` | Datetime | Cards Counted On |  | ✓ | When the controller last said how many cards it holds. A controller with doors is asked once a day and after its cards are reloaded. Empty until its first answer. |
| `cards_difference` | Integer | Difference in Cards |  | ✓ | The cards the controller holds less the cards that have access to its doors, when they were last counted. Below zero: cards are missing and their holders may not be let in. Above zero: the controller also holds cards without access. "Reload cards" in the Actions menu puts it right. Not shown while cards were still on their way to the controller. |
| `cards_difference_told` | Integer | Cards Difference Told |  | ✓ | The difference in cards last written in the system events of the controller, so that the same one is not written every day. Back to zero when the cards are there or are reloaded. |
| `max_events_count` | Integer | Maximum Events |  | ✓ | Maximum number of access events (card swipes, door openings, alarms) the controller can store before overwriting old events. Events should be regularly downloaded to prevent data loss. |
| `hotel_readers` | Integer | Hotel readers |  | ✓ | Number of hotel-style card readers connected. These readers support card insertion detection and guest service buttons (e.g., "Do Not Disturb", "Make Up Room"). |
| `hotel_readers_card_presence` | Integer | Hotel readers card presence |  | ✓ | Binary representation of which hotel readers currently have a card inserted. Each bit represents one reader: 1 = card present, 0 = no card. Used for energy saving systems. |
| `hotel_readers_buttons_pressed` | Integer | Hotel readers buttons pressed |  | ✓ | Binary representation of which service buttons are currently pressed on hotel readers. Each bit represents a button state. Typically used for guest service requests. |
| `io_table` | Char | Input/Output Table |  | ✓ | Programmable logic table in hexadecimal format. Defines automated responses linking inputs to outputs (e.g., "when input 1 triggers, activate output 3 for 5 seconds"). Advanced feature for custom automation. |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module | ✓ | ✓ | IP communication module (webstack) this controller is connected to. The webstack provides network connectivity and manages communication between the server and controllers. |
| `door_ids` | One2many → \`hr.rfid.door\` | Controlled Doors |  | ✓ | Doors managed by this controller. Each door has its own reader, lock, and access rules. The number of doors depends on the controller mode. |
| `reader_ids` | One2many → \`hr.rfid.reader\` | Controlled Readers |  | ✓ | RFID card readers connected to this controller. Readers scan access cards and send the data to the controller for access decisions. Usually 1-2 readers per door (entry/exit). |
| `alarm_line_ids` | One2many → \`hr.rfid.ctrl.alarm\` | Controlled Alarm Lines |  | ✓ | Security alarm zones monitored by this controller. Each line can connect to different sensors (motion, door contact, glass break, etc.) and trigger appropriate responses. |
| `read_b3_cmd` | Boolean | Read Controller Status |  | ✓ | When enabled, the system will periodically read the controller status (inputs, outputs, alarms). Useful for real-time monitoring but increases network traffic. |
| `sensor_ids` | One2many → \`hr.rfid.ctrl.th\` | Sensors |  | ✓ | Temperature and humidity sensors connected to this controller. Used for environmental monitoring in server rooms, warehouses, or other climate-sensitive areas. |
| `temperature` | Float | Temperature |  | ✓ | Current temperature reading from the controller's internal or primary external sensor in Celsius. Updated when status is read. |
| `humidity` | Float | Humidity |  | ✓ | Current relative humidity percentage from the controller's internal or primary external sensor. Updated when status is read. |
| `event_interval` | Integer | Event Interval |  | - | Interval in minutes for automatic temperature/humidity event reporting. Set to 0 to disable automatic reporting. Valid range: 0-99 minutes. The controller will send readings at this interval. |
| `high_temperature` | Float | High Temperature |  | ✓ | Upper temperature threshold in Celsius. When exceeded, the controller triggers a high temperature alarm event. Valid range: -55 to 125°C. Use for overheating protection. |
| `low_temperature` | Float | Low Temperature |  | ✓ | Lower temperature threshold in Celsius. When temperature drops below this value, the controller triggers a low temperature alarm event. Valid range: -55 to 125°C. Use for freeze protection. |
| `hysteresis` | Float | Hysteresis |  | ✓ | Temperature hysteresis (dead band) in Celsius to prevent alarm flickering. The temperature must change by this amount before the alarm state changes. Valid range: 0.5 to 9°C. Example: If high temp is 30°C with 2°C hysteresis, alarm triggers at 30°C but clears only when temp drops below 28°C. |
| `temperature_limits_size` | Integer | Length of the Temperature Limits |  | ✓ | How many bytes this controller uses for its temperature limits, as it last answered. Its firmware decides it, and the limits are sent back to it the same way. Zero until the controller has been asked for its limits. |
| `system_voltage` | Float | System Voltage |  | ✓ | Current voltage level of the controller's internal power supply in VDC. Normal range is typically 11-14V for 12V systems. Low voltage may indicate power supply issues. |
| `input_voltage` | Float | Input Voltage |  | ✓ | Voltage level supplied to the controller from the external power source in VDC. Should match the controller's specifications (usually 12-24V). Monitor for power stability. |
| `holidays_written` | Char | Holidays Written |  | ✓ | The public holidays as last sent to this controller; empty when none were ever sent, '?' when they or a time schedule did not reach it: the daily job sends them again. |
| `last_f0_read` | Datetime | Last System Information Update |  | ✓ | Date and time when the controller's system information (hardware details, capabilities, firmware version) was last retrieved. Updates when F0 command is executed. |
| `commands_count` | Integer | Commands count |  | - | Total number of commands (pending and executed) for this controller. High numbers may indicate communication issues if commands are not being processed. |
| `system_event_count` | Integer | System Events count |  | - | Number of system events (errors, status changes, communication issues) logged by this controller. Review these events to monitor controller health. |
| `user_event_count` | Integer | User events count |  | - | Number of user access events (card swipes, access granted/denied, door forced) recorded by this controller's readers. Shows access activity level. |
| `readers_count` | Integer | Readers count |  | - | Number of card readers configured for this controller. Typically matches the number of doors multiplied by 2 (one reader per side of each door). |
| `doors_count` | Integer | Doors count |  | - | Number of doors managed by this controller. Depends on the controller mode: single door, two doors, or up to four doors for advanced models. |
| `alarm_line_count` | Integer | Alarm line count |  | - | Number of alarm zones configured for this controller. Each zone can monitor different security sensors and trigger specific responses. |
| `default_io_table` | Char | Default Io Table |  | - | Factory default I/O table configuration for this controller model and mode. Used as a template when resetting or initializing the I/O logic table. |

#### Notable methods

- **`_compute_event_interval(self)`** - decorators: `@api.depends`
- **`_check_ctrl_id_fits_the_line(self)`** - decorators: `@api.constrains`
  - A controller's number on the module's line is one byte (0-255).
  - effects: `raise:ValidationError`
- **`_check_event_interval(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_high_temperature(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_low_temperature(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_hysteresis(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_mode(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_compute_emergency_input(self)`** - decorators: `@api.depends`
- **`_compute_emergency_state(self)`** - decorators: `@api.depends`
- **`_compute_controller_mode(self)`** - decorators: `@api.depends`
- **`_compute_controller_mode_31(self)`** - decorators: `@api.depends`
- **`_compute_counts(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.command`, `hr.rfid.event.system`, `hr.rfid.event.user`
- **`_compute_siren_state(self)`** - decorators: `@api.depends`
- **`_compute_default_io_table(self)`** - decorators: `@api.depends`
- **`return_action_to_open(self)`** - decorators: -
  - This opens the xml view specified in xml_id for the current app
  - touches: `ir.actions.act_window`
- **`update_ctrl_alarm_lines(self)`** - decorators: `@api.private`, `@api.model`
  - effects: `sudo`
  - touches: `hr.rfid.ctrl`
- **`button_reload_cards(self)`** - decorators: -
  - effects: `with_context`
  - touches: `hr.rfid.card.door.rel`
- **`_wake_the_writing_of_the_cards(self)`** - decorators: `@api.model`
  - effects: `log_warn`, `sudo`
- **`_cron_write_the_cards(self)`** - decorators: `@api.model`
  - Write the cards of the controllers that have erased them, in portions: each is kept as soon as it is ready.
  - effects: `log_info`, `sudo`
  - touches: `ir.cron`
- **`_cron_count_the_cards(self)`** - decorators: `@api.model`
  - effects: `log_info`, `sudo`
- *52 more not listed*

### `hr.rfid.ctrl.alarm` <a id='model-hr-rfid-ctrl-alarm'></a>
Python class `HrRfidCtrlAlarm` in `models/hr_rfid_ctrl_alarm.py:10`.  Model.  Inherits: `mail.thread`, `balloon.mixin`, `hr.rfid.command.right.mixin`.  Description: *Controller Alarm Lines*.  Default order: `controller_id, line_number`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Enter a descriptive name for this alarm sensor (e.g., 'Main Entrance Motion Detector', 'Window Sensor - Office 1'). This name helps you quickly identify which sensor triggered an alarm. |
| `line_number` | Integer | Line Number |  | ✓ | The physical input number on the controller where this sensor is connected (1-16). Each controller has numbered terminals for connecting alarm sensors. |
| `state` | Selection | State |  | - | Current status of the alarm sensor: • Unknown - Communication lost with sensor • Disabled - Sensor is turned off • Short - Wiring problem detected (short circuit) • Normal - Everything is OK, no alarm • Sensor 1/2 - Motion or contact detected • Open - Wiring problem detected (open circuit) |
| `armed` | Selection | Armed |  | ✓ | Security status of this alarm line: • No Alarm functionality - This line is not configured for alarm monitoring • Armed - Actively monitoring for intrusions (any sensor trigger will raise an alarm) • Disarmed - Temporarily disabled (sensor triggers will be ignored) |
| `enableAC` | Boolean | Integrate with Access control |  | ✓ | When enabled, this alarm line will work together with door access control: • Automatically disarms when authorized person enters • Re-arms after the door is closed • Useful for motion detectors near controlled doors |
| `enableDC` | Boolean | Include Door contact |  | ✓ | Monitor the door's open/closed status as part of this alarm: • When armed, an open door will trigger the alarm • Useful for securing doors outside business hours • Works with magnetic door contacts |
| `enabled` | Boolean | Enabled |  | ✓ | Master switch for this alarm line: • ON - The sensor is active and can trigger alarms • OFF - The sensor is completely disabled Note: Even when enabled, you still need to ARM the line for it to trigger alarms |
| `siren_state` | Boolean | *from controller_id.siren_state* |  | - | Shows whether the alarm siren is currently sounding: • ON - Siren is active (loud alarm sound) • OFF - Siren is silent The siren automatically activates when an armed sensor is triggered |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | The RFID controller device that monitors this alarm sensor. Each controller can manage multiple alarm lines and is usually installed in a secure location. |
| `control_output` | Integer | Control Output |  | ✓ | Technical field: The output number used to arm/disarm this line remotely |
| `door_id` | Many2one → \`hr.rfid.door\` | Door |  | ✓ | Link this alarm to a specific door for integrated security: • The alarm can automatically arm/disarm based on door access • Door events and alarm events will be connected • Useful for motion sensors protecting door areas |
| `user_event_count` | Integer | User Event Count |  | - | Number of alarm events triggered by user actions (e.g., motion detected, door opened while armed) |
| `system_event_count` | Integer | System Event Count |  | - | Number of technical events for this alarm line (e.g., sensor faults, communication errors, arm/disarm actions) |
| `alarm_group_id` | Many2one → \`hr.rfid.ctrl.alarm.group\` | Alarm Group |  | ✓ | Assign this alarm to a group for easier management: • Arm/disarm multiple alarms at once • Organize alarms by building area or security zone • Create hierarchical alarm structures (e.g., Floor > Room > Sensor) |

#### Notable methods

- **`_compute_states(self)`** - decorators: `@api.depends`
- **`_compute_armed(self)`** - decorators: `@api.depends`
- **`return_action_to_open(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`disarm(self)`** - decorators: -
- **`arm(self)`** - decorators: -
- **`siren_off(self)`** - decorators: -
  - effects: `sudo`
- **`siren_on(self)`** - decorators: -
  - effects: `sudo`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``

### `hr.rfid.ctrl.alarm.group` <a id='model-hr-rfid-ctrl-alarm-group'></a>
Python class `HrRfidCtrlAlarmGroup` in `models/hr_rfid_ctrl_alarm_group.py:5`.  Model.  Inherits: `mail.thread`, `balloon.mixin`, `hr.rfid.command.right.mixin`.  Description: *Alarm system groups*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Enter a descriptive name for this alarm group (e.g., 'First Floor Alarms', 'Warehouse Security', 'Office Area'). Groups help you manage multiple alarms together. |
| `color` | Integer | Color Index |  | ✓ | Choose a color to visually distinguish this group in the hierarchy view. This helps you quickly identify different security zones or areas. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company that owns this alarm group. Used in multi-company setups to separate alarm management by organization. |
| `state` | Selection | State |  | ✓ | Overall security status of all alarms in this group: • No Alarm functionality - No active alarms in this group • Armed - All alarms are armed and monitoring • Disarmed - All alarms are disarmed • Partially armed - Some alarms are armed, others are disarmed |
| `parent_id` | Many2one → \`hr.rfid.ctrl.alarm.group\` | Parent |  | ✓ | Parent group for creating hierarchical alarm structures. For example: • Building → Floor → Room • Campus → Building → Department This allows you to arm/disarm entire areas at once. |
| `child_ids` | One2many → \`hr.rfid.ctrl.alarm.group\` | Child |  | ✓ | Sub-groups under this group. When you arm/disarm this group, all child groups will also be armed/disarmed. Useful for managing large facilities with multiple security zones. |
| `alarm_line_ids` | One2many → \`hr.rfid.ctrl.alarm\` | Alarm Line | ✓ | ✓ | Individual alarm sensors that belong to this group. You can: • Add multiple sensors from different controllers • Arm/disarm all sensors at once • Monitor the combined status of all sensors Example: Group all window sensors in 'Perimeter Security' |

#### Notable methods

- **`create_child(self)`** - decorators: -
- **`open_alarm_line_list_action(self)`** - decorators: -
- **`_compute_states(self)`** - decorators: `@api.depends`
- **`disarm(self)`** - decorators: -
- **`arm(self)`** - decorators: -

### `hr.rfid.ctrl.emergency.group` <a id='model-hr-rfid-ctrl-emergency-group'></a>
Python class `EmergencyGroup` in `models/hr_rfid_ctrl_emergency_group.py:9`.  Model.  Inherits: `mail.thread`, `balloon.mixin`, `hr.rfid.command.right.mixin`.  Description: *Emergency signal distribution group*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | ✓ | Name of the emergency group (e.g., 'Emergency Floor 1', 'Building A Emergency'). This helps identify which area or set of controllers this group manages. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns this emergency group. Used to separate emergency groups between different companies in a multi-company setup. |
| `controller_ids` | One2many → \`hr.rfid.ctrl\` | Controller |  | ✓ | List of controllers that belong to this emergency group. When emergency mode is activated, all controllers in this group will switch to emergency state together. |
| `state` | Selection | State |  | - | Current state of the emergency group: • Normal: All controllers operating normally • Emergency: Emergency mode activated - doors may unlock or follow special rules |
| `can_switch_on` | Boolean | Can Switch On |  | - | Computed from the controllers of the group: one is not in emergency, or has not confirmed it yet. |
| `can_switch_off` | Boolean | Can Switch Off |  | - | Computed from the controllers of the group: one is in emergency, or has not confirmed that it ended. |

#### Notable methods

- **`_compute_state(self)`** - decorators: `@api.depends`
- **`_compute_can_switch(self)`** - decorators: `@api.depends`
- **`emergency_on(self)`** - decorators: -
- **`emergency_off(self)`** - decorators: -

### `hr.rfid.ctrl.io.table.row` <a id='model-hr-rfid-ctrl-io-table-row'></a>
Python class `HrRfidCtrlIoTableRow` in `models/hr_rfid_ctrl_iotable.py:7`.  TransientModel (wizard).  Description: *Controller IO Table row*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_number` | Selection | Event Number | ✓ | ✓ | What the outs are set to when this event occurs |
| `out8` | Integer | Out8 | ✓ | ✓ | Output #8 setting for this event (0-99). Bound to a relay / output by the controller's wiring. |
| `out7` | Integer | Out7 | ✓ | ✓ | Output #7 setting for this event (0-99). |
| `out6` | Integer | Out6 | ✓ | ✓ | Output #6 setting for this event (0-99). |
| `out5` | Integer | Out5 | ✓ | ✓ | Output #5 setting for this event (0-99). |
| `out4` | Integer | Out4 | ✓ | ✓ | Output #4 setting for this event (0-99). |
| `out3` | Integer | Out3 | ✓ | ✓ | Output #3 setting for this event (0-99). |
| `out2` | Integer | Out2 | ✓ | ✓ | Output #2 setting for this event (0-99). |
| `out1` | Integer | Out1 | ✓ | ✓ | Output #1 setting for this event (0-99). |

### `hr.rfid.ctrl.io.table.wiz` <a id='model-hr-rfid-ctrl-io-table-wiz'></a>
Python class `HrRfidCtrlIoTableWiz` in `models/hr_rfid_ctrl_iotable.py:85`.  TransientModel (wizard).  Description: *Controller IO Table Wizard*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | Controller being edited. Set automatically from the active record when the wizard opens. |
| `io_row_ids` | Many2many → \`hr.rfid.ctrl.io.table.row\` | IO Table |  | ✓ | One row per event code (Duress, Card OK, etc.) with the values written to each of the 8 outputs when that event fires. |
| `outs` | Integer | Outs |  | ✓ | Number of output columns shown in the table (4 for relay controllers, otherwise inherited from the controller's hardware capabilities). |
| `keeps_alarm_state` | Boolean | Shows Alarm Lines |  | - | Set when the controller keeps in this table which of its alarm lines are on: of the rows "On Delay" and "Off Delay" only the delays are then saved. |
| `switches_alarm_lines` | Boolean | Switches Alarm Lines |  | - | Set when the alarm lines of the controller are switched on and off only in this table, with Out8 of the row "On Delay". |
| `alarm_lines_shown` | Integer | Alarm Lines When Opened |  | ✓ | Out8 of the row "On Delay" when the table was opened. The alarm lines are switched only if it is changed; otherwise they stay as they are on the controller. |

#### Notable methods

- **`_compute_keeps_alarm_state(self)`** - decorators: `@api.depends`
- **`load_system_defaults(self)`** - decorators: -
  - effects: `sudo`
- **`save_table(self)`** - decorators: -
  - effects: `raise:ValidationError`

### `hr.rfid.reader` <a id='model-hr-rfid-reader'></a>
Python class `HrRfidReader` in `models/hr_rfid_ctrl_reader.py:6`.  Model.  Inherits: `mail.thread`.  Description: *Reader*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Reader name |  | ✓ | Give this reader a descriptive name to easily identify it. For example: "Main Entrance Reader" or "Server Room Exit". |
| `number` | Integer | Number |  | ✓ | The physical reader number on the controller device (1-4). This corresponds to the terminal connection on the controller hardware. |
| `reader_type` | Selection | Reader type | ✓ | ✓ | Defines the direction of access: • In: Entry reader - used when entering an area • Out: Exit reader - used when leaving an area This affects access logs and presence tracking. |
| `mode` | Selection | Reader mode | ✓ | ✓ | Defines the authentication method required: • Card Only: Just scan your RFID card • Card and Pin: Scan card then enter PIN code • Card and Workcode: Scan card then enter work/project code • Card or Pin: Either scan card OR enter PIN (flexible) Note: Once set, Unknown mode cannot be selected again. |
| `schedule_setting` | Char | Reader schedule setting |  | ✓ | How the reader works by a time schedule, as the controller reported it: the mode it switches to and the number of the schedule. It is set on the controller itself and is kept when the reader mode is changed here. |
| `mode_waits_to_be_sent` | Boolean | Mode waits to be sent |  | ✓ | The reader mode was changed here before the controller reported its reader schedule setting. The mode is sent as soon as the controller reports it, so that the schedule set on the controller is kept. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller |  | ✓ | The access control device that manages this reader. Controllers handle communication between readers and the system. |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module |  | - | The network module (webstack) that connects this reader's controller to the system. This is automatically determined by the controller. |
| `barcode_webstack_id` | Many2one → \`hr.rfid.webstack\` | Barcode module |  | ✓ | The module whose barcode reader this is. Such a reader is not wired to a controller: it is the reader port of the module itself, and it is created when the module first tells about it: with a scan, when it connects, or when its settings are read. Number 1 is the entry reader, number 2 the exit reader. Set by the system only: it says whose scans the reader brings. |
| `user_event_ids` | One2many → \`hr.rfid.event.user\` | Events |  | ✓ | History of all access events (card scans, entries, exits) that occurred at this reader. Useful for auditing and troubleshooting. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors |  | ✓ | Select which doors this reader can control. When access is granted, these doors will be unlocked. A reader can control multiple doors (e.g., main door + emergency exit). |
| `door_id` | Many2one → \`hr.rfid.door\` | Door |  | - | The primary door controlled by this reader. This field is shown when the reader controls exactly one door. |
| `door_count` | Integer | Door Count |  | - | Number of doors controlled by this reader. |
| `user_event_count` | Integer | Event Count |  | - | Total number of access events recorded by this reader. |

#### Notable methods

- **`_compute_counts(self)`** - decorators: `@api.depends`
- **`_compute_reader_name(self)`** - decorators: `@api.depends`
- **`_compute_reader_door(self)`** - decorators: `@api.depends`
- **`_bc_refuse_added_by_hand(self, readers)`** - decorators: `@api.model`
  - No barcode reader among those of a record somebody has just added.
  - effects: `raise:AccessError`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
- **`unlink(self)`** - decorators: -
  - super-split (super `unlink`): pre=`sudo` · post=-
  - effects: `sudo`
- **`button_door_list(self)`** - decorators: -
  - effects: `i18n`
- **`button_event_list(self)`** - decorators: -
  - effects: `i18n`

### `hr.rfid.ctrl.th` <a id='model-hr-rfid-ctrl-th'></a>
Python class `CtrlTemperatureAndHumidity` in `models/hr_rfid_ctrl_th.py:9`.  Model.  Inherits: `mail.thread`.  Description: *Temperature and Humidity Sensor*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `active` | Boolean | Active |  | ✓ | When unchecked, this sensor will be hidden and stop recording data. You can reactivate it later without losing historical data. |
| `name` | Char | Sensor Name | ✓ | ✓ | Give this sensor a descriptive name (e.g., "Server Room Temperature", "Warehouse Humidity"). This name will appear in reports and alerts. |
| `uid` | Char | Serial Number |  | ✓ | The unique serial number of this temperature/humidity sensor. This is set by the manufacturer and cannot be changed. |
| `internal_number` | Char | Internal ID |  | ✓ | The internal identification number assigned by the controller. This is used for communication between the sensor and controller. |
| `temperature` | Float | Current Temperature |  | ✓ | The most recent temperature reading from this sensor (in Celsius). This value updates automatically when the sensor sends new data. |
| `humidity` | Float | Current Humidity |  | ✓ | The most recent humidity reading from this sensor (as a percentage). This value updates automatically when the sensor sends new data. |
| `sensor_number` | Integer | Sensor Number | ✓ | ✓ | The position number of this sensor in the controller's sensor list. This is automatically assigned and cannot be changed. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller | ✓ | ✓ | The RFID controller that manages this temperature/humidity sensor. Each sensor must be connected to a controller to function. |
| `door_id` | Many2one → \`hr.rfid.door\` | Associated Door |  | ✓ | Link this sensor to a specific door to monitor its environmental conditions. This is useful for server rooms or sensitive areas. |
| `th_log_ids` | One2many → \`hr.rfid.ctrl.th.log\` | Sensor Logs |  | ✓ | Historical temperature and humidity readings from this sensor. Use the "View Logs" button to see detailed history and trends. |
| `log_every_read` | Boolean | Log All Readings |  | ✓ | Check this box to save every reading from the sensor, even if values haven't changed. Leave unchecked to save storage space by only recording when temperature or humidity changes. Enable this for critical areas requiring complete audit trails. |

#### Notable methods

- **`button_log(self)`** - decorators: -
  - effects: `i18n`
  - touches: `ir.actions.act_window`
- **`create_d1_temperature_cmd(self)`** - decorators: `@api.private`
  - touches: `hr.rfid.command`
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=`sudo` · post=-
  - effects: `sudo`
  - touches: `hr.rfid.ctrl.th.log`
- **`write_log(self, timestamp, values)`** - decorators: -
  - effects: `sudo`, `with_context`
  - touches: `hr.rfid.ctrl.th.log`

### `hr.rfid.ctrl.th.log` <a id='model-hr-rfid-ctrl-th-log'></a>
Python class `CtrlTemperatureAndHumidityLog` in `models/hr_rfid_ctrl_th_log.py:4`.  Model.  Description: *Temperature and Humidity Reading History*.  Default order: `event_time desc, id`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `temperature` | Float | Temperature (°C) |  | ✓ | The temperature reading at this point in time (in Celsius). These historical values help identify patterns and anomalies. |
| `humidity` | Float | Humidity (%) |  | ✓ | The humidity reading at this point in time (as a percentage). Track changes over time to ensure optimal environmental conditions. |
| `th_id` | Many2one → \`hr.rfid.ctrl.th\` | Sensor | ✓ | ✓ | The temperature/humidity sensor that recorded this reading. Each log entry is linked to its source sensor for tracking. |
| `event_time` | Datetime | Reading Time |  | ✓ | The exact date and time when this temperature/humidity reading was taken. Use this to analyze environmental conditions over specific time periods. |

### `hr.rfid.time.schedule` <a id='model-hr-rfid-time-schedule'></a>
Python class `HrRfidTimeSchedule` in `models/hr_rfid_ctrl_time_schedule.py:25`.  Model.  Inherits: `mail.thread`.  Description: *Time Schedule*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Give this time schedule a descriptive name that helps identify when it's used. For example: "Regular Working Hours", "Night Shift", "Weekend Access", etc. |
| `number` | Integer | TS Number | ✓ | ✓ | System-assigned time schedule number (0-15). TS 0 is reserved for "Not using TS" which means no time restrictions. Each controller can store up to 16 time schedules. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company this time schedule belongs to. Time schedules are company-specific and cannot be shared between companies. |
| `use_holidays` | Boolean | Own Hours on Public Holidays |  | ✓ | On a public holiday of the company the hours of the Holiday row apply instead of those of the weekday; a Holiday row without hours lets nobody in on these days. When it is off, a public holiday is a day like any other. |
| `holiday_row_is_empty` | Boolean | Holiday Row Is Empty |  | - | The Holiday row of this schedule has no hours. |
| `public_holidays_count` | Integer | Public Holidays |  | - | Number of public holidays the company has in the coming year, counted from its list of public holidays. The nearest 32 are kept in the controllers. |
| `controllers_without_holidays` | Char | Controllers Without Holidays |  | - | The controllers of this schedule that do not keep the public holidays (iCON50): its hours on these days do not apply there. |
| `controllers_that_did_not_take_it` | Char | Controllers That Did Not Take It |  | - | Computed from the controllers of this schedule: those that did not get the public holidays or one of their time schedules. Everything is sent to them again once a day. |
| `is_empty` | Boolean | Is Empty |  | - | Indicates whether this time schedule has any active time periods defined. Empty time schedules block all access when assigned to doors. |
| `ts_data` | Char | Ts Data |  | ✓ | Internal representation of the time schedule data in hexadecimal format. Contains a 7x24 grid plus holiday settings. Do not modify directly - use the Details button to edit time periods through the wizard. |
| `access_group_door_ids` | One2many → \`hr.rfid.access.group.door.rel\` | Access Group/Door Combinations |  | ✓ | Shows all doors and access groups that use this time schedule. This helps you understand which areas and employee groups are affected by changes to this schedule. |
| `controller_ids` | Many2many → \`hr.rfid.ctrl\` | Controller |  | ✓ | RFID controllers that have this time schedule programmed. The schedule is automatically synchronized to controllers when doors using this schedule are configured. |

#### Notable methods

- **`_compute_is_empty(self)`** - decorators: `@api.depends`
- **`_compute_public_holidays_count(self)`** - decorators: `@api.depends`
- **`_compute_controllers_without_holidays(self)`** - decorators: `@api.depends`
- **`_compute_controllers_that_did_not_take_it(self)`** - decorators: `@api.depends`
  - effects: `sudo`
- **`_public_holidays(self, company, day=None)`** - decorators: `@api.model`
  - The public holidays of a company: from yesterday to a year ahead, or only whether ``day`` is one.
  - effects: `sudo`
  - touches: `resource.calendar.leaves`
- **`action_public_holidays(self)`** - decorators: -
  - The list the company keeps its public holidays in.
  - touches: `ir.actions.act_window`
- **`reset_ts_data(self)`** - decorators: -
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - effects: `raise:ValidationError`
- **`_default_for_company(self, company=None)`** - decorators: `@api.model`
  - The working time to offer, from the right company.
  - effects: `raise:UserError`
- **`set_company_ts(self)`** - decorators: `@api.model`
  - effects: `sudo`
  - touches: `hr.rfid.time.schedule`, `res.company`

### `hr.rfid.ctrl.ts.line` <a id='model-hr-rfid-ctrl-ts-line'></a>
Python class `HrRfidTimeScheduleWizDayLine` in `models/hr_rfid_ctrl_time_schedule.py:323`.  TransientModel (wizard).  Description: *Time Schedule line Wizard*.  Default order: `day`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `display_name` | Char | Display Name |  | - | Display name showing the day and interval number for easy identification. |
| `begin` | Float | Begin |  | ✓ | Start time for this access period. Enter in 24-hour format (e.g., 8.5 for 8:30 AM, 17.25 for 5:15 PM). Leave at 0:00 if this interval is not used. |
| `end` | Float | End |  | ✓ | End time for this access period. Enter in 24-hour format (e.g., 17.5 for 5:30 PM, 23.75 for 11:45 PM). Must be after the begin time. Set to 0:00 to disable this interval. |
| `number` | Integer | Number |  | ✓ | Interval number (1-4). Each day can have up to 4 separate access periods. For example: Interval 1 for morning (8:00-12:00), Interval 2 for afternoon (13:00-17:00). |
| `day_number` | Integer | Day Number |  | ✓ | Internal day number (0-7) used for data processing. |
| `day` | Selection | Day |  | ✓ | Day of the week or Holiday. The hours of the Holiday row apply on the public holidays of the company instead of those of the weekday, when the schedule has its own hours on public holidays. |
| `week_id` | Many2one → \`hr.rfid.ctrl.ts.week.wiz\` | Week |  | ✓ | Reference to the parent time schedule week wizard. |

#### Notable methods

- **`_check_description(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_compute_display_name(self)`** - decorators: `@api.depends`
- **`_get_float_to_str(self, f)`** - decorators: `@api.model`
- **`get_interval_str(self)`** - decorators: -
- **`get_set_str(self)`** - decorators: -

### `hr.rfid.ctrl.ts.week.wiz` <a id='model-hr-rfid-ctrl-ts-week-wiz'></a>
Python class `HrRfidTimeScheduleWizWeek` in `models/hr_rfid_ctrl_time_schedule.py:405`.  TransientModel (wizard).  Description: *Time Schedule Week Wizard*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `ts_id` | Many2one → \`hr.rfid.time.schedule\` | Time Schedule |  | ✓ | The time schedule being edited. This wizard allows you to configure when access is allowed for each day of the week and holidays. |
| `interval_ids` | One2many → \`hr.rfid.ctrl.ts.line\` | Interval |  | ✓ | Define up to 4 time periods per day when access is allowed. The schedule works as a 7x24 grid: 7 days plus holidays, with up to 4 intervals each day. Outside these periods, access will be denied. Leave intervals at 0:00 - 0:00 to skip them. |

#### Notable methods

- **`_default_interval_ids(self)`** - decorators: `@api.model`
  - touches: `hr.rfid.ctrl.ts.line`, `hr.rfid.time.schedule`
- **`_check_interval_ids(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`save_ts(self)`** - decorators: -
  - effects: `sudo`

### `resource.calendar.leaves` <a id='model-resource-calendar-leaves'></a>
Python class `ResourceCalendarLeaves` in `models/hr_rfid_ctrl_time_schedule.py:469`.  Model.  Inherits: `resource.calendar.leaves`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.door` <a id='model-hr-rfid-door'></a>
Python class `HrRfidDoor` in `models/hr_rfid_door.py:14`.  Model.  Inherits: `mail.thread`, `balloon.mixin`, `hr.rfid.command.right.mixin`.  Description: *Door*.  Default order: `controller_id,number`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Enter a descriptive name for this door (e.g. "Main Entrance", "Server Room", "Warehouse Gate"). This name will be used throughout the system to identify this door. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company that owns or manages this door. This is automatically determined from the webstack module. |
| `number` | Integer | Number | ✓ | ✓ | The door number as configured in the physical controller (1-4). This must match the door number set on the controller hardware. |
| `card_type` | Many2one → \`hr.rfid.card.type\` | Card type |  | ✓ | Select which type of RFID cards can open this door (e.g. Employee cards, Visitor badges). Only cards matching this type will be granted access, even if they are in an access group. |
| `apb_mode` | Boolean | APB Mode |  | ✓ | Enable Anti-Passback (APB) mode to prevent card sharing. When active, a person must exit through the same door before they can enter again. This helps prevent unauthorized access by sharing cards. |
| `anti_passback_offered` | Boolean | Anti Passback Offered |  | - | The controller of the door can refuse a second entry without an exit. Computed from the type of the controller, not stored. A hotel controller cannot. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller |  | ✓ | The physical RFID controller device that manages this door. This is set automatically when the door is created by the controller. |
| `hotel_readers` | Integer | *from controller_id.hotel_readers* |  | - | Number of hotel-mode readers connected to the controller. Used for hotel room management features. |
| `access_group_ids` | One2many → \`hr.rfid.access.group.door.rel\` | Door Access Groups |  | ✓ | Access groups that include this door. Members of these groups will have access to this door according to their time schedules. You can add this door to multiple access groups. |
| `reader_ids` | Many2many → \`hr.rfid.reader\` | Readers |  | ✓ | RFID card readers that control this door. Typically includes one reader on each side of the door (entry/exit). Cards presented to these readers will unlock this door if authorized. |
| `card_rel_ids` | One2many → \`hr.rfid.card.door.rel\` | Cards |  | ✓ | All RFID cards that currently have access to this door. This list is automatically managed based on access groups and shows which cards can unlock this door. |
| `zone_ids` | Many2many → \`hr.rfid.zone\` | Zones |  | ✓ | Security zones that include this door. Zones are used to group doors by area (e.g. "Production Floor", "Office Area") for reporting and access control purposes. |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module |  | - | The webstack module that connects this door's controller to the system. This manages the network communication with the physical hardware. |
| `lock_time` | Integer | Lock Time |  | - | How long the door stays unlocked after a valid card is presented (in seconds). Common values: 3-5 seconds for normal doors, 10-15 seconds for disabled access. Set to 0 for permanent unlock (not recommended). |
| `lock_state` | Boolean | Lock State |  | - | Current state of the door lock. When checked, the door is unlocked. When unchecked, the door is locked. You can manually change this to remotely lock/unlock the door. |
| `lock_output` | Integer | Lock Output |  | - | The physical output number on the controller that controls this door's lock mechanism. This is configured automatically based on the door and reader setup. |
| `alarm_line_ids` | One2many → \`hr.rfid.ctrl.alarm\` | Alarm Lines |  | ✓ | Alarm sensors connected to this door (e.g. door forced open sensor, door held open sensor). These trigger security alerts when activated. |
| `alarm_state` | Selection | Alarm State |  | - | Current alarm status of this door. Armed: alarms are active and will trigger alerts. Disarmed: alarms are disabled. No Alarm: this door has no alarm sensors installed. |
| `siren_state` | Boolean | Siren State |  | - | Indicates if the alarm siren is currently active. When checked, the siren is sounding. This is controlled at the controller level. |
| `emergency_state` | Selection | Emergency State |  | - | Emergency unlock status. Off: normal operation. Soft: doors unlocked via software command. Hard: doors unlocked by physical emergency button. In emergency state, all doors remain open for evacuation. |
| `th_id` | One2many → \`hr.rfid.ctrl.th\` | Temperature/Humidity Sensor |  | ✓ | Temperature and humidity sensor associated with this door. Used for environmental monitoring of sensitive areas. |
| `temperature` | Float | Temperature |  | - | Current temperature reading from the door's environmental sensor (in Celsius). Useful for monitoring server rooms or storage areas. |
| `humidity` | Float | Humidity |  | - | Current humidity reading from the door's environmental sensor (percentage). Important for climate-controlled areas. |
| `hb_dnd` | Boolean | DND button pressed |  | - | Do Not Disturb status for hotel mode. When checked, indicates the room occupant does not want to be disturbed. Staff cards may override this setting. |
| `hb_clean` | Boolean | Clean button pressed |  | - | Room cleaning request for hotel mode. When checked, indicates the room occupant has requested cleaning service. |
| `hb_card_present` | Boolean | Present card in reader |  | - | Hotel mode indicator showing if a card is currently inserted in the room's energy-saving card reader. Often used to control room electricity. |
| `access_group_count` | Integer | Access Group Count |  | - | Number of access groups that include this door. Click to see all access groups. |
| `reader_count` | Integer | Reader Count |  | - | Number of card readers connected to this door. Typically 2 (one for entry, one for exit). |
| `card_count` | Integer | Card Count |  | - | Total number of RFID cards that have access to this door. Click to see all authorized cards. |
| `zone_count` | Integer | Zone Count |  | - | Number of security zones this door belongs to. Click to see all zones. |
| `alarm_lines_count` | Integer | Alarm Lines Count |  | - | Number of alarm sensors connected to this door. Click to view alarm configuration. |
| `user_event_count` | Integer | User Event Count |  | - | Total number of user access events (card swipes, entries, exits) for this door. Click to view event history. |
| `system_event_count` | Integer | System Event Count |  | - | Total number of system events (alarms, errors, configuration changes) for this door. Click to view system logs. |

#### Notable methods

- **`compute_company_id(self)`** - decorators: `@api.depends`
- **`_compute_counts(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.event.system`, `hr.rfid.event.user`, `hr.rfid.zone`
- **`_compute_hotel_buttons(self)`** - decorators: `@api.depends`
- **`_compute_alarm_state(self)`** - decorators: `@api.depends`
- **`_compute_lock_time(self)`** - decorators: `@api.depends`
- **`_compute_lock_output(self)`** - decorators: `@api.depends`
- **`_compute_lock_status(self)`** - decorators: `@api.depends`
- **`get_cards(self, access_groups=None, all=True)`** - decorators: -
  - Returns a list of tuples (card, time_schedule) for which the card potentially has access to this door
  - touches: `hr.rfid.access.group.door.rel`
- **`_command_of(self, result)`** - decorators: `@api.model`
  - The command an output change made, or nothing.
- **`_why_it_failed(self, command)`** - decorators: `@api.model`
  - The reason a command Odoo handed over itself is already closed as failed, or nothing: a module Odoo reaches answers before the button is done.
- **`_may_have_moved(self, command)`** - decorators: `@api.model`
  - Whether it is not known if the controller did what it was told.
- **`_surely_not_done(self, command)`** - decorators: `@api.model`
  - Whether the command has failed and changed nothing.
- **`_who_can_put_it_right(self)`** - decorators: `@api.model`
  - A guard opens doors but sees neither the commands nor the modules.
- **`_may_read_the_commands(self)`** - decorators: `@api.model`
  - effects: `sudo`
  - touches: `hr.rfid.command`
- **`_what_failed(self, named_commands)`** - decorators: `@api.model`
  - What the person is told about the commands that have already failed.
- **`_tell_what_is_not_done(self, named_commands)`** - decorators: `@api.model`
  - What has failed and what still waits, as a message on the screen of the person: saving the switch of a form has no answer of its own.
- **`_what_waits(self, named_commands)`** - decorators: `@api.model`
  - The same about the commands that wait for the module to get in touch.
- **`_links_to(self, command)`** - decorators: `@api.model`
  - The link to a command, for a person who may open it.
- **`open_door(self)`** - decorators: -
  - effects: `with_context`
- **`close_door(self)`** - decorators: -
  - effects: `with_context`
- *10 more not listed*

### `hr.rfid.door.open.close.wiz` <a id='model-hr-rfid-door-open-close-wiz'></a>
Python class `HrRfidDoorOpenCloseWiz` in `models/hr_rfid_door.py:811`.  TransientModel (wizard).  Inherits: `balloon.mixin`.  Description: *Open or close door*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `doors` | Many2many → \`hr.rfid.door\` | Doors to open/close | ✓ | ✓ | The doors that will be opened or closed. You can select multiple doors to control them simultaneously. |
| `time` | Integer | Time | ✓ | ✓ | Duration in seconds for the door action. For opening: how long the door stays unlocked before automatically locking again. Common values are 3-5 seconds for normal access, 10-15 seconds for disabled access. Set to 0 to keep the door permanently open/closed (use with caution). |

#### Notable methods

- **`open_doors(self)`** - decorators: -
- **`close_doors(self)`** - decorators: -

### `hr.rfid.card.door.rel` <a id='model-hr-rfid-card-door-rel'></a>
Python class `HrRfidCardDoorRel` in `models/hr_rfid_door.py:898`.  Model.  Description: *Card and door relation model*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `card_id` | Many2one → \`hr.rfid.card\` | Card | ✓ | ✓ | The RFID card that has access to this door. This relationship is automatically managed by the system. |
| `door_id` | Many2one → \`hr.rfid.door\` | Door | ✓ | ✓ | The door that this card can access. When the card is presented to this door's readers, access will be granted according to the time schedule. |
| `time_schedule_id` | Many2one → \`hr.rfid.time.schedule\` | Time Schedule | ✓ | ✓ | Defines when this card can access this door. For example, "Business Hours" might allow access Monday-Friday 8AM-6PM, while "24/7" allows access at all times. |
| `alarm_right` | Boolean | Alarm Rights | ✓ | ✓ | When enabled, this card can arm/disarm the alarm system for this door. Typically given to security personnel or managers who need to control the alarm system. |

#### Notable methods

- **`get_ts_code_string(self)`** - decorators: -
  - The card's schedule for each of the controller's four readers.
- **`update_card_rels(self, card_id, access_group=None)`** - decorators: `@api.model`
  - Checks all card-door relations and updates them :param card_id: Card for which the relations to be checked :param access_group: Which access groups to go through when searching for the doors. If None…
- **`update_door_rels(self, door_id, access_group=None)`** - decorators: `@api.model`
  - Checks all card-door relations and updates them :param door_id: Door for which the relations to be checked :param access_group: Which access groups to go through when searching for the cards. If None…
- **`reload_door_rels(self, door_id)`** - decorators: `@api.model`
- **`check_relevance_slow(self, card_id, door_id, ts_id=None)`** - decorators: `@api.model`
  - Check if card has access to door. If it does, create relation or do nothing if it exists, and if not remove relation or do nothing if it does not exist. :param card_id: Recordset containing a single…
  - effects: `create`, `raise:ValidationError`
- **`check_relevance_fast(self, card_id, door_id, ts_id=None, alarm_right=False)`** - decorators: `@api.model`
  - Check if card is compatible with the door. If it is, create relation or do nothing if it exists, and if not remove relation or do nothing if it does not exist. :param card_id: Recordset containing a…
  - effects: `create`
- **`create_rel(self, card_id, door_id, ts_id=None, alarm_right=False)`** - decorators: `@api.model`
  - effects: `create`, `raise:ValidationError`
- **`check_rel_relevance(self)`** - decorators: -
- **`time_schedule_changed(self, new_ts)`** - decorators: -
- **`pin_code_changed(self)`** - decorators: `@api.private`
- **`card_number_changed(self, old_number)`** - decorators: `@api.private`
- **`reload_add_card_command(self)`** - decorators: `@api.private`
- **`_check_compat_n_rdy(self, card_id, door_id)`** - decorators: `@api.model`
- **`_door_constrains(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_check_shared_module_card_collision(self)`** - decorators: `@api.constrains`
  - On a module shared between companies the controller stores bare card numbers with no company attached, so two granted cards carrying the same number would make events impossible to attribute. Block…
  - effects: `raise:ValidationError`, `sudo`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - touches: `hr.rfid.card.door.rel`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self, create_cmd=True)`** - decorators: -
  - calls `super() `unlink``

### `hr.rfid.event` <a id='model-hr-rfid-event'></a>
Python class `HRRFIDEvent` in `models/hr_rfid_event.py:4`.  AbstractModel.  Description: *Helper for RFID Events*.

#### Notable methods

- **`get_event_action_text(self)`** - decorators: -

### `hr.rfid.event.system` <a id='model-hr-rfid-event-system'></a>
Python class `HrRfidSystemEvent` in `models/hr_rfid_event_system.py:85`.  Model.  Inherits: `hr.rfid.event`, `mail.thread`.  Description: *RFID System Event*.  Default order: `timestamp desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | Auto-generated system event description combining event type and location |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module |  | ✓ | The RFID webstack module (network interface) where this system event occurred. Webstacks manage communication between controllers and the server. |
| `controller_id` | Many2one → \`hr.rfid.ctrl\` | Controller |  | ✓ | The RFID controller device that generated this system event. Controllers manage doors, readers, and alarms. |
| `door_id` | Many2one → \`hr.rfid.door\` | Door |  | ✓ | The specific door involved in this system event (e.g., forced open, overtime). May be empty for controller-wide events. |
| `alarm_line_id` | Many2one → \`hr.rfid.ctrl.alarm\` | Alarm line |  | ✓ | The alarm input/output line that triggered this event. Used for security sensors, fire alarms, and emergency systems. |
| `siren` | Boolean | Siren |  | ✓ | Indicates whether the siren/alarm is currently active. True = Siren ON (alarm condition), False = Siren OFF (normal state). |
| `timestamp` | Datetime | Timestamp | ✓ | ✓ | Exact date and time when this system event was detected. Critical for security audits and troubleshooting. |
| `occurrences` | Integer | Occurrences |  | ✓ | Count of how many times this identical event has occurred. System groups repeated events to reduce log clutter. |
| `last_occurrence` | Datetime | Last occurrence |  | ✓ | Date and time of the most recent occurrence when the same event happened multiple times. |
| `event_action` | Selection | Event Type |  | ✓ | Type of system event: • Power On: Controller started • Door Overtime: Door held open too long • Forced Door: Door opened without authorization • Fire/Emergency: Emergency alarm triggered • Exit Button: Manual door release • Temperature: Environmental monitoring • Wiring Error: Hardware malfunction • Unknown Card/Plate: Unregistered access attempt |
| `error_description` | Char | Description |  | ✓ | Detailed explanation of the error or event condition. Provides context for troubleshooting system issues. |
| `card_number` | Char | Card number from this event |  | ✓ | RFID card number that triggered this system event. Only populated for card-related errors (unknown card, etc.). |
| `waits_for_type` | Boolean | Waits For Type |  | ✓ | The report came before the controller said what type it is, and what it means depends on the type. It is read again when the controller answers. |
| `input_js` | Char | Input JSON |  | ✓ | Raw JSON data received from the controller. Contains technical details for debugging. Only stored when system debugging is enabled. |
| `is_card_event` | Boolean | Is Card Event |  | - | Indicates if this system event is related to an unknown/denied card, allowing card registration from the event. |

#### Notable methods

- **`_compute_is_card_event(self)`** - decorators: `@api.depends`
- **`_compute_sys_ev_name(self)`** - decorators: `@api.depends`
- **`_report_without_key(self, raw)`** - decorators: `@api.model`
  - A report as the module sent it, without the module's key.
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - effects: `create`, `with_context`
  - touches: `hr.rfid.event.system`
- **`zone_process_event(self)`** - decorators: -
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``

### `hr.rfid.event.sys.wiz` <a id='model-hr-rfid-event-sys-wiz'></a>
Python class `HrRfidSystemEventWizard` in `models/hr_rfid_event_system.py:396`.  TransientModel (wizard).  Description: *Add card to employee/contact*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `sys_ev_id` | Many2one → \`hr.rfid.event.system\` | System event | ✓ | ✓ | The system event containing the unknown card information to be registered. |
| `employee_id` | Many2one → \`hr.employee\` | Card owner (employee) |  | ✓ | Select the employee who will own this card. Choose either an employee OR a contact, not both. |
| `contact_id` | Many2one → \`res.partner\` | Card owner (contact) |  | ✓ | Select the external contact (visitor/contractor) who will own this card. Choose either a contact OR an employee, not both. |
| `card_number` | Char | Card Number |  | ✓ | The RFID card number extracted from the system event. This will be registered in the system. |
| `card_type` | Many2one → \`hr.rfid.card.type\` | Card type |  | ✓ | Select the card technology type (e.g., Mifare, EM, HID). Only doors configured for this card type will accept it. |
| `activate_on` | Datetime | Activate on |  | ✓ | Date and time when the card becomes active. Set to a future date for scheduled activation. |
| `deactivate_on` | Datetime | Deactivate on |  | ✓ | Optional expiration date for the card. Leave empty for permanent cards. Useful for temporary visitors or contractors. |
| `active` | Boolean | Active |  | ✓ | Enable this card immediately. Uncheck to create an inactive card that can be activated later. |
| `cloud_card` | Boolean | Cloud Card | ✓ | ✓ | Cloud cards are managed centrally by the server. They work with online controllers but not with standalone/external database controllers. |

#### Notable methods

- **`add_card(self)`** - decorators: -
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.card`

### `hr.rfid.event.user` <a id='model-hr-rfid-event-user'></a>
Python class `HrRfidUserEvent` in `models/hr_rfid_event_user.py:44`.  Model.  Inherits: `hr.rfid.event`, `mail.thread`.  Description: *RFID User Event*.  Default order: `event_time desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | Auto-generated event description combining person name, action, and location |
| `ctrl_addr` | Integer | Controller ID |  | ✓ | Unique identifier for the controller within its webstack network. Used for internal communication and device identification. |
| `workcode` | Char | Workcode (Raw) |  | ✓ | Raw workcode number received from the RFID reader. This appears when the workcode hasn't been configured in the system. Configure workcodes in Settings > RFID > Workcodes to see meaningful labels instead. |
| `workcode_id` | Many2one → \`hr.rfid.workcode\` | Workcode |  | ✓ | Associated workcode defining the type of work activity (e.g., start work, break, stop work). Used for time tracking and attendance management. |
| `employee_id` | Many2one → \`hr.employee\` | Employee |  | ✓ | The employee who triggered this access event. Automatically populated from the card assignment. |
| `contact_id` | Many2one → \`res.partner\` | Contact |  | ✓ | The external contact (visitor, contractor) who triggered this access event. Used for non-employee access tracking. |
| `department_id` | Many2one → \`hr.department\` | Department |  | ✓ | Department of the employee at the time of this event. It stays the same when the employee moves to another department later. |
| `door_id` | Many2one → \`hr.rfid.door\` | Door |  | ✓ | The access door where this event occurred. Represents the physical entry/exit point. |
| `reader_id` | Many2one → \`hr.rfid.reader\` | Reader | ✓ | ✓ | The RFID card reader device that captured this event. Can be an entry or exit reader. |
| `alarm_line_id` | Many2one → \`hr.rfid.ctrl.alarm\` | Alarm line |  | ✓ | The alarm input/output line involved in this event. Used for security zone arming/disarming operations. |
| `card_id` | Many2one → \`hr.rfid.card\` | Card |  | ✓ | The RFID card used to trigger this event. Links to the card's configuration and access rights. |
| `card_number` | Char | Card Number |  | - | The unique identification number of the RFID card used in this event. |
| `command_id` | Many2one → \`hr.rfid.command\` | Response |  | ✓ | System command sent in response to this event (e.g., open door, deny access). Used for audit trail. |
| `event_time` | Datetime | Timestamp | ✓ | ✓ | Exact date and time when the access event occurred at the reader. Used for attendance tracking and security logs. |
| `event_action` | Selection | Action | ✓ | ✓ | The type of access event: • Card Granted: Access allowed • Card Denied: Access blocked (invalid rights) • Card Denied T/S: Access blocked (outside time schedule) • Card Denied APB: Anti-passback violation • Card Denied Interlock: Another door of the controller was open • Zone Arm/Disarm: Security zone control • Card Insert/Eject: Card reader operations • Request Instructions: Cloud card verification |
| `company_id` | Many2one → \`res.company\` | Company |  | - | The company of the person. For a card nobody has, and for a contact of no company, the one that owns the door. |
| `is_denied` | Boolean | Denied |  | - | The person was refused: the door did not open, or the zone was not armed or disarmed. |
| `action_string` | Char | Action String |  | - | Human-readable description of the event action for display purposes. |
| `more_json` | Char | More info about event in JSON |  | ✓ | Additional technical details about the event in JSON format. Used for debugging and advanced analysis. |

#### Notable methods

- **`_compute_department_id(self)`** - decorators: `@api.depends`
  - The department the person was in on the day of the event.
- **`_compute_user_ev_name(self)`** - decorators: `@api.depends`
- **`_search_name_owner(self, who)`** - decorators: `@api.model`
  - Who the name starts with: the person, else the contact, else the door.
- **`_search_name_actions(self, operator, value)`** - decorators: `@api.model`
  - The actions whose label contains ``value``.
- **`_compute_company_id(self)`** - decorators: `@api.depends`
- **`_search_company_id(self, operator, value)`** - decorators: `@api.model`
- **`_compute_is_denied(self)`** - decorators: `@api.depends`
- **`_search_is_denied(self, operator, value)`** - decorators: `@api.model`
- **`_compute_user_ev_action_str(self)`** - decorators: `@api.depends`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - Create RFID events with duplicate prevention.
  - super-split (super `create`): pre=`log_info`, `log_warn` · post=`log_warn`, `with_context`
  - effects: `create`, `log_info`, `log_warn`, `with_context`
- **`zone_process_event(self)`** - decorators: -
- **`button_show_employee_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_show_contact_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_show_card_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_show_door_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_show_reader_events(self)`** - decorators: -
  - effects: `i18n`
- **`last_event(self, door_ids=None, partner_id=None, employee_id=None, event_action=None, domain=None, limit=1)`** - decorators: `@api.model`
  - Get last event for user

### `hr.rfid.notification` <a id='model-hr-rfid-notification'></a>
Python class `RFIDNotification` in `models/hr_rfid_notification.py:11`.  Model.  Description: *RFID Notification*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | - | Computed display label combining the event type and notification channel (e.g. 'Door Forced Open (Email)'). |
| `zone_id` | Many2one → \`hr.rfid.zone\` | Zone | ✓ | ✓ | The zone or area where this notification rule applies. When events occur in this zone, the notification will be triggered. |
| `company_id` | Many2one → \`res.company\` | Company | ✓ | - | Company that owns this notification. Automatically set based on the selected zone. |
| `notification_type` | Selection | Notification Type |  | ✓ | How to send the notification: • System Chat: Send instant message through Odoo's internal chat • Email: Send notification via email |
| `user_event` | Selection | User Event |  | ✓ | Select a user-related event that will trigger this notification. Examples: Access granted, Access denied, Card not found, etc. Leave empty if you want to trigger on system events instead. |
| `system_event` | Selection | System Event |  | ✓ | Select a system-related event that will trigger this notification. Examples: Controller offline, Door forced open, Emergency activated, etc. Leave empty if you want to trigger on user events instead. |
| `notify_followers` | Boolean | Notify Followers |  | ✓ | Send notifications to all users who follow this zone. This is useful for security teams or managers who need to monitor all activity in an area. |
| `notify_partner_ids` | Many2many → \`res.partner\` | Notify Partner |  | ✓ | Specific people to notify when this event occurs. You can add multiple recipients. Important: • For System Chat: Recipients must have an Odoo user account • For Email: Recipients must have an email address |

#### Notable methods

- **`get_notification_type_text(self)`** - decorators: -
- **`get_user_event_text(self)`** - decorators: -
- **`get_system_event_text(self)`** - decorators: -
- **`_default_name(self)`** - decorators: `@api.depends`
- **`make_message(self, event, partner_id)`** - decorators: -
- **`generate_recipients(self)`** - decorators: -
  - touches: `res.partner`
- **`process_event(self, event)`** - decorators: -
  - effects: `with_context`
- **`notify_by_discuss(self, recipients, msg)`** - decorators: -
- **`_tell_in_chat(self, partners, body, attachments=None)`** - decorators: `@api.model`
  - Post ``body`` from OdooBot in its private chat with each partner.
  - effects: `message_post`
  - touches: `discuss.channel`
- **`notify_by_email(self, recipients, subject, body)`** - decorators: -
- **`notify_by_sms(self, recipients, msg)`** - decorators: -
  - touches: `ir.model.data`
- **`check_recipients(self)`** - decorators: `@api.constrains`
  - effects: `raise:UserError`

### `hr.rfid.screen` <a id='model-hr-rfid-screen'></a>
Python class `HrRfidScreen` in `models/hr_rfid_screen.py:46`.  Model.  Description: *Screen Next to a Door*.  Default order: `webstack_id, number`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Where the screen is, in the words of the people who look after the site. |
| `active` | Boolean | Active |  | ✓ | An archived screen gets no messages from Odoo. |
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Module | ✓ | ✓ | The module the screen is connected to. It says by itself that it has a screen. |
| `company_id` | Many2one | *from webstack_id.company_id* |  | - | The company of the module. |
| `number` | Integer | Number | ✓ | ✓ | The number the module gives to the screen. |
| `reader_ids` | Many2many → \`hr.rfid.reader\` | Next to Readers |  | ✓ | The readers the screen stands next to. Only a card at one of them brings a message to the screen; without a reader it shows nothing from Odoo. |
| `text_max` | Integer | Longest Text (Bytes) |  | ✓ | The longest message the screen takes, as the module says. A Cyrillic or Greek letter takes two bytes. A longer message is not sent. |
| `alphabets` | Char | Alphabets |  | ✓ | The alphabets the screen can write, as the module names them. For information. |
| `announced` | Boolean | Connected |  | ✓ | The module says that the screen is there. When it stops saying so, the screen is missing: it gets no messages and keeps its settings. |
| `announced_at` | Datetime | Last Reported |  | ✓ | When the module last said that it has this screen. A module connected in real time says it only when it connects. |
| `late_by` | Integer | Last Card Came Late By (Seconds) |  | ✓ | How many seconds after its own time the last card reached Odoo, when that was too late for a message. Zero as soon as a card comes in time. |
| `why_empty` | Char | Why the Screen Is Empty |  | - | Why the last card brought nothing to the screen. Empty when it came in time. Computed from how late the last card came. |

#### Notable methods

- **`_compute_why_empty(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_check_readers_of_the_module(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_good_until(self, happened_at)`** - decorators: `@api.model`
  - The latest moment for a message about what happened then. A controller whose clock runs ahead does not keep the message longer.

### `hr.rfid.screen.message` <a id='model-hr-rfid-screen-message'></a>
Python class `HrRfidScreenMessage` in `models/hr_rfid_screen.py:244`.  Model.  Description: *Message on a Screen Next to a Door*.  Default order: `id desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `screen_id` | Many2one → \`hr.rfid.screen\` | Screen | ✓ | ✓ | The screen the message was meant for. |
| `kind` | Char | Kind | ✓ | ✓ | What the message was about, as named by the module that composed it. |
| `text` | Char | Text |  | ✓ | What the screen has to show. It is deleted as soon as the message has ended. |
| `show_s` | Integer | Seconds on the Screen |  | ✓ | For how long the message stands on the screen. |
| `lang` | Char | Language |  | ✓ | The language of the words the screen itself puts around the message. |
| `until` | Datetime | Until | ✓ | ✓ | The latest moment at which the message may come out on the screen. |
| `state` | Selection | State | ✓ | ✓ | What became of the message. Shown means that it stood on the screen long enough to be read. |
| `ended_at` | Datetime | Ended At |  | ✓ | When Odoo learned what became of the message. Empty while it is on its way. |

#### Notable methods

- **`_cron_end_unanswered(self)`** - decorators: `@api.model`
  - End the messages nobody told us about: one that never went out is too late, one that did has no answer.

### `hr.rfid.ctrl` <a id='model-hr-rfid-ctrl'></a>
Python class `HrRfidCtrlScreen` in `models/hr_rfid_screen.py:392`.  Model.  Inherits: `hr.rfid.ctrl`.

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - A controller moved to another module leaves the screens of the old one: a screen shows only what happens at its own module.
  - super-split (super `write`): pre=- · post=`with_context`
  - effects: `with_context`
  - touches: `hr.rfid.screen`

### `res.config.settings` <a id='model-res-config-settings'></a>
Python class `ResConfigSettings` in `models/hr_rfid_settings.py:4`.  TransientModel (wizard).  Inherits: `res.config.settings`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_lifetime` | Integer | Event life time |  | - | Number of days events are kept. Older ones are deleted every night. 0 or empty keeps all events. Default is 365 days (1 year). |
| `save_new_webstacks` | Boolean | Accept new Modules |  | ✓ | Allow the system to automatically register new hardware modules when they connect. Enable this when adding new controllers to your system. Disable for security after all modules are registered. Note: Does not support Multi-Company setups. |
| `save_webstack_communications` | Boolean | Debug JSON communication |  | ✓ | Save all communication between the system and hardware controllers to logs. Only enable this for troubleshooting hardware issues. It creates large log files and should be disabled during normal operation. |
| `module_hr_attendance_multi_rfid` | Boolean | Time & Attendance control |  | ✓ | Enable time tracking features using RFID cards. Employees can check in/out by scanning their cards at designated readers. |
| `module_hr_attendance_late` | Boolean | Time & Attendance additional calculations |  | ✓ | Add advanced attendance calculations like late arrivals, early departures, and overtime tracking to the basic time & attendance features. |
| `module_hr_rfid_vending` | Boolean | Vending Control |  | ✓ | Control vending machines with RFID cards. Allows employees to purchase items from vending machines using their access cards. |
| `module_hr_rfid_realtime_dashboard` | Boolean | Realtime Dashboards |  | ✓ | Display live dashboards showing current access activity, who's in each area, and real-time security monitoring. |
| `module_rfid_pms_base` | Boolean | PMS Base functionality |  | ✓ | Property Management System integration. Allows using RFID system for hotel room access and guest management. |
| `module_hr_rfid_andromeda_import` | Boolean | Andromeda Import |  | ✓ | Import data from Andromeda access control systems. Use this to migrate from an existing Andromeda installation. |

#### Notable methods

- **`get_values(self)`** - decorators: `@api.model`
  - calls `super() `get_values``
- **`set_values(self)`** - decorators: -
  - calls `super() `set_values``

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstack` in `models/hr_rfid_webstack.py:116`.  Model.  Inherits: `mail.activity.mixin`, `mail.thread`, `balloon.mixin`.  Description: *Module*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Enter a descriptive name to identify this module (e.g., "Main Building Module" or "Warehouse Gate Module"). This helps you manage multiple modules in your system. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Select which company this module belongs to. Controllers and access rights will be managed within this company context. |
| `shared_company_ids` | Many2many → \`res.company\` | Shared With |  | ✓ | Other companies that use this module together with the owner company. They can see its controllers, doors and readers and grant access to their own people with their own access groups. Setting up the module and its hardware, and how long its events are kept, stay with the owner company. |
| `tz` | Selection | Timezone | ✓ | ✓ | Select the timezone where this module is physically located. This ensures accurate time synchronization between the module and Odoo for access logs and schedules. |
| `tz_offset` | Char | Timezone offset |  | - | Automatically calculated timezone offset from UTC (e.g., +0200 for UTC+2) as it is now. For information: times are converted by the timezone itself. |
| `time_format` | Char | Time Format |  | - | Time format used by this module based on its hardware version. Automatically determined. |
| `serial` | Char | Serial number |  | ✓ | Unique 6-digit serial number printed on the module hardware. This is automatically detected when the module connects to Odoo. Contact support if you need to register a new module. |
| `active` | Boolean | Active |  | ✓ | Enable this to allow the module to communicate with Odoo. When disabled, the module will not be able to send events or receive commands. Useful for maintenance or troubleshooting. |
| `version` | Char | Version |  | ✓ | Firmware version running on the module. This is automatically detected. Contact support if an update is needed. |
| `hw_version` | Char | Hardware Version |  | ✓ | Hardware model/version of the module (e.g., 10.3, 50.1, 100.1, 100.2). This determines the module's capabilities and supported features. |
| `behind_nat` | Boolean | Behind NAT | ✓ | ✓ | Enable if the module is behind a firewall/router (most common). When enabled, the module initiates connection to Odoo. When disabled, Odoo can directly connect to the module's IP address. |
| `last_ip` | Char | Last IP |  | ✓ | The IP address the module last connected from. For modules behind NAT, this is the public IP. For direct connection modules, this is used to send commands. |
| `updated_at` | Datetime | Last Update |  | ✓ | Last time this module communicated with Odoo. If this is more than 10 minutes ago, the module may be offline or experiencing connection issues. |
| `line_taken_until` | Datetime | Commands Rest Until |  | ✓ | Set when the module says that the line to its controllers is in use: firmware is being written to a controller, or a program is connected to the controllers through the module. Until this moment changes of cards and settings wait; then the first of them is offered to the module again. |
| `controllers` | One2many → \`hr.rfid.ctrl\` | Controllers |  | ✓ | List of access control devices connected to this module. Each controller manages doors, readers, and access permissions. Click "Read controllers" to auto-detect connected devices. |
| `http_link` | Char | Http Link |  | - | Direct web interface link to the module. Only available when "Behind NAT" is disabled. Click to access the module's configuration page. |
| `module_username` | Selection | Module Username |  | ✓ | The user Odoo tries when the module refuses its usual one. A module has two: "admin" for its own settings and "SDK" for reading and commands; Odoo uses the right one by itself. |
| `module_password` | Char | Module Password |  | ✓ | The password set on the module's own page. Odoo sends it when it connects to the module directly: to set it up, to read its controllers and for commands. Leave it empty if the module asks for none. |
| `available` | Selection | Available? |  | ✓ | Connection status indicator: • Available (green): Module is online and responding • Unavailable (red): Module is offline or not responding Updated when using "Test module connection" button. |
| `presence_misses` | Integer | Missed presence checks |  | ✓ | How many presence scans in a row found this module silent. Reset by the next contact; the module is reported as dark only once the count reaches its limit. |
| `last_update` | Boolean | Contacted recently |  | ✓ | Whether the module is currently reachable. Set when it checks in and cleared by the presence scan once it has been silent for too long - a module that goes dark cannot report it itself. |
| `commands_count` | Integer | Commands count |  | - | Total number of commands sent to this module. Includes pending, successful, and failed commands. |
| `system_event_count` | Integer | System Events count |  | - | Total number of system events logged by this module. Includes errors, warnings, and diagnostic information. |
| `controllers_count` | Integer | Controllers count |  | - | Number of controllers currently connected to this module. Each controller manages doors and readers. |

#### Notable methods

- **`_cron_check_presence(self)`** - decorators: `@api.model`
  - Turn the ABSENCE of device traffic into something the operator sees.
  - effects: `log_warn`
- **`_notify_inactive(self)`** - decorators: `@api.model`
  - Notify Inactive
  - effects: `with_context`
  - touches: `ir.model`, `mail.activity`, `res.users`
- **`_compute_time_format(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_compute_counts(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.command`, `hr.rfid.event.system`
- **`return_action_to_open(self)`** - decorators: -
  - This opens the xml view specified in xml_id for the current app
  - touches: `ir.actions.act_window`
- **`toggle_ws_active(self)`** - decorators: -
- **`action_set_active(self)`** - decorators: -
- **`action_set_inactive(self)`** - decorators: -
- **`action_set_webstack_settings(self)`** - decorators: -
  - Set the module up to report here, and say how it went.
- **`action_check_if_ws_available(self)`** - decorators: -
  - effects: `raise:ValidationError`
- **`get_controllers(self)`** - decorators: -
  - Retrieve the list of controllers from the webstack.
  - effects: `i18n`, `log_error`, `raise:ValidationError`, `with_context`
- **`reboot_cmd(self)`** - decorators: -
  - Restart the module and say so; a module that cannot be is refused.
  - effects: `raise:ValidationError`
- **`_compute_tz_offset(self)`** - decorators: `@api.depends`
- **`_compute_http_link(self)`** - decorators: `@api.depends`
- **`_check_shared_card_number_collisions(self)`** - decorators: `@api.constrains`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
  - touches: `hr.rfid.command`
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`sys_log(self, error_description, input_json=None)`** - decorators: -
  - :param error_description: (str) Description of the error that occurred. :param input_json: (str) JSON input for the logs. :return: None
  - effects: `sudo`
  - touches: `hr.rfid.event.system`
- **`sync_all_clocks(self)`** - decorators: `@api.private`, `@api.model`
  - touches: `hr.rfid.webstack`
- **`_says_the_line_is_taken(self, response)`** - decorators: `@api.model`
  - The module refused a direct command with 503 and the reason in it.
- *17 more not listed*

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackBarcode` in `models/hr_rfid_webstack_barcode.py:28`.  Model.  Inherits: `hr.rfid.webstack`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `barcode_reader_ids` | One2many → \`hr.rfid.reader\` | Barcode readers |  | ✓ | The barcode readers of this module: number 1 is the entry reader, number 2 the exit reader. They are created when the module first tells about them: with a scan, when it connects, or when its settings are read. |
| `barcode_door_id` | Many2one → \`hr.rfid.door\` | Barcode door |  | - | The door the barcode readers of this module belong to. Put it in an access group to say who may pass with a barcode or QR code. Computed from the barcode readers of the module. |
| `barcode_cloud_use` | Boolean | Barcode checked by Odoo |  | ✓ | The module asks Odoo about the codes it does not know itself, as the module reports it. |
| `barcode_cloud_validation` | Boolean | Barcode decided by Odoo |  | ✓ | The module waits for the answer of Odoo before it opens the door, as the module reports it. |
| `barcode_local_fiscal` | Boolean | Fiscal receipt mode on the module |  | ✓ | The module checks fiscal receipts itself, as the module reports it. Codes of receipts are then handled by the module and not by Odoo. |
| `barcode_scan_count` | Integer | Barcode scans |  | - | How many barcode scans of this module are recorded. Computed from the barcode scans. |

#### Notable methods

- **`_compute_barcode_door_id(self)`** - decorators: `@api.depends`
- **`action_open_barcode_scans(self)`** - decorators: -
  - touches: `ir.actions.act_window`

### `hr.rfid.webstack.discovery.row` <a id='model-hr-rfid-webstack-discovery-row'></a>
Python class `HrRfidWebstackDiscoveryRow` in `models/hr_rfid_webstack_discovery.py:14`.  TransientModel (wizard).  Description: *Webstack discovery rows*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name |  | ✓ | Module name as reported in the UDP discovery beacon. |
| `last_ip` | Char | Last Ip |  | ✓ | IP address from which the module's discovery beacon was received. |
| `version` | Char | Version |  | ✓ | Firmware/software version reported by the discovered module. |
| `hw_version` | Char | Hw Version |  | ✓ | Hardware version reported by the discovered module. |
| `serial` | Char | Serial |  | ✓ | Serial number reported by the discovered module - used as the unique key when adopting the module into the registered list. |
| `behind_nat` | Boolean | Behind Nat |  | ✓ | Discovery flag indicating whether the module sits behind a NAT and must initiate the connection itself. |
| `discovery_id` | Many2one → \`hr.rfid.webstack.discovery\` | Discovery |  | ✓ | Discovery wizard run that found this module. |

### `hr.rfid.webstack.discovery` <a id='model-hr-rfid-webstack-discovery'></a>
Python class `HrRfidWebstackDiscovery` in `models/hr_rfid_webstack_discovery.py:47`.  TransientModel (wizard).  Description: *Webstack discovery*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `found_webstacks` | One2many → \`hr.rfid.webstack.discovery.row\` | Found modules |  | ✓ | Modules that were just found during the discovery process |
| `what_to_do` | Selection | What To Do | ✓ | ✓ | What Process does with the modules in the list. Inactive only: they are written down and nothing is sent to them, for a site that is not ready yet. Active: each one is told to report to this Odoo and its controllers are read. |

#### Notable methods

- **`setup_modules(self)`** - decorators: -
  - effects: `log_warn`, `sudo`
  - touches: `hr.rfid.webstack`
- **`_what_to_do_with(self, refusals, alone, without_a_number, port_is_taken, refuse_commands)`** - decorators: `@api.model`
  - What a person does about the modules that are not ready.

### `hr.rfid.webstack.manual.create` <a id='model-hr-rfid-webstack-manual-create'></a>
Python class `HrRfidWebstackManualCreate` in `models/hr_rfid_webstack_discovery.py:240`.  TransientModel (wizard).  Description: *Webstack Manual Creation*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `webstack_name` | Char | Module Name |  | ✓ | Friendly name for the module (e.g. 'Warehouse Gate Module'). Auto-filled from the serial if left empty. |
| `webstack_serial` | Char | Serial Number | ✓ | ✓ | Serial number printed on the module's label. Must be unique across the database; used as the key to talk to the device. |
| `behind_nat` | Boolean | Behind Nat |  | ✓ | Check if the module sits behind a NAT and Odoo cannot reach its IP directly. In that case the module initiates the connection; otherwise Odoo dials out via Last IP. |
| `local_ip_address` | Char | Local Ip Address |  | ✓ | Required when Behind NAT is off - the LAN IP at which Odoo can reach the module to send commands. |

#### Notable methods

- **`create_webstack(self)`** - decorators: -
  - effects: `raise:UserError`, `raise:ValidationError`, `sudo`, `with_context`
  - touches: `hr.rfid.webstack`

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackHealth` in `models/hr_rfid_webstack_health.py:12`.  Model.  Inherits: `hr.rfid.webstack`.

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackHwEvents` in `models/hr_rfid_webstack_hw_events.py:26`.  Model.  Inherits: `hr.rfid.webstack`.

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackIo` in `models/hr_rfid_webstack_io.py:45`.  Model.  Inherits: `hr.rfid.webstack`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `io_report` | Json | Inputs and Outputs as Reported |  | ✓ | The newest state of the inputs and outputs of the module and of the devices connected to it, as the module sent it. Inputs and Outputs show it in words. |
| `io_reported_at` | Datetime | Reported At |  | ✓ | When the module last told the state of its inputs and outputs. Empty for a module that never did. |
| `io_inputs` | Char | Inputs |  | - | The inputs of the module and of the devices connected to it, as it last reported them: closed means that the contact is closed, no answer that the device of this input does not answer the module. Computed from the last report of the module, not stored. |
| `io_outputs` | Char | Outputs |  | - | The outputs of the module and of the devices connected to it, as it last reported them: on means that the relay is switched on, no answer that the device of this output does not answer the module. Computed from the last report of the module, not stored. |
| `io_lost` | Integer | Changes Not Received |  | - | How many changes of its inputs and outputs the module had to drop since it was last started, because it could not send them in time. They are not in the system events. Computed from the last report of the module, not stored. |
| `no_password` | Selection | Without a Password |  | ✓ | Which password is not set on the module, as the module itself says. Empty when it has them, and for a module with older firmware, which does not say it. |

#### Notable methods

- **`_compute_io_texts(self)`** - decorators: `@api.depends`, `@api.depends_context`
- **`_io_is_announced(self, said)`** - decorators: `@api.model`
  - Whether the module says that it can send its changes. Only such a module is told that they are welcome; every other one gets the answer it always got.
- **`_io_welcome(self, said)`** - decorators: `@api.model`
  - What the answer to the module says of its inputs and outputs: that the changes are welcome, and those of the connected devices too, each only when the module says that it can send them.
- **`_io_read_block(self, block)`** - decorators: `@api.model`
  - The block of the module, or None when it cannot be read.
- **`_io_block_name(self, block)`** - decorators: `@api.model`
  - The two numbers by which the module knows which block an answer is for. A number that is none is not repeated: the answer is signed, and not everything can be.

### `hr.rfid.webstack.replace.wiz` <a id='model-hr-rfid-webstack-replace-wiz'></a>
Python class `HrRfidWebstackReplaceWiz` in `models/hr_rfid_webstack_replace_wiz.py:11`.  TransientModel (wizard).  Description: *Wizard for replacing one webstack with another*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `source_webstack_id` | Many2one → \`hr.rfid.webstack\` | Source Webstack |  | ✓ | Old webstack being replaced. Inactive modules are included to allow swap-in of pre-archived devices. |
| `destination_webstack_id` | Many2one → \`hr.rfid.webstack\` | Destination Webstack |  | ✓ | New webstack that will take over the controllers. Inactive modules are included so a newly registered device can be activated as part of the swap. |
| `source_controller_ids` | Many2many → \`hr.rfid.ctrl\` | Source Controller |  | ✓ | Controllers attached to the source webstack - these will be moved to the destination webstack on confirmation. |
| `destination_controller_ids` | One2many → \`hr.rfid.ctrl\` | *from destination_webstack_id.controllers* |  | - | Controllers currently attached to the destination webstack - shown for reference so you can spot collisions before clicking Replace. |
| `replace_existing` | Boolean | Replace Existing |  | ✓ | Replace existing controllers in destination module. This will remove the existing controller in destination module. If it already has a barcode door, the access given to that door is removed too, and the door of the source module takes its place. |
| `destination_active_state` | Boolean | Destination Active State |  | ✓ | The Active state of the destination module. |

#### Notable methods

- **`confirm_transfer(self)`** - decorators: -
  - effects: `message_post`, `raise:ValidationError`, `sudo`
  - touches: `hr.rfid.command`, `ir.config_parameter`

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackScreen` in `models/hr_rfid_webstack_screen.py:54`.  Model.  Inherits: `hr.rfid.webstack`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `has_screens` | Boolean | Has Screens |  | ✓ | The module says that it has at least one screen. Kept on the module, so that a passage at a module without a screen asks nothing about screens. |

#### Notable methods

- **`_screens_are_welcome(self)`** - decorators: `@api.model`
  - Whether the modules are told that Odoo talks to their screens. Nothing here has anything to say, so they are not.
- **`_screens_said(self, message)`** - decorators: `@api.model`
  - What a heartbeat or a hello says of the screens, as it came.
- **`_screens_in(self, message)`** - decorators: `@api.model`
  - The screens a heartbeat or a hello speaks of, by number. What cannot be read is passed over: a heartbeat is still one.
- **`_screen_alphabets(self, names)`** - decorators: `@api.model`
- **`parse_heartbeat(self, post_data)`** - decorators: `@api.private`
  - calls `super() `parse_heartbeat``

### `hr.rfid.webstack` <a id='model-hr-rfid-webstack'></a>
Python class `HrRfidWebstackWs` in `models/hr_rfid_webstack_ws.py:57`.  Model.  Inherits: `hr.rfid.webstack`, `polimex.ws.mixin`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `endpoint_id` | Many2one → \`polimex.ws.endpoint\` | Real-time endpoint | ✓ | ✓ | The real-time connection of the module, found by its serial number. A device that is also an IoT gateway shares this one connection. |
| `ws_refused` | Selection | Refused Real-time Address |  | ✓ | Why the module did not take the address of the real-time connection it was told last. Until that is settled it keeps the address it had. Reported by the module itself; empty when it refuses nothing. |
| `ws_address` | Char | New Address |  | - | The address of the real-time connection Odoo gives to its modules. Computed from the system parameters, not stored: hr_rfid.ws_base_url if it is set, otherwise web.base.url. |

#### Notable methods

- **`unlink(self)`** - decorators: -
  - super-split (super `unlink`): pre=`log_warn` · post=-
  - effects: `log_warn`

### `hr.rfid.workcode` <a id='model-hr-rfid-workcode'></a>
Python class `HrRfidWorkcode` in `models/hr_rfid_workcode.py:5`.  Model.  Inherits: `mail.thread`.  Description: *RFID Workcode for Time Tracking*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | A descriptive name for this workcode that helps employees understand its purpose. For example: "Start Work", "Lunch Break", "End of Day", etc. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company this workcode belongs to. In multi-company setups, each company can have its own set of workcodes. |
| `workcode` | Char | Workcode | ✓ | ✓ | A 4-digit numerical code that employees will enter on RFID terminals to record their time tracking actions. Must be exactly 4 digits (0000-9999). Common examples: 0001 for start work, 0002 for break, 0003 for end work. |
| `user_action` | Selection | User action | ✓ | ✓ | Defines what type of time tracking action this workcode represents: • Start: Records the beginning of a work shift (clock in) • Break: Records when an employee goes on break (lunch, rest, etc.) • Stop: Records the end of an action (returning from break, leaving work, etc.) |

#### Notable methods

- **`_check_workcode_code(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`

### `hr.rfid.ws.dedup` <a id='model-hr-rfid-ws-dedup'></a>
Python class `HrRfidWsDedup` in `models/hr_rfid_ws_dedup.py:37`.  Model.  Description: *Real-time Event Deduplication*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `webstack_id` | Many2one → \`hr.rfid.webstack\` | Webstack | ✓ | ✓ | The module that sent the event. |
| `ctrl_id_num` | Integer | Ctrl Id Num | ✓ | ✓ | Number of the controller in the module (1 - 255) whose event this is; 0 for what the module says about itself. |
| `bos` | Integer | Bos | ✓ | ✓ | Place of the event in the memory of the controller. The memory is reused in a circle, so the place alone does not tell events apart. |
| `ev_ts` | Char | Ev Ts | ✓ | ✓ | Controller date+time string of the event; for what the module says about itself, the number of its start. |
| `ev_sig` | Char | Ev Sig | ✓ | ✓ | What the event is: its code, reader, card and extra data. Two passages in the same second take the same place in the memory of the controller when the first is read and erased before the second comes; this tells them apart. "-" for a claim kept without it. For what the module says about itself: the kind of the message and its number. |
| `create_date` | Datetime | Create Date |  | ✓ |  |

#### Notable methods

- **`_event_sig(self, event)`** - decorators: `@api.model`
  - What the event is, beyond its place and moment (see ``ev_sig``).
- **`_claim_key(self, event)`** - decorators: `@api.model`
  - What tells one hardware report from its repeat: ``(bos, ev_ts, ev_sig)``.
- **`_event_key(self, event)`** - decorators: `@api.model`
  - The place of the event in the controller's memory and the controller's own date and time of it: ``(bos, ev_ts)``.
- **`_message_key(self, kind, boot, number)`** - decorators: `@api.model`
  - The key of a message the module sends about itself, not about one of its controllers: ``(ctrl_id_num, bos, ev_ts, ev_sig)``.
- **`_seen(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig)`** - decorators: `@api.model`
  - True when this event key was already processed.
  - effects: `sudo`
- **`_is_handled_or_claim(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig)`** - decorators: `@api.model`
  - True when the event was already taken; otherwise it is claimed for the caller, who handles it now.
- **`_claim(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig)`** - decorators: `@api.model`
  - Take an event to be processed; False when somebody already has it.
  - effects: `sudo`
- **`_release(self, webstack, ctrl_id_num, bos, ev_ts, ev_sig)`** - decorators: `@api.model`
  - Give up a claim taken BEFORE the event was processed.
  - effects: `sudo`

### `hr.rfid.zone` <a id='model-hr-rfid-zone'></a>
Python class `HrRfidZone` in `models/hr_rfid_zone.py:19`.  Model.  Inherits: `mail.thread`.  Description: *Zone*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Zone Name | ✓ | ✓ | A descriptive name for this zone (e.g., 'Main Building', 'Production Area', 'Warehouse'). This helps organize your facility into logical areas for access control and tracking. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | The company this zone belongs to. Zones are company-specific for multi-company setups. |
| `anti_pass_back` | Boolean | Anti-Pass Back |  | ✓ | Security feature that prevents tailgating and ensures accurate tracking. When enabled: • People can only enter if they're currently outside the zone • People can only exit if they're currently inside the zone • Prevents using the same card twice to enter without exiting first This helps maintain accurate occupancy counts and prevents unauthorized access. |
| `doors_without_anti_passback` | Char | Doors Without Anti Passback |  | - | The doors of the zone whose controllers cannot refuse a second entry. Computed from the type of the controller of each door, not stored. |
| `log_out_on_exit` | Boolean | Logout on Exit |  | ✓ | Automatically log out employees from the system when they exit this zone. Useful for high-security areas where you want to ensure users are logged out when they physically leave the zone. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors |  | ✓ | Select all doors that define the boundaries of this zone. These are the entry/exit points that will track when people enter or leave the zone. The zone will monitor access events from all selected doors to maintain accurate occupancy. |
| `permitted_department_ids` | Many2many → \`hr.department\` | Departments |  | ✓ | The zone follows only employees of these departments. Leave empty to follow all departments. The doors still open for everyone whose access groups allow it. |
| `permitted_employee_category_ids` | Many2many → \`hr.employee.category\` | Tags |  | ✓ | The zone follows only employees with at least one of these tags. Leave empty to follow all employees. The doors still open for everyone whose access groups allow it. |
| `employee_ids` | Many2many → \`hr.employee\` | Employees |  | ✓ | Real-time list of employees currently present in this zone. This field is automatically updated when employees enter or exit through the zone's doors. Use this to monitor current occupancy and locate employees. |
| `contact_ids` | Many2many → \`res.partner\` | Contacts |  | ✓ | Real-time list of external contacts (visitors, contractors, vendors) currently in this zone. Automatically updated as contacts enter/exit. Useful for visitor tracking and emergency evacuation lists. |
| `notification_ids` | One2many → \`hr.rfid.notification\` | Notifications |  | ✓ | Messages sent automatically when a chosen event happens at a door of this zone: an access event of a person (for example access granted or denied) or a system event (for example a door forced open or a controller offline). Each message goes by system chat or email to the followers of the zone and to the people you add. |
| `employee_count` | Integer | Employee Count |  | - | Current number of employees in this zone. Automatically calculated based on entry/exit events. |
| `contact_count` | Integer | Contact Count |  | - | Current number of external contacts (visitors) in this zone. Automatically calculated. |

#### Notable methods

- **`_compute_counts(self)`** - decorators: `@api.depends`
- **`person_went_through(self, event)`** - decorators: `@api.private`
  - touches: `hr.employee`
- **`person_entered(self, person, event)`** - decorators: `@api.private`
  - touches: `hr.employee`
- **`person_left(self, person, event=None)`** - decorators: `@api.private`
  - touches: `hr.employee`
- **`clear_employees(self)`** - decorators: -
  - touches: `hr.rfid.event.user`
- **`clear_contacts(self)`** - decorators: -
  - touches: `hr.rfid.event.user`
- **`employee_in_current_zone(self)`** - decorators: -
  - effects: `i18n`
- **`contact_in_current_zone(self)`** - decorators: -
  - effects: `i18n`
- **`_compute_doors_without_anti_passback(self)`** - decorators: `@api.depends`
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`process_event(self, event)`** - decorators: -

### `hr.rfid.zone.doors.wiz` <a id='model-hr-rfid-zone-doors-wiz'></a>
Python class `HrRfidZoneDoorsWizard` in `models/hr_rfid_zone.py:428`.  TransientModel (wizard).  Description: *Add or remove doors to the zone*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `zone_id` | Many2one → \`hr.rfid.zone\` | Zone | ✓ | ✓ | The zone you are modifying. This field is read-only as you're working with the currently selected zone. |
| `door_ids` | Many2many → \`hr.rfid.door\` | Doors | ✓ | ✓ | Select doors to add or remove from this zone. These doors will serve as entry/exit points that track when people move in and out of the zone. Choose all doors that provide access to this physical area. |

#### Notable methods

- **`add_doors(self)`** - decorators: -
- **`remove_doors(self)`** - decorators: -

### `ir.websocket` <a id='model-ir-websocket'></a>
Python class `IrWebsocket` in `models/ir_websocket.py:18`.  AbstractModel.  Inherits: `ir.websocket`.

### `onboarding.onboarding` <a id='model-onboarding-onboarding'></a>
Python class `OnboardingOnboarding` in `models/onboarding_onboarding.py:13`.  Model.  Inherits: `onboarding.onboarding`.

#### Notable methods

- **`action_close_panel_rfid_setup(self)`** - decorators: `@api.model`
  - effects: `sudo`
- **`close_onboarding_panel(self, route_name)`** - decorators: `@api.model`
  - Close (hide) the onboarding panel identified by ``route_name``.
  - effects: `sudo`
- **`get_onboarding_panel_html(self, route_name)`** - decorators: `@api.model`
  - Render Odoo's standard onboarding panel for ``route_name``.
  - effects: `log_warn`, `sudo`
  - touches: `ir.qweb`

### `onboarding.onboarding.step` <a id='model-onboarding-onboarding-step'></a>
Python class `OnboardingOnboardingStep` in `models/onboarding_onboarding_step.py:4`.  Model.  Inherits: `onboarding.onboarding.step`.

#### Notable methods

- **`action_open_step_rfid_settings(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_add_webstack(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_scan_controllers(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_create_access_group(self)`** - decorators: `@api.model`
- **`action_open_step_register_card(self)`** - decorators: `@api.model`

### `res.company` <a id='model-res-company'></a>
Python class `ResCompany` in `models/res_company.py:7`.  Model.  Inherits: `res.company`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `event_lifetime` | Integer | Event life time |  | ✓ | Number of days events are kept. Older ones are deleted every night. 0 or empty keeps all events. |
| `card_input_type` | Selection | Card Input Type |  | ✓ | Format readers in this company report card numbers in - Wiegand 34 (5d+5d): facility code + card number separated; Wiegand 34 (10d): single 10-digit decimal. Set to match how cards are printed/sourced. |

#### Notable methods

- **`create(self, values_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
  - effects: `with_context`
  - touches: `hr.rfid.time.schedule`
- **`_check_event_lifetime(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`_all_that_keep_events(self)`** - decorators: `@api.model`
  - Every company, an archived one too, and none: a module may belong to no company, and its events are deleted like all the others.
  - effects: `with_context`

### `res.partner` <a id='model-res-partner'></a>
Python class `ResPartner` in `models/res_partner.py:54`.  Model.  Inherits: `res.partner`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ |  |
| `hr_rfid_pin_code` | Char | RFID PIN Code |  | ✓ | 4-digit PIN code for secure door access. Use this along with an RFID card for high-security areas. Default "0000" means no PIN required - the card alone grants access. Change this to add an extra security layer. |
| `hr_rfid_access_group_ids` | One2many → \`hr.rfid.access.group.contact.rel\` | Access Groups |  | ✓ | Door access permissions for this contact. Each group defines which doors they can open and when (time schedules). Contacts can have multiple groups for different areas. |
| `hr_rfid_card_ids` | One2many → \`hr.rfid.card\` | RFID Cards |  | ✓ | All RFID cards assigned to this contact. A person can have multiple cards (e.g., main card, backup card, temporary card). Inactive cards are also shown for history. |
| `hr_rfid_event_ids` | One2many → \`hr.rfid.event.user\` | Access History |  | ✓ | Complete history of door access attempts by this contact. Includes successful entries, denied access, and the reasons why. |
| `is_employee` | Boolean | Is Employee |  | - | Set when the contact is linked to at least one employee. |
| `partner_event_count` | Integer | Total Events |  | - | Total number of access events recorded for this contact. |
| `partner_doors_count` | Integer | Accessible Doors |  | - | Number of doors this contact can currently access based on their access groups. |

#### Notable methods

- **`_default_rfid_company(self)`** - decorators: `@api.model`
  - A new contact belongs to the company it is created in. The address of a new company is the exception: core creates it without a company (res.company.create), and the new company's warehouse and other…
- **`button_partner_events(self)`** - decorators: -
  - effects: `i18n`
- **`button_doors_list(self)`** - decorators: -
  - effects: `i18n`
- **`add_acc_gr(self, access_groups, expiration=None)`** - decorators: -
  - The twin of hr.employee.add_acc_gr: an expiration that is not given (None) keeps the end date already there, False removes it.
  - touches: `hr.rfid.access.group`, `hr.rfid.access.group.contact.rel`
- **`remove_acc_gr(self, access_groups)`** - decorators: -
  - touches: `hr.rfid.access.group.contact.rel`
- **`get_doors(self, excluding_acc_grs=None, including_acc_grs=None)`** - decorators: -
  - touches: `hr.rfid.access.group`
- **`check_for_ts_inconsistencies_when_adding(self, new_acc_grs)`** - decorators: -
  - touches: `hr.rfid.access.group.door.rel`
- **`check_for_ts_inconsistencies(self)`** - decorators: -
  - touches: `hr.rfid.access.group.door.rel`
- **`check_access_group(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
  - touches: `hr.rfid.access.group`, `hr.rfid.door`
- **`_check_pin_code(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`log_person_out(self)`** - decorators: `@api.private`
  - End the sessions of the contact in Odoo, as "Log out from all devices" of the user does. ``user_id`` is the salesperson; the contact's own user is among ``user_ids``.
- **`generate_random_barcode_card(self)`** - decorators: -
  - effects: `write`
  - touches: `hr.rfid.card`
- **`generate_partner(self, name, parent_id=None, card_number=None, unlink_card_if_exsist=True, access_group_id=None)`** - decorators: `@api.model`
  - Require: name Optional: parent_id: int - res.partner.id card_number: str unlink_card_if_exsist:bool access_group_id: hr.rfid.access.group.id Context: activate_on: datetime deactivate_on: datetime
  - effects: `with_context`
  - touches: `hr.rfid.card`, `res.partner`
- **`add_access_group(self, access_group_id, activate_on=None, expire_on=None, visits=0)`** - decorators: -
  - Adding access group
  - effects: `raise:ValidationError`
- **`add_card_number(self, card_number, activate_on=None, expire_on=None, card_input_type=None)`** - decorators: -
- **`action_send_badge_email(self, template_xml_id=None)`** - decorators: -
  - Open a window to compose an email, with the template - 'card_badge' message loaded by default
- **`decode_mrz(self, mrz_string)`** - decorators: `@api.model`
  - What the machine readable zone of a personal document says.

### `res.partner.mass.wiz` <a id='model-res-partner-mass-wiz'></a>
Python class `HrPartnerMassAccGrsWiz` in `models/res_partner.py:497`.  TransientModel (wizard).  Description: *Bulk Access Group Management for Contacts*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `partner_ids` | Many2many → \`res.partner\` | Selected Contacts | ✓ | ✓ | The contacts whose access permissions you want to modify. |
| `remove_existing` | Boolean | Remove Existing Groups First |  | ✓ | Check this to remove all current access groups before adding the new ones. Use with caution - this will revoke all existing access permissions. |
| `acc_gr_ids` | Many2many → \`hr.rfid.access.group\` | Access Groups to Add |  | ✓ | Select the access groups to grant to the selected contacts. Each group defines specific doors and time schedules. |
| `expiration` | Datetime | Access Expiration |  | ✓ | Optional expiration date for these access rights. Perfect for temporary access, visitors, or contractors. Leave empty for permanent access. |

#### Notable methods

- **`add_acc_grs(self)`** - decorators: -
  - touches: `hr.rfid.access.group.contact.rel`
- **`remove_acc_grs(self)`** - decorators: -


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `controllers/main.py`

- **`BARCODE_BODY_MAX_BYTES`** *(expression)* = `128 * 1024`  - line 27
- **`BARCODE_MAX_ITEMS`** *(scalar)* = `100`  - line 28

### `controllers/polimex.py`

- **`RUN_AGAIN_ERRORS`** *(collection)* = `(*PG_CONCURRENCY_EXCEPTIONS_TO_RETRY, ConcurrencyError)`  - line 10
- **`MAX_DIRECT_EXECUTE`** *(scalar)* = `10`  - line 12
- **`MAX_DIRECT_EXECUTE_TIME`** *(scalar)* = `5`  - line 13
- **`CLOCK_AHEAD`** *(expression)* = `timedelta(minutes=5)`  - line 17
- **`CMD_ANSWER_TIMEOUT_S`** *(scalar)* = `15`  - line 24
- **`CMD_MAX_RETRIES`** *(scalar)* = `5`  - line 26
- **`MOMENT_COMMAND_WAIT_S`** *(scalar)* = `60`  - line 31
- **`FAILED_EVENT_REFUSALS_MAX`** *(scalar)* = `5`  - line 43
- **`OLD_CLOUD_EVENT_PATH`** *(scalar)* = `'/v11'`  - line 45
- **`MODULE_NOT_ACCEPTED_HTTP_STATUS`** *(scalar)* = `403`  - line 50
- **`MODULE_KEY`** *(expression)* = `re.compile('[0-9A-Fa-f]{4}')`  - line 55
- **`UNPROVISIONED_MODULE_KEY`** *(scalar)* = `'0000'`  - line 56
- **`NO_CARD`** *(scalar)* = `'0000000000'`  - line 58
- **`EVENT_ASKS_THE_SERVER`** *(scalar)* = `64`  - line 62
- **`ROUTINE_COMMANDS`** *(collection)* = `('D7', 'B3')`  - line 66
- **`HOW_MANY_CARDS`** *(scalar)* = `'000000000000'`  - line 68
- **`ERROR_NO_ANSWER`** *(scalar)* = `'30'`  - line 71
- **`ERROR_NOT_SENT`** *(scalar)* = `'32'`  - line 74
- **`ERROR_NOT_BUILT`** *(scalar)* = `'4'`  - line 77
- **`ERROR_CONTROLLER_SILENT`** *(scalar)* = `'20'`  - line 78
- **`ERROR_ANSWER_DAMAGED`** *(scalar)* = `'22'`  - line 82
- **`ERROR_LINE_WRITES_FIRMWARE`** *(scalar)* = `'15'`  - line 87
- **`ERROR_LINE_IS_BRIDGED`** *(scalar)* = `'23'`  - line 88
- **`ERRORS_LINE_TAKEN`** *(collection)* = `(ERROR_LINE_WRITES_FIRMWARE, ERROR_LINE_IS_BRIDGED)`  - line 89
- **`ERROR_NO_ROOM`** *(scalar)* = `'24'`  - line 92
- **`LINE_TAKEN_PAUSE_S`** *(scalar)* = `60`  - line 94
- **`ERROR_ANSWER_NOT_KEPT`** *(scalar)* = `'95'`  - line 101
- **`READS_THAT_BRING_DATA`** *(collection)* = `('F0', 'F2', 'F3', 'F4', 'F6', 'F9', 'FB', 'FF', 'B3')`  - line 104
- **`ERRORS_OUTCOME_UNKNOWN`** *(collection)* = `(ERROR_NO_ANSWER, ERROR_CONTROLLER_SILENT, ERROR_ANSWER_DAMAGED, ERROR_ANSWER_NOT_KEPT)`  - line 106
- **`ERROR_LOGIN_REFUSED`** *(scalar)* = `'401'`  - line 110
- **`MODULE_HAS_NO_PASSWORD`** *(scalar)* = `103`  - line 113
- **`OUTPUT_STAYS_ON_AT_99_HW_VERSIONS`** *(collection)* = `('6', '8', '12')`  - line 157
- **`OUTPUT_STAYS_ON`** *(scalar)* = `99`  - line 158
- **`OUTPUT_TURNS_OVER`** *(scalar)* = `98`  - line 159
- **`OUTPUT_LONGEST`** *(scalar)* = `255`  - line 160
- **`OUTPUT_KEEPS_COUNTING_HW_VERSIONS`** *(collection)* = `('10', '11', '14', '17')`  - line 164
- **`TURNSTILE_HW_VERSION`** *(scalar)* = `'9'`  - line 167
- **`EMERGENCY_INPUT_BY_HW_VERSION`** *(collection)* = `{'9': (9, 747), '10': (10, 747), '11': (5, 746), '17': (9, 746)}`  - line 171
- **`EMERGENCY_OUTPUT`** *(scalar)* = `99`  - line 174
- **`EMERGENCY_FROM_ODOO_INPUT`** *(scalar)* = `14`  - line 175
- **`EMERGENCY_COMMAND_START`** *(expression)* = `'%02X' % EMERGENCY_OUTPUT`  - line 177
- **`NO_EMERGENCY_HW_VERSIONS`** *(collection)* = `('12',)`  - line 181
- **`EMERGENCY_WAITS_S`** *(scalar)* = `60`  - line 184
- **`RELAY_EMERGENCY_SINCE_BY_HW_VERSION`** *(collection)* = `{'31': 747}`  - line 190
- **`RELAY_EMERGENCY_UNUSED_BYTES`** *(expression)* = `'00' * 12`  - line 191
- **`RELAY_MODE_EMERGENCY_END_LIKE_START`** *(scalar)* = `2`  - line 194
- **`EMERGENCY_END_TOLD_SINCE_BY_HW_VERSION`** *(collection)* = `{'6': 741, '8': 741, '10': 742, '11': 742, '17': 742, '22': 744, '31': 747}`  - line 200
- **`CARDS_IN_A_PORTION`** *(scalar)* = `200`  - line 204
- **`INPUTS_IN_A_MASK_BYTE`** *(scalar)* = `7`  - line 207
- **`INPUT_MASK_BYTES`** *(scalar)* = `2`  - line 208
- **`TURNSTILE_COUNTING_OUTPUT`** *(scalar)* = `3`  - line 209
- **`ALARM_STATE_IN_IO_TABLE_HW_VERSIONS`** *(collection)* = `('10', '14')`  - line 213
- **`ALARM_STATE_IO_LINES`** *(collection)* = `(27, 28)`  - line 214
- **`ALARM_LINES_SWITCHED_IN_IO_TABLE_HW_VERSIONS`** *(collection)* = `('14',)`  - line 217
- **`ALARM_LINES_IO_LINE`** *(scalar)* = `27`  - line 218
- **`ROWS_LEAVING_A_DOOR_CLOSED`** *(collection)* = `{(17, 2): {1: '0000000000000303', 19: '0000000000006363'}, (17, 3): {1: '0000000000030303', 19: '0000000000636363'}}`  - line 224
- **`OUTPUT_OFF_BEFORE_ON`** *(scalar)* = `'0001'`  - line 230
- **`HW_TYPES`** *(collection)* = `[('1', 'iCON200'), ('2', 'iCON150'), ('3', 'iCON150'), ('4', 'iCON140'), ('5', 'iCON120'), ('6', 'iCON110'), ('7', 'iCON160'), ('8', 'iCON170'), ('9', 'Turnstile'), ('10', 'iCON180'), ('11', 'iCON115'), ('12', 'iCON50'), ('13', 'iCON115 hot  # ...truncated`  - line 233
- **`VENDING_HW_VERSIONS`** *(collection)* = `('16', '20', '21')`  - line 250
- **`NO_OUTPUT_SCHEDULES_HW_VERSIONS`** *(collection)* = `(*VENDING_HW_VERSIONS, '25', '12')`  - line 255
- **`OUTPUTS_WITH_SCHEDULE`** *(scalar)* = `8`  - line 257
- **`HOTEL_HW_VERSIONS`** *(collection)* = `('13', '14')`  - line 263
- **`INTERLOCK_MODE_BY_HW_VERSION`** *(collection)* = `{'10': 4, '11': 2, '17': 4}`  - line 268
- **`NEW_CONTROLLER_NAME`** *(scalar)* = `'Controller'`  - line 270
- **`FIRE_PANEL_HW_VERSION`** *(scalar)* = `'18'`  - line 272
- **`FIRE_PANEL_EVENTS`** *(collection)* = `(20, 31, 39, 40)`  - line 273
- **`NOT_MANAGED_HW_VERSIONS`** *(collection)* = `(FIRE_PANEL_HW_VERSION, '23', '24', '26', '34', '35')`  - line 276
- **`DUAL_PERSON_HW_VERSIONS`** *(collection)* = `('17',)`  - line 283
- **`RELAY_DUAL_PERSON_SINCE_BY_HW_VERSION`** *(collection)* = `{'31': 752}`  - line 286
- **`RELAY_HW_VERSIONS_NAMING_THE_READER`** *(collection)* = `('31',)`  - line 295
- **`CARD_SCHEDULE_MAX`** *(collection)* = `{'17': 3, '10': 3, '14': 3, '6': 15, '11': 15, '13': 15, '9': 15}`  - line 302
- **`WORKING_CARD_SCHEDULE_MAX`** *(collection)* = `{'9': 8, '11': 8, '13': 8}`  - line 307
- **`CARD_SCHEDULE_MISREAD_BY`** *(expression)* = `frozenset({('11', '744'), ('11', '746')})`  - line 318
- **`CARD_SCHEDULE_MISREAD_MAX`** *(scalar)* = `3`  - line 319
- **`TS_HOURS_LENGTH`** *(expression)* = `8 * 4 * 8`  - line 322
- **`TS_HOLIDAY_ROW`** *(scalar)* = `7`  - line 323
- **`HOLIDAY_LIST_NUMBER`** *(scalar)* = `8`  - line 328
- **`HOLIDAYS_IN_A_LIST`** *(scalar)* = `32`  - line 329
- **`NO_HOLIDAYS_HW_VERSIONS`** *(collection)* = `('12',)`  - line 331
- **`DATE_DAY_FIRST`** *(scalar)* = `'dmy'`  - line 340
- **`DATE_MONTH_FIRST`** *(scalar)* = `'mdy'`  - line 341
- **`DATE_FORMAT_OF_ORDER`** *(collection)* = `{DATE_DAY_FIRST: '%d.%m.%y %H:%M:%S', DATE_MONTH_FIRST: '%m.%d.%y %H:%M:%S'}`  - line 342
- **`PUSH_DRIVER_USER_AGENT`** *(scalar)* = `'Polimex-Device/'`  - line 346
- **`DEFAULT_IO_TABLES`** *(collection)* = `[[6, 2, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,   # ...truncated`  - line 347
- **`READ_CARDS_BLOCK_SIZE`** *(scalar)* = `5`  - line 840
- **`TEMPERATURE_LIMITS_SIZE`** *(scalar)* = `7`  - line 930
- **`TEMPERATURE_LIMITS_WITH_HUMIDITY`** *(scalar)* = `10`  - line 931
- **`TEMPERATURE_LIMITS_SIZES`** *(collection)* = `(TEMPERATURE_LIMITS_SIZE, TEMPERATURE_LIMITS_WITH_HUMIDITY, 11, 12)`  - line 932
- **`TEMPERATURE_LIMITS_SIZE_SINCE`** *(collection)* = `((747, 12), (745, 11))`  - line 935

### `models/barcode_pattern.py`

- **`PATTERN_CODE_MAX_CHARS`** *(scalar)* = `1024`  - line 35
- **`PATTERN_MAX_CHARS`** *(scalar)* = `500`  - line 36
- **`MAX_WAYS`** *(scalar)* = `5000`  - line 39
- **`_FIRST_PLANE`** *(expression)* = `''.join(map(chr, range(65536)))`  - line 43
- **`_LAST_SIGN`** *(scalar)* = `1114111`  - line 44
- **`_REPEATS`** *(collection)* = `('MAX_REPEAT', 'MIN_REPEAT', 'POSSESSIVE_REPEAT')`  - line 45
- **`_LOOK_AROUND`** *(collection)* = `('ASSERT', 'ASSERT_NOT')`  - line 46
- **`_ONE_CHARACTER`** *(collection)* = `('LITERAL', 'NOT_LITERAL', 'IN', 'ANY', 'CATEGORY', 'RANGE')`  - line 47

### `models/command_right_mixin.py`

- **`RIGHT_OPEN_CLOSE`** *(scalar)* = `'hr_rfid.hr_rfid_view_door_open_close'`  - line 4
- **`RIGHT_ARM_DISARM`** *(scalar)* = `'hr_rfid.hr_rfid_view_door_arm_disarm'`  - line 5
- **`RIGHT_EMERGENCY`** *(scalar)* = `'hr_rfid.hr_rfid_view_emergency_on_off'`  - line 6

### `models/event_attachments.py`

- **`ORPHANS_PER_BATCH`** *(scalar)* = `1000`  - line 26
- **`ORPHAN_BATCHES_PER_SWEEP`** *(scalar)* = `20`  - line 27

### `models/event_cleanup.py`

- **`EVENTS_PER_BATCH`** *(scalar)* = `1000`  - line 23
- **`BATCHES_PER_COMPANY`** *(scalar)* = `20`  - line 24
- **`CORRESPONDENCE`** *(collection)* = `(('mail.message', 'model'), ('mail.scheduled.message', 'model'), ('mail.followers', 'res_model'), ('mail.activity', 'res_model'))`  - line 27

### `models/hr_rfid_barcode_auth_fail.py`

- **`BARCODE_AUTH_FAIL_LIMIT`** *(scalar)* = `10`  - line 28
- **`BARCODE_AUTH_FAIL_WINDOW_S`** *(scalar)* = `600`  - line 29
- **`BARCODE_AUTH_FAIL_MAX_ROWS`** *(scalar)* = `20000`  - line 34
- **`IPV6_NETWORK_BITS`** *(scalar)* = `64`  - line 36

### `models/hr_rfid_barcode_exchange.py`

- **`QUICK_SCAN_WINDOW_S`** *(scalar)* = `10`  - line 23
- **`QUICK_SCAN_MAX_AGE_S`** *(scalar)* = `300`  - line 27
- **`BARCODE_CTRL_ID_NUM`** *(expression)* = `-1`  - line 29
- **`MODULE_ERROR_BAD_ANSWER`** *(scalar)* = `67`  - line 31
- **`REPROCESS_BATCH`** *(scalar)* = `50`  - line 33
- **`REPROCESS_MAX_ATTEMPTS`** *(scalar)* = `3`  - line 34
- **`GC_UNLINK_LIMIT`** *(scalar)* = `1000`  - line 35
- **`REPLY_MAX_BYTES`** *(scalar)* = `1900`  - line 37
- **`CLAIMED_CODE_MAX_CHARS`** *(scalar)* = `100`  - line 40
- **`CLAIMED_TIME_MAX_CHARS`** *(scalar)* = `20`  - line 42
- **`CODE_MAX_CHARS`** *(scalar)* = `8192`  - line 44
- **`MAX_UNIX_TIME`** *(expression)* = `10 ** 12`  - line 46
- **`ERROR_DETAIL_MAX_CHARS`** *(scalar)* = `200`  - line 48

### `models/hr_rfid_barcode_scan.py`

- **`CONFIRMATION_WAIT_S`** *(scalar)* = `60`  - line 19
- **`RECEIPT_CODE`** *(expression)* = `re.compile('([0-9A-Za-z]{8})\\*(\\d+)')`  - line 25
- **`RESULT_DONE`** *(scalar)* = `0`  - line 29
- **`RESULT_TOO_LATE`** *(scalar)* = `11`  - line 30
- **`KNOWN_RESULT_FIELDS`** *(collection)* = `{'id', 'action', 'result'}`  - line 32
- **`MAX_INTEGER`** *(expression)* = `2 ** 31 - 1`  - line 34
- **`MIN_PLAUSIBLE_TIMESTAMP`** *(scalar)* = `1500000000`  - line 36
- **`MAX_CLOCK_AHEAD_S`** *(expression)* = `24 * 3600`  - line 39

### `models/hr_rfid_barcode_validator.py`

- **`CARD_CODE`** *(expression)* = `re.compile('[0-9A-Fa-f]{8}')`  - line 35
- **`GRANTED`** *(scalar)* = `'granted'`  - line 37
- **`DENIED`** *(scalar)* = `'denied'`  - line 38
- **`NOT_MINE`** *(scalar)* = `'not_mine'`  - line 39

### `models/hr_rfid_command.py`

- **`HEX_DATA`** *(expression)* = `re.compile('[0-9A-Fa-f]*')`  - line 18

### `models/hr_rfid_command_ws.py`

- **`WS_CMD_REPUBLISH_TIMEOUT_S`** *(expression)* = `CMD_ANSWER_TIMEOUT_S`  - line 30
- **`WS_CMD_MAX_RETRIES`** *(expression)* = `CMD_MAX_RETRIES`  - line 31

### `models/hr_rfid_ctrl.py`

- **`TURNSTILE_NO_TURN_REPORT_HOURS`** *(scalar)* = `24`  - line 17

### `models/hr_rfid_ctrl_emergency_group.py`

- **`SWITCHED_FROM_TO`** *(collection)* = `{'normal': ('soft', 'off'), 'emergency': ('off', 'soft')}`  - line 6

### `models/hr_rfid_ctrl_time_schedule.py`

- **`DEFAULT_TS_LINE`** *(expression)* = `'01\n                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00\n                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00 \n                   00 00  00 00  00 00  00 00  00 00  00 00  00 00  00 00\n         `  - line 13

### `models/hr_rfid_event_system.py`

- **`SYS_EV_DEDUP_WINDOW_SECONDS`** *(scalar)* = `300`  - line 18
- **`KEPT_REPORT_MAX_CHARS`** *(scalar)* = `20000`  - line 23

### `models/hr_rfid_event_user.py`

- **`ANONYMOUS_EVENT_ACTIONS`** *(collection)* = `('47', '-1')`  - line 19
- **`DENIED_EVENT_ACTIONS`** *(collection)* = `('2', '3', '4', '5', '8', '15', '16')`  - line 21
- **`WORKCODE_MEMORY_HOURS`** *(scalar)* = `12`  - line 23

### `models/hr_rfid_screen.py`

- **`MESSAGE_FRESH_S`** *(scalar)* = `30`  - line 21
- **`ANSWER_WAIT_S`** *(expression)* = `120 + 60`  - line 27
- **`MESSAGES_KEPT_DAYS`** *(scalar)* = `30`  - line 28
- **`GC_UNLINK_LIMIT`** *(scalar)* = `1000`  - line 29
- **`SHORTENED`** *(scalar)* = `'...'`  - line 30
- **`SAID_BY_THE_MODULE`** *(collection)* = `[('shown', 'Shown'), ('answer', 'Answered'), ('timeout', 'Nobody Answered'), ('closed', 'Closed Without an Answer'), ('replaced', 'Replaced by a Newer One'), ('late', 'Too Late to Be Shown'), ('no_screen', 'No Screen'), ('bad', 'Could Not B  # ...truncated`  - line 33

### `models/hr_rfid_webstack.py`

- **`MAX_DETECTED_CONTROLLERS`** *(scalar)* = `64`  - line 23
- **`ANSWER_WITHOUT_A_COMMAND`** *(scalar)* = `'00'`  - line 26
- **`SERIAL_PORT_OF_THE_CONTROLLERS`** *(scalar)* = `2`  - line 27
- **`SET_UP_SERIAL_PORTS`** *(collection)* = `({'br': 9600, 'db': 3, 'fc': 0, 'ft': 122, 'port': 0, 'pr': 0, 'rt': False, 'sb': 1, 'usage': 0}, {'br': 9600, 'db': 3, 'fc': 0, 'ft': 122, 'port': SERIAL_PORT_OF_THE_CONTROLLERS, 'pr': 0, 'rt': False, 'sb': 1, 'usage': 1})`  - line 30
- **`SERIAL_USAGES_OF_THE_SET_UP`** *(collection)* = `(0, 1)`  - line 36
- **`NOT_THE_MODULE`** *(collection)* = `(*polimex.RUN_AGAIN_ERRORS, psycopg2.IntegrityError, exceptions.AccessError)`  - line 41
- **`NO_CONNECTION`** *(collection)* = `(ConnectionError, requests.exceptions.ConnectionError)`  - line 49
- **`MODULES_LIKE_100_1`** *(collection)* = `('100.1', '100.2')`  - line 67
- **`PRESENCE_WINDOW_MINUTES`** *(scalar)* = `10`  - line 72
- **`PRESENCE_MISSES_BEFORE_DARK`** *(scalar)* = `3`  - line 80

### `models/hr_rfid_webstack_barcode.py`

- **`BARCODE_READER_OF_UART`** *(collection)* = `{0: 1, 2: 2}`  - line 23
- **`UART_USAGE_BARCODE`** *(scalar)* = `2`  - line 25

### `models/hr_rfid_webstack_io.py`

- **`IO_EVENT`** *(scalar)* = `'io_event'`  - line 20
- **`IO_POINTS`** *(scalar)* = `'io_points'`  - line 24
- **`IO_SILENT`** *(expression)* = `-1`  - line 25
- **`IO_NUMBER_MAX`** *(expression)* = `2 ** 32 - 1`  - line 27

### `models/hr_rfid_webstack_screen.py`

- **`SCREENS`** *(scalar)* = `'screens'`  - line 29
- **`SAID`** *(scalar)* = `'said'`  - line 31
- **`SCREEN_NUMBER_MAX`** *(scalar)* = `255`  - line 33
- **`SCREEN_TEXT_MAX`** *(expression)* = `2 ** 31 - 1`  - line 34
- **`ALPHABET_NAME_MAX`** *(scalar)* = `32`  - line 35
- **`DURESS_EVENTS`** *(collection)* = `(1, 2)`  - line 37
- **`ENDS`** *(expression)* = `{state for state, _label in SAID_BY_THE_MODULE}`  - line 38

### `models/hr_rfid_webstack_ws.py`

- **`WS_EV_BATCH_MAX`** *(scalar)* = `20`  - line 49
- **`WS_CTRL_ID_MIN`** *(scalar)* = `1`  - line 53
- **`WS_CTRL_ID_MAX`** *(scalar)* = `254`  - line 54

### `models/hr_rfid_ws_dedup.py`

- **`WS_DEDUP_RETENTION_DAYS`** *(scalar)* = `7`  - line 28
- **`NO_SIGNATURE`** *(scalar)* = `'-'`  - line 31
- **`EV_TS_SIZE`** *(scalar)* = `20`  - line 33
- **`GC_UNLINK_LIMIT`** *(scalar)* = `1000`  - line 34

### `models/hr_rfid_zone.py`

- **`LATE_PASSAGE_AFTER_MINUTES`** *(scalar)* = `10`  - line 16


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Public helpers

- **`WebRfidController.post_barcode(self, **post)`** (`@http.route`) - `controllers/main.py:79`
  - The barcode entry of a module with a barcode reader.
- **`WebRfidController.post_event(self, **post)`** (`@http.route`) - `controllers/main.py:551`
  - This method handles the POST request to the '/hr/rfid/event' route. It processes the received data from the request and performs necessary actions based on the data.
  - effects: `log_error`, `log_info`, `with_context`
  - touches: `hr.rfid.event.system`, `hr.rfid.webstack`
- **`WebRfidController.vending_request_for_balance(self)`** - `controllers/main.py:766`
- **`has_no_password_yet(response)`** - `controllers/polimex.py:116`
  - Whether this is the refusal of a new module: 403 with 103 in its body. A module answers 403 for other reasons too.
- **`users_of_a_page(page, chosen)`** - `controllers/polimex.py:127`
  - The users to ask a page of a module with, the likely one first.
- **`ask_as_the_right_user(send, page, chosen)`** - `controllers/polimex.py:140`
  - The answer of a page to the first user it takes, or its last refusal.
- **`get_default_io_table(hw_version, mode, as_string=True)`** - `controllers/polimex.py:843`
- **`io_table_row(io_table, line)`** - `controllers/polimex.py:852`
  - Row ``line`` of an I/O table, counted from 1; eight bytes as text.
- **`with_io_table_row(io_table, line, row)`** - `controllers/polimex.py:857`
- **`rows_leaving_a_door_closed(hw_version, mode)`** - `controllers/polimex.py:861`
  - {row: (the factory rows that leave a door of this mode closed, what it should hold)}
- **`input_masks_from_bytes(data)`** - `controllers/polimex.py:882`
  - The first bytes of FB and DD as one number, input 1 in its lowest bit.
- **`bytes_to_num(data, start, digits)`** - `controllers/polimex.py:888`
- **`str_hex_to_array(str)`** - `controllers/polimex.py:898`
- **`str_dec_to_array(str)`** - `controllers/polimex.py:900`
- **`get_temperature(h, l, precision=0.5)`** - `controllers/polimex.py:903`
- **`get_status_temperature(digits)`** - `controllers/polimex.py:911`
  - The temperature of a status answer (B3): four decimal digits, tenths.
- **`read_temperature_limits(data)`** - `controllers/polimex.py:937`
  - (high, low, hysteresis) of a B1 answer.
- **`write_temperature_limits(high, low, hysteresis, size)`** - `controllers/polimex.py:945`
  - The data of the B1 command that sets them, `size` bytes long.
- **`get_reverse_temperature(temp)`** - `controllers/polimex.py:955`
- **`check_pattern(pattern)`** - `models/barcode_pattern.py:58`
  - Raise :class:`PatternTooSlow` for a pattern that may not finish.
- **`_PatternWays.of_sequence(self, items, follow)`** - `models/barcode_pattern.py:195`
  - The ways of ``items`` one after another, with ``follow`` the characters that can come after them.
- **`each_by_itself(records, due, change, told_on, wording=_start_or_end_refused, since=_last_saved)`** - `models/each_by_itself.py:34`
  - Call ``change`` with every record that is due, each by itself.
  - effects: `log_exception`, `log_warn`, `with_context`
- **`unlink_attachments_of(env, model_name, record_ids)`** - `models/event_attachments.py:30`
  - Remove the files attached to records that were deleted in the database.
  - effects: `log_exception`, `sudo`
- **`unlink_orphan_attachments(records)`** - `models/event_attachments.py:75`
  - Remove files attached to records of this model that no longer exist.
- **`unlink_left_behind(records, kinds)`** - `models/event_attachments.py:84`
  - Remove what belongs to records of this model that no longer exist.
- **`unlink_in_batches(records, ids_after, per_batch, batches, what)`** - `models/event_attachments.py:142`
  - Remove many records through the ORM, a part at a time, each part saved.
  - effects: `log_error`, `log_info`
  - touches: `ir.cron`
- **`delete_old_events(events, old_events)`** - `models/event_cleanup.py:35`
  - Delete the events older than their company keeps them.
  - touches: `res.company`
- **`by_company(companies, delete_of_company, what)`** - `models/event_cleanup.py:53`
  - Clean up one company after another.
  - effects: `log_exception`
- **`unlink_correspondence_of(env, model_name, record_ids)`** - `models/event_cleanup.py:117`
  - Remove the messages, followers and activities of deleted records.
  - effects: `log_exception`, `with_context`
- **`unlink_orphan_correspondence(records)`** - `models/event_cleanup.py:142`
  - Remove what is written about records of this model that no longer exist.
- **`compact_json(commands)`** - `models/hr_rfid_barcode_exchange.py:51`
  - The commands as the module reads them: a bare JSON array, no spaces.
- **`unix_time(moment)`** - `models/hr_rfid_barcode_scan.py:42`
  - The Unix seconds of a moment as the database holds it (UTC).
- **`whole_number(value)`** - `models/hr_rfid_barcode_scan.py:47`
  - A number of a module's report. Yes, no and a part of a number are refused: Python would read them as 1 and 0, and 0 says that the door was opened.
- **`is_clock_set(timestamp, received_at)`** - `models/hr_rfid_barcode_scan.py:55`
  - Whether these Unix seconds are of a module whose clock was set when its request reached us (it may be handled again days later).
- **`get_local_ip()`** - `models/hr_rfid_webstack.py:86`
  - Return the IP address of the machine running the code.
- **`widened_period(old_start, old_end, start=None, end=None)`** - `models/res_partner.py:9`
  - The period that holds both ``old_start``-``old_end`` and a new one.
- **`period_to_widen(existing, start=None, end=None)`** - `models/res_partner.py:31`
  - Which of several periods of one access group a new grant widens.

### Private helpers

- **`_ws_db_update_dict()`** - `controllers/main.py:31`
- **`_get_remote_ip_address()`** - `controllers/main.py:38`
- **`_number_or_its_text(digits)`** - `controllers/main.py:47`
  - A number of a JSON document; one too long for Python stays the text it is, so only the part of the request that has it cannot be read.
- **`_key_bytes(key)`** - `controllers/main.py:56`
  - A key as bytes: as text only plain letters can be compared.
- **`WebRfidController._parse_event(self, post_data, webstack)`** - `controllers/main.py:63`
  - Thin delegate - the parsing core lives on ``hr.rfid.webstack`` (``models/hr_rfid_webstack_hw_events.py``) so the websocket ingress can reuse it. Kept as a method so route overrides that call it keep working unchanged.
- **`WebRfidController._respond_to_ev_64(self, open_door, controller, reader, card, post_data)`** - `controllers/main.py:70`
  - Thin delegate - core on hr.rfid.webstack (see _hw_respond_to_ev_64).
- **`WebRfidController._body_text()`** (`@staticmethod`) - `controllers/main.py:108`
  - The body of the request as text, and whether it had to be read as Latin-1 because it is not UTF-8 (every byte is then kept as a sign of its own, so nothing of a code is lost).
- **`WebRfidController._is_barcode_request(data)`** (`@staticmethod`) - `controllers/main.py:119`
  - The shape of a barcode request: serial + security + scans, answers or an error of the module, and none of the ``convertor`` of the reports of the controllers' modules.
- **`WebRfidController._may_hold_codes(data)`** (`@staticmethod`) - `controllers/main.py:128`
  - Whether this is a barcode request that lost its serial or its key: it is not handled as one, and its scans are still no text for the log. No report of a controllers' module has these parts without ``convertor``.
- **`WebRfidController._serial_for_the_log(data)`** (`@staticmethod`) - `controllers/main.py:135`
  - The serial of a request nobody has checked, when it reads as one.
- **`WebRfidController._barcode_refuse(self, unreadable=None)`** - `controllers/main.py:140`
  - The one answer of a refusal at the barcode entry.
  - effects: `log_info`
- **`WebRfidController._barcode_reply(commands)`** (`@staticmethod`) - `controllers/main.py:154`
  - The commands for the module as a bare JSON array, compact.
- **`WebRfidController._is_more_than_a_module_sends(data)`** (`@staticmethod`) - `controllers/main.py:160`
  - Whether this barcode request is bigger than any a module can send, so that nothing of it is looked at or kept.
- **`WebRfidController._log_barcode_request(serial, data)`** (`@staticmethod`) - `controllers/main.py:168`
  - The line of a barcode request in the log. A code opens a door for whoever shows it and the key speaks for the module, so neither is written: only how much came and of which types.
  - effects: `log_info`
- **`WebRfidController._is_an_own_key(key)`** (`@staticmethod`) - `controllers/main.py:183`
  - Whether this is a key the firmware can have as its own: four hexadecimal digits, not the factory "0000".
- **`WebRfidController._module_by_serial(serial)`** (`@staticmethod`) - `controllers/main.py:190`
  - The module with this serial, switched off ones too.
  - touches: `hr.rfid.webstack`
- **`WebRfidController._barcode_exchange(self, data, latin1=False)`** - `controllers/main.py:197`
  - Authenticate a barcode request, write it down, handle it, answer it.
  - effects: `log_info`
  - touches: `hr.rfid.barcode.auth.fail`, `hr.rfid.barcode.exchange`, `hr.rfid.webstack`
- **`WebRfidController._decode_post(self, post)`** - `controllers/main.py:269`
  - What the module sent, unwrapped - and, settled here once, the shape its reply must have (:meth:`_make_response`).
  - touches: `hr.rfid.webstack`
- **`WebRfidController._date_order_of_a_bare_report(self, serial)`** - `controllers/main.py:305`
  - The order of day and month in a report that came without the JSON-RPC envelope, when the request itself says it - else nothing.
  - touches: `hr.rfid.webstack`
- **`WebRfidController._in_the_date_order_of_this_report(self, webstack)`** - `controllers/main.py:329`
  - The module, reading dates the way THIS report writes them.
  - effects: `with_context`
- **`WebRfidController._reply_with_settings(self, webstack, post_data, result, plain)`** - `controllers/main.py:334`
  - The reply with what it says besides the answer to the report. A command goes alone in a ``plain`` one. A module that does not announce that it can send the changes of its inputs and outputs gets the reply it always got.
- **`WebRfidController._take_a_block(self, webstack, post_data)`** - `controllers/main.py:346`
  - What the module keeps until it is answered: a change of its inputs or outputs, or what became of a message on its screen.
  - effects: `log_info`
- **`WebRfidController._make_response(self, result)`** - `controllers/main.py:356`
  - Wrap the result for the wire the module speaks. THREE shapes:
- **`WebRfidController._refuse_the_module(self)`** - `controllers/main.py:402`
  - What a module is told when it is not accepted here: nobody registered it, it is switched off, or its key is not the one on record.
- **`WebRfidController._authenticate_webstack(self, post_data)`** - `controllers/main.py:422`
  - Find and authenticate the webstack behind a hardware POST.
- **`WebRfidController._authenticate_module(self, serial, key, post_data, wrap=None)`** - `controllers/main.py:447`
  - Find the module by its serial and prove its key.
  - effects: `log_info`, `message_post`, `sudo`, `with_context`
  - touches: `hr.rfid.webstack`, `ir.config_parameter`, `res.company`, `res.users`
- **`WebRfidController._answer_a_failed_report(self, webstack, post_data, authenticated)`** - `controllers/main.py:711`
  - What a module is told when the handling of its report failed here.
  - effects: `log_warn`
- **`WebRfidController._parse_raw_data(self, post_data)`** - `controllers/main.py:745`
  - Answer a device that speaks a shape this endpoint does not handle.
  - effects: `log_info`
- **`_looks_around(parsed)`** - `models/barcode_pattern.py:72`
  - How many times a parsed pattern looks ahead or behind, at any depth.
- **`_signs_named_in(parsed)`** - `models/barcode_pattern.py:81`
  - The numbers of the signs written in a parsed pattern, the two ends of a range among them.
- **`_signs_above_the_first_plane(parsed)`** - `models/barcode_pattern.py:100`
  - One sign for each group of signs above the first plane that the pattern cannot tell apart: a group begins and ends where a sign of the pattern stands (or the same letter in the other case), and has at most a digit, a…
- **`_PatternWays.__init__(self, parsed)`** - `models/barcode_pattern.py:129`
- **`_PatternWays._characters(self, item)`** - `models/barcode_pattern.py:138`
- **`_PatternWays._items_of_group(value)`** (`@staticmethod`) - `models/barcode_pattern.py:150`
- **`_PatternWays._first_of_item(self, item)`** - `models/barcode_pattern.py:156`
  - ``(characters it can begin with, whether it can be empty)``
- **`_PatternWays._first(self, items)`** - `models/barcode_pattern.py:179`
- **`_PatternWays._within_the_limit(ways)`** (`@staticmethod`) - `models/barcode_pattern.py:190`
- **`_PatternWays._of_item(self, item, follow)`** - `models/barcode_pattern.py:205`
- **`_PatternWays._of_branches(self, branches, follow)`** - `models/barcode_pattern.py:224`
- **`_PatternWays._of_repeat(self, least, most, items, follow)`** - `models/barcode_pattern.py:239`
- **`_start_or_end_refused(record, name, refusal)`** - `models/each_by_itself.py:21`
- **`_last_saved(record)`** - `models/each_by_itself.py:30`
- **`_tell_once(record, document, name, refusal, wording, since)`** - `models/each_by_itself.py:99`
  - Write the refusal in the history of the document, unless it is there.
  - effects: `log_exception`
- **`_write_down(document, text, since)`** - `models/each_by_itself.py:116`
  - touches: `mail.message`
- **`_unlink_left_behind_of_kind(records, name, model_field)`** - `models/event_attachments.py:106`
  - effects: `sql`
- **`_unlink_what_can_go(records, refused)`** - `models/event_attachments.py:178`
  - Remove these records; when that fails, one half and then the other, until what cannot go is alone. It stays; why is logged for the first one, so that one cause for all of them does not fill the log.
  - effects: `log_exception`
- **`_delete_of_company(events, company, old_events)`** - `models/event_cleanup.py:79`
  - effects: `log_info`, `sql`
- **`_check_overlap(ranges)`** - `models/hr_rfid_access_group.py:732`
- **`_one_sender(ip)`** - `models/hr_rfid_barcode_auth_fail.py:39`
  - The address as the wrong keys are counted by it: an IPv6 one with its whole network.
- **`_clean_text(value)`** - `models/hr_rfid_barcode_exchange.py:56`
  - What the module sent as text the database can hold: no zero bytes and no halves of a character (JSON lets both through).
- **`_dicts_of(value)`** - `models/hr_rfid_barcode_exchange.py:63`
  - The objects of a list the module sent, and how many things in it cannot be read as one (something that is no list at all is one such thing).
- **`_tz_get(self)`** - `models/hr_rfid_webstack.py:108`
- **`_is_whole(value, lowest, highest=IO_NUMBER_MAX)`** - `models/hr_rfid_webstack_io.py:30`
- **`_silent_points(report)`** - `models/hr_rfid_webstack_io.py:35`
  - The inputs and outputs whose device does not answer, by kind and number.
- **`WrittenEvents.__init__(self)`** - `models/hr_rfid_webstack_screen.py:50`


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `digest_digest_view_form` | `digest.digest` | - | digest.digest_digest_view_form | `views/digest_views.xml` |
| `hr_department_add_acc_grs_wiz` | `hr.department.acc.grs` | - |  | `views/hr_department_views.xml` |
| `hr_department_def_acc_gr_wiz` | `hr.department.def.acc.gr` | - |  | `views/hr_department_views.xml` |
| `hr_department_mass_acc_grs_wiz` | `hr.department.mass.wiz` | - |  | `views/hr_department_views.xml` |
| `hr_department_add_def_acc_gr_wiz` | `hr.department.add.def.acc.grs` | - |  | `views/hr_department_views.xml` |
| `hr_view_department_form_inherit_hr_rfid` | `hr.department` | - | hr.view_department_form | `views/hr_department_views.xml` |
| `hr_department_view_kanban_inherit_hr_rfid` | `hr.department` | - | hr.hr_department_view_kanban | `views/hr_department_views.xml` |
| `hr_view_employee_form_inherit_hr_rfid` | `hr.employee` | - | hr.view_employee_form | `views/hr_employee_views.xml` |
| `hr_rfid_access_group_add_doors_wiz` | `hr.rfid.access.group.wizard` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_del_doors_wiz` | `hr.rfid.access.group.wizard` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_view_form` | `hr.rfid.access.group` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_view_list` | `hr.rfid.access.group` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_view_kanban` | `hr.rfid.access.group` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_tree_view_hierarchy` | `hr.rfid.access.group.tree` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_tree_view_form` | `hr.rfid.access.group.tree` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_tree_view_search` | `hr.rfid.access.group.tree` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_view_search` | `hr.rfid.access.group` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_access_group_door_rel_view_form` | `hr.rfid.access.group.door.rel` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_acc_gr_employee_rel_view_form` | `hr.rfid.access.group.employee.rel` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_acc_gr_employee_rel_view_list` | `hr.rfid.access.group.employee.rel` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_acc_gr_contact_rel_view_form` | `hr.rfid.access.group.contact.rel` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_acc_gr_contact_rel_view_list` | `hr.rfid.access.group.contact.rel` | - |  | `views/hr_rfid_access_group.xml` |
| `hr_rfid_barcode_scan_view_list` | `hr.rfid.barcode.scan` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_scan_view_form` | `hr.rfid.barcode.scan` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_scan_view_kanban` | `hr.rfid.barcode.scan` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_scan_view_search` | `hr.rfid.barcode.scan` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_exchange_view_list` | `hr.rfid.barcode.exchange` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_exchange_view_form` | `hr.rfid.barcode.exchange` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_exchange_view_search` | `hr.rfid.barcode.exchange` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_barcode_validator_view_list` | `hr.rfid.barcode.validator` | - |  | `views/hr_rfid_barcode.xml` |
| `hr_rfid_webstack_view_form_barcode` | `hr.rfid.webstack` | - | hr_rfid.hr_rfid_webstack_view_form | `views/hr_rfid_barcode.xml` |
| `hr_rfid_reader_view_form_barcode` | `hr.rfid.reader` | - | hr_rfid.hr_rfid_reader_view_form | `views/hr_rfid_barcode.xml` |
| `hr_rfid_card_view_form` | `hr.rfid.card` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_view_list` | `hr.rfid.card` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_view_search` | `hr.rfid.card` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_type_view_form` | `hr.rfid.card.type` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_type_view_list` | `hr.rfid.card.type` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_type_view_search` | `hr.rfid.card.type` | - |  | `views/hr_rfid_card.xml` |
| `hr_rfid_card_door_rel_view_form` | `hr.rfid.card.door.rel` | - |  | `views/hr_rfid_card_door_rel.xml` |
| `hr_rfid_card_door_rel_view_list` | `hr.rfid.card.door.rel` | - |  | `views/hr_rfid_card_door_rel.xml` |
| `hr_rfid_card_door_rel_view_search` | `hr.rfid.card.door.rel` | - |  | `views/hr_rfid_card_door_rel.xml` |
| `hr_rfid_command_view_form` | `hr.rfid.command` | - |  | `views/hr_rfid_command.xml` |
| `hr_rfid_command_view_list` | `hr.rfid.command` | - |  | `views/hr_rfid_command.xml` |
| `hr_rfid_command_view_search` | `hr.rfid.command` | - |  | `views/hr_rfid_command.xml` |
| `hr_rfid_command_view_calendar` | `hr.rfid.command` | - |  | `views/hr_rfid_command.xml` |
| `hr_rfid_command_view_pivot` | `hr.rfid.command` | - |  | `views/hr_rfid_command.xml` |
| `hr_rfid_controller_view_form` | `hr.rfid.ctrl` | - |  | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_controller_view_kanban` | `hr.rfid.ctrl` | - |  | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_controller_view_list` | `hr.rfid.ctrl` | - |  | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_controller_view_search` | `hr.rfid.ctrl` | - |  | `views/hr_rfid_ctrl.xml` |
| `hr_rfid_ctrl_alarm_list_view` | `hr.rfid.ctrl.alarm` | - |  | `views/hr_rfid_ctrl_alarm.xml` |
| `hr_rfid_ctrl_alarm_form_view` | `hr.rfid.ctrl.alarm` | - |  | `views/hr_rfid_ctrl_alarm.xml` |
| `hr_rfid_ctrl_alarm_view_kanban` | `hr.rfid.ctrl.alarm` | - |  | `views/hr_rfid_ctrl_alarm.xml` |
| `hr_rfid_ctrl_alarm_search_view` | `hr.rfid.ctrl.alarm` | - |  | `views/hr_rfid_ctrl_alarm.xml` |
| `hr_rfid_ctrl_alarm_group_list_view` | `hr.rfid.ctrl.alarm.group` | - |  | `views/hr_rfid_ctrl_alarm_group.xml` |
| `hr_rfid_ctrl_alarm_group_form_view` | `hr.rfid.ctrl.alarm.group` | - |  | `views/hr_rfid_ctrl_alarm_group.xml` |
| `hr_rfid_ctrl_alarm_group_hierarchy_view` | `hr.rfid.ctrl.alarm.group` | - |  | `views/hr_rfid_ctrl_alarm_group.xml` |
| `hr_rfid_ctrl_alarm_group_view_kanban` | `hr.rfid.ctrl.alarm.group` | - |  | `views/hr_rfid_ctrl_alarm_group.xml` |
| `hr_rfid_ctrl_alarm_group_search_view` | `hr.rfid.ctrl.alarm.group` | - |  | `views/hr_rfid_ctrl_alarm_group.xml` |
| `emergency_group_form_view` | `hr.rfid.ctrl.emergency.group` | - |  | `views/hr_rfid_ctrl_emergency_group.xml` |
| `emergency_group_list_view` | `hr.rfid.ctrl.emergency.group` | - |  | `views/hr_rfid_ctrl_emergency_group.xml` |
| `emergency_group_view_kanban` | `hr.rfid.ctrl.emergency.group` | - |  | `views/hr_rfid_ctrl_emergency_group.xml` |
| `hr_rfid_controller_io_table_wiz` | `hr.rfid.ctrl.io.table.wiz` | - |  | `views/hr_rfid_ctrl_iotable.xml` |
| `hr_rfid_ctrl_th_form_view` | `hr.rfid.ctrl.th` | - |  | `views/hr_rfid_ctrl_th.xml` |
| `hr_rfid_ctrl_th_list_view` | `hr.rfid.ctrl.th` | - |  | `views/hr_rfid_ctrl_th.xml` |
| `hr_rfid_ctrl_th_search_view` | `hr.rfid.ctrl.th` | - |  | `views/hr_rfid_ctrl_th.xml` |
| `hr_rfid_ctrl_th_log_list_view` | `hr.rfid.ctrl.th.log` | - |  | `views/hr_rfid_ctrl_th_log.xml` |
| `hr_rfid_ctrl_th_log_graph_view` | `hr.rfid.ctrl.th.log` | - |  | `views/hr_rfid_ctrl_th_log.xml` |
| `hr_rfid_ctrl_th_log_pivot_view` | `hr.rfid.ctrl.th.log` | - |  | `views/hr_rfid_ctrl_th_log.xml` |
| `hr_rfid_ctrl_th_log_search_view` | `hr.rfid.ctrl.th.log` | - |  | `views/hr_rfid_ctrl_th_log.xml` |
| `hr_rfid_controller_ts_wiz` | `hr.rfid.ctrl.ts.week.wiz` | - |  | `views/hr_rfid_ctrl_time_schedule.xml` |
| `hr_rfid_time_schedule_view_form` | `hr.rfid.time.schedule` | - |  | `views/hr_rfid_ctrl_time_schedule.xml` |
| `hr_rfid_time_schedule_view_kanban` | `hr.rfid.time.schedule` | - |  | `views/hr_rfid_ctrl_time_schedule.xml` |
| `hr_rfid_time_schedule_view_list` | `hr.rfid.time.schedule` | - |  | `views/hr_rfid_ctrl_time_schedule.xml` |
| `hr_rfid_door_open_close_wiz_form` | `hr.rfid.door.open.close.wiz` | - |  | `views/hr_rfid_door.xml` |
| `hr_rfid_door_view_form` | `hr.rfid.door` | - |  | `views/hr_rfid_door.xml` |
| `hr_rfid_door_view_list` | `hr.rfid.door` | - |  | `views/hr_rfid_door.xml` |
| `hr_rfid_door_view_kanban` | `hr.rfid.door` | - |  | `views/hr_rfid_door.xml` |
| `hr_rfid_door_view_search` | `hr.rfid.door` | - |  | `views/hr_rfid_door.xml` |
| `hr_rfid_sys_ev_wiz_form` | `hr.rfid.event.sys.wiz` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_sys_ev_view_form` | `hr.rfid.event.system` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_sys_ev_view_list` | `hr.rfid.event.system` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_sys_ev_view_search` | `hr.rfid.event.system` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_sys_ev_view_calendar` | `hr.rfid.event.system` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_system_ev_view_pivot` | `hr.rfid.event.system` | - |  | `views/hr_rfid_event_system.xml` |
| `hr_rfid_user_ev_view_form` | `hr.rfid.event.user` | - |  | `views/hr_rfid_event_user.xml` |
| `hr_rfid_user_ev_view_list` | `hr.rfid.event.user` | - |  | `views/hr_rfid_event_user.xml` |
| `hr_rfid_user_ev_view_search` | `hr.rfid.event.user` | - |  | `views/hr_rfid_event_user.xml` |
| `hr_rfid_user_ev_view_calendar` | `hr.rfid.event.user` | - |  | `views/hr_rfid_event_user.xml` |
| `hr_rfid_user_ev_view_pivot` | `hr.rfid.event.user` | - |  | `views/hr_rfid_event_user.xml` |
| `hr_rfid_reader_view_form` | `hr.rfid.reader` | - |  | `views/hr_rfid_reader.xml` |
| `hr_rfid_reader_view_list` | `hr.rfid.reader` | - |  | `views/hr_rfid_reader.xml` |
| `hr_rfid_reader_view_search` | `hr.rfid.reader` | - |  | `views/hr_rfid_reader.xml` |
| `hr_rfid_webstack_view_form` | `hr.rfid.webstack` | - |  | `views/hr_rfid_webstack.xml` |
| `hr_rfid_webstack_view_list` | `hr.rfid.webstack` | - |  | `views/hr_rfid_webstack.xml` |
| `webstack_view_search` | `hr.rfid.webstack` | - |  | `views/hr_rfid_webstack.xml` |
| `hr_rfid_webstack_view_kanban` | `hr.rfid.webstack` | - |  | `views/hr_rfid_webstack.xml` |
| `hr_rfid_webstack_discovery_wiz` | `hr.rfid.webstack.discovery` | - |  | `views/hr_rfid_webstack_discovery.xml` |
| `hr_rfid_webstack_manual_create_wiz` | `hr.rfid.webstack.manual.create` | - |  | `views/hr_rfid_webstack_discovery.xml` |
| `hr_rfid_webstack_replace_wiz_view_form` | `hr.rfid.webstack.replace.wiz` | - |  | `views/hr_rfid_webstack_replace_wiz.xml` |
| `hr_rfid_workcode_view_form` | `hr.rfid.workcode` | - |  | `views/hr_rfid_workcode.xml` |
| `hr_rfid_workcode_view_list` | `hr.rfid.workcode` | - |  | `views/hr_rfid_workcode.xml` |
| `hr_rfid_zone_doors_wiz` | `hr.rfid.zone.doors.wiz` | - |  | `views/hr_rfid_zone.xml` |
| `hr_rfid_zone_view_form` | `hr.rfid.zone` | - |  | `views/hr_rfid_zone.xml` |
| `hr_rfid_zone_view_list` | `hr.rfid.zone` | - |  | `views/hr_rfid_zone.xml` |
| `rfid_form_inherit_res_company` | `res.company` | - | base.view_company_form | `views/res_company.xml` |
| `res_config_settings_view_form` | `res.config.settings` | - | base.res_config_settings_view_form | `views/res_config_setting_view.xml` |
| `hr_view_partner_form_inherit_hr_rfid` | `res.partner` | - | base.view_partner_form | `views/res_partner_views.xml` |
| `view_res_partner_filter_inherit` | `res.partner` | - | base.view_res_partner_filter | `views/res_partner_views.xml` |
| `res_partner_mass_acc_grs_wiz` | `res.partner.mass.wiz` | - |  | `views/res_partner_views.xml` |

#### Sample XPath operations

- In `digest_digest_view_form`:
  - `//group[@name='kpi_general'] [after]`

- In `hr_department_view_kanban_inherit_hr_rfid`:
  - `//div[@name='kanban_primary_right'] [inside]`

- In `hr_view_employee_form_inherit_hr_rfid`:
  - `//div[@name='button_box'] [inside]`

- In `hr_rfid_webstack_view_form_barcode`:
  - `//div[@name='button_box'] [inside]`
  - `//sheet/group [after]`

- In `rfid_form_inherit_res_company`:
  - `//notebook [inside]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `hr_rfid_group_viewer`, `hr_rfid_group_officer`, `hr_rfid_group_manager`, `hr_rfid_view_module_discovery`, `hr_rfid_view_rfid_data`, `hr_rfid_view_rfid_pin_code_data`, `hr_rfid_view_door_open_close`, `hr_rfid_view_door_arm_disarm`, `hr_rfid_view_emergency_on_off`, `hr_view_own_department`, `hr_rfid_view_own_department`


### Access rights (ir.model.access; v20: ir.access rows with a group)

| CSV id | Model | Group | R | W | C | D |
|---|---|---|---|---|---|---|

| `access_hr_manager_department_acc_grs` | `model_hr_department_acc_grs` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_manager_department_add_def_acc_grs` | `model_hr_department_add_def_acc_grs` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_manager_department_def_acc_gr` | `model_hr_department_def_acc_gr` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_manager_department_mass_wiz` | `model_hr_department_mass_wiz` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_rfid_data_access_group` | `model_hr_rfid_access_group` | `hr_rfid.hr_rfid_view_rfid_data` | ✓ |  |  |  |

| `access_hr_rfid_rfid_data_card` | `model_hr_rfid_card` | `hr_rfid.hr_rfid_view_rfid_data` | ✓ |  |  |  |

| `access_hr_rfid_officer_access_group` | `model_hr_rfid_access_group` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_access_group` | `model_hr_rfid_access_group` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_officer_access_group_c_rel` | `model_hr_rfid_access_group_contact_rel` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_access_group_door_rel` | `model_hr_rfid_access_group_door_rel` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_access_group_door_rel` | `model_hr_rfid_access_group_door_rel` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_officer_access_group_e_rel` | `model_hr_rfid_access_group_employee_rel` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_manager_access_group_wizard` | `model_hr_rfid_access_group_wizard` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_card` | `model_hr_rfid_card` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_card` | `model_hr_rfid_card` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_card_door_rel` | `model_hr_rfid_card_door_rel` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_card_door_rel` | `model_hr_rfid_card_door_rel` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_officer_card_type` | `model_hr_rfid_card_type` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_officer_command` | `model_hr_rfid_command` | `hr_rfid.hr_rfid_group_officer` | ✓ |  |  |  |

| `access_hr_rfid_manager_command` | `model_hr_rfid_command` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_ctrl` | `model_hr_rfid_ctrl` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_ctrl` | `model_hr_rfid_ctrl` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_ctrl` | `model_hr_rfid_ctrl` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_ctrl_output_ts` | `model_hr_rfid_ctrl_output_ts` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_ctrl_output_ts` | `model_hr_rfid_ctrl_output_ts` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_viewer_ctrl_alarm` | `model_hr_rfid_ctrl_alarm` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_ctrl_alarm` | `model_hr_rfid_ctrl_alarm` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_viewer_ctrl_alarm_group` | `model_hr_rfid_ctrl_alarm_group` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_ctrl_alarm_group` | `model_hr_rfid_ctrl_alarm_group` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_ctrl_emergency_group` | `model_hr_rfid_ctrl_emergency_group` | `hr_rfid.hr_rfid_group_viewer` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_ctrl_emergency_group` | `model_hr_rfid_ctrl_emergency_group` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_manager_ctrl_io_table_row` | `model_hr_rfid_ctrl_io_table_row` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_ctrl_io_table_wiz` | `model_hr_rfid_ctrl_io_table_wiz` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ |  |

| `access_hr_rfid_viewer_ctrl_th` | `model_hr_rfid_ctrl_th` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_ctrl_th` | `model_hr_rfid_ctrl_th` | `hr_rfid.hr_rfid_group_viewer` | ✓ | ✓ |  |  |

| `access_hr_rfid_viewer_ctrl_th_log` | `model_hr_rfid_ctrl_th_log` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_ctrl_th_log` | `model_hr_rfid_ctrl_th_log` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_ctrl_ts_line` | `model_hr_rfid_ctrl_ts_line` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_ctrl_ts_line` | `model_hr_rfid_ctrl_ts_line` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_manager_ctrl_ts_week_wiz` | `model_hr_rfid_ctrl_ts_week_wiz` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_manager_ctrl_input_mask` | `hr_rfid.model_hr_rfid_ctrl_input_mask` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ |  |  |

| `access_hr_rfid_office_ctrl_input_mask` | `hr_rfid.model_hr_rfid_ctrl_input_mask` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_viewer_door` | `model_hr_rfid_door` | `hr_rfid.hr_rfid_group_viewer` | ✓ | ✓ |  |  |

| `access_hr_rfid_viewer_door_open_close_wiz` | `model_hr_rfid_door_open_close_wiz` | `hr_rfid.hr_rfid_view_door_open_close` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_manager_event_sys_wiz` | `model_hr_rfid_event_sys_wiz` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_event_system` | `model_hr_rfid_event_system` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_event_system` | `model_hr_rfid_event_system` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ |  |

| `access_hr_rfid_erp_manager_event_system` | `model_hr_rfid_event_system` | `base.group_erp_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_rfid_data_event_user` | `model_hr_rfid_event_user` | `hr_rfid.hr_rfid_view_rfid_data` | ✓ |  |  |  |

| `access_hr_rfid_viewer_event_user` | `model_hr_rfid_event_user` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_event_user` | `model_hr_rfid_event_user` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ |  |

| `access_hr_rfid_erp_manager_event_user` | `model_hr_rfid_event_user` | `base.group_erp_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_viewer_reader` | `model_hr_rfid_reader` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_officer_reader` | `model_hr_rfid_reader` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_officer_time_schedule` | `model_hr_rfid_time_schedule` | `hr_rfid.hr_rfid_group_officer` | ✓ |  |  |  |

| `access_hr_rfid_manager_time_schedule` | `model_hr_rfid_time_schedule` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ |  |  |

| `access_hr_rfid_officer_webstack` | `model_hr_rfid_webstack` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_webstack` | `model_hr_rfid_webstack` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_webstack_discovery` | `model_hr_rfid_webstack_discovery` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_webstack_discovery_row` | `model_hr_rfid_webstack_discovery_row` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_webstack_manual_create` | `model_hr_rfid_webstack_manual_create` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_webstack_replace_wiz` | `hr_rfid.model_hr_rfid_webstack_replace_wiz` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_officer_workcode` | `model_hr_rfid_workcode` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ |  |  |

| `access_hr_rfid_manager_workcode` | `model_hr_rfid_workcode` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_officer_zone` | `model_hr_rfid_zone` | `hr_rfid.hr_rfid_group_officer` | ✓ |  |  |  |

| `access_hr_rfid_manager_zone` | `model_hr_rfid_zone` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_zone_doors_wiz` | `model_hr_rfid_zone_doors_wiz` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_notification_officer` | `hr_rfid.model_hr_rfid_notification` | `hr_rfid.hr_rfid_group_officer` | ✓ |  |  |  |

| `access_hr_rfid_notification_manager` | `hr_rfid.model_hr_rfid_notification` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_res_partner_mass_wiz_officer` | `hr_rfid.model_res_partner_mass_wiz` | `hr_rfid.hr_rfid_group_officer` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_ws_dedup_manager` | `model_hr_rfid_ws_dedup` | `hr_rfid.hr_rfid_group_manager` | ✓ |  |  |  |

| `access_hr_rfid_rfid_data_access_group_tree` | `model_hr_rfid_access_group_tree` | `hr_rfid.hr_rfid_view_rfid_data` | ✓ |  |  |  |

| `access_hr_rfid_officer_access_group_tree` | `model_hr_rfid_access_group_tree` | `hr_rfid.hr_rfid_group_officer` | ✓ |  |  |  |

| `access_hr_rfid_manager_access_group_tree` | `model_hr_rfid_access_group_tree` | `hr_rfid.hr_rfid_group_manager` | ✓ |  |  |  |

| `access_hr_rfid_viewer_screen` | `model_hr_rfid_screen` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_screen` | `model_hr_rfid_screen` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ |  |  |

| `access_hr_rfid_viewer_screen_message` | `model_hr_rfid_screen_message` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_viewer_barcode_scan` | `model_hr_rfid_barcode_scan` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_erp_manager_barcode_scan` | `model_hr_rfid_barcode_scan` | `base.group_erp_manager` | ✓ |  |  | ✓ |

| `access_hr_rfid_manager_barcode_exchange` | `model_hr_rfid_barcode_exchange` | `hr_rfid.hr_rfid_group_manager` | ✓ |  |  |  |

| `access_hr_rfid_erp_manager_barcode_exchange` | `model_hr_rfid_barcode_exchange` | `base.group_erp_manager` | ✓ |  |  | ✓ |

| `access_hr_rfid_viewer_barcode_validator` | `model_hr_rfid_barcode_validator` | `hr_rfid.hr_rfid_group_viewer` | ✓ |  |  |  |

| `access_hr_rfid_manager_barcode_validator` | `model_hr_rfid_barcode_validator` | `hr_rfid.hr_rfid_group_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_erp_manager_barcode_validator` | `model_hr_rfid_barcode_validator` | `base.group_erp_manager` | ✓ | ✓ | ✓ | ✓ |

| `access_hr_rfid_erp_manager_barcode_auth_fail` | `model_hr_rfid_barcode_auth_fail` | `base.group_erp_manager` | ✓ |  |  |  |


### Record rules (ir.rule)

- **`ir_rule_hr_rfid_card_multi_company`** on `model_hr_rfid_card` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_access_group_multi_company`** on `model_hr_rfid_access_group` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_access_group_tree_multi_company`** on `model_hr_rfid_access_group_tree` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_zone_multi_company`** on `model_hr_rfid_zone` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_workcode_multi_company`** on `model_hr_rfid_workcode` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids + [False])]`
- **`ir_rule_hr_rfid_webstack_multi_company`** on `model_hr_rfid_webstack` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_controllers_multi_company`** on `model_hr_rfid_ctrl` - perms=`R`, groups=`global`, domain=`['|', ('webstack_id.company_id', 'in', company_ids), ('webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_controllers_multi_company_write`** on `model_hr_rfid_ctrl` - perms=`WCD`, groups=`global`, domain=`[('webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_time_schedule_multi_company`** on `model_hr_rfid_time_schedule` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_door_multi_company`** on `model_hr_rfid_door` - perms=`R`, groups=`global`, domain=`['|', '|', ('company_id', 'in', company_ids + [False]), ('webstack_id.shared_company_ids', 'in', company_ids), ('reader_ids.barcode_webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_door_multi_company_write`** on `model_hr_rfid_door` - perms=`WCD`, groups=`global`, domain=`[('company_id', 'in', company_ids + [False])]`
- **`ir_rule_hr_rfid_reader_multi_company`** on `model_hr_rfid_reader` - perms=`R`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|', '|',
                '&', ('controller_id', '=', False), ('barcode_webstack_id', '=', False),
                ('webstack_id.company_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids),
                ('webstack_id.shared_company_ids', 'in', company_ids),
                ('barcode_webstack_id.company_id', '=', False),
                ('barcode_webstack_id.company_id', 'in', company_ids),
                ('barcode_webstack_id.shared_company_ids', 'in', company_ids)
            ]`
- **`ir_rule_hr_rfid_reader_multi_company_write`** on `model_hr_rfid_reader` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|', '|', '|',
                '&', ('controller_id', '=', False), ('barcode_webstack_id', '=', False),
                ('webstack_id.company_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids),
                ('barcode_webstack_id.company_id', '=', False),
                ('barcode_webstack_id.company_id', 'in', company_ids)
            ]`
- **`ir_rule_hr_rfid_alarm_line_multi_company`** on `model_hr_rfid_ctrl_alarm` - perms=`R`, groups=`global`, domain=`['|', ('controller_id.webstack_id.company_id', 'in', company_ids), ('controller_id.webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_alarm_line_multi_company_write`** on `model_hr_rfid_ctrl_alarm` - perms=`WCD`, groups=`global`, domain=`[('controller_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_output_ts_multi_company`** on `model_hr_rfid_ctrl_output_ts` - perms=`R`, groups=`global`, domain=`['|', ('controller_id.webstack_id.company_id', 'in', company_ids), ('controller_id.webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_output_ts_multi_company_write`** on `model_hr_rfid_ctrl_output_ts` - perms=`WCD`, groups=`global`, domain=`[('controller_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_input_mask_multi_company`** on `model_hr_rfid_ctrl_input_mask` - perms=`R`, groups=`global`, domain=`['|', ('controller_id.webstack_id.company_id', 'in', company_ids), ('controller_id.webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_input_mask_multi_company_write`** on `model_hr_rfid_ctrl_input_mask` - perms=`WCD`, groups=`global`, domain=`[('controller_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_th_multi_company`** on `model_hr_rfid_ctrl_th` - perms=`R`, groups=`global`, domain=`['|', ('controller_id.webstack_id.company_id', 'in', company_ids), ('controller_id.webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_th_multi_company_write`** on `model_hr_rfid_ctrl_th` - perms=`WCD`, groups=`global`, domain=`[('controller_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_th_log_multi_company`** on `model_hr_rfid_ctrl_th_log` - perms=`R`, groups=`global`, domain=`['|', ('th_id.controller_id.webstack_id.company_id', 'in', company_ids), ('th_id.controller_id.webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_th_log_multi_company_write`** on `model_hr_rfid_ctrl_th_log` - perms=`WCD`, groups=`global`, domain=`[('th_id.controller_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_event_user_multi_company`** on `model_hr_rfid_event_user` - perms=`R`, groups=`global`, domain=`[
                '|', '|',
                '|', ('employee_id.company_id', 'in', company_ids),
                ('employee_id.company_id', '=', False),
                ('contact_id.company_id', 'in', company_ids),
                '&', ('employee_id', '=', False),
                '&', '|', ('contact_id', '=', False), ('contact_id.company_id', '=', False),
                '|', '|', '|', '|', '|', '|',
                ('reader_id.controller_id.webstack_id.company_id', 'in', company_ids),
                ('reader_id.controller_id.webstack_id.shared_company_ids', 'in', company_ids),
                ('reader_id', '=', False),
                '&', ('reader_id.controller_id', '=', False), ('reader_id.barcode_webstack_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', '=', False),
                ('reader_id.barcode_webstack_id.company_id', 'in', company_ids),
                ('reader_id.barcode_webstack_id.company_id', '=', False)
            ]`
- **`ir_rule_hr_rfid_event_user_multi_company_write`** on `model_hr_rfid_event_user` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|',
                ('employee_id.company_id', 'in', company_ids),
                ('contact_id.company_id', 'in', company_ids),
                '&', ('employee_id', '=', False),
                '&', '|', ('contact_id', '=', False), ('contact_id.company_id', '=', False),
                '|', '|', '|', '|', '|',
                ('reader_id.controller_id.webstack_id.company_id', 'in', company_ids),
                ('reader_id', '=', False),
                '&', ('reader_id.controller_id', '=', False), ('reader_id.barcode_webstack_id', '=', False),
                ('reader_id.controller_id.webstack_id.company_id', '=', False),
                ('reader_id.barcode_webstack_id.company_id', 'in', company_ids),
                ('reader_id.barcode_webstack_id.company_id', '=', False)
            ]`
- **`ir_rule_hr_rfid_event_system_multi_company`** on `model_hr_rfid_event_system` - perms=`R`, groups=`global`, domain=`[
                '|', '|', '|', '|', '|',
                '&', '&', ('controller_id', '=', False), ('webstack_id', '=', False),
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
- **`ir_rule_hr_rfid_event_system_multi_company_write`** on `model_hr_rfid_event_system` - perms=`WCD`, groups=`global`, domain=`[
                '|', '|', '|', '|',
                '&', '&', ('controller_id', '=', False), ('webstack_id', '=', False),
                '!', ('door_id.reader_ids.barcode_webstack_id', '!=', False),
                '&', ('controller_id', '=', False),
                ('webstack_id.company_id', 'in', company_ids + [False]),
                ('controller_id.webstack_id.company_id', '=', False),
                ('controller_id.webstack_id.company_id', 'in', company_ids),
                ('door_id.reader_ids.barcode_webstack_id.company_id', 'in', company_ids)
            ]`
- **`ir_rule_hr_rfid_command_multi_company`** on `model_hr_rfid_command` - perms=`RWCD`, groups=`global`, domain=`[('webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_alarm_groups_multi_company`** on `model_hr_rfid_ctrl_alarm_group` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_emergency_groups_multi_company`** on `model_hr_rfid_ctrl_emergency_group` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_card_door_rel_multi_company`** on `model_hr_rfid_card_door_rel` - perms=`R`, groups=`global`, domain=`['|', ('card_id.company_id', 'in', company_ids), '|', '|', ('door_id.company_id', 'in', company_ids + [False]), ('door_id.webstack_id.shared_company_ids', 'in', company_ids), ('door_id.reader_ids.barcode_webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_card_door_rel_multi_company_write`** on `model_hr_rfid_card_door_rel` - perms=`WCD`, groups=`global`, domain=`['|', ('card_id.company_id', 'in', company_ids), ('door_id.company_id', 'in', company_ids + [False])]`
- **`ir_rule_hr_rfid_access_group_door_rel_multi_company`** on `model_hr_rfid_access_group_door_rel` - perms=`R`, groups=`global`, domain=`['|', ('access_group_id.company_id', 'in', company_ids), '|', '|', ('door_id.company_id', 'in', company_ids + [False]), ('door_id.webstack_id.shared_company_ids', 'in', company_ids), ('door_id.reader_ids.barcode_webstack_id.shared_company_ids', 'in', company_ids)]`
- **`ir_rule_hr_rfid_access_group_door_rel_multi_company_write`** on `model_hr_rfid_access_group_door_rel` - perms=`WCD`, groups=`global`, domain=`['|', ('access_group_id.company_id', 'in', company_ids), ('door_id.company_id', 'in', company_ids + [False])]`
- **`ir_rule_hr_rfid_barcode_exchange_multi_company`** on `model_hr_rfid_barcode_exchange` - perms=`RWCD`, groups=`global`, domain=`['|', ('webstack_id.company_id', '=', False), ('webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_barcode_scan_multi_company`** on `model_hr_rfid_barcode_scan` - perms=`R`, groups=`global`, domain=`[
                '|', '|', '|',
                ('card_id.company_id', 'in', company_ids),
                ('employee_id.company_id', 'in', company_ids),
                ('contact_id.company_id', 'in', company_ids),
                '&', '&', '&',
                '|', ('webstack_id.company_id', '=', False), ('webstack_id.company_id', 'in', company_ids),
                ('card_id', '=', False),
                ('employee_id', '=', False),
                '|', ('contact_id', '=', False), ('contact_id.company_id', '=', False)
            ]`
- **`ir_rule_hr_rfid_barcode_scan_multi_company_write`** on `model_hr_rfid_barcode_scan` - perms=`WCD`, groups=`global`, domain=`['|', ('webstack_id.company_id', '=', False), ('webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_screen_multi_company`** on `model_hr_rfid_screen` - perms=`RWCD`, groups=`global`, domain=`['|', ('webstack_id.company_id', '=', False), ('webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_screen_message_multi_company`** on `model_hr_rfid_screen_message` - perms=`RWCD`, groups=`global`, domain=`['|', ('screen_id.webstack_id.company_id', '=', False), ('screen_id.webstack_id.company_id', 'in', company_ids)]`
- **`ir_rule_hr_rfid_barcode_validator_multi_company`** on `model_hr_rfid_barcode_validator` - perms=`R`, groups=`global`, domain=`[('company_id', 'in', company_ids + [False])]`
- **`ir_rule_hr_rfid_barcode_validator_multi_company_write`** on `model_hr_rfid_barcode_validator` - perms=`WCD`, groups=`global`, domain=`[('company_id', 'in', company_ids + ([False] if user.has_group('base.group_system') else []))]`
- **`hr_rfid_group_officer_department_cards_rule`** on `hr_rfid.model_hr_rfid_card` - perms=`RWCD`, groups=`hr_rfid_view_own_department`, domain=`[('employee_id.department_id', 'in', user.employee_ids.department_id.ids)]`
- **`hr_rfid_view_own_department_employees_rule`** on `hr.model_hr_employee` - perms=`RWCD`, groups=`hr_view_own_department`, domain=`[('department_id', 'in', user.employee_ids.department_id.ids)]`
- **`hr_rfid_view_own_department_department_rule`** on `hr.model_hr_department` - perms=`RWCD`, groups=`hr_view_own_department`, domain=`[('id', 'in', user.employee_ids.department_id.ids)]`
- **`hr_rfid_group_view_own_department_events_rule`** on `hr_rfid.model_hr_rfid_event_user` - perms=`RWCD`, groups=`hr_rfid_view_own_department`, domain=`[('employee_id.department_id', 'in', user.employee_ids.department_id.ids)]`
- **`hr_rfid_group_view_own_department_scans_rule`** on `hr_rfid.model_hr_rfid_barcode_scan` - perms=`RWCD`, groups=`hr_rfid_view_own_department`, domain=`[('employee_id', '!=', False), ('employee_id.department_id', 'in', user.employee_ids.department_id.ids)]`


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Cron jobs

- **`hr_rfid_set_card_active_inactive_status`** (HR RFID: Check card activation status) on `model_hr_rfid_card`, runs every 1 minutes, active=True
- **`hr_rfid_sync_ctrl_clock_cron`** (HR RFID: Synchronize controller clocks) on `model_hr_rfid_command`, runs every 3 hours, active=True
- **`hr_rfid_read_ctrl_status_cron`** (HR RFID: Read controller statuses) on `model_hr_rfid_command`, runs every 5 minutes, active=True
- **`hr_rfid_check_module_presence_cron`** (HR RFID: Check module presence) on `model_hr_rfid_webstack`, runs every 5 minutes, active=True
- **`hr_rfid_ws_republish_cron`** (HR RFID: Real-time command re-publish) on `model_hr_rfid_command`, runs every 1 minutes, active=True
- **`hr_rfid_barcode_expire_cron`** (HR RFID: Barcode answers not confirmed) on `model_hr_rfid_barcode_scan`, runs every 1 minutes, active=True
- **`hr_rfid_screen_message_cron`** (HR RFID: Screen messages without an answer) on `model_hr_rfid_screen_message`, runs every 1 minutes, active=True
- **`hr_rfid_barcode_reprocess_cron`** (HR RFID: Barcode requests handled again) on `model_hr_rfid_barcode_exchange`, runs every 10 minutes, active=True
- **`hr_rfid_write_holidays_cron`** (HR RFID: Public holidays in the controllers) on `model_hr_rfid_ctrl`, runs every 1 days, active=True
- **`hr_rfid_write_cards_cron`** (HR RFID: Cards of a controller in a new mode) on `model_hr_rfid_ctrl`, runs every 1 hours, active=True
- **`hr_rfid_count_cards_cron`** (HR RFID: Count the cards in the controllers) on `model_hr_rfid_ctrl`, runs every 1 days, active=True

### Data records summary

- `ir.actions.act_window`: 48 record(s)
- `ir.cron`: 11 record(s)
- `hr.rfid.event.user`: 11 record(s)
- `hr.rfid.card.type`: 10 record(s)
- `ir.actions.server`: 10 record(s)
- `hr.rfid.card`: 7 record(s)
- `onboarding.onboarding.step`: 5 record(s)
- `hr.rfid.access.group.employee.rel`: 5 record(s)
- `hr.rfid.door`: 4 record(s)
- `hr.rfid.reader`: 4 record(s)
- `ir.config_parameter`: 3 record(s)
- `hr.department`: 3 record(s)
- `hr.rfid.workcode`: 3 record(s)
- `ir.actions.report`: 3 record(s)
- `hr.rfid.ctrl`: 2 record(s)
- `hr.rfid.access.group`: 2 record(s)
- `hr.rfid.barcode.validator`: 1 record(s)
- `mail.template`: 1 record(s)
- `onboarding.onboarding`: 1 record(s)
- `res.lang`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**OWL components**: `OnboardingBanner`


**JS files** (2): `static/src/components/onboarding/onboarding.js`, `static/src/views/onboarding_anywhere/onboarding_anywhere.js`


**SCSS files** (4): `static/src/scss/_variables.scss`, `static/src/scss/card_foldable_badge_report.scss`, `static/src/scss/card_full_page_ticket_report.scss`, `static/src/scss/card_full_page_ticket_report_pdf.scss`


**QWeb templates** (2): `static/src/components/onboarding/onboarding.xml`, `static/src/views/onboarding_anywhere/onboarding_anywhere.xml`


**QWeb templates in XML data, rendered by the server** (5): `card_barcode_report_template_foldable_badge`, `hr_rfid_card_report_template_foldable_badge`, `res_partner_report_template_foldable_badge`, `hr_employee_report_template_foldable_badge`, `card_barcode_report_template_formatted_address`


**Asset bundles extended in the manifest**: `web.assets_backend`, `web.report_assets_common`, `web.report_assets_pdf`, `web.assets_unit_tests` (tests only), `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (34): `static/tests/onboarding_banner.test.js`, `static/tests/onboarding_in_any_view.test.js`, `static/tests/tours/access_group_add_door_tour.js`, `static/tests/tours/add_webstack_tour.js`, `static/tests/tours/barcode_tours.js`, `static/tests/tours/card_assign_tour.js`, `static/tests/tours/card_filters_tour.js`, `static/tests/tours/cards_are_counted_tour.js`, `static/tests/tours/command_unanswered_tour.js`, `static/tests/tours/dates_of_access_tour.js`, `static/tests/tours/department_default_group_tour.js`, `static/tests/tours/event_lifetime_tour.js`, `static/tests/tours/event_search_by_name_tour.js`, `static/tests/tours/every_door_opens_tour.js`, `static/tests/tours/find_card.js`, `static/tests/tours/guard_buttons_tour.js`, `static/tests/tours/hardware_is_opened_tour.js`, `static/tests/tours/lists_open_from_hardware_tour.js`, `static/tests/tours/lost_card_tour.js`, `static/tests/tours/module_approval_tour.js`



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

<figure id='fig-static-src-img-how-to-fold-1-png'>

![How To Fold 1](static/src/img/how_to_fold_1.png)

<figcaption>How To Fold 1</figcaption>
</figure>

> Tags: `how`, `fold`

<figure id='fig-static-src-img-how-to-fold-2-png'>

![How To Fold 2](static/src/img/how_to_fold_2.png)

<figcaption>How To Fold 2</figcaption>
</figure>

> Tags: `how`, `fold`

<figure id='fig-static-src-img-how-to-fold-3-png'>

![How To Fold 3](static/src/img/how_to_fold_3.png)

<figcaption>How To Fold 3</figcaption>
</figure>

> Tags: `how`, `fold`

<figure id='fig-static-src-img-how-to-fold-4-png'>

![How To Fold 4](static/src/img/how_to_fold_4.png)

<figcaption>How To Fold 4</figcaption>
</figure>

> Tags: `how`, `fold`

<figure id='fig-static-src-img-report-foldable-badge-background-png'>

![Report Foldable Badge Background](static/src/img/report_foldable_badge_background.png)

<figcaption>Report Foldable Badge Background</figcaption>
</figure>

> Tags: `report`, `foldable`, `badge`, `background`

<figure id='fig-static-src-img-report-full-page-ticket-background-png'>

![Report Full Page Ticket Background](static/src/img/report_full_page_ticket_background.png)

<figcaption>Report Full Page Ticket Background</figcaption>
</figure>

> Tags: `report`, `full`, `page`, `ticket`, `background`


## FAQ & Troubleshooting <a id='faq'></a>

### Curated (docs/faq.md)

##### How Odoo talks to a module

How Odoo answers the reports of an RFID module and delivers its commands to the
controllers - for whoever maintains or supports this module.

###### The command queue (`controllers/polimex.py`)

- **`CMD_ANSWER_TIMEOUT_S`** *(scalar)* = `15` - how long a command handed to a module may stay unanswered before it counts as lost; shared by the classic delivery and the real-time channel
- **`CMD_MAX_RETRIES`** *(scalar)* = `5` - how many times a lost command is handed over again
- **`ROUTINE_COMMANDS`** *(collection)* = `('D7', 'B3')` - the clock and the status reading: `single_attempt`, one system event when the controller stops answering them
- **`ERROR_NO_ANSWER`** = `'30'`, **`ERROR_CONTROLLER_SILENT`** = `'20'` - the reasons a command is closed for
- **`WS_CMD_REPUBLISH_TIMEOUT_S`** = `CMD_ANSWER_TIMEOUT_S` (15) and **`WS_CMD_MAX_RETRIES`** = `CMD_MAX_RETRIES` (5) in `models/hr_rfid_command_ws.py` - the real-time channel uses the same limits

###### Commands in `hr.rfid.command`

- **`_next_waiting(self, webstack)`**
  - The next command to hand to a module: a door opened or closed from the
    screen first (unless an older command about the same output waits), then
    the oldest in `Wait`. The one rule
    for both deliveries - `hr.rfid.webstack.check_for_unsent_cmd` (the reply
    to a module's report) and the real-time channel
    (`_ws_publish_next_command`, `_ws_on_connect_sync`).
- **`_is_still_awaited(self)`**
  - True while less than `CMD_ANSWER_TIMEOUT_S` (15 s, `controllers/polimex.py`)
    has passed since `sent_at`: the module may still be carrying the command
    out. A command with no `sent_at` (from before the field existed) counts
    as overdue.
- **`_may_be_sent_again(self)`**
  - False for a `single_attempt` command and once `retries` reached
    `CMD_MAX_RETRIES` (5).
- **`_close_unanswered(self, error='30')`**
  - Gives a command up: `status='Failure'`, the reason in `error` ('30' no
    answer from the module, '20' the module said the controller was silent),
    `ex_timestamp`. The controller's log gets a system event naming the
    command, the card and the number of attempts ("No answer came to ..." -
    whether the controller carried it out is not known). Routine upkeep
    (`ROUTINE_COMMANDS`: D7, B3) gets its event once, when the controller
    stops answering (`_controller_was_answering`), not at every failure after
    it. The event is written inside a savepoint: a failure to write it is
    logged and never keeps the command open. A `single_attempt` command that
    is not upkeep (a door opened or closed from the screen, an answer to a
    card) says instead that it is not sent again, because it was meant for
    that moment.
- **`_finds_the_line_taken(self, error)`, `_wait_for_the_line(self, error, post_data)`, `_held_by_the_line(self)`**
  - The module refused the command without trying: '15' (it writes firmware to
    a controller), '23' (a program uses the module as a bridge), or '24' (no
    room) with the attempts used up. The command goes back to `Wait` without
    spending an attempt, `hr.rfid.webstack.line_taken_until` is set
    `LINE_TAKEN_PAUSE_S` (60 s) ahead and one line goes to the controller's
    log for the whole episode. What was meant for the moment, and upkeep, is
    closed instead. During the rest `_next_waiting` hands over only commands
    meant for the moment that do not wait behind an older one about the same
    output. After it the next report of the module, or
    `_ws_republish_cron` in real time, offers the first waiting command again.
  - The module says it for itself: `id` 255, `c` "FF", `e` 23 or 24 with HTTP
    200, or HTTP 503 with `{"response": {"e": 15}}` on a direct call
    (`_says_the_line_is_taken`); `parse_response` matches it to the command
    that is out.
- **Error '22' (the answer came damaged)** is repeated like '20' and closed by
  `_close_unanswered` with its own text; a `single_attempt` command is not
  repeated.
- **`_meant_for_the_moment(self)`**
  - `single_attempt` and not routine upkeep. Such a command that Odoo could
    not hand straight to a module it reaches (`_not_delivered_directly`,
    `hr.rfid.ctrl._base_command`) is closed at once instead of waiting for
    the module's next report; upkeep still waits.
- **`_gc_clean_old_commands(self)`** *(autovacuum)*
  - Removes commands created more than 14 days ago, except those still to be
    delivered: `Wait` or `Process` and in `_KEPT_UNTIL_DELIVERED` (D1 the
    rights of a card, D3 a time schedule, D4 the public holidays) or the erasing of all cards
    (DC 0303). A card taken away while the module
    was out of touch for weeks still reaches the controller; an old clock,
    setting or door opened from the screen does not.
- **`_queue_card_change(...)`**
  - The one place a card's D1 is queued (`add_remove_card`,
    `_add_remove_card_relay`). The change joins only the LAST waiting command
    of the card at that controller, a right taken away is always said, and
    waiting commands it settles completely are dropped - so the controller
    ends with the last decision, whatever waited. It never joins a command
    waiting ahead of an erasing of all cards, one of another module, or one
    already sent (the module answers those from memory).
- **`_queue_new(vals)`**
  - Every command is written down here. One that sets a state
    (`_SETS_A_STATE`: a schedule, the I/O table, a lasting output, the mode,
    the input masks) drops the waiting ones that set the same thing. Line 00
    of the I/O table (D9) is the whole table and is about every line: it drops
    the waiting lines, a line does not drop the table waiting before it. The
    line number is a byte in hex (`change_io_table`): line 11 is `0B`.
- **`resend_action(self)`**
  - Refuses a command that a newer one about the same card or setting has
    replaced (`_newer_about_the_same`); of a card's command, the rights nothing
    newer has settled are queued as a new one, and an I/O table goes with the
    lines changed since. An old erasing of all cards is
    refused once cards were written after it.
- **`_follow_moved_controllers(controllers)`**
  - Called when a module is replaced: the undelivered rights and settings go
    to the new module; a door opened for a moment does not.
- **The time of an output (DB)** (`hr.rfid.ctrl._output_time`)
  - A byte in hex, 1-255. With `rfid_output_once` in the context (Open, Close,
    "Open / close doors") 99 counts as seconds; without it 99 means "until
    changed", and 0 always does. What a controller does with it is its own:
    iCON50, iCON110 and iCON111 stay on at 99 and turn the output over at 98 (an
    opening for either is sent as 97), every other one stays on at 0 and counts
    the rest (`controllers/polimex.py`,
    `OUTPUT_*`).
  - A door output that is to stay on is switched off first on iCON115, iCON130,
    iCON180 and the hotel reader (`change_output_state` queues both, sending a
    failed one again does too): "stays on" does not stop an opening that already
    counts, and it would lock the door when it ends. A card or an exit button
    used later starts a new count and the door locks after it.
  - The "off" of such a pair is never sent again alone: it would close the door
    the "on" has opened. Send the "on" again, it brings its own "off".
  - On upgrade to 19.0.2.36.25 the commands already written get the numbers the
    module reads. An output switched on for "99" that is not delivered yet stays
    153 seconds: the row does not say whether the door was to stay unlocked.
- **`write_io_table_cmd` on iCON180 and the hotel RF189** (`ALARM_STATE_IN_IO_TABLE_HW_VERSIONS`)
  - Out5 - Out8 of rows 27 and 28 hold which alarm lines are on. A whole table
    (D9 with line 00) from Odoo's copy would switch them off, so these
    controllers never get one: rows 1-26 go one by one, rows 27 and 28 are read
    (F9 1B, 1C) and written with the state just read, only if their delays
    differ (`_write_alarm_delays`). No answer to the reading: nothing is
    written and a system event says so. A failed table or row of these is resent
    the same way.
  - The RF189 (`ALARM_LINES_SWITCHED_IN_IO_TABLE_HW_VERSIONS`) takes no B0: OUT8
    of row 27 is the only way to switch its lines, one bit for each. The screen
    sends it only when the person changed it since the opening
    (`alarm_lines_shown`); `alarm_delays_asked` is then OUT8 and the delays (10
    characters), otherwise the delays alone (8). A later save that leaves OUT8
    keeps a switching still waiting; a lost row is asked again with it
    (`_alarm_delays_it_writes`). Not carried out, a system event says so.
    The firmware reads the row only at start, so a change works after a power
    cycle. An older hotel firmware says hw 10; its hotel readers tell it apart
    (`_switches_alarm_lines_in_io_table`).
  - What reads or changes that state goes in the order asked, also on a module
    Odoo reaches directly (`_waits_behind_alarm_rows`): the rows, a reading
    after them (F9), the switching of alarm lines (B0) and the status after it
    (B3). `io_table` keeps rows 27 and 28 as the controller told them until it answers
    the D9 that changes them; the
    screen opens with those still waiting (`_io_table_with_delays_asked`).
  - From the firmware source (protocol team, 22.12.2026), not tried on a device.
- **`_waits_behind_another(self)`**
  - A module Odoo reaches directly is handed a new command at once, after the
    older ones about the same output or I/O table line that still wait
    (`_after_what_waits_before`). If one of them gets no answer the new one waits
    too: the older one, handed over later, would undo it.
- **`_controller_was_answering(self)`**
  - True unless the controller's previous finished command was closed for no
    answer ('30' or '20'); True when there is none before.

###### Replies and reports (`controllers/main.py`, `models/hr_rfid_webstack.py`)

- **The shape of the reply** is settled per request by `_decode_post` and kept on the request (`request.rfid_reply_shape`: `json_rpc`, `id`, `plain`), never on the controller object, which is shared by every request. `_make_response` reads it: JSON-RPC envelope, plain JSON for a 100.1 (serial starting with '4'), and for a 10.3 an empty body or `{"cmd": {...}}` and nothing else - no `status`, no `ws` block.
- **One command out at a time** (`check_for_unsent_cmd`): while ANY command in `Process` is still awaited nothing is handed over and none is re-sent; once all are overdue, those that may not be sent again are closed (`_close_unanswered`), the oldest of the rest is re-sent (`retries + 1`), and with none left the next waiting one goes out in the same reply.
- **What the module answers to a command** (`parse_response`): `e=20` (controller silent) in the reply to a report re-sends the command in place (`_retry_command`) or closes it with '20'; on a delivery of its own (`direct_cmd=True`: the real-time channel, a module Odoo reaches) it goes back to `Wait` with `retries + 1` or is closed, because no reply carries a command there. `e=24` (module full) puts the command back to `Wait`. Neither re-queues a `single_attempt` command: it is closed.
- **On reconnect** (`_ws_on_connect_sync`): a `Process` command that may not be sent again is closed if its time is up, and holds the slot if it is still awaited; so does a command the module took in the reply to a report (`sent_on_channel` False) while it is still awaited - it has no id the module knows, and published now it would be carried out a second time. Otherwise the oldest `Process` command is published again (one of the channel is recognised by the module by its id), else the next waiting one.
- **A controller that has not described itself** (`_hw_description_is_on_its_way`): a card event for a controller with no `hw_version` is answered 400 while its F0 is `Wait`/`Process` (asked here if it never was), with a system event that keeps the report. After an F0 that ended without describing it, the event is noted ("Could not find a reader with that id") and accepted, so the module is not held back.
- **`_reply_with_command(command, status_code)`** - used by the reports that are answered with a command of their own (event 30 the clock, event 25/31 the status reading, an unknown controller its F0): the command goes out in the reply only when nothing else is out; otherwise it waits its turn.
- **`single_attempt`** commands are never re-sent: the answer to event 64 (DB, and DB2 for vending credit) and routine upkeep.
- **The answer to event 64** (a controller in external database mode asks about a card it does not keep) follows the same rights Odoo writes to the controllers that keep their cards (`hr.rfid.card._doors_it_opens_now`): the card is valid now (`card_ready`) and of the door's card type; the owner's place in the access group has started, has not expired and has visits left; the doors of inherited groups count; and the door's time schedule in that group covers the controller's local time (server time plus the module's time zone, `hr.rfid.time.schedule._lets_in_at`: Monday-first weekday rows, the last minute of a period included, schedule 0 at any time, 00:00-00:00 unused, the Holiday row on a public holiday of the company when the schedule has `use_holidays`). A group whose minimum time between passes is not over opens nothing - the member's group and, for an inherited door, the group the door comes from. A relay controller opens only the doors the card opens now.
- **Hours on public holidays** (`hr.rfid.time.schedule.use_holidays`, off by default): the days are the company's `resource.calendar.leaves` without a resource (`_public_holidays`: for every calendar or for the company's own; a day counts when the holiday covers its noon in the company's time zone; a year ahead). `hr.rfid.ctrl._write_holidays` sends the nearest 32 as D4 (day and month in BCD, as in the clock: 25 December is 25 12) to list 8, before the schedule (D3), whose last byte says which list its Holiday row goes by (`_for_the_controller`: 08 with the switch on; with it off, the list another software set, never ours). `holidays_written` keeps what was sent: the daily job `hr_rfid_write_holidays_cron`, also run when a public holiday is entered, changed or deleted, sends only where it differs. A D4 or a D3 that failed on such a controller leaves '?' there: the form of the schedule names it, and the job sends the days and the schedules again, also when the switch was turned off. iCON50 has neither command (`NO_HOLIDAYS_HW_VERSIONS`): it is named on the form of the schedule.
- **Which reader asked (relay iCON115 and iCON EL, hardware 31)** (`_reader_asking_in_event_64`): both readers report the same `reader`; the real one is the second of the four 3-digit numbers in `dt` (characters 11-12 when `reader` is 1, characters 9-10 when `reader` is 0 - the builds that send the numbers before the reader byte). The rights, the answer (3/4 for reader 1, 7/8 for reader 2) and the event follow that reader. In modes 1 and 3 all relays answer to both readers (`_doors_answering_to`), in mode 2 each reader has its own. In mode 3 the answer carries the number of ONE relay, in modes 1 and 2 a bit for each (`_relay_answer_to_event_64`); "open" never goes out without a relay. Hardware 30 and 32 keep the answer they always had.
- **The door of a passage on a relay controller** (`_door_named_by_event`): mode 3 names one relay by number, modes 1 and 2 carry a bit for each; one bit among the relays of that reader is one door, several bits name none and the door is taken from the card's own doors as before. The builds that send the numbers before the reader byte report what is left after counting off the relay boards (floor 10 as 2), so in mode 3 their passage is kept for the one relay the card may open there.
- **Visits through an inherited door** count on the membership that gave the door (`filter_by_door` reads `all_door_ids`): a day pass whose group includes the gym is used up at the gym door.
- **The working time editor** numbers a day's periods 1-4 and keeps every minute on save (whole minutes, rounded; the 4th period's end is read in full).
- **A report that fails here** is recorded as a system event with the traceback AND the raw report (`with_context(keep_report=True)` bypasses the "save communications" setting, up to `KEPT_REPORT_MAX_CHARS` = 20000): a 10.3 reads an empty reply as "accepted" and forgets the event, so this record is its only copy. The kept copy leaves out the module's key (`_report_without_key`). Only for a module that has proved its key; before that the report is kept only if the site keeps its communication. The work on the report runs inside a savepoint (`post_event`, and the vending override): a failure undoes what was half done, and the record can still be written after a database error. The real-time channel does the same per event (`_ws_on_event_batch`).
- **The module's own inputs and outputs** (`models/hr_rfid_webstack_io.py`): a 100.1 sends a block for every change (`io_event` by `POST /hr/rfid/event` or as a real-time message) and repeats it until it is told 200. `hr.rfid.ws.dedup` claims serial + kind + `boot` + `n` (`_message_key`), one claim for both ways; the claim is taken back with everything else when the block fails (500, the module sends it again). 400 = it cannot be read and is not wanted again. A change is a system event of its own (context `sys_ev_own_row` skips the counting together of `_check_duplicate_sys_ev`); a block without `kind`, `num`, `on` updates the state, and is how a module says that a connected device stopped or is back. With `"io_points": 1` beside `io_event` (announced by the module and answered by Odoo, `_io_welcome`) the lists go on with the inputs and outputs of the connected devices: `null` is a number nothing stands behind, -1 one whose device does not answer; `_io_record_silence` writes one event for all that stopped and one for all that are back, and `silent` in `io_report` is what was told. A block with a change does not tell it (its time is that of the change); after a loss the module sends the state alone, which settles it. An older block never replaces a newer state of the same `boot`. Odoo says that it takes the blocks (`"io_event": 1`) only to a module that announces them: in the heartbeat, or in `cap` of the hello (`_ws_hello_ack_from`, polimex_ws 19.0.1.7.0; with an older one the real-time connection stays silent about it). Everybody else gets the reply as it always was.
- **`no_password`** of a module comes from `health.no_password` of its heartbeat, hello or real-time heartbeat. Silence clears it.
- **The condition of a module** (`models/hr_rfid_webstack_health.py`): the same `health` object carries `rst`, `cnt`, `img`, `elf`, `up`, `mem`, `blk` and, after something the module did by itself, `evt`. `polimex_ws` (19.0.1.8.0 or newer) reads it and keeps it on `polimex.ws.endpoint` (`_ws_take_health`), once for the device; the module has the `ws_*` fields through `_inherits`. Real-time messages are read by `polimex_ws` itself; the heartbeat over HTTP by `_take_health_from_heartbeat`, in a savepoint: a failure is a system event, and the heartbeat is answered. `_ws_on_health_event` writes a restart (`evt.c` 1) or a return to the previous firmware (2) in the system events, once for an event, however many times and over whichever connection the module repeats it. No `health` in a heartbeat keeps what is known.
- **A report with no key** is refused like a wrong key (400, "Webstack key and key in json did not match"); it used to raise.
- **A refused report** (wrong key, archived module) is written by `webstack._report_a_refusal`: one row per reason, counted in `occurrences`. The payload is not compared (context `rfid_any_payload`), because a module counts its own reports in it; for every other system event it still is.
- **Events 27/28** (alarm zone delay) are logged and acknowledged; they used to raise.
- **A late passage** (`hr.rfid.zone._passage_is_overtaken`): a granted passage more than `LATE_PASSAGE_AFTER_MINUTES` (10) old on arrival, with a newer one of the same person through a door of the zone, does not change the zone's people or the anti-passback flags; it is still recorded and still counts for attendance by its own time. A "newer" passage stamped after the server's own time is not counted (a controller with its clock ahead), and a passage that is not late always moves the zone. Each skip is logged at INFO with both passages.
- **Vending without a server for it** (`_hw_vending_request_for_balance`): logged as "the vending add-on is not installed here" and accepted. Reached only on a site without `hr_rfid_vending`: the add-on overrides `_hw_parse_event` and answers the reports of vending controllers itself, on the classic route and in real time alike.

###### The inputs of a controller (`hr.rfid.ctrl.input.mask`)

- **FB (read) and DD (write)** carry seven inputs to a byte
  (`INPUTS_IN_A_MASK_BYTE`), two bytes of inputs and two of outputs (relay
  controllers). Bit 1: active when closed. Before 19.0.2.37.8 the second byte
  was read as zeros, and the next change of any input wrote it back: the
  emergency input of iCON130, iCON180 and the turnstile was turned over and the
  doors stayed open.
- **`inputs_known`**: the controller has answered FB. Until then
  `write_input_masks_cmd()` asks (FB) instead of writing; what a person changed
  carries `waits_to_be_sent` (`relay_output_mask_waits` for the relay outputs)
  and `process_input_masks()` sends it after the answer. A controller that never
  answered is asked again with the clocks (`_send_inputs_still_waiting`, every
  3 hours); one replaced by another device, or that reports another firmware,
  is asked anew. An answer too short for the inputs the controller has is not
  taken (a warning in the log). **Read Input Masks** on the form asks at any time.
- An FB answer older than a DD still waiting is left aside: it is the state
  before that change. A failed DD sent again is made from the inputs as they
  are set now; when they are no longer as it asked, it is not sent and the
  screen says so.
- **Outputs turned over** (`outputs_turned`, `outputs_known`): the last two
  bytes say which outputs the controller works the other way round. They are set
  with another program, kept from FB and written back with every change of an
  input; before 19.0.2.38.43 Odoo wrote zeros there and the output went back to
  normal. iCON110 and iCON111 report them in the third byte and are told in the
  second. The upgrade to that version asks (FB) every controller read before it;
  a change of an input waits for the answer. A vending machine does not say
  output 8 while its input 8 is active when closed: what was known of it stays.
  On a relay controller the relay output setting decides.
- **Upgrade to 19.0.2.37.8**: controllers with more than 7 inputs and relay
  controllers are asked again. One whose emergency input was already turned over
  shows the warning on its form after it answers - check the input there.

###### Cards and their schedules

- **`hr.rfid.card._update_cards()`** (every minute)
  - Switches on the cards whose start has come (the same moment as in
    `card_ready()`), with or without an end and however long ago, gives their
    doors to those that were on before their start, and stops the ones whose end
    has passed. Each card is changed by itself
    (`models/each_by_itself.py`, `each_by_itself()`), in its own savepoint and
    under its own lock; the scheduled run commits after each. A refusal is
    written once in the history of the card, a clash with another run is only
    tried again the next minute.
  - `hr.rfid.access.group.*.rel._check_expirations()` goes the same way: the
    accesses that end first, then those that begin; a refusal is written in the
    history of the person. The steps of `do_cron_jobs()` do not stop one another.
  - A card created with `active=False` and a start not ahead gets
    `stopped_by='hand'`, and is not switched on by time. The same for one that
    waits for its start and is archived, or written `active=False` without new
    dates.
  - Only a date that really changes takes the `hand` mark away; the same dates
    written again, another number or an end date that is cleared do not.
  - A start chosen on the form sends `waits_for_start`: whether the card is on
    is then decided when it is saved, not when the date was chosen.
- **`add_acc_gr(access_groups, expiration=None)`** on the employee and the contact
  - A group the person already has keeps its end date when `expiration` is not
    given; `False` removes the date, a date replaces it. A date already passed
    stays too: applying the default group of a department to everyone names the
    people whose access has expired.

- **`hr.rfid.card._take_the_doors_of_the_holder(old_pin)`**
  - A card given to another person opens what that person may open NOW: access
    expired, not started or with its visits used up gives no door
    (`_filter_active`), and the schedule, alarm right and PIN are the new
    holder's. The upgrade to 19.0.2.37.8 takes from the cards the doors only
    such idle access gives; a schedule left from an earlier holder is corrected
    by "Reload cards" on the controller or by the next change of the card.

- **`hr.rfid.ctrl._cards_were_counted(count)`**
  - The answer to F2 at position 0: the number of records in the card table, on
    every model with cards. Asked by `_ask_how_many_cards()` from the daily
    `_cron_count_the_cards()`, from "Reload cards" and after the last portion of
    a renewal. Compared with `_cards_it_should_hold()` (distinct cards of
    `hr.rfid.card.door.rel` for the doors of the controller) only when no D1 and
    no erasing waits; `cards_difference_told` keeps the difference last reported,
    so the same one is reported once and again after a reload that did not help. A temperature controller answers the same question
    with the number of its sensors and is not compared.

- **`hr.rfid.access.group.door.rel._check_schedule_fits_the_controller()`**
  - Refuses a schedule above what the door's controller holds for a card: `hr.rfid.ctrl._card_schedule_max()` from `controllers/polimex.py` `CARD_SCHEDULE_MAX` (protocol D47: iCON130/iCON180/hotel 0-3, iCON110/iCON115/turnstile 0-15, others no known limit). The controller would otherwise refuse the whole card write (e=4). A new choice on an iCON115 (hotel too) or a turnstile is held to 0-8 (`_working_card_schedule_max()`, `WORKING_CARD_SCHEDULE_MAX`): they take 9-15 and do not keep their hours; what a transfer brings is held to 0-15. A controller that refuses a card anyway is explained in its system events by `hr.rfid.command._explain_a_refused_card_schedule()` (D1 with error 4 and a schedule above the limit).
- **`hr.rfid.card.door.rel.get_ts_code_string()`**
  - The card's schedule for each of the four readers, every reader of the door included. The card write itself does not read it: `hr.rfid.command.add_card` sends one D1 per reader, merged per slot by `hr.rfid.ctrl.add_remove_card`.
- **`hr.rfid.card._number_as_kept(number, card_type)`**
  - The number in the form the card stores it, or a refusal, applied in
    `create` and `write` BEFORE the ORM takes the value. The `number` field
    has `size=10` and the ORM cuts a longer value to fit (Char.convert_to_cache),
    so no constraint ever saw a number that was too long: the card was saved
    under its first 10 characters. Calls the card type's
    `check_and_fix_card_numer` (leading zeros; a number plate without its
    separators) and raises when the result is longer than the field.

###### Searching the user events by name (`hr.rfid.event.user`)

- **`_search_name(self, operator, value)`** - the search method of the computed,
  unstored `name` (first field of the events' search view and part of
  `_rec_names_search`, so also the name search of an event link): `like` /
  `ilike` become an OR over `employee_id.name`, `contact_id.name`,
  `door_id.name` and the `event_action` keys whose label, in the searcher's
  language, contains the text (`_search_name_actions`); `in` (what `=` and
  "is set" arrive as) reads each exact name back into action, owner and door
  (`_search_name_equal`), and `False` matches nothing because every name
  holds the action; a negative operator returns `NotImplemented` and the ORM
  negates the positive search. `hr.rfid.vending.event` inherits it and
  overrides `_search_name_containing` / `_search_name_equal` for sales, whose
  name is "product - buyer". Without it every text search in that box raised "Cannot convert
  hr.rfid.event.user.name to SQL because it is not stored" (client case,
  10.11.2026).

###### The barcode entry (`controllers/main.py`, `models/hr_rfid_barcode_*.py`)

- **Addresses:** `POST /hr/rfid/barcode`; the same documents are also recognised
  at `/v11` and `/hr/rfid/event` (`_is_barcode_request`). The answer is a bare
  JSON array of commands with status 200; every refusal is the same 403 with an
  empty body (unknown serial, wrong key, module switched off, locked serial, a
  body that cannot be read). A body that is not UTF-8 is read as Latin-1 at all
  three addresses, so the bytes of a code are kept. The answer is never longer
  than 1900 bytes, because a module reads 2048: commands that do not fit are not
  sent and their scans end as `unconfirmed`.
- **Limits, from what the firmware can send** (a batch of 20 scans, a buffer of
  6144 bytes at the reader port, a code sent twice): a body of 128 KiB
  (`BARCODE_BODY_MAX_BYTES`), 100 scans or answers in a request
  (`BARCODE_MAX_ITEMS`), a code of 8192 characters (`CODE_MAX_CHARS`). A bigger
  request is refused before anything of it is looked up or kept (413 at its own
  address, 403 at the shared ones); a longer code counts as a scan that cannot be
  read. The reports of ordinary modules have no such limits.
- **The log** has one line for a barcode request: the serial, how many scans and
  of which types, how many answers. The key and the codes are never written there,
  also when the request lacks its serial or its key and so is not handled as one.
- **The language:** what is written because of a module (its system events, the
  names of its readers and door, the error of a request) is in the language of the
  module's company (`_bc_in_company_lang`), whoever handles the request again. Why a
  code was refused is a value (`hr.rfid.barcode.scan.reason`), read by everybody in
  his own language.
- **Three documents:** scans (`events`, key as four hexadecimal characters),
  results of our commands (`results`, key as a decimal number) and an error
  (`err`; 67 = the module could not read our answer), which becomes a system
  event of the module.
- **`hr.rfid.barcode.exchange`** keeps each request, without its key, before it
  is handled; the handling runs in a savepoint and a failure leaves the request
  `failed`, with a system event of the module. `action_reprocess` and the cron
  (up to 3 attempts, then a second event) handle it again as history: no answer,
  no door. Nobody writes a request (its `webstack_id` and `body` are handled as sent
  by the module): `action_reprocess` asks for the manager group and works with all
  rights. `body` holds the codes of everybody, so only `base.group_system` reads
  it. A scan or a result that cannot be read is counted in `error` and told
  by a system event; the others in the request are recorded. A conflict of the
  database is raised, for Odoo to run the request again; in the cron it stops
  only its own request, which keeps its attempts and waits for the next run. The
  cron commits after each request (`_commit_progress`). `error` never holds the
  text of the exception: it gives the number of the request to look for in the log.
- **`webstack._bc_tell`** writes the system events about the module itself; the
  same one within a few minutes is counted in `occurrences`.
- **A shared module:** `_module_of_the_door()` is the module of a door with or
  without a controller - use it, and not `door.webstack_id`, wherever sharing is
  asked about. The company the module is shared with sees the door, its readers and
  what its own people did; scans and passes with no person, the system events that
  name the door and the exchanges are the owner's only. The owner in turn does not
  see the scans of the other company's people. The system event of an answer the
  module could not carry out names the scan, not the code, when the person is known.
  A guard with "own department" sees only the scans of the employees of his
  department.
- **Which module a barcode reader is of, and which door it opens**, is written by
  the system only (`hr.rfid.reader._bc_links_kept`), also through the door, the
  module or the controller. Call such code with `sudo()`. The readers of controllers
  are free as before.
- **System events with no controller** belong to the company of their module, or
  of their camera; only an event with neither is seen by every company.
- **Record rules of another module:** `polimex_ip_cam` replaces the rules of the
  readers and events by the same external id, so a branch added here is added
  there too (`test_barcode_readers_beside_cameras.py`).
- **Replacing a module:** the wizard calls `webstack._bc_take_over(source,
  replace_existing)`: the readers and the door change module, and what a door made
  by the first scan of the new module recorded goes to the door that came.
- **No reader, no door:** deleting the module or its last barcode reader deletes
  the door (`_bc_unlink_without_readers`). A door of a controller is not touched.
- **A scan somebody waits for** has `q`, or is alone, with a reader number that
  is not 0 and a time within 10 seconds (`_bc_is_quick`). Everything else is
  history. The same code at the same second and module is one scan, however late it
  comes again (`_bc_seen_before` looks in the scans, then takes a claim); the time 0
  and the type 3 of a module without a clock are not compared. A time that cannot
  be true is compared (the repeat brings the same one), by the claim only, so for
  the days claims are kept.
- **Requests of a module of no company** are kept as long as a new company keeps its
  events (the default of `event_lifetime`); the others by the setting of the company.
- **An old scan opens nothing**, also with `q`: more than 5 minutes by the clock of
  the module (`QUICK_SCAN_MAX_AGE_S`) and it is history, with a system event that
  asks to check the clock. A time more than a day ahead of the reception of the
  request (`is_clock_set`) is treated as a clock that is not set: the scan gets the
  time of the reception, also when the request is handled again days later.
- **A module whose clock is not set yet** sends every read at once as type 3, with
  the time 0, whatever its settings for checking in the cloud, and Odoo answers it
  by its own time. Newer module software adds `code` (without the prefix and
  suffix) and the kind of the code (`bc_t` 1 barcode, 2 card), and the scan is
  decided like any other. Older software sends only `data`, as read: with a prefix
  or suffix set on the module it is in the code, so the code is not recognised
  and the door stays shut until the clock is set. Odoo does not know the prefix;
  set the clock of the module (or update its software).
- **Such a scan without `q`** opens only when the request has no `bc_t` (firmware 1.66
  and 1.69 send a scan at once without it) or names the kind of the code (1 or 2). With
  `bc_t` 0 it may come from the memory of the module, also when it names a reader, so
  it is recorded as history.
- **Events:** granted -> user event "64", and only a result 0 of the module adds
  the passage "1"; any other result of an approval -> `not_opened` (11 = too
  late; the rest are faults and leave a system event); nothing within 60 seconds
  -> `unconfirmed` (cron), and a result that comes later still counts.
- **A new kind of code:** `selection_add` a value to
  `hr.rfid.barcode.validator.validator_type` and add the method
  `_bc_decide_<value>(scan)` returning a `BarcodeVerdict`; add its reasons for a
  refusal to `hr.rfid.barcode.scan.reason` the same way. A verdict may name a
  person without a card (a ticket): both events carry the person. A validator with
  no company decides for every company, so only `base.group_system` changes it.
- **A pattern that would not finish is not saved:** `barcode_pattern.check_pattern`
  counts the ways the pattern can take one code apart and refuses more than 5000 -
  a repeated part inside a repeated part, or several that can take the same
  characters (`.+-.+-[0-9]+`; `[^-]+-[^-]+-[0-9]+` and `.{1,9}-.{1,9}-[0-9]+` are
  fine). Looking ahead or behind from inside a repeated part, settings of one group
  (`(?i:...)`) and conditions on a group cannot be counted and are refused with a
  message of their own. A code longer than 1024
  characters is not compared and matches no pattern.
- **Guessing keys:** `hr.rfid.barcode.auth.fail` counts the wrong keys per
  serial and address (an IPv6 address with its /64 network); ten within ten minutes
  refuse the serial from that address for ten minutes from the last one, also with
  the right key. The module, at another address, works on. Behind a proxy Odoo needs
  `proxy_mode`, else every request has the address of the proxy. Only barcode requests are counted and refused, at
  every address: an ordinary module is never locked out, whatever key it shows.

##### The second exit button of a two-door iCON110 does not open its door

Row 22 of the I/O table ("exit button of door 2") was empty in the default table
Odoo keeps for an iCON110 with two doors, while the factory table of the controller
opens output 2 for 3 seconds. The default table is written when the mode of the
controller changes and by **Load factory defaults** in the I/O table editor, so such
a controller recorded the press and did not unlock. Since 19.0.2.37.1 the default is
the factory one. A controller that already has the empty row keeps it: open its I/O
table and set row 22, Out2 to 3 (or use **Load factory defaults**, which resets every
other row as well), then save.

##### The last door of an iCON130 stays closed in an emergency

The default table Odoo kept for an iCON130 with two or three doors named outputs 1 and
2 (or 1, 2 and 3) in the rows of the emergency input (19) and of the duress code (1),
while its doors are on outputs 1 and 3 (or 1, 3 and 4). So with the fire panel on,
door 2 of two or door 3 of three did not open. Since 19.0.2.38.22 the default table
names the outputs of the doors. A controller that already has the old rows keeps them
until somebody corrects them: its form shows a red message with the button **Correct
the I/O Table**, which writes only these two rows. The message goes away when the controller
confirms them. If the button is there again, the controller did not take them - check its
connection and press it once more. The upgrade adds a system
event. Afterwards try the emergency input and see that every door opens. An iCON130
with four doors and an iCON180 were not affected.

##### A module that asks for a password on its /sdk pages

A module has two users: `admin` for its own settings (`/protect`) and `sdk` for reading
and commands (`/sdk`). Its form in Odoo has one user and one password. Up to 19.0.2.38.22
Odoo sent the chosen user everywhere and no login at all when it read the controllers,
so with the `/sdk` password switched on one of the two parts was refused. Since
19.0.2.38.23 Odoo sends the password with the user each page wants and tries the
user from the form after it, for older modules. A refused login (401, 403) is not repeated.

The set up button also used to switch the `/sdk` password off: the form of the module turns
off every switch that is not named in it. Now Odoo reads the present setting first and
keeps it. A module set up by an older version may have been left without a password: look at
"SDK password required" on its own page.

The set up ends with a question to `/sdk/status.json` (`_refuses_the_commands`), before a 10.3
restarts and only for a module that is not behind NAT. Only a refused login (401) is told to the
person, as a warning; any other answer, or none, goes to the server log and the set up goes on.
`_set_it_up_to_report_here` returns the message, whether the port for controllers was left to
another device, and whether the commands are refused.

A new module with later firmware answers 403 with `status` 103 until it gets an administrator
password. `Test module connection`, the set up, reading the controllers and the restart say so.
A command given for the moment (opening a door) is closed with error 401 and a line in the log of
the controller that says it was the password, and the screen says that the door was not opened;
any other command waits, with one such line a day.

## What goes along when a contact or a department is duplicated

- The PIN code never does: it is of one person, the copy starts with "0000".
- The access groups of a department, its limits for lateness and overtime, and
  the sites of a contact go along only when whoever duplicates may see them.
  Otherwise the copy starts as a new record does, and somebody who works with
  the access control sets them. Before 19.0.2.38.44 such a person was refused
  the whole "Duplicate".
- An emergency group is duplicated by everybody who may create one; the copy has
  no controllers. Who is not shown the companies gets the copy in their own.
  Before 19.0.2.38.45 they were refused.

Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `code_comments` (14)

#### TODO: Need to review and delete this

**TODO** in `models/hr_rfid_access_group.py:483`

> Need to review and delete this

#### TODO: Why this is here?!

**TODO** in `models/hr_rfid_command.py:783`

> Why this is here?!

#### TODO: Check if result is usless and delete command as previos function

**TODO** in `models/hr_rfid_ctrl.py:2853`

> Check if result is usless and delete command as previos function

#### TODO: Rename to just 'type'

**TODO** in `models/hr_rfid_ctrl_reader.py:41`

> Rename to just 'type'

#### TODO: Store command in model as in execution

**TODO** in `models/hr_rfid_webstack.py:1281`

> Store command in model as in execution

#### TODO: get list of stored webstack serials

**TODO** in `models/hr_rfid_webstack_discovery.py:52`

> get list of stored webstack serials

#### TODO: Debug and test relay controller with this event

**TODO** in `models/hr_rfid_webstack_hw_events.py:307`

> Debug and test relay controller with this event

#### TODO: Reader number in relay controller hold the door 1 or 2!!!!!

**TODO** in `models/hr_rfid_webstack_hw_events.py:432`

> Reader number in relay controller hold the door 1 or 2!!!!!

#### TODO: Check details

**TODO** in `tests/test_functional.py:72`

> Check details

#### TODO: Check details

**TODO** in `tests/test_functional_old.py:74`

> Check details

#### TODO: remove buttons and move actions

**TODO** in `views/hr_rfid_access_group.xml:347`

> remove buttons and move actions

#### TODO: move view to actions

**TODO** in `views/hr_rfid_card.xml:212`

> move view to actions

#### TODO: delete buttons and move the actions

**TODO** in `views/hr_rfid_door.xml:373`

> delete buttons and move the actions

#### TODO: remove buttons and move actions

**TODO** in `views/hr_rfid_zone.xml:166`

> remove buttons and move actions

### From `git_log` (29)

#### Fix: fix(hr_rfid): green the vending + tour tests broken by three prior ...

Commit `b5dfd0bc1f` (2026-07-22): fix(hr_rfid): green the vending + tour tests broken by three prior changes

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: fix(hr_rfid): HTTP auth idempotent for unprovisioned 0000 + G1 heal ...

Commit `03a923e8c4` (2026-07-19): fix(hr_rfid): HTTP auth idempotent for unprovisioned 0000 + G1 heal (precommit)

#### Fix: fix(hr_rfid): remove dead orphaned hr_rfid_notification.xml ...

Commit `e6f8f6b466` (2026-07-19): fix(hr_rfid): remove dead orphaned hr_rfid_notification.xml (precommit A12)

#### Fix: fix(hr_rfid): system-event grouping never matched door events + no ...

Commit `c2a718801b` (2026-07-17): fix(hr_rfid): system-event grouping never matched door events + no time bound

#### Fix: fix(hr_rfid): reword two WS log lines so a serial doesn't read as ...

Commit `7f232e99c3` (2026-07-14): fix(hr_rfid): reword two WS log lines so a serial doesn't read as "N failed"

#### Fix: [FIX] hr_rfid: silent-failure-hunter findings on the websocket layer

Commit `639141922a` (2026-07-11): [FIX] hr_rfid: silent-failure-hunter findings on the websocket layer

#### Fix: [FIX] hr_rfid: security-review hardening of the websocket ingress

Commit `a22ec8fd10` (2026-07-11): [FIX] hr_rfid: security-review hardening of the websocket ingress

#### Fix: [FIX] revert malformed manual bg.po appends (broke web translation ...

Commit `fdb5eabb0c` (2026-06-24): [FIX] revert malformed manual bg.po appends (broke web translation loading)

#### Fix: [FIX] hr_rfid/vending/ip_cam: authenticate hardware & camera webhooks

Commit `93125c7183` (2026-06-11): [FIX] hr_rfid/vending/ip_cam: authenticate hardware & camera webhooks

#### Fix: [FIX] hr_rfid family: multi-company rules - global records + broken ...

Commit `a58ac6f455` (2026-06-11): [FIX] hr_rfid family: multi-company rules - global records + broken M2O chains were hidden

#### Fix: [FIX] hr_rfid: honor 'delay 0 = disabled' for delay_between_events

Commit `d78c5a8466` (2026-06-10): [FIX] hr_rfid: honor 'delay 0 = disabled' for delay_between_events

#### Fix: [FIX] hr_rfid: QR code mismatches hardware hex for w34s cards

Commit `47456010aa` (2026-05-20): [FIX] hr_rfid: QR code mismatches hardware hex for w34s cards

#### Fix: [FIX] hr_rfid: preserve card access on overlapping access group rels

Commit `46650f3373` (2026-05-19): [FIX] hr_rfid: preserve card access on overlapping access group rels

#### Fix: [FIX] hr_rfid: handle firmware event 32 (SOT_DENIED) as card event

Commit `3213db515a` (2026-04-23): [FIX] hr_rfid: handle firmware event 32 (SOT_DENIED) as card event

#### Fix: [IMP] hr_rfid: Fix exception variable naming and lazy log formatting

Commit `c3a615d172` (2026-04-03): [IMP] hr_rfid: Fix exception variable naming and lazy log formatting

#### Fix: [FIX] hr_rfid: Continue command chain on controller error response

Commit `7367e5bccc` (2026-04-03): [FIX] hr_rfid: Continue command chain on controller error response

#### Fix: [FIX] hr_rfid: Skip FF command for vending controllers during init

Commit `ccfff62d89` (2026-04-03): [FIX] hr_rfid: Skip FF command for vending controllers during init

#### Fix: [FIX] hr_rfid: Handle concurrent onboarding step progress creation

Commit `e4438fc921` (2026-03-28): [FIX] hr_rfid: Handle concurrent onboarding step progress creation

#### Fix: [FIX] hr_rfid: Fix legacy module 10.3 JSON response format

Commit `58827cc6c4` (2026-03-26): [FIX] hr_rfid: Fix legacy module 10.3 JSON response format

#### Fix: [FIX] hr_rfid: Stop command flooding on controller error response

Commit `a751b6c771` (2026-03-26): [FIX] hr_rfid: Stop command flooding on controller error response

#### Fix: [FIX] hr_rfid: Fix command retry loop causing event flooding

Commit `1b62ae05df` (2026-03-26): [FIX] hr_rfid: Fix command retry loop causing event flooding

#### Fix: [FIX] hr_rfid: Handle concurrent onboarding progress creation

Commit `1a00ac4e5b` (2026-03-26): [FIX] hr_rfid: Handle concurrent onboarding progress creation

#### Fix: [REM] hr_rfid: Delete obsolete http.py monkey-patch

Commit `311ce5c7e3` (2026-03-19): [REM] hr_rfid: Delete obsolete http.py monkey-patch

#### Fix: [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher

Commit `57aba8363e` (2026-03-19): [MIG] all: Migrate hardware routes to Odoo 19 Json2Dispatcher


## Source provenance <a id='provenance'></a>

- Module: `hr_rfid`
- Source digest: `sha256:68a36414c766b55aba3963446ec6e8c1ca27102bf09a1ae640db35195e5146bc`
- Generated at: `2027-01-01T17:34:17+00:00`
- Generator: `polimex_module_knowledge`
