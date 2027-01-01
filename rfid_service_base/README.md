# RFID Service Base

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.0.2.0-green.svg)](https://apps.odoo.com)

Foundation module for visitor management and temporary access services integrated with RFID access control.

## 🎯 Overview

RFID Service Base provides the infrastructure for managing temporary access services, visitor passes, and time-limited access cards. It's designed for facilities that need to issue temporary RFID access for visitors, contractors, events, or services.

## ✨ Key Features

### Service Management
- **Service Templates**: Define reusable access patterns
- **Time-based Access**: Daily, weekly, monthly periods
- **Visit-based Access**: Limited number of entries
- **Combined Limits**: Time AND visit restrictions

### Access Configuration
- **Access Groups**: Link services to door groups
- **Zone Restrictions**: Limit access to specific areas
- **Time Schedules**: Business hours, weekends
- **Automatic Expiry**: Cards expire automatically

### Card Generation
- **Barcode Cards**: Auto-generated for quick printing
- **RFID Assignment**: Link to physical RFID cards
- **Batch Creation**: Generate multiple cards at once
- **Template-based**: Consistent card formatting

### Sales Integration
- **Service Sales**: Sell access as a service
- **Pricing Models**: Fixed price or time-based
- **Partner Integration**: Link to customers
- **Invoice Generation**: Automatic billing

## 📋 Requirements

- Odoo 18.0+
- hr_rfid module installed
- Python 3.8+

### Dependencies
```python
'depends': ['hr_rfid']
```

## 🛠️ Installation

1. Install hr_rfid module first

2. Install the service base module:
```bash
./odoo-bin -d your_database -i rfid_service_base
```

3. Configure services and access groups

## 🔧 Configuration

### Service Setup

1. **Create Service**
   - RFID → Services → Create
   - Name: "Day Pass", "Monthly Parking", etc.
   - Select service type (time/count/both)

2. **Configure Access**
   - Select access group (doors)
   - Set time limits (hours, days, months)
   - Set visit count (if applicable)
   - Define valid hours (9 AM - 6 PM)

3. **Card Settings**
   - Enable barcode generation
   - Select card type
   - Configure email template
   - Set print template

### Access Groups

1. **Visitor Groups**
   - Create dedicated visitor access groups
   - Assign appropriate doors
   - Set emergency behavior

2. **Zone Assignment**
   - Link services to zones
   - Configure zone restrictions
   - Set default zones

### Email Configuration

```python
# Email template for sending badges
mail_template_id = fields.Many2one(
    'mail.template',
    default=lambda self: self.env.ref('hr_rfid.card_barcode_mail_template_badge')
)
```

### Print Configuration

```python
# Print template for badges
print_template_id = fields.Many2one(
    'ir.actions.report',
    default=lambda self: self.env.ref('hr_rfid.action_report_res_partner_foldable_badge')
)
```

## 📖 Usage

### Creating a Service

1. **Define Service**
```
Name: "Visitor Day Pass"
Type: Time-based
Duration: 1 Day
Valid Hours: 08:00 - 18:00
Access Group: Visitor Doors
Generate Barcode: Yes
```

2. **Sell Service**
   - Click "New Sale" on service
   - Enter visitor details
   - Generate and email/print badge

### Service Types

#### Time-based Services
```
Examples:
- Day Pass (1 day)
- Week Pass (7 days)
- Monthly Pass (1 month)
- Annual Pass (1 year)
```

#### Count-based Services
```
Examples:
- 5-Visit Pass
- 10-Entry Ticket
- Single Use Pass
```

#### Combined Services
```
Examples:
- 10 visits within 30 days
- Unlimited access for 1 week
- 5 entries per month for 6 months
```

### Selling Services

1. **Quick Sale**
   - Service → New Sale
   - Fill visitor information
   - Generate card instantly

2. **Partner Sale**
   - Select existing partner
   - Choose service
   - Auto-fill information

3. **Bulk Sales**
   - Create multiple cards
   - Same service, different visitors
   - Batch print/email

### Who may sell

The role "User" of "RFID Services Access" is enough for the person at the till:
they sell to a new or a known customer, extend and cancel a service, print and
e-mail the card. They do not need the roles for all contacts or for all cards,
and the list of cards stays closed to them. The phone and e-mail of a contact
who has a login in the system are changed only by somebody who may edit
contacts. Services are set up by the role "Manager".

### Time, visits, and the next period

- A service "Time based" has no limit on the visits. The number of visits
  counts for "Visits based" and "Time and Visits based". On an upgrade, a
  "Time based" service that had a number of visits becomes "Time and Visits
  based", so it keeps selling the same.
- The next period of the same service starts when the paid one ends, both with
  **Extend Service** and with a new sale to the same customer. A service with
  opening hours starts at the first opening after it. When the service has
  ended, was canceled or has no visits left, the new period starts now.
- When the visits run out before the end of the period, the next paid period of
  the same service begins at that entry. Its end stays as sold.
- **Cancel Service** on a period that has not begun closes only that period; the
  one that runs now goes on. A canceled period can be sold again.
- The opening hours hold for the first and the last day of a service with
  "Fixed Time". To open the doors in certain hours every day, set a time
  schedule on the access group.
- Two tills that sell to one customer at the same moment do not sell the same
  days twice: the second one is asked to try again.
- A start or an end the cashier types is kept.
- One entry takes one visit, also when several services open the same door: one
  without a limit is used first, then the one that ends first. Going out through
  a door with two readers takes no visit.

### Deleting a sale

The access given by that sale goes with it; accesses given by hand stay. The
card is shortened to the last service its holder still has. With none left it
ends at once, and the bracelet can be sold to the next customer. A card that is
also needed for an access given by hand keeps its period. The customer's own
card, which the sale made last longer, ends again on the day it had before. A
card stopped by hand stays stopped.

When an old sale does not show which access it gave, and the customer has access
to the same doors for other days, the sale is not deleted: the message lists
those days, so that the right access is removed from the contact first.

### Bracelets that are used many times

Take the bracelet back and sell the next customer a service with the same
number - there is nothing to clear by hand. It opens the doors at once.

- The bracelet is free when the service sold with it was canceled, has ended or
  has no visits left, and its holder has no other access.
- A bracelet that still serves its holder, or is sold for a later date, is
  refused with the name of the holder.
- A working card with no "Deactivate on" date is the holder's own card and is
  not sold to somebody else. To give it to another customer, switch it off
  first.

## 🔌 API Extension

### Custom Services

```python
class CustomService(models.Model):
    _inherit = 'rfid.service'
    
    # Add custom fields
    requires_approval = fields.Boolean()
    approval_user_id = fields.Many2one('res.users')
    
    def action_new_sale(self):
        # Custom validation
        if self.requires_approval:
            self.check_approval()
        return super().action_new_sale()
```

### Service Validation

```python
class ServiceSaleWizard(models.TransientModel):
    _inherit = 'rfid.service.sale.wiz'
    
    @api.constrains('email')
    def _check_visitor_blacklist(self):
        # Custom validation logic
        if self.email in self.get_blacklist():
            raise ValidationError("Visitor is blacklisted")
```

## The setup checklist

Until visitor services are set up, a checklist appears above the services
(**Services**): define a visitor service, then issue the first visitor card.
Each step opens the screen where it is done, and ticks itself off as soon as
the thing exists - there is nothing to mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

## 🐛 Troubleshooting

### Common Issues

1. **Card not working**
   - Check service active dates
   - Verify visit count remaining
   - Confirm time restrictions
   - Check access group doors

2. **Email not sending**
   - Verify email configuration
   - Check template settings
   - Confirm partner email

3. **Print issues**
   - Check print template
   - Verify report configuration
   - Test with preview

### Debug Checklist

- [ ] Service is active
- [ ] Access group has doors
- [ ] Card is not expired
- [ ] Time schedule matches
- [ ] Visit count available
- [ ] Partner has access rights

## ⚙️ Advanced Features

### Multi-Service Cards

Assign multiple services to one card:
```python
# One card, multiple services
card.service_ids = [(4, service1.id), (4, service2.id)]
```

### Service Inheritance

Create service variations:
```python
# Base service as template
base_service = self.env.ref('rfid_service_base.visitor_day_pass')
new_service = base_service.copy({
    'name': 'VIP Day Pass',
    'access_group_id': vip_access_group.id
})
```

### Automatic Renewals

Configure auto-renewal:
```python
# In service configuration
auto_renew = fields.Boolean()
renew_before_days = fields.Integer(default=7)
```

## 📊 Reports

### Service Analytics
- Services sold by period
- Revenue by service type
- Popular services ranking
- Utilization rates

### Visitor Reports
- Active visitors count
- Visitor frequency
- Access patterns
- Expired services

### Usage Statistics
- Entry count by service
- Peak usage times
- Average visit duration
- Zone utilization

## 🤝 Contributing

Contributions welcome:
1. Fork repository
2. Create feature branch
3. Add tests
4. Submit pull request

## 📄 License

Licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

## 👥 Credits

### Authors
- Polimex Dev Team

### Contributors
- See [contributors](https://github.com/polimex/odoo-apps/contributors)

### Maintainer
- [Polimex](https://polimex.co)

## 🌐 Links

- [Documentation](https://polimex.co/docs/rfid-services)
- [Video Tutorials](https://polimex.co/tutorials)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/rfid_service_base/)

---

For more information, visit [polimex.co](https://polimex.co)