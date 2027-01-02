# RFID PMS Base

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.0.1.0-green.svg)](https://apps.odoo.com)

Property Management System integration for RFID access control.

## 🎯 Overview

RFID PMS Base bridges the gap between property management and access control, providing seamless integration for hotels, student accommodation, serviced apartments, and residential complexes. It manages room assignments, guest check-ins, and automatically configures RFID access based on room bookings.

## ✨ Key Features

### Room Management
- **Room Registry**: Complete room database
- **Status Tracking**: Available, occupied, cleaning, maintenance
- **Multi-property**: Support for multiple buildings
- **Room Types**: Single, double, suite configurations

### Guest Integration
- **Check-in/out**: Streamlined guest processing
- **Card Encoding**: Instant RFID card programming
- **Room Moves**: Easy guest relocation
- **Group Bookings**: Handle multiple guests

### Access Control
- **Automatic Rights**: Room-based access configuration
- **Time Limits**: Check-in to check-out access
- **Common Areas**: Gym, pool, parking access
- **Master Keys**: Staff and emergency access

### Status Indicators
- **Occupancy Status**: Real-time room status
- **Cleaning Flags**: Housekeeping coordination
- **DND Indicators**: Do not disturb tracking
- **Maintenance Mode**: Block room access

## 📋 Requirements

- Odoo 20.0
- hr_rfid module
- Python 3.8+

### Dependencies
```python
'depends': ['hr_rfid']
```

## 🛠️ Installation

1. Install hr_rfid module first

2. Install PMS base module:
```bash
./odoo-bin -d your_database -i rfid_pms_base
```

3. Configure rooms and access rules

## 🔧 Configuration

### Initial Setup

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

### Room Types

Configure different room categories:
```python
# Room type examples
room_types = [
    ('single', 'Single Room'),
    ('double', 'Double Room'),
    ('suite', 'Suite'),
    ('dormitory', 'Dormitory'),
    ('apartment', 'Apartment'),
]
```

### Door Assignment

Link rooms to physical doors:
1. Navigate to room record
2. Assign primary door (room entrance)
3. Add common area doors
4. Set access schedules

## 📖 Usage

### Guest Check-in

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

### Cards that are used many times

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

### Room Status Management

#### Status Types
- 🟢 **Available**: Ready for guests
- 🔴 **Occupied**: Guest checked in
- 🟡 **Cleaning**: Housekeeping in progress
- 🔧 **Maintenance**: Under repair
- 🚫 **Blocked**: Temporarily unavailable

#### Status Changes
```python
# Automatic status updates
room.state = 'occupied'  # On check-in
room.state = 'cleaning'  # On check-out
room.state = 'available' # After cleaning
```

### Card Management

#### Card Encoding Wizard
1. **From Room View**
   - Open room record
   - Click "Encode Card"
   - Select guest
   - Program card

2. **Batch Encoding**
   - Select multiple rooms
   - Action → Encode Cards
   - Process group bookings

#### Access Rights
- Room door access
- Floor elevator access
- Common areas (configurable)
- Parking (if assigned)

### Room Moves

Handle guest relocations:
1. **Initiate Move**
   - Current room → Move Guest
   - Select new room
   - Choose move time

2. **Access Update**
   - Old room access revoked
   - New room access granted
   - Card reprogrammed if needed

## 🏨 Hotel-Specific Features

### Housekeeping Integration
```python
# Cleaning workflow
room.request_cleaning()  # After checkout
room.start_cleaning()    # Housekeeper begins
room.complete_cleaning() # Ready for next guest
```

### Mini-bar & Services
- Link to POS for charges
- Room service ordering
- Amenity usage tracking

### Group Management
- Tour groups
- Conference attendees  
- Corporate bookings

## 🏢 Other Verticals

### Student Accommodation
- Semester-long access
- Shared room management
- Study room bookings
- Meal plan integration

### Corporate Housing
- Long-term assignments
- Visitor management
- Maintenance requests
- Utility tracking

### Residential Complexes
- Tenant management
- Visitor passes
- Amenity bookings
- Package notifications

## 🔌 API Extensions

### Custom Check-in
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

### Integration Webhooks
```python
# Notify external PMS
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

## The setup checklist

Until the rooms are set up, a checklist appears above the rooms
(**Hotel Rooms**): define an access group for guests, then register the first
room. Each step opens the screen where it is done, and ticks itself off as soon
as the thing exists - there is nothing to mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

## 🐛 Troubleshooting

### Common Issues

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

### Maintenance Mode

Enable for debugging:
```python
# System parameters
pms_debug_mode = True
pms_log_door_events = True
pms_test_mode = False  # Disables actual door control
```

## 📊 Reports

### Occupancy Reports
- Daily occupancy rate
- Room utilization
- Average stay duration
- Revenue per room

### Guest Reports
- Check-in/out list
- Guest history
- No-show tracking
- Repeat guest analysis

### Access Reports
- Door usage by room
- Failed access attempts
- Emergency opens
- Master key usage

## 🤝 Contributing

We welcome contributions:
1. Fork repository
2. Add PMS features
3. Test with demo data
4. Submit pull request

## 📄 License

Licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

## 👥 Credits

### Authors
- Polimex Dev Team

### Maintainer
- [Polimex](https://polimex.co)

## 🌐 Links

- [Documentation](https://polimex.co/docs/rfid-pms)
- [PMS Integration Guide](https://polimex.co/docs/pms-integration)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/rfid_pms_base/)

---

For more information, visit [polimex.co](https://polimex.co)