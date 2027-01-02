# HR RFID Access Control

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-20.0.2.38.40-green.svg)](https://apps.odoo.com)

The main RFID Access Control module for Odoo, providing comprehensive hardware integration and access management capabilities.

## 🎯 Overview

HR RFID is the core module of the Polimex RFID Suite, offering enterprise-grade access control management integrated with Odoo's HR system. It supports various RFID controllers and provides real-time monitoring, advanced access rules, and comprehensive reporting.

## ✨ Key Features

### Hardware Management
- **Multi-Controller Support**: iCON50, iCON110, iCON115, iCON130, iCON180
- **Webstack Communication**: HTTP-based controller management
- **Real-time Events**: Live event processing and monitoring
- **Hardware Discovery**: Automatic detection of controllers on network
- **Inputs and Outputs of the Module**: A 100.1 module with firmware that supports it tells Odoo the state of its own inputs and outputs - the ones on the module, not on its controllers. The form of the module shows them with the time they were reported, and every change is a line of its own in the system events of the module, with the moment it happened. Inputs and outputs of devices connected to a module that supports it are shown after its own, under the numbers they have on the page of the module; when such a device stops answering, they say "no answer", and the system events say when it stopped and when it is back. A module that does not report them works as before and shows nothing
- **Condition of the Module**: A 100.1 module with firmware that supports it says since when it runs, why it last started (power switched on, a fault in the program, supply voltage too low), how many times it has started since its power was switched on and which exact firmware it has. The form of the module shows it under **Module Condition**, whether the module reports in real time or the classic way. When the module restarted by itself because it had stopped asking its controllers, or went back to its previous firmware by itself, this is a line in its system events with the moment it happened. A module that does not say it works as before and shows nothing

### Access Control
- **Access Groups**: Define who can access which doors
- **Time Schedules**: Configure access based on time periods
- **Zone Management**: Group doors into logical zones
- **Emergency Groups**: Special access during emergencies
- **Anti-passback**: Prevent card sharing and enforce area occupancy. The doors follow their zone: a door added to a zone with anti-passback refuses a second entry like the others, and one taken out, or whose zone is deleted, stops refusing it unless another such zone still holds it

### Card Management
- **Multiple Card Types**: RFID, Barcode, PIN support
- **Card Lifecycle**: Issue, activate, deactivate, expire. The working cards of a person stop when the person is archived and come back with them; a card stopped by hand stays stopped until it is switched on or given new dates. A lost card is reported with **Report Lost** on its form: it stops at once and stays off - the end of a leave, new dates, a sale at the till or the person coming back do not switch it on. When it is back, **Card Found** makes it do what it would do had it not been lost: it works, or, when somebody had stopped it, its period is over or its owner is on leave, it stays off and its history says why. The filter **Lost** in the list of cards shows the cards reported lost. A card with a later start begins to work at that moment, with or without an end date; one that should not start after all is archived from the list of cards (filter **Archived**). A card or an access that cannot be switched when its time comes does not hold the others, and the reason is written in the history of the card or the person. After the upgrade to 19.0.2.38.5 the switched off cards with no end date whose start has passed count as stopped by hand: one that should have started by itself is switched on from its form
- **Temporary Access**: An access group given until a date ends on that date. Moving the person to another department or applying the department's default group keeps the date, and whose access has already expired is shown after the default group is applied to everyone; the bulk change of access groups sets the date chosen there, and left empty it makes the access permanent
- **Planned change of department**: When a new department is entered ahead in the employee's history, the access follows on the day it takes effect, normally within a minute after the employee is shown in the new department: what the new department does not allow is taken away and its default access group is given, the same as when the department is changed by hand. If the change is refused for somebody, that person keeps the old access, the reason is written in their history, and the others go on. An upgrade changes nobody's access: where a planned change had already taken effect before the upgrade that brought this, the access was never moved and is not moved now either. Check those people by hand: on the form of the employee, **History** shows since when each department holds; under **RFID Info**, **Access Groups**, remove the groups of the old department and add the default access group of the new one
- **Bulk Operations**: Import/export card data
- **Card Templates**: Predefined card configurations

### Security Features
- **Duress PIN**: Silent alarm triggering
- **Alarm Management**: Door forced, door open too long
- **Audit Trail**: Complete event logging
- **Modules without a Password**: A module that says it has no password shows a warning on its form, and the filter **Without a Password** in the list of modules finds all of them. Nothing is blocked; the warning goes away after the password is set and the module reports again. A module with older firmware does not say it, so no warning does not mean that it has one
- **Roles**: A viewer watches, an officer gives access, a manager sets the hardware up. A viewer opens the events and, from them, the controllers and the doors, without the zones and the commands. When the outputs of a controller work is seen by all three and changed only by a manager of the company the module belongs to
- **Commands**: To open or close a door, to arm or disarm an alarm line and to start or stop an emergency from Odoo a user needs the technical right that shows the buttons: "View the door open/close buttons", "View the door arm/disarm buttons", "View the Emergency On/Off buttons". Without it the command is refused, also when it comes from another program with the same login, when it is written straight into the list of commands, and when an old one is sent again. The hotel buttons "do not disturb" and "clean" of a door need the right to open and close it, and an I/O table that switches the alarm lines needs the right to arm. Setting an alarm line up, erasing or loading the cards of a controller and changing its hours need no such right, but only who may change the controller does them. What the hardware reports itself, a fire input for example, needs no right
- **Multi-Company**: Data isolation between companies. The passage of a person of no company is seen by the company the door belongs to and by those its module is shared with (at a barcode reader: only by the company of the module). A user changes only the passages their own company may see; a company a module is only shared with does not change what an unknown card left at it

### Integration
- **HR Integration**: Link cards to employees
- **Partner Integration**: Visitor and contractor management
- **Event Webhooks**: External system notifications
- **REST API**: For third-party integrations

## 📋 Requirements

- Odoo 20.0
- Python 3.8+
- PostgreSQL 12+
- Compatible RFID hardware

### Python Dependencies
```
- Standard Odoo dependencies
```

### Odoo Dependencies
- `base`
- `mail`
- `hr`
- `digest`

## 🛠️ Installation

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

## 🔧 Configuration

### Initial Setup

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

### Hardware Setup

#### Network Configuration
```
Webstack Default Port: 80
Controller Communication: HTTP
Event Endpoint: /hr/rfid/event
```

#### Controller Types
- **iCON50**: 1 door, 1 readers
- **iCON110**: 1-2 door, 2 readers, IO support
- **iCON115**: 1-2 door, 2 readers, IO support, alarm support
- **iCON130**: 2-4 doors, 4 readers, IO support
- **turnstile**: 1 doors, 4 readers, IO support with specific turnstile features
- **iCON180**: 2-4 doors, 4 readers, IO support, alarm support
- **Relay**: up to 1000 relays on expansion boards, 2 readers, IO support with relays for elevator control and etc.
- **Fire**: IO support with fire alarm control panel with 4 analog fire line inputs
- **iTemp**: up to 90 temperature sensors, IO support with temperature monitoring

#### Inputs: Normally Open or Normally Closed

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

## 📖 Usage

### Managing Cards

1. **Issue New Card**
   - Go to RFID → Cards → Create
   - Enter card number (or scan)
   - Assign to employee/partner. Any contact may hold a card, also one with a
     VAT number: people who work for themselves have one too
   - Select access groups

2. **Bulk Import**
   - RFID → Cards → Import
   - Use Excel template provided
   - Map columns and import

### Switches on a Form

A switch on a form (an active card, the anti-passback of a controller, a module
behind NAT) is kept when you press **Save**, like every other field. What has to
happen at once has a button: opening a door, arming, the emergency and the siren.

### Other Hours on Public Holidays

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

### Monitoring Access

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

### Reports

- Access logs by person
- Door usage statistics
- Failed access attempts
- Alarm history

## 🔌 API Reference

### Event Processing
```python
# Event endpoint: /hr/rfid/event
POST /hr/rfid/event
{
    "controller_id": "ctrl_serial",
    "event_type": "card_read",
    "reader_id": 1,
    "card_number": "1234567890",
    "timestamp": "2024-01-01 12:00:00"
}
```

### Remote Commands
```python
# Open door remotely
door.remote_open(user_id)

# Add card to controller
card.add_to_controllers()

# Emergency open all doors
access_group.emergency_open()
```

### Messages on a Screen Next to a Door

A module that says it has a screen gets a record (`hr.rfid.screen`), and a person chooses the readers it stands next to. What the screen shows is decided by a module on top of this one; without such a module nothing is sent. That module overrides, on `hr.rfid.webstack`, `_screens_are_welcome()` to return True, and `_screen_say_after_event(screen, event)` to return nothing or a dict with `text`, `kind`, `show_s` (3 to 60 seconds) and `lang`; it is called right after a card is used at one of the readers, and an error in it never changes what is recorded. A text longer than `screen.text_max` bytes is refused and not cut: `screen._text_that_fits(compose, variable)` shortens only the variable part, such as the name of a door. A message without a passage is sent with `screen._say(...)`. When a message has ended, `_on_ended()` is called on its record (`hr.rfid.screen.message`), with what became of it in `state`; the text is already deleted then. It is called once: an error in it is logged and told in the system events of the module, and the message stays ended. When the last card came too late for a message, `why_empty` on the screen says so until a card comes in time. A card at a vending machine is not asked about.

## 🐛 Troubleshooting

### Common Issues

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

### Messages you may see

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

### Debug Mode

Enable debug logging:
```python
# In configuration
log_level = debug
log_handler = hr_rfid:DEBUG
```

## 🤝 Contributing

1. Fork the repository
2. Create your feature branch
3. Commit your changes
4. Push to the branch
5. Create a Pull Request

## 📄 License

This module is licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

## 👥 Credits

### Authors
- Polimex Dev Team

### Contributors
- See [contributors](https://github.com/polimex/odoo-apps/contributors)

### Maintainer
- [Polimex](https://polimex.co)

## 🌐 Links

- [Documentation](https://polimex.co/docs/rfid)
- [Issue Tracker](https://github.com/polimex/odoo-apps/issues)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_rfid/)

---

For more information, visit [polimex.co](https://polimex.co)