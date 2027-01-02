---
id: rfid_pms_base
title: RFID PMS Base
module: rfid_pms_base
module_version: 20.0.0.12.11
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: RFID PMS system Base structures
last_updated: '2027-01-01'
source_digest: sha256:3430885abbd4471a4f8a1cb75daab91bd52bea023639370236284c5a3a8f69e9
depends:
- hr_rfid
- onboarding
entities:
  primary: rfid_pms_base.room
  related:
  - rfid_pms_base.card_encode_wiz
  - onboarding.onboarding
  - onboarding.onboarding.step
  - rfid_pms_base.room_move_wiz
keywords:
- base
- card_encode_wiz
- onboarding
- pms
- rfid
- rfid_pms_base
- room
- room_move_wiz
- step
- structures
- system
license: AGPL-3
author: Polimex Dev Team
category: Generic Modules/Property Management System
installable: true
application: true
auto_install: false
counts:
  models: 5
  views: 7
  access_rules: 6
  record_rules: 0
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:864eec372ae750cfa76c82f802bd53a2066289a076713c72bbc5b534533b0ee5
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:84c0d3c97f8d64ee019ad86bc71a6ef4c002586d3cdbbbe27a966bcec8f6fe7c
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID PMS Base - `rfid_pms_base` v20.0.0.12.11

RFID PMS system Base structures

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `rfid_pms_base`
- **Version**: `20.0.0.12.11`
- **Category**: Generic Modules/Property Management System
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: yes
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `onboarding`

### README (verbatim)

