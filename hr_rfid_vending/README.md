# RFID Vending Machine Integration

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.6.0-green.svg)](https://apps.odoo.com)

Complete vending machine management system integrated with RFID access control and employee accounts.

## 🎯 Overview

RFID Vending integrates EXECUTIVE-based vending machines with Odoo's RFID system, enabling cashless transactions using employee RFID cards. It provides balance management, transaction tracking, automatic refills, and comprehensive reporting.

## ✨ Key Features

### Vending Management
- **Machine Configuration**: Support multiple vending machines
- **Product Mapping**: Link Odoo products to vending slots
- **Price Management**: Centralized pricing control
- **Stock Tracking**: Monitor product levels per machine

### Employee Features
- **Card Balance**: Prepaid balance on RFID cards
- **Transaction History**: Complete purchase history
- **Auto-refill**: Automatic balance top-ups
- **Spending Limits**: Daily/monthly limits

### Financial Control
- **Balance Management**: Add/deduct employee balances. With several companies, a balance is changed only from the company of the employee, a sale only from the company of the machine
- **Payroll Integration**: Deduct from salary
- **Subsidy System**: Company-subsidized products
- **Cash Collection**: Track physical cash removal

### Reporting & Analytics
- **Sales Reports**: By product, employee, machine
- **Balance Reports**: Current balances, movements
- **Consumption Analysis**: Patterns and trends
- **Machine Performance**: Uptime, sales volume

## 📋 Requirements

- Odoo 18.0+
- hr_rfid module installed
- EXECUTIVE vending machines with RFID readers
- Network connectivity to vending machines

### Vending firmwares

The iCON180 vending board runs one of three firmwares, shown as the
controller's Hardware Type:

- **Vending** - Executive with a coin mechanism. Sells at the prices set in
  Odoo.
- **Vending Executive** - Executive only, no coin mechanism. Sells at the
  prices set in Odoo, exactly like Vending.
- **Vending MDB** - MDB cashless. The machine keeps its own prices, so the
  controller has no Prices button. Card payments on it are refused for now,
  because Odoo cannot yet record a sale the machine reports without its
  price. Each refused card, and any sale the machine still reports, leaves a
  system event on the controller with the card and the machine's data, for
  the operator to check on the machine.

A refused card on any vending machine (unknown, archived, without an
employee, or an employee who must be checked in first) leaves a system event
on the controller with the card number and the reason.

A machine is served the same whichever way its module talks to Odoo: over the
classic connection or in real time. On a real-time module the credit reaches
the machine with the acknowledgement of the card that asked for it.

A sale, or money put on a card at the machine, is recorded once however often
the module reports it. A module that did not get the answer to its report
sends the report again, over either connection; the repeat is accepted and
nothing is charged or added a second time.

### Dependencies
```python
'depends': ['hr_rfid', 'product', 'hr']
```

## 🛠️ Installation

1. Install hr_rfid module first

2. Install the vending module:
```bash
./odoo-bin -d your_database -i hr_rfid_vending
```

3. Configure vending controllers in RFID system

## 🔧 Configuration

### Vending Controller Setup

1. **Add Controller**
   - RFID → Configuration → Controllers
   - Select type: "Vending Machine"
   - Configure network settings

2. **Configure Products**
   - RFID → Vending → Machine Configuration
   - Map slots to Odoo products
   - Set prices per slot (Vending and Vending Executive; a Vending MDB machine
     keeps its own prices)

3. **Enable on Employees**
   - HR → Employees → RFID tab
   - Check "Enable Vending"
   - Set initial balance

### System Parameters

Configure in Settings → Technical → System Parameters:

```
# Default balance for new employees
hr_rfid_vending.default_balance: 50.00

# Maximum negative balance allowed
hr_rfid_vending.max_negative_balance: -10.00

# Auto-refill settings
hr_rfid_vending.auto_refill_enabled: True
hr_rfid_vending.auto_refill_amount: 100.00
hr_rfid_vending.auto_refill_threshold: 10.00
```

### Product Configuration

1. **Create Products**
   - Inventory → Products
   - Set as "Can be Sold"
   - Define vending price

2. **Map to Slots**
   - Vending → Machines → Select machine
   - Configure each slot/row
   - Assign product and capacity

## 📖 Usage

### Employee Perspective

1. **Check Balance**
   - Employee portal → My Vending Balance
   - View transaction history
   - Request balance top-up

2. **Make Purchase**
   - Scan RFID card at vending machine
   - Select product
   - Balance automatically deducted

3. **Top-up Balance**
   - Request through portal
   - Automatic refill when low
   - Manager approval for manual adds

### Manager Functions

1. **Balance Management**
   - HR → Employees → Vending Balance
   - Add/deduct amounts
   - View employee history

2. **Machine Monitoring**
   - Vending → Machines
   - Check online status
   - View sales in real-time
   - In Vending Events, type part of a product's name or a person's name in
     the search box and press Enter: a sale reads "product - buyer", so the
     list keeps that product's sales or that person's purchases. A machine
     error or a cash collection is found by the person, the door or the
     action, as an access event is

3. **Reports**
   - Vending → Reports
   - Sales analysis
   - Balance movements
   - Product popularity

### Accounting Integration

1. **Journal Entries**
   - Automatic entries for sales
   - Balance movements tracking
   - Cash collection reconciliation

2. **Payroll Deduction**
   - Monthly balance settlement
   - Automatic salary deduction
   - Detailed payslip lines

## 🔌 API Integration

### Vending Events

```python
# Process vending transaction
POST /hr/rfid/vending/event
{
    "controller_id": "VEND001",
    "card_number": "1234567890",
    "slot": 5,
    "price": 2.50,
    "product_code": "COLA330"
}
```

### Balance Operations

```python
# Check balance
GET /api/vending/balance/{card_number}

# Add balance
POST /api/vending/balance/add
{
    "employee_id": 123,
    "amount": 50.00,
    "reference": "Manual top-up"
}
```

## 🐛 Troubleshooting

### Common Issues

1. **Card not recognized**
   - Verify card is active in RFID system
   - Check vending enabled for employee
   - Confirm machine is online

2. **Insufficient balance**
   - Check current balance
   - Verify price configuration
   - Review negative balance settings

3. **Product not dispensing**
   - Check machine mechanical status
   - Verify product mapping
   - Review transaction logs

### Machine Diagnostics

1. **Connection Test**
   - Vending → Machines → Test Connection
   - Check network settings
   - Verify controller status

2. **Event Logs**
   - Review vending events
   - Check for error codes
   - Monitor response times

### Messages you may see

- **"The credit was returned to the card: nothing was chosen in time."** in the machine's system events - not a fault: the card holder put credit on the machine and chose nothing, so it went back. "Item N did not come out" means the chosen item failed and the credit went back; nobody is charged in either case.
- **The machine's own errors** are named in its system events by firmware: on the Executive machines (16, 20) "does not answer", "did not answer after a status request", "sent a command the controller does not know" and "product error" (16 also reports "the connection is back"); on the MDB machine (21) the MDB bus going silent and back, the link layer not answering (check the wiring), a session closed after 30 seconds (check the machine's software), and the connection to the server lost and back. A code the firmware does not have is shown as it came, with the raw data.

