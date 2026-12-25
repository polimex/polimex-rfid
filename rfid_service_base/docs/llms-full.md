---
id: rfid_service_base
title: RFID Service system Base
module: rfid_service_base
module_version: 19.0.0.12.14
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: "\n        Base module for visitor management and temporary RFID access control\n    "
last_updated: '2026-12-25'
source_digest: sha256:1116ef5f2eb33578dd7bb7a3381de8fb730f1d504b692610d1ef4d30a98018cf
depends:
- hr_rfid
- onboarding
entities:
  primary: rfid.service.sale.wiz
  related:
  - hr.rfid.access.group.contact.rel
  - onboarding.onboarding
  - onboarding.onboarding.step
  - res.company
  - res.partner
  - rfid.service
  - rfid.service.tags
  - rfid.service.sale
keywords:
- access
- base
- company
- contact
- control
- group
- management
- module
- onboarding
- rel
- res
- rfid
- sale
- service
- step
- temporary
- visitor
- wiz
license: AGPL-3
author: Polimex Dev Team
category: Generic Modules/Property Management System
installable: true
application: true
auto_install: false
counts:
  models: 9
  views: 12
  access_rules: 9
  record_rules: 3
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:714df9502f542c9f3355f806c2f51bcb313e53656b044662cecba22ea8026c5d
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:766956bf01d21ba05a4bcccfde341bb9f2822c2cb8a914099a001b5563c6cbcb
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Service system Base - `rfid_service_base` v19.0.0.12.14


        Base module for visitor management and temporary RFID access control
    

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `rfid_service_base`
- **Version**: `19.0.0.12.14`
- **Category**: Generic Modules/Property Management System
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: yes
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_rfid`, `onboarding`

### README (verbatim)

#### RFID Service Base

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.0.2.0-green.svg)](https://apps.odoo.com)

Foundation module for visitor management and temporary access services integrated with RFID access control.

##### 🎯 Overview

RFID Service Base provides the infrastructure for managing temporary access services, visitor passes, and time-limited access cards. It's designed for facilities that need to issue temporary RFID access for visitors, contractors, events, or services.

##### ✨ Key Features

###### Service Management
- **Service Templates**: Define reusable access patterns
- **Time-based Access**: Daily, weekly, monthly periods
- **Visit-based Access**: Limited number of entries
- **Combined Limits**: Time AND visit restrictions

###### Access Configuration
- **Access Groups**: Link services to door groups
- **Zone Restrictions**: Limit access to specific areas
- **Time Schedules**: Business hours, weekends
- **Automatic Expiry**: Cards expire automatically

###### Card Generation
- **Barcode Cards**: Auto-generated for quick printing
- **RFID Assignment**: Link to physical RFID cards
- **Batch Creation**: Generate multiple cards at once
- **Template-based**: Consistent card formatting

###### Sales Integration
- **Service Sales**: Sell access as a service
- **Pricing Models**: Fixed price or time-based
- **Partner Integration**: Link to customers
- **Invoice Generation**: Automatic billing

##### 📋 Requirements

- Odoo 18.0+
- hr_rfid module installed
- Python 3.8+

###### Dependencies
```python
'depends': ['hr_rfid']
```

##### 🛠️ Installation

1. Install hr_rfid module first

2. Install the service base module:
```bash
./odoo-bin -d your_database -i rfid_service_base
```

3. Configure services and access groups

##### 🔧 Configuration

###### Service Setup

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

###### Access Groups

1. **Visitor Groups**
   - Create dedicated visitor access groups
   - Assign appropriate doors
   - Set emergency behavior

2. **Zone Assignment**
   - Link services to zones
   - Configure zone restrictions
   - Set default zones

###### Email Configuration

```python
#### Email template for sending badges
mail_template_id = fields.Many2one(
    'mail.template',
    default=lambda self: self.env.ref('hr_rfid.card_barcode_mail_template_badge')
)
```

###### Print Configuration

```python
#### Print template for badges
print_template_id = fields.Many2one(
    'ir.actions.report',
    default=lambda self: self.env.ref('hr_rfid.action_report_res_partner_foldable_badge')
)
```

##### 📖 Usage

###### Creating a Service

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

###### Service Types

###### Time-based Services
```
Examples:
- Day Pass (1 day)
- Week Pass (7 days)
- Monthly Pass (1 month)
- Annual Pass (1 year)
```

###### Count-based Services
```
Examples:
- 5-Visit Pass
- 10-Entry Ticket
- Single Use Pass
```

###### Combined Services
```
Examples:
- 10 visits within 30 days
- Unlimited access for 1 week
- 5 entries per month for 6 months
```

###### Selling Services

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

###### Who may sell

The role "User" of "RFID Services Access" is enough for the person at the till:
they sell to a new or a known customer, extend and cancel a service, print and
e-mail the card. They do not need the roles for all contacts or for all cards,
and the list of cards stays closed to them. The phone and e-mail of a contact
who has a login in the system are changed only by somebody who may edit
contacts. Services are set up by the role "Manager".

###### Time, visits, and the next period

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

###### Deleting a sale

The access given by that sale goes with it; accesses given by hand stay. The
card is shortened to the last service its holder still has. With none left it
ends at once, and the bracelet can be sold to the next customer. A card that is
also needed for an access given by hand keeps its period. The customer's own
card, which the sale made last longer, ends again on the day it had before. A
card stopped by hand stays stopped.

When an old sale does not show which access it gave, and the customer has access
to the same doors for other days, the sale is not deleted: the message lists
those days, so that the right access is removed from the contact first.

###### Bracelets that are used many times

Take the bracelet back and sell the next customer a service with the same
number - there is nothing to clear by hand. It opens the doors at once.

- The bracelet is free when the service sold with it was canceled, has ended or
  has no visits left, and its holder has no other access.
- A bracelet that still serves its holder, or is sold for a later date, is
  refused with the name of the holder.
- A working card with no "Deactivate on" date is the holder's own card and is
  not sold to somebody else. To give it to another customer, switch it off
  first.

##### 🔌 API Extension

###### Custom Services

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

###### Service Validation

```python
class ServiceSaleWizard(models.TransientModel):
    _inherit = 'rfid.service.sale.wiz'
    
    @api.constrains('email')
    def _check_visitor_blacklist(self):
        # Custom validation logic
        if self.email in self.get_blacklist():
            raise ValidationError("Visitor is blacklisted")
