# HR RFID Access Control

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.2.2.0-green.svg)](https://apps.odoo.com)

The main RFID Access Control module for Odoo, providing comprehensive hardware integration and access management capabilities.

## 🎯 Overview

HR RFID is the core module of the Polimex RFID Suite, offering enterprise-grade access control management integrated with Odoo's HR system. It supports various RFID controllers and provides real-time monitoring, advanced access rules, and comprehensive reporting.

## ✨ Key Features

### Hardware Management
- **Multi-Controller Support**: iCON50, iCON110, iCON115, iCON130, iCON180
- **Webstack Communication**: HTTP-based controller management
- **Real-time Events**: Live event processing and monitoring
- **Hardware Discovery**: Automatic detection of controllers on network

### Access Control
- **Access Groups**: Define who can access which doors
- **Time Schedules**: Configure access based on time periods
- **Zone Management**: Group doors into logical zones
- **Emergency Groups**: Special access during emergencies
- **Anti-passback**: Prevent card sharing and enforce area occupancy

### Card Management
- **Multiple Card Types**: RFID, Barcode, PIN support
- **Card Lifecycle**: Issue, activate, deactivate, expire. The working cards of a person stop when the person is archived and come back with them; a card stopped by hand stays stopped until it is switched on or given new dates
- **Bulk Operations**: Import/export card data
- **Card Templates**: Predefined card configurations

### Security Features
- **Duress PIN**: Silent alarm triggering
- **Alarm Management**: Door forced, door open too long
- **Audit Trail**: Complete event logging
- **Multi-Company**: Data isolation between companies. A user changes only the passages their own company may see

### Integration
- **HR Integration**: Link cards to employees
- **Partner Integration**: Visitor and contractor management
- **Event Webhooks**: External system notifications
- **REST API**: For third-party integrations

## 📋 Requirements

- Odoo 18.0+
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

3. **Controller Setup**
   - Controllers will auto-appear after webstack connection
   - Configure each controller's settings
   - Map readers to doors

4. **Access Groups**
   - Create access groups under RFID → Access Groups
   - Define time schedules if needed
   - Assign doors to groups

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
   - Assign to employee/partner
   - Select access groups

2. **Bulk Import**
   - RFID → Cards → Import
   - Use Excel template provided
   - Map columns and import

### Monitoring Access

1. **Live Events**
   - RFID → Events → User Events
   - Real-time event stream
   - Filter by door, person, or time

2. **Door Status**
   - RFID → Doors
   - View current door states
   - Remote open/close doors

3. **Turnstiles count only real passages**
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

## 🐛 Troubleshooting

### Common Issues

- **A command has been waiting for weeks** - a change made while a module is out of touch is not lost: a card taken away or a new schedule waits, however long, and goes to the controller when the module reports again. Until then the controller works with what it had. When the module is replaced with the wizard, the new one gets them. All other commands are removed after 14 days.
- **Saving the IO table of an iCON180 leaves its alarm lines as they are.** In the rows "On Delay" and "Off Delay" only Out1 - Out4, the delays to leave and to enter, are saved: the controller keeps the state of its alarm lines in Out5 - Out8. Odoo reads the two rows first; if the controller does not answer, they are not changed, its system events say so and the table shows the old delays - save it again. On a hotel RF189 only this table says which alarm lines the controller watches, with Out8 of the row "On Delay": add 1 for line 1, 2 for line 2, 4 for line 3 and 8 for line 4 (5 = lines 1 and 3, 0 = none). Left as it was when the table was opened, the lines stay as they are. A change starts to work after the power of the controller is switched off and on again. The table shows it once the controller has taken it; if it does not, its system events say "The alarm lines were not switched" - set Out8 again and save.
- **A door can be opened for up to 255 seconds.** Open / close doors refuses a longer time: the controllers cannot count more. On iCON50, iCON110 and iCON111 98 and 99 seconds are given as 97: these two numbers mean something else to them.
- **"Not sent again" when a command is sent again** - something newer was asked about the same card or setting (the card was taken away after it was given). Sending the old command would bring the old state back. If the newer command has failed, send that one again.

1. **Webstack not connecting**
   - Check network connectivity
   - Verify firewall rules
   - Confirm webstack service is running

2. **Cards not working**
   - Verify card is active
   - Check access group assignments
   - Confirm time schedules

3. **Events not appearing**
   - Check controller online status
   - Verify event processing cron job
   - Review system logs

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