## ⚙️ Advanced Features

### Auto-refill Rules

Configure automatic balance top-ups:

```python
# In employee vending settings
auto_refill_enabled = True
auto_refill_amount = 100.00
auto_refill_threshold = 10.00
auto_refill_day = 1  # 1st of month
```

### Subsidy System

Company-subsidized products:

```python
# Product subsidy configuration
subsidy_percentage = 50  # Company pays 50%
employee_price = original_price * (1 - subsidy_percentage / 100)
```

### Multi-Currency

Support for different currencies:
- Machine currency setting
- Automatic conversion
- Exchange rate updates

## 📊 Reports

### Standard Reports
- Daily sales summary
- Employee consumption report
- Product popularity analysis
- Machine revenue report

### Financial Reports
- Balance movement report
- Payroll deduction summary
- Cash collection report
- Subsidy cost analysis

### Custom Analytics
- Peak usage times
- Product preferences by department
- Machine utilization rates
- Predictive restocking

## 🤝 Contributing

We welcome contributions:
1. Fork the repository
2. Create feature branch
3. Test thoroughly
4. Submit pull request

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

- [User Manual](https://polimex.co/docs/rfid-vending)
- [Technical Documentation](https://github.com/polimex/odoo-apps/wiki)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_rfid_vending/)

---

For more information, visit [polimex.co](https://polimex.co)