```

##### The setup checklist

Until visitor services are set up, a checklist appears above the services
(**Services**): define a visitor service, then issue the first visitor card.
Each step opens the screen where it is done, and ticks itself off as soon as
the thing exists - there is nothing to mark by hand.

Close it with the **X** (you are asked to confirm) and it is gone for good for
everybody in the company. It has no effect on anything else.

##### 🐛 Troubleshooting

###### Common Issues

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

###### Debug Checklist

- [ ] Service is active
- [ ] Access group has doors
- [ ] Card is not expired
- [ ] Time schedule matches
- [ ] Visit count available
- [ ] Partner has access rights

##### ⚙️ Advanced Features

###### Multi-Service Cards

Assign multiple services to one card:
```python
#### One card, multiple services
card.service_ids = [(4, service1.id), (4, service2.id)]
```

###### Service Inheritance

Create service variations:
```python
#### Base service as template
base_service = self.env.ref('rfid_service_base.visitor_day_pass')
new_service = base_service.copy({
    'name': 'VIP Day Pass',
    'access_group_id': vip_access_group.id
})
```

###### Automatic Renewals

Configure auto-renewal:
```python
#### In service configuration
auto_renew = fields.Boolean()
renew_before_days = fields.Integer(default=7)
```

##### 📊 Reports

###### Service Analytics
- Services sold by period
- Revenue by service type
- Popular services ranking
- Utilization rates

###### Visitor Reports
- Active visitors count
- Visitor frequency
- Access patterns
- Expired services

###### Usage Statistics
- Entry count by service
- Peak usage times
- Average visit duration
- Zone utilization

##### 🤝 Contributing

Contributions welcome:
1. Fork repository
2. Create feature branch
3. Add tests
4. Submit pull request

##### 📄 License

Licensed under AGPL-3.0. See [LICENSE](../LICENSE) for details.

##### 👥 Credits

###### Authors
- Polimex Dev Team

###### Contributors
- See [contributors](https://github.com/polimex/odoo-apps/contributors)

###### Maintainer
- [Polimex](https://polimex.co)

##### 🌐 Links

- [Documentation](https://polimex.co/docs/rfid-services)
- [Video Tutorials](https://polimex.co/tutorials)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/rfid_service_base/)

---

For more information, visit [polimex.co](https://polimex.co)


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i rfid_service_base --stop-after-init
```