#### RFID PMS Base

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.0.1.0-green.svg)](https://apps.odoo.com)

Property Management System integration for RFID access control.

##### 🎯 Overview

RFID PMS Base bridges the gap between property management and access control, providing seamless integration for hotels, student accommodation, serviced apartments, and residential complexes. It manages room assignments, guest check-ins, and automatically configures RFID access based on room bookings.

##### ✨ Key Features

###### Room Management
- **Room Registry**: Complete room database
- **Status Tracking**: Available, occupied, cleaning, maintenance
- **Multi-property**: Support for multiple buildings
- **Room Types**: Single, double, suite configurations

###### Guest Integration
- **Check-in/out**: Streamlined guest processing
- **Card Encoding**: Instant RFID card programming
- **Room Moves**: Easy guest relocation
- **Group Bookings**: Handle multiple guests

###### Access Control
- **Automatic Rights**: Room-based access configuration
- **Time Limits**: Check-in to check-out access
- **Common Areas**: Gym, pool, parking access
- **Master Keys**: Staff and emergency access

###### Status Indicators
- **Occupancy Status**: Real-time room status
- **Cleaning Flags**: Housekeeping coordination
- **DND Indicators**: Do not disturb tracking
- **Maintenance Mode**: Block room access

##### 📋 Requirements

- Odoo 20.0
- hr_rfid module
- Python 3.8+

###### Dependencies
```python
'depends': ['hr_rfid']
```

##### 🛠️ Installation

1. Install hr_rfid module first

2. Install PMS base module:
```bash
./odoo-bin -d your_database -i rfid_pms_base
```

3. Configure rooms and access rules

##### 🔧 Configuration

###### Initial Setup

1. **Building Configuration**
   - Create building records
   - Set address and details
   - Configure access zones

2. **Room Setup**
   - Add rooms to buildings
   - Set room numbers and types
   - Assign doors to rooms
   - Configure amenity access

3. **Access Templates**
   - Guest room access
   - Common area access
   - Time-based restrictions
   - Emergency procedures

###### Room Types

Configure different room categories:
```python
#### Room type examples
room_types = [
    ('single', 'Single Room'),
    ('double', 'Double Room'),
    ('suite', 'Suite'),
    ('dormitory', 'Dormitory'),
    ('apartment', 'Apartment'),
]
```

###### Door Assignment

Link rooms to physical doors:
1. Navigate to room record
2. Assign primary door (room entrance)
3. Add common area doors
4. Set access schedules

##### 📖 Usage

###### Guest Check-in

1. **Create/Select Guest**
   - New guest registration
   - Or select existing guest
   - Enter stay details

2. **Assign Room**
   - Select available room
   - Set check-in/out dates
   - Configure access level

3. **Encode Card**
   - Insert blank RFID card
   - Click "Encode Card"
   - Card automatically configured
   - Hand to guest

###### Cards that are used many times

- The card of a guest who has left is encoded for the next guest with the same
  number. Its passages stay in the history.
- A card of a guest who is still in, of an employee or of another contact is
  refused, with the name of its holder.
- **New** ends the reservation before in this room: its cards stop and can be
  encoded again, also for the new guest. With a later check-in the guest who is
  in the room stays until then. A stay booked before that begins while the new
  guest is still in is cancelled; one that begins on the day they leave, or
  later, is kept. The receptionist reads whose stay became shorter, or was
  cancelled.
- Somebody whose access group only includes the room, such as a cleaner, or
  whose access to it has no end, such as the maintenance, keeps their card and
  access. A guest who has another valid access, such as a paid parking, keeps
  the card for it.
- With two reservations for one room, the room shows the guests who are in, and
  **Move** is for them. **Add** offers them too; for one more card of the guests
  who come later choose their **Reservation** in the form.
- The card is made for the lock of the room: its type of cards, and its own list
  of cards when it keeps one.

###### Room Status Management

###### Status Types
- 🟢 **Available**: Ready for guests
- 🔴 **Occupied**: Guest checked in
- 🟡 **Cleaning**: Housekeeping in progress
- 🔧 **Maintenance**: Under repair
- 🚫 **Blocked**: Temporarily unavailable

###### Status Changes
```python
#### Automatic status updates
room.state = 'occupied'  # On check-in
room.state = 'cleaning'  # On check-out
room.state = 'available' # After cleaning
```

###### Card Management

###### Card Encoding Wizard
1. **From Room View**
   - Open room record
   - Click "Encode Card"
   - Select guest
   - Program card

2. **Batch Encoding**
   - Select multiple rooms
   - Action → Encode Cards
   - Process group bookings

###### Access Rights
- Room door access
- Floor elevator access
- Common areas (configurable)
- Parking (if assigned)

###### Room Moves

Handle guest relocations:
1. **Initiate Move**
   - Current room → Move Guest
   - Select new room
   - Choose move time

2. **Access Update**
   - Old room access revoked
   - New room access granted
   - Card reprogrammed if needed

##### 🏨 Hotel-Specific Features

###### Housekeeping Integration
```python
#### Cleaning workflow
room.request_cleaning()  # After checkout
room.start_cleaning()    # Housekeeper begins
room.complete_cleaning() # Ready for next guest
```

###### Mini-bar & Services
- Link to POS for charges
- Room service ordering
- Amenity usage tracking

###### Group Management
- Tour groups
- Conference attendees  
- Corporate bookings

##### 🏢 Other Verticals

###### Student Accommodation
- Semester-long access
- Shared room management
- Study room bookings
- Meal plan integration

###### Corporate Housing
- Long-term assignments
- Visitor management
- Maintenance requests
- Utility tracking

###### Residential Complexes
- Tenant management
- Visitor passes
- Amenity bookings
- Package notifications

##### 🔌 API Extensions

###### Custom Check-in
```python
class CustomPMSRoom(models.Model):
    _inherit = 'pms.room'
    
    def custom_checkin(self, guest_data):
        # Pre-checkin validation
        self.validate_guest(guest_data)
        
        # Standard check-in
        res = super().checkin(guest_data)
        
        # Post-checkin actions
        self.send_welcome_message()
        self.activate_room_features()
        
        return res
```

###### Integration Webhooks
```python
#### Notify external PMS
@api.model
def create_booking_webhook(self, booking_data):
    webhook_url = self.env['ir.config_parameter'].sudo().get_str('pms.webhook.url')
    requests.post(webhook_url, json={
        'room': booking_data['room_id'],
        'guest': booking_data['guest_name'],
        'checkin': booking_data['checkin_date'],
        'checkout': booking_data['checkout_date'],
    })
```

##### The setup checklist

Until the rooms are set up, a checklist appears above the rooms
(**Hotel Rooms**): define an access group for guests, then register the first
room. Each step opens the screen where it is done, and ticks itself off as soon
as the thing exists - there is nothing to mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

##### 🐛 Troubleshooting

###### Common Issues

1. **Card not opening door**
   - Check room assignment
   - Verify check-in completed
   - Confirm door mapping
   - Test access schedule

2. **Wrong room status**
   - Manual status update
   - Check automation rules
   - Review housekeeping workflow

3. **Guest can't access amenities**
   - Verify access template
   - Check amenity doors configuration
   - Review time restrictions

###### Maintenance Mode

Enable for debugging:
```python
#### System parameters
pms_debug_mode = True
pms_log_door_events = True
pms_test_mode = False  # Disables actual door control
```

##### 📊 Reports

###### Occupancy Reports
- Daily occupancy rate
- Room utilization
- Average stay duration
- Revenue per room

###### Guest Reports
- Check-in/out list
- Guest history
- No-show tracking
- Repeat guest analysis

###### Access Reports
- Door usage by room
- Failed access attempts
- Emergency opens
- Master key usage

##### 🤝 Contributing

We welcome contributions:
1. Fork repository
2. Add PMS features
3. Test with demo data
4. Submit pull request

##### 📄 License

Licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

##### 👥 Credits

###### Authors
- Polimex Dev Team

###### Maintainer
- [Polimex](https://polimex.co)

##### 🌐 Links

- [Documentation](https://polimex.co/docs/rfid-pms)
- [PMS Integration Guide](https://polimex.co/docs/pms-integration)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/rfid_pms_base/)

---

For more information, visit [polimex.co](https://polimex.co)


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i rfid_pms_base --stop-after-init
```

> **Application**: this module will appear as a top-level app in the Apps menu.


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `rfid_pms_base.card_encode_wiz` <a id='model-rfid-pms-base-card-encode-wiz'></a>
Python class `RfidPmsBaseCardEncodeWiz` in `models/card_encode_wiz.py:10`.  TransientModel (wizard).  Description: *Base PMS Card encoding Wizard*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `room_id` | Many2one → \`rfid_pms_base.room\` | Room | ✓ | ✓ | The hotel room this card opens. Set automatically from the kanban card you clicked New / Add on. |
| `reservation` | Char | New Reservation Number |  | ✓ | Reservation reference used as the parent partner name (e.g. R002615). Only meaningful in New mode; in Current mode the wizard reuses the existing reservation. |
| `booked_reservation_id` | Many2one → \`res.partner\` | Reservation |  | ✓ | Whose card this is: of the guests in the room now, or of a reservation for later days. The check-in and the check-out follow it. |
| `offered_reservation_ids` | Many2many → \`res.partner\` | Offered Reservation |  | - | The reservations of this room that are not over. Worked out for the choice of a reservation, not stored. |
| `checkin_date` | Datetime | Check In |  | ✓ | Moment the card starts working. In New mode defaults to now; in Current mode inherits from the room's first guest card. |
| `checkout_date` | Datetime | Check Out |  | ✓ | Moment the card stops working. In New mode defaults to tomorrow at 09:00; in Current mode inherits from the room's first guest card. Maximum 30 days from check-in. |
| `mode` | Selection | Mode |  | ✓ | New = open a fresh reservation and revoke any leftover cards; Current = add another card to the room's existing reservation. |

#### Notable methods

- **`_tomorrow_morning(self)`** - decorators: `@api.model`
- **`_days_of(self, room, reservation)`** - decorators: `@api.model`
  - Check-in and check-out for one more card of a reservation.
- **`_compute_offered_reservations(self)`** - decorators: `@api.depends`
- **`write_card(self)`** - decorators: -
  - effects: `i18n`, `raise:UserError`
  - touches: `hr.rfid.card`, `res.partner`

### `onboarding.onboarding` <a id='model-onboarding-onboarding'></a>
Python class `OnboardingOnboarding` in `models/onboarding_onboarding.py:4`.  Model.  Inherits: `onboarding.onboarding`.

#### Notable methods

- **`action_close_panel_pms_setup(self)`** - decorators: `@api.model`
  - effects: `sudo`

### `onboarding.onboarding.step` <a id='model-onboarding-onboarding-step'></a>
Python class `OnboardingOnboardingStep` in `models/onboarding_onboarding_step.py:4`.  Model.  Inherits: `onboarding.onboarding.step`.

#### Notable methods

- **`action_open_step_pms_access_group(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_pms_first_room(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`

### `rfid_pms_base.room` <a id='model-rfid-pms-base-room'></a>
Python class `SchEncoderRoom` in `models/room.py:7`.  Model.  Description: *Rooms*.  Default order: `number`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Name | ✓ | ✓ | Friendly label for the room shown to the receptionist (e.g. 'Suite 101' or 'Twin Sea View'). The internal number below is the technical identifier used by the controller. |
| `group` | Char | Group |  | ✓ | Optional grouping label used to split the kanban into columns (e.g. floor or wing). Rooms with the same group appear side by side. |
| `number` | Integer | Internal number | ✓ | ✓ | Numeric identifier the controller uses to address this room's door. Must be unique across the whole hotel; valid range 1–65535. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns the room. Hotel data is isolated per company; users only see rooms of their allowed companies. |
| `door_id` | Many2one → \`hr.rfid.door\` | Room door | ✓ | ✓ | The controller door wired to this room's lock. The DND, Clean and Card-present flags shown on the kanban card mirror this door's hotel-mode state. |
| `access_group_id` | Many2one → \`hr.rfid.access.group\` | Guest Group | ✓ | ✓ | Access group the issued guest cards are added to. Defines which doors a card can open (typically the room + common areas) and on what schedule. |
| `all_employee_ids` | Many2many → \`hr.rfid.access.group.employee.rel\` | All employees |  | - | All employees that use this access group, including the ones from the inheritors |
| `all_contact_ids` | Many2many → \`hr.rfid.access.group.contact.rel\` | All contacts |  | - | All contacts that use this access group, including the ones from the inheritors |
| `reservation` | Many2one → \`res.partner\` | Reservation |  | - | Parent partner that groups every guest card currently issued for this room. Empty when the room is free; populated automatically when the first card is encoded. |
| `hb_dnd` | Boolean | DND button pressed |  | - | True when the guest pressed Do Not Disturb on the in-room console. Staff cards still open the door; cleaning carts visiting the room will see the DND flag on the kanban card. |
| `hb_clean` | Boolean | Clean button pressed |  | - | True when the guest requested cleaning from the in-room console. Visible to housekeeping on the kanban so they know which rooms to prioritise. |
| `hb_card_present` | Boolean | Present card in reader |  | - | True while a card is inserted in the room's energy-saver reader. Used by the kanban to switch the guest icon between present / absent and to gate the Last Insert Card label. |
| `last_temperature` | Float | Temperature |  | - | Room temperature reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected. |
| `last_humidity` | Float | Humidity |  | - | Room humidity reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected. |
| `last_occupancy` | Char | Occupancy |  | - | Occupancy state reported by the BMS sensor. Currently a stub value until a BMS sensor module is connected. |
| `last_insert_name` | Char | Last Insert Card |  | - | Name of the employee or guest whose card was last inserted at the room's energy-saver reader. Shown only while a card is currently in the reader. |
| `has_hotel_buttons` | Boolean | Has Do Not Disturb and Clean Buttons |  | - | Whether the controller of the room has the Do Not Disturb and Clean buttons. Some hotel controllers have card readers only; the two buttons are then not shown on the room card. |

#### Notable methods

- **`_compute_has_hotel_buttons(self)`** - decorators: `@api.depends`
- **`_compute_last_insert_name(self)`** - decorators: `@api.depends`
  - touches: `hr.rfid.event.user`
- **`_compute_reservation(self)`** - decorators: `@api.depends`
- **`user_events_act(self)`** - decorators: -
  - effects: `with_context`
- **`toggle_hotel(self)`** - decorators: -
- **`_check_number(self)`** - decorators: `@api.constrains`
  - effects: `raise:ValidationError`

### `rfid_pms_base.room_move_wiz` <a id='model-rfid-pms-base-room-move-wiz'></a>
Python class `RoomMoveWiz` in `models/room_move_wiz.py:4`.  TransientModel (wizard).  Description: *Move customers from one room to another*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `room_from_id` | Many2one → \`rfid_pms_base.room\` | Room From |  | ✓ | Source room the reservation is currently registered against. Read-only — set automatically from the room you clicked Move on. |
| `room_to_id` | Many2one → \`rfid_pms_base.room\` | Room To | ✓ | ✓ | Destination room. Only rooms with no active reservation are offered. After confirmation, the guest cards stay valid but now open the destination room's door. |

#### Notable methods

- **`move_customers(self)`** - decorators: -


## Module Constants <a id='constants'></a>

No module-level UPPER_CASE constants are declared by this module.


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_rfid_card_view_list_base_pms_inherit` | `hr.rfid.card` | - | hr_rfid.hr_rfid_card_view_list | `views/hr_rfid_card.xml` |
| `rfid_pms_base_room_form` | `rfid_pms_base.room` | - |  | `views/room.xml` |
| `rfid_pms_base_room_list` | `rfid_pms_base.room` | - |  | `views/room.xml` |
| `rfid_pms_base_room_kanban` | `rfid_pms_base.room` | - |  | `views/room.xml` |
| `rfid_pms_base_room_search` | `rfid_pms_base.room` | - |  | `views/room.xml` |
| `cards_encode_wiz_view_form` | `rfid_pms_base.card_encode_wiz` | - |  | `views/wiz_card_from_room.xml` |
| `room_move_wiz_view_form` | `rfid_pms_base.room_move_wiz` | - |  | `views/wiz_room_move.xml` |

#### Sample XPath operations

- In `hr_rfid_card_view_list_base_pms_inherit`:
  - `//field[@name='card_type'] [replace]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_card_user`, `group_card_manager`


### Access (ir.access)

A grant allows the operations to a group, on the records its condition matches; several grants add up. A restriction applies to everyone on top of the grants and gives no right by itself: the operations stay possible only on the records its condition matches.

#### `rfid_pms_base.room`

- **Grant** to `rfid_pms_base.group_card_user`: read, all records (`access_rfid_pms_base_room_user`)
- **Grant** to `rfid_pms_base.group_card_manager`: create, read, update, delete, all records (`access_rfid_pms_base_room_manager`)

#### `rfid_pms_base.card_encode_wiz`

- **Grant** to `base.group_user`: create, read, update, delete, all records (`access_rfid_pms_base_card_encode_wiz`)

#### `hr.rfid.command`

- **Grant** to `rfid_pms_base.group_card_user`: read, update, all records (`access_rfid_pms_base_hr_rfid_command`)

#### `hr.rfid.access.group.door.rel`

- **Grant** to `rfid_pms_base.group_card_user`: create, read, update, delete, all records (`access_rfid_pms_base_hr_rfid_access_group_door_rel`)

#### `rfid_pms_base.room_move_wiz`

- **Grant** to `base.group_user`: create, read, update, delete, all records (`access_rfid_pms_base_room_move_wiz`)



## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `ir.actions.act_window`: 6 record(s)
- `hr.rfid.access.group`: 4 record(s)
- `rfid_pms_base.room`: 4 record(s)
- `onboarding.onboarding.step`: 2 record(s)
- `res.partner`: 2 record(s)
- `ir.sequence`: 1 record(s)
- `onboarding.onboarding`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (5): `static/tests/tours/book_for_later_tour.js`, `static/tests/tours/encode_a_used_card_tour.js`, `static/tests/tours/onboarding_panel_tour.js`, `static/tests/tours/room_kanban_actions_tour.js`, `static/tests/tours/room_move_tour.js`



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

##### The setup checklist (onboarding banner)

The banner is NOT a view class of this module. It is attached by putting the
onboarding's `route_name` in the CONTEXT of the action:

```xml
<field name="context">{'onboarding_route_name': 'rfid_pms_base_setup'}</field>
```

on ``action_window_room` (Hotel Rooms, kanban/list/form)` (`views/room.xml`). That is the whole integration on this side.

Everything else lives in `hr_rfid`: the `OnboardingBanner` OWL component, the
extension of the stock `web.ListView` / `web.KanbanView` templates, and the two
server methods `onboarding.onboarding.get_onboarding_panel_html(route_name)` /
`close_onboarding_panel(route_name)` - which render and close core's own
`onboarding.onboarding_panel` template, so the banner is identical to Odoo's
native one and translated server-side.

**Do not go back to `js_class`.** It was one until August 2026, and a view
carries exactly ONE `js_class`: `hr_rfid_refresh_views` (auto_install, so on
nearly every database) writes its own over the view it inherits, and the banner
component was then never created at all - no error, no request, no banner, with
the server side rendering perfectly the whole time. Keying on the action context
removes the conflict: the view can carry any `js_class` and still show the
banner.

This module's own part is `models/onboarding_onboarding.py`:
`_prepare_rendering_values` auto-completes its two steps (an `hr.rfid.access.group` with doors exists; a `rfid_pms_base.room` exists) for the CURRENT company
before delegating to core, and `action_close_panel_pms_setup` is the close action named on the
onboarding record. Nothing here has to know how the banner is drawn.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (14)

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: [TEST] rfid_pms_base: add 2 kanban tours + fix v18 data-context residue

Commit `e488452599` (2026-05-13): [TEST] rfid_pms_base: add 2 kanban tours + fix v18 data-context residue

#### Fix: [FIX] rfid_pms_base: v18 -> v19 migration (attrs, view-id, range ...

Commit `572b1708c1` (2026-05-03): [FIX] rfid_pms_base: v18 -> v19 migration (attrs, view-id, range check, tests)

#### Fix: [FIX] noupdate on user-tunable data records (3 modules)

Commit `df70ee6943` (2026-05-01): [FIX] noupdate on user-tunable data records (3 modules)

#### Fix: [FIX] all: Replace deprecated self._context with self.env.context

Commit `c2b001ba20` (2026-02-16): [FIX] all: Replace deprecated self._context with self.env.context

#### Fix: v2.1 Added portal functionality, barcode generation and RFID ...

Commit `3c84986ac4` (2023-07-24): v2.1 Added portal functionality, barcode generation and RFID services. Many bugfixes

#### Fix: Port functionality and fixes from 14.0

Commit `10637e0f69` (2022-03-22): Port functionality and fixes from 14.0

#### Fix: Port fixes from 14.0

Commit `4428bc253e` (2022-02-13): Port fixes from 14.0

#### Fix: [FIX] New reservation counter

Commit `f936e189f1` (2021-09-19): [FIX] New reservation counter

#### Fix: [FIX] License

Commit `5e78739c12` (2021-09-11): [FIX] License

#### Fix: [FIX] Fix expiration encoding

Commit `6236d5f1c6` (2021-09-08): [FIX] Fix expiration encoding

#### Fix: [FIX] Fix expiration encoding

Commit `fa2c4b7f2f` (2021-09-07): [FIX] Fix expiration encoding

#### Fix: [FIX] Reservation Time, User rights, User event menu

Commit `d63c60bfd5` (2021-09-03): [FIX] Reservation Time, User rights, User event menu

#### Fix: [FIX] Reservation Time, User rights, User event menu

Commit `f387026209` (2021-09-03): [FIX] Reservation Time, User rights, User event menu


## Source provenance <a id='provenance'></a>

- Module: `rfid_pms_base`
- Source digest: `sha256:3430885abbd4471a4f8a1cb75daab91bd52bea023639370236284c5a3a8f69e9`
- Generated at: `2027-01-01T23:07:01+00:00`
- Generator: `polimex_module_knowledge`