> **Application**: this module will appear as a top-level app in the Apps menu.


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.rfid.access.group.contact.rel` <a id='model-hr-rfid-access-group-contact-rel'></a>
Python class `HrRfidAccessGroupContactRel` in `models/hr_rfid_access_group_contact_rel.py:10`.  Model.  Inherits: `hr.rfid.access.group.contact.rel`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `rfid_service_sale_id` | One2many → \`rfid.service.sale\` | Rfid Service Sale |  | ✓ | Visitor service sales backed by this contact-to-access-group binding. Used to cascade state changes to all related sales when the underlying relation activates or expires. |

#### Notable methods

- **`active_for_visits(self)`** - decorators: -
  - A cancelled access lets nobody in, also when its day comes, and does not stand in the way of a new one for the same days.
  - calls `super() `active_for_visits``
- **`write(self, vals)`** - decorators: -
  - super-split (super `write`): pre=- · post=`sudo`
  - effects: `sudo`

### `onboarding.onboarding` <a id='model-onboarding-onboarding'></a>
Python class `OnboardingOnboarding` in `models/onboarding_onboarding.py:4`.  Model.  Inherits: `onboarding.onboarding`.

#### Notable methods

- **`action_close_panel_service_setup(self)`** - decorators: `@api.model`
  - effects: `sudo`

### `onboarding.onboarding.step` <a id='model-onboarding-onboarding-step'></a>
Python class `OnboardingOnboardingStep` in `models/onboarding_onboarding_step.py:4`.  Model.  Inherits: `onboarding.onboarding.step`.

#### Notable methods

- **`action_open_step_service_define(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`
- **`action_open_step_service_first_sale(self)`** - decorators: `@api.model`
  - touches: `ir.actions.act_window`

### `res.company` <a id='model-res-company'></a>
Python class `ResCompany` in `models/res_company.py:4`.  Model.  Inherits: `res.company`.

#### Notable methods

- **`create(self, values_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``

### `res.partner` <a id='model-res-partner'></a>
Python class `ResPartner` in `models/res_partner.py:7`.  Model.  Inherits: `res.partner`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `partner_rfid_sales_count` | Integer | Partner Rfid Sales Count |  | - | Number of visitor service sales registered against this contact across all services. Used by the smart button to drive the user to the sales history. |

#### Notable methods

- **`action_rfid_sales(self)`** - decorators: -
  - effects: `i18n`

### `rfid.service` <a id='model-rfid-service'></a>
Python class `BaseRFIDService` in `models/rfid_service.py:11`.  Model.  Inherits: `mail.activity.mixin`, `mail.thread`.  Description: *RFID Service*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Service Name | ✓ | ✓ | User-friendly name for this RFID service offering. • Purpose: Identify the service for staff and customers • Examples: "Daily Visitor Pass", "Monthly Gym Access", "Conference Badge" • Usage: Displayed on service cards, reports, and customer communications • Best practice: Use clear, descriptive names that explain the service purpose This name appears throughout the system and on printed badges. |
| `active` | Boolean | Active |  | ✓ | Whether this service is currently available for new sales. • Active: Service can be sold and new customers can register • Inactive: Service is archived and unavailable for new sales • Existing sales: Continues to work for already registered customers • Use case: Temporarily disable services or archive old offerings Deactivate to stop new sales while preserving existing customer access. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns this service template. Services are isolated per company - users only see services of their allowed companies. |
| `color` | Integer | Color |  | ✓ | Color coding for visual identification in kanban and other views. • Visual organization: Helps distinguish different service types • User interface: Used in kanban cards and service displays • Customization: Choose colors that match your organization's branding • Default: System assigns random colors if not specified Colors improve visual organization when managing multiple services. |
| `displayed_image_id` | Many2one → \`ir.attachment\` | Cover Image |  | ✓ | Visual image displayed on service cards and promotional materials. • Purpose: Visual identification and marketing appeal • Display: Shown in kanban view, service cards, and customer portals • Format: Supports common image formats (PNG, JPG, etc.) • Branding: Use logos, photos, or graphics that represent the service A good cover image helps customers quickly identify the service they need. |
| `tag_ids` | Many2many → \`rfid.service.tags\` | Service Tags |  | ✓ | Categorization tags for organizing and filtering services. • Organization: Group related services together (e.g., 'VIP', 'Visitor', 'Staff') • Filtering: Use in search panels and reports to find specific service types • Color coding: Tags have colors for visual identification • Multiple tags: Services can have multiple tags for flexible categorization Use tags to create logical groupings that match your business needs. |
| `service_type` | Selection | Service Type |  | ✓ | How this service controls customer access duration and usage. • Time based: Access valid for a specific time period (days, weeks, months) • Visits based: Access limited by number of entries (e.g., 5 visits) • Time and Visits: Both time period AND visit count restrictions apply Choose based on how you want to limit and charge for the service. |
| `visits` | Integer | Number of Visits |  | ✓ | Maximum number of times a customer can access with this service. • Purpose: Limit usage for visit-based or combined service types • Tracking: System automatically counts and decreases available visits • Zero means: Unlimited visits (only for time-based services) • Examples: 5 visits for "Weekly Gym Pass", 1 visit for "Single Day Access" Only applies to 'Visits based' and 'Time and Visits based' service types. |
| `time_interval_number` | Integer | Duration Number |  | ✓ | Numeric part of the service duration (combined with Duration Unit). • Purpose: Define how long the service access remains valid • Examples: 7 days, 1 month, 2 weeks, 30 minutes • Calculation: Combined with Duration Unit to create total service period • Pricing: Longer durations typically have higher prices Set to 1 for single-unit periods (1 day, 1 week, etc.). |
| `time_interval_type` | Selection | Duration Unit |  | ✓ | Time unit for the service duration (combined with Duration Number). • Minutes: Very short access (meeting rooms, temporary access) • Hours: Short-term access (day passes, events) • Days: Short-term services (daily visitor passes) • Weeks: Medium-term access (weekly memberships) • Months: Long-term services (monthly subscriptions) Choose the unit that best matches your service offering period. |
| `time_interval_start` | Float | Access Start Time |  | ✓ | The hour at which the service begins on its first day. Used only with Fixed Time. On the days between the first and the last one the doors open at any hour; to open them in certain hours only, set a time schedule on the access group. |
| `time_interval_end` | Float | Access End Time |  | ✓ | The hour at which the service ends on its last day; 00:00 is the beginning of that day. Used only with Fixed Time. On the days before it the doors do not close at this hour; to open them in certain hours only, set a time schedule on the access group. |
| `access_group_id` | Many2one → \`hr.rfid.access.group\` | Access Group | ✓ | ✓ | RFID access group that defines which doors customers can access. • Purpose: Controls physical access permissions for service customers • Door mapping: Determines which doors/areas this service provides access to • Security: Customers only get access to doors included in this group • Configuration: Must be set up before selling services Choose the access group that matches the physical areas this service should provide. |
| `generate_barcode_card` | Boolean | Generate Barcode Cards |  | ✓ | Automatically create barcode-based cards instead of RFID cards. • When enabled: System generates QR/barcode cards for mobile scanning • When disabled: Traditional RFID cards are used • Use cases: Mobile-first access, temporary visitors, events • Card type: Automatically changes to barcode card type when enabled Barcode cards can be scanned with mobile devices and don't require physical RFID cards. |
| `zone_id` | Many2one → \`hr.rfid.zone\` | Tracking Zone |  | ✓ | Optional zone for tracking customer presence and behavior. • Purpose: Monitor when and how long customers stay in specific areas • Analytics: Generate reports on zone usage and customer patterns • Integration: Works with attendance and presence tracking systems • Optional: Leave empty if zone tracking is not needed Useful for understanding customer behavior and facility utilization. |
| `parent_id` | Many2one → \`res.partner\` | Parent Customer |  | ✓ | Parent company or organization that all service customers will be linked to. • Purpose: Group individual customers under a parent organization • Hierarchy: Creates customer hierarchy for reporting and management • Billing: Useful for corporate accounts or group bookings • Optional: Leave empty for individual customers without parent organization Example: Link all conference attendees to the hosting company. |
| `card_type` | Many2one → \`hr.rfid.card.type\` | Card Type |  | ✓ | Type of RFID card issued to customers for this service. • Purpose: Defines the physical/technical card characteristics • Compatibility: Must match your RFID readers and system setup • Automatic: Changes to barcode type when 'Generate Barcode Cards' is enabled • Default: Uses system default card type if not specified Ensure the card type is compatible with your hardware and security requirements. |
| `fixed_time` | Boolean | Fixed Time Schedule |  | ✓ | Whether service times are fixed or can be customized per sale. • Fixed (enabled): All sales use the same start/end times defined in service • Flexible (disabled): Staff can customize start/end times for each individual sale • Use cases: Fixed for standard services, flexible for custom bookings • Control: Determines if operators can modify service timing during sales Enable for standardized services, disable for custom or event-based access. |
| `mail_template_id` | Many2one → \`mail.template\` | Email Template |  | ✓ | Email template used when sending badges/cards to customers. • Purpose: Customize the email content and appearance sent to customers • Content: Can include card details, access instructions, and company branding • Automation: Template is used when clicking 'Email Card' in sales process • Default: Uses system default badge email template if not specified Customize the template to match your organization's communication style. |
| `print_template_id` | Many2one → \`ir.actions.report\` | Print Template |  | ✓ | Report template used when printing physical badges/cards for customers. • Purpose: Define the layout and content of printed badges • Customization: Can include logos, QR codes, access information, and design elements • Usage: Template is used when clicking 'Print Card' in sales process • Default: Uses system default foldable badge template if not specified Customize to create professional badges that match your organization's branding. |

#### Notable methods

- **`action_new_sale(self)`** - decorators: -
  - effects: `sudo`
  - touches: `hr.rfid.card`
- **`action_view_sales(self)`** - decorators: -
  - effects: `sudo`

### `rfid.service.tags` <a id='model-rfid-service-tags'></a>
Python class `ServiceTags` in `models/rfid_service.py:290`.  Model.  Description: *Service Tags*.

> Tags of service's

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Tag Name | ✓ | ✓ | Name of the service tag for categorization and filtering. • Purpose: Create logical groupings of related services • Examples: 'VIP', 'Visitor', 'Staff', 'Premium', 'Basic', 'Event' • Usage: Used in search filters and service organization • Uniqueness: Tag names must be unique within a company Use clear, descriptive names that help organize your service offerings. |
| `color` | Integer | Color |  | ✓ | Color for visual identification of this tag in lists and kanban views. • Visual organization: Helps quickly identify different tag categories • User interface: Displayed in tag widgets and service cards • Random default: System assigns random colors to new tags • Customization: Choose colors that match your organization's color scheme Colors improve visual organization when managing multiple service categories. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Company that owns this tag. Tags are isolated per company so each tenant can build its own catalog taxonomy. |

### `rfid.service.sale` <a id='model-rfid-service-sale'></a>
Python class `BaseRFIDService` in `models/rfid_service_sale.py:14`.  Model.  Inherits: `mail.thread`.  Description: *RFID Service Sales*.  Default order: `create_date desc`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `name` | Char | Sale Reference |  | ✓ | Unique identifier for this service sale transaction. • Purpose: Track and reference individual service sales • Generation: Automatically generated using system sequence • Usage: Used in customer communications, reports, and internal tracking • Format: Follows company's configured numbering sequence This reference number identifies the specific sale in the system. |
| `service_id` | Many2one → \`rfid.service\` | Service | ✓ | ✓ | RFID service that was sold to the customer. • Purpose: Links this sale to the specific service offering • Configuration: Inherits all service settings (duration, access rights, etc.) • Pricing: Service determines access permissions and time limits • Required: Every sale must be linked to a service The service defines what access and duration the customer receives. |
| `start_date` | Datetime | Access Start Date | ✓ | ✓ | Date and time when customer access begins. • Activation: Customer's card becomes active at this date/time • Scheduling: Can be set for future activation (advance bookings) • Timezone: Interpreted according to user's timezone settings • Calculation: Combined with service duration to determine end date Customer will be able to access designated areas starting from this date/time. |
| `end_date` | Datetime | Access End Date | ✓ | ✓ | Date and time when customer access expires. • Expiration: Customer's card becomes inactive at this date/time • Calculation: Usually computed from start date + service duration • Manual override: Can be manually adjusted for custom service periods • Security: Access is automatically revoked after this date/time Customer will lose access to designated areas after this date/time. |
| `state` | Selection | Status |  | ✓ | Current status of this service sale. • Registered: Sale created but service period hasn't started yet • Active: Service is currently active and customer has access • Finished: Service period has ended or all visits have been used • Canceled: Service was manually canceled before completion Status is automatically calculated based on dates, visits, and access permissions. |
| `company_id` | Many2one → \`res.company\` | Company |  | - | Company that owns this sale - inherited from the underlying service. Used for multi-company record-rule scoping. |
| `partner_id` | Many2one → \`res.partner\` | Customer |  | ✓ | Customer who purchased this service. • Individual: Must be a person, not a company contact • Creation: Can be created automatically during service sale process • Communication: Used for sending emails and printing badges • Tracking: Links all service sales to the same customer for history This is the person who will receive access and communications about the service. |
| `card_id` | Many2one → \`hr.rfid.card\` | RFID Card |  | ✓ | Physical or digital card assigned to the customer for access. • Access method: Card that customer uses to gain physical access • Card types: Can be RFID card or barcode card (the barcode can be shown on a phone screen) • Creation: Automatically created during service sale process • Security: Activated/deactivated according to service period This is the physical/digital token the customer uses to access areas. |
| `card_number` | Char | Card Number |  | - | Unique identifier/number of the card assigned to this service sale. |
| `access_group_contact_rel` | Many2one → \`hr.rfid.access.group.contact.rel\` | Access Permission |  | ✓ | Technical link between customer and access group that grants permissions. • Purpose: System record that actually grants access to doors/areas • Timing: Controls when access starts and ends • Visits: Tracks remaining visits for visit-based services • Automatic: Created and managed automatically by the system This is the technical record that enables physical access for the customer. |
| `card_end_before` | Datetime | Card End Before the Sale |  | ✓ | Until when the customer's own card is valid without the services they bought. When the sale is deleted, the card does not end before that. Empty when the card was given with a service, or does not expire. |
| `visits` | Integer | Remaining Visits |  | - | How many more times the customer can come in on this service. Every entry through a door of the service takes one; at zero the service is over. A service sold for a period only, with no limit on visits, shows 0. |

#### Notable methods

- **`_compute_visits(self)`** - decorators: `@api.depends`
- **`_compute_state(self)`** - decorators: `@api.depends`
- **`unlink(self)`** - decorators: -
  - A deleted sale takes back its own access, and what it added to the card.
  - calls `super() `unlink``
- **`_shorten_the_card(self, card, own_end=False)`** - decorators: `@api.model`
  - End the card with the last service of its holder that goes on.
- **`extend_service(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`partner_sales(self)`** - decorators: -
  - touches: `ir.actions.act_window`
- **`email_card(self)`** - decorators: -
  - effects: `raise:UserError`
- **`print_card(self)`** - decorators: -
- **`cancel_sale(self)`** - decorators: -
  - effects: `message_post`, `sudo`
- **`fix_partner(self)`** - decorators: -
  - touches: `rfid.service.sale`

### `rfid.service.sale.wiz` <a id='model-rfid-service-sale-wiz'></a>
Python class `RfidServiceBaseSaleWiz` in `models/rfid_service_sale_wiz.py:18`.  TransientModel (wizard).  Inherits: `balloon.mixin`.  Description: *Base RFID Service Sale Wizard*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `extend_sale_id` | Many2one → \`rfid.service.sale\` | Extend Sale |  | ✓ | When set, the wizard runs in Extend mode - it adds time to the linked sale instead of creating a new one. Populated automatically from the Extend action on the existing sale. |
| `ext_start_date` | Datetime | Old start |  | - | Original start date of the sale being extended (shown for reference). |
| `ext_end_date` | Datetime | Old end |  | - | Original end date of the sale being extended (shown for reference). The new end below replaces it on confirmation. |
| `service_id` | Many2one → \`rfid.service\` | Service |  | ✓ | Catalog entry from which the card inherits its access group, time window and card type. Set automatically when the wizard is opened from a service. |
| `fixed_time` | Boolean | *from service_id.fixed_time* |  | - | Mirrors the service's Fixed Time flag - when true, the end date snaps to a fixed daily cut-off instead of a rolling interval. |
| `generate_barcode_card` | Boolean | *from service_id.generate_barcode_card* |  | - | Mirrors the service flag - when true, the wizard auto-generates a printable barcode instead of expecting a scanned RFID number. |
| `parent_id` | Many2one → \`res.partner\` | *from service_id.parent_id* |  | - | Parent partner the new visitor contact will be filed under (inherited from the service template). |
| `partner_id` | Many2one → \`res.partner\` | Partner |  | ✓ | The value will be generated automatic if empty! |
| `email` | Char | Email |  | ✓ | Visitor email address. Pre-filled from the selected partner; editing here also updates the partner record on confirmation. |
| `mobile` | Char | Mobile |  | ✓ | Visitor mobile/phone number. Pre-filled from the selected partner; editing here also updates the partner's phone field on confirmation (in Odoo 19 mobile was merged into phone). |
| `start_date` | Datetime | Service start |  | ✓ | Moment the card becomes active. When the customer already has this service, it is the moment the paid period ends; otherwise it is now, or the opening time of the service. You can type another one. |
| `offered_start_date` | Datetime | Offered Start Date |  | ✓ | The start the wizard offered last. A start that differs from it was typed by hand and is kept. |
| `end_date` | Datetime | Service end |  | ✓ | Moment the card stops working. Calculated from start + the service's time interval; for Fixed Time services it snaps to the daily cut-off. |
| `offered_end_date` | Datetime | Offered End Date |  | ✓ | The end the wizard offered last. While the start and the service stay the same, an end typed by hand is kept. |
| `card_number` | Char | The card number | ✓ | ✓ | The RFID number or generated barcode the visitor will carry. For RFID services, type or scan the printed number; for barcode services, the value is generated automatically. |
| `visits` | Integer | Visits |  | - | How many times the customer can come in on this service. A service sold for a period only has no limit and shows 0. Set on the service, not here. |

#### Notable methods

- **`_compute_visits(self)`** - decorators: `@api.depends`
- **`_onchange_service_id(self)`** - decorators: `@api.depends`
- **`_onchange_start_date(self)`** - decorators: `@api.depends`
- **`email_card(self)`** - decorators: -
  - effects: `raise:UserError`
- **`print_card(self)`** - decorators: -
- **`write_card(self)`** - decorators: -
  - touches: `ir.actions.act_window`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_rfid_access_group_contact_rel.py`

- **`CANCELLED_LASTS`** *(expression)* = `timedelta(seconds=1)`  - line 6
- **`VISIT_FIELDS`** *(collection)* = `{'visits_counting', 'permitted_visits', 'visits_counter'}`  - line 7


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `hr_view_partner_form_inherit_hr_rfid` | `res.partner` | - | base.view_partner_form | `views/res_partner_views.xml` |
| `hr_rfid_service_kanban` | `rfid.service` | - |  | `views/rfid_service.xml` |
| `services_form` | `rfid.service` | - |  | `views/rfid_service.xml` |
| `services_tree` | `rfid.service` | - |  | `views/rfid_service.xml` |
| `hr_rfid_service_search` | `rfid.service` | - |  | `views/rfid_service.xml` |
| `hr_rfid_service_sale_action_search` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `hr_rfid_service_sale_form` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `hr_rfid_service_sale_tree` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `hr_rfid_service_sale_pivot` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `hr_rfid_service_sale_graph` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `hr_rfid_service_sale_calendar` | `rfid.service.sale` | - |  | `views/rfid_service_sale.xml` |
| `sale_wiz_form` | `rfid.service.sale.wiz` | - |  | `views/rfid_service_sale_wiz.xml` |

#### Sample XPath operations

- In `hr_view_partner_form_inherit_hr_rfid`:
  - `//div[@name='button_box'] [inside]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


**Groups defined**: `group_card_user`, `group_card_manager`


### Access rights (ir.model.access; v20: ir.access rows with a group)

| CSV id | Model | Group | R | W | C | D |
|---|---|---|---|---|---|---|

| `rfid_service_base.access_service.user` | `rfid_service_base.model_rfid_service` | `rfid_service_base.group_card_user` | ✓ |  |  |  |

| `rfid_service_base.access_service.manager` | `rfid_service_base.model_rfid_service` | `rfid_service_base.group_card_manager` | ✓ | ✓ | ✓ |  |

| `rfid_service_base.access_service.erp.manager` | `rfid_service_base.model_rfid_service` | `base.group_erp_manager` | ✓ | ✓ | ✓ | ✓ |

| `rfid_service_base.access_rfid_service_tags_user` | `rfid_service_base.model_rfid_service_tags` | `rfid_service_base.group_card_user` | ✓ |  |  |  |

| `rfid_service_base.access_rfid_service_tags_manager` | `rfid_service_base.model_rfid_service_tags` | `rfid_service_base.group_card_manager` | ✓ | ✓ | ✓ | ✓ |

| `rfid_service_base.access_service_sale.user` | `rfid_service_base.model_rfid_service_sale` | `rfid_service_base.group_card_user` | ✓ |  |  |  |

| `rfid_service_base.access_service_sale.manager` | `rfid_service_base.model_rfid_service_sale` | `rfid_service_base.group_card_manager` | ✓ | ✓ |  |  |

| `rfid_service_base.access_service_sale.erp.manager` | `rfid_service_base.model_rfid_service_sale` | `base.group_erp_manager` | ✓ | ✓ |  | ✓ |

| `rfid_service_base.access_service_sale_wiz.user` | `rfid_service_base.model_rfid_service_sale_wiz` | `rfid_service_base.group_card_user` | ✓ | ✓ | ✓ | ✓ |


### Record rules (ir.rule)

- **`ir_rule_rfid_service_multi_company`** on `model_rfid_service` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_rfid_service_sale_multi_company`** on `model_rfid_service_sale` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids)]`
- **`ir_rule_rfid_service_tag_multi_company`** on `model_rfid_service_tags` - perms=`RWCD`, groups=`global`, domain=`[('company_id', 'in', company_ids + [False])]`


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `rfid.service`: 12 record(s)
- `rfid.service.tags`: 7 record(s)
- `hr.rfid.card`: 5 record(s)
- `rfid.service.sale`: 5 record(s)
- `ir.attachment`: 5 record(s)
- `ir.actions.act_window`: 3 record(s)
- `onboarding.onboarding.step`: 2 record(s)
- `hr.rfid.access.group.contact.rel`: 2 record(s)
- `ir.sequence`: 1 record(s)
- `onboarding.onboarding`: 1 record(s)
- `res.users`: 1 record(s)
- `res.partner`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (3): `static/tests/tours/cancel_a_waiting_period_tour.js`, `static/tests/tours/extend_a_running_service_tour.js`, `static/tests/tours/issue_visitor_card_tour.js`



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
<field name="context">{'onboarding_route_name': 'rfid_service_base_setup'}</field>
```

on ``hr_rfid_service_action` (Services, kanban/list/form)` (`views/rfid_service.xml`). That is the whole integration on this side.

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
`_prepare_rendering_values` auto-completes its two steps (a `rfid.service` exists; a `rfid.service.sale` exists) for the CURRENT company
before delegating to core, and `action_close_panel_service_setup` is the close action named on the
onboarding record. Nothing here has to know how the banner is drawn.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (14)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [TOUR] rfid_service_base: issue-visitor-card E2E + v19 view fixes

Commit `ec9fb6b37a` (2026-05-14): [TOUR] rfid_service_base: issue-visitor-card E2E + v19 view fixes

#### Fix: [FIX] noupdate on user-tunable data records (3 modules)

Commit `df70ee6943` (2026-05-01): [FIX] noupdate on user-tunable data records (3 modules)

#### Fix: Fix SQL constraint error message formatting in rfid_service_sale.py

Commit `3e1885ed8b` (2025-04-02): Fix SQL constraint error message formatting in rfid_service_sale.py

#### Fix: Fix translation for unique service constraint message

Commit `8edeb56832` (2025-03-31): Fix translation for unique service constraint message

#### Fix: fixes ported from 17.0

Commit `09608db843` (2024-10-15): fixes ported from 17.0

#### Fix: Fix mail composer params to 17.0

Commit `e581c4e6b2` (2024-09-25): Fix mail composer params to 17.0

#### Fix: fix security and bugs

Commit `7e2b0572af` (2024-09-18): fix security and bugs

#### Fix: fix security and bugs

Commit `88d8f7cf6f` (2024-09-13): fix security and bugs

#### Fix: fix re-issue old un-active cards

Commit `9220189542` (2024-07-07): fix re-issue old un-active cards

#### Fix: fix re-issue old un-active cards

Commit `08425a7d03` (2024-07-07): fix re-issue old un-active cards

#### Fix: fix operator rights

Commit `a3f5bdc3f4` (2024-06-25): fix operator rights

#### Fix: fix demo data

Commit `58a6b16e4f` (2023-09-26): fix demo data

#### Fix: fix demo data

Commit `9fe5aa23d7` (2023-09-26): fix demo data


## Source provenance <a id='provenance'></a>

- Module: `rfid_service_base`
- Source digest: `sha256:1116ef5f2eb33578dd7bb7a3381de8fb730f1d504b692610d1ef4d30a98018cf`
- Generated at: `2026-12-25T23:29:28+00:00`
- Generator: `polimex_module_knowledge`
