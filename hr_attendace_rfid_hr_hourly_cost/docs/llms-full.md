---
id: hr_attendace_rfid_hr_hourly_cost
title: RFID Hourly Cost
module: hr_attendace_rfid_hr_hourly_cost
module_version: 20.0.1.3.7
odoo_version: '20.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: "\n        RFID attendance hourly cost plugin\n    "
last_updated: '2027-01-01'
source_digest: sha256:42aeddb14167d07fdb18df5e0fb3cdf8954143f163c90757a103e7e878e9841b
depends:
- hr_attendance_late
- mail_tracking
entities:
  primary: hr.attendance.extra
  related:
  - hr.employee
  - hr.attendance.extra.wizard
keywords:
- attendace
- attendance
- cost
- employee
- extra
- hourly
- plugin
- rfid
- wizard
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: false
auto_install: true
counts:
  models: 3
  views: 3
  access_rules: 0
  record_rules: 0
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:2444cc5df0681536669a69fb47f218a57d2537e5c9db5e08a16d44818ce00b0d
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:c0cfcd950de25cb7dc94a82004e536df45c2cd078dcf433116fc6903ae345980
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# RFID Hourly Cost - `hr_attendace_rfid_hr_hourly_cost` v20.0.1.3.7


        RFID attendance hourly cost plugin
    

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_attendace_rfid_hr_hourly_cost`
- **Version**: `20.0.1.3.7`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: yes
- **Installable**: yes
- **Depends on**: `hr_attendance_late`, `mail_tracking`

### README (verbatim)

#### RFID Hourly Cost

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.0.0-green.svg)](https://apps.odoo.com)

Hourly cost tracking integration for RFID-based attendance records.

##### 🎯 Overview

RFID Hourly Cost bridges RFID attendance tracking with hourly cost calculations, providing accurate labor cost analysis based on actual worked hours captured through RFID access control systems. It automatically calculates labor costs for projects, departments, and cost centers.

##### ✨ Key Features

###### Cost Tracking
- **Automatic Calculation**: Real-time hourly cost computation
- **Multi-rate Support**: Different rates for regular/overtime
- **Department Costs**: Track costs by department
- **Project Allocation**: Assign costs to projects

###### Integration
- **RFID Attendance**: Seamless integration with RFID attendance
- **Payroll Ready**: Export data for payroll processing
- **Accounting Links**: Direct posting to accounting
- **Timesheet Sync**: Update timesheets automatically

###### Reporting
- **Cost Analytics**: Detailed cost breakdowns
- **Department Comparison**: Compare labor costs
- **Project Profitability**: Track project labor costs
- **Budget vs Actual**: Monitor cost overruns

##### 📋 Requirements

- Odoo 20.0
- The employee hourly cost of Odoo (Employees, in the core of Odoo 20)
- mail_tracking: the history of the hourly cost
- hr_attendance_late module
- Python 3.8+

###### Dependencies
```python
'depends': ['hr_attendance_late', 'mail_tracking']
'auto_install': True  # Installs automatically when both dependencies are present
```

##### 🛠️ Installation

This module auto-installs when both dependencies are installed:

```bash
#### Install dependencies first
./odoo-bin -d your_database -i hr_attendace_rfid_hr_hourly_cost

#### Module will auto-install
```

##### 🔧 Configuration

###### Employee Setup

1. **Navigate to**: Employees → Employee → HR Settings tab
2. **Configure**:
   - Hourly Cost: Base hourly rate
   - Overtime Rate: Overtime multiplier
   - Currency: Cost currency
   - Cost Center: Default allocation

###### Attendance Configuration

Set up in hr_attendance_late module:
- Work schedules
- Overtime rules
- Break deductions
- Shift differentials

###### Cost Rules

Configure in Settings → Attendance → Hourly Cost:
```python
#### Example configuration
regular_hours_limit = 40  # Weekly regular hours
overtime_multiplier = 1.5  # Overtime rate multiplier
include_breaks = False  # Include breaks in cost
```

##### 📖 Usage

###### Automatic Calculation

Costs are calculated automatically when:
1. Employee checks in/out via RFID
2. Attendance records are created
3. Late attendance is processed

###### View Costs

1. **Individual Employee**
   - Employee form → Attendance tab
   - View hourly costs summary
   - Check detailed breakdown

2. **Department Level**
   - Reporting → Attendance → Department Costs
   - Select period and department
   - View aggregated costs

3. **Project Costs**
   - Project → Labor Costs tab
   - See allocated employee costs
   - Track budget utilization

###### After a raise

Every day is paid at the hourly cost that was in force on that day. A new
hourly cost applies from the day you enter it on the employee; the days before
it keep the old one.

- A day already calculated keeps its rate, also when its hours are corrected
  later. That includes the day of the raise itself, for whoever had already
  come in when you entered it.
- A past day calculated later - a forgotten attendance entered, time off
  refused or moved, attendance rebuilt - takes the rate of its own date. It is
  read from the changes of **Hourly Cost** in the history on the employee form.
- When the history says nothing for that date (for example, the cost was
  imported), a day before days that are already calculated takes the rate of
  the nearest earlier day that has one. Any other day takes the present rate.
- Days before the employee had any hourly cost get the first one entered, and
  their cost with it.

To pay past days at the present rate on purpose, for example after a raise
entered late:

1. Delete those days in **Attendances > Reporting > Extra calculations**. Only
   an attendance administrator can.
2. Run **Recompute Extra Attendance** for the same employees and dates, with
   **At Present Hourly Cost** on. It also needs the right to see employees.

Every day in the chosen period that has no row takes the present rate. The days
that still have a row keep their rate, also with **Overwrite Existing** on.
Without **At Present Hourly Cost** a day with no row takes the rate of its own
date, as everywhere else.

###### Which days are paid at the holiday rate

A day is an official holiday when a public holiday covers that day as the
employee lives it, in their own **Timezone** (employee form, *Settings*
tab). A holiday begins at midnight in Sofia, which is the evening before
in UTC: work on the eve of a holiday and on the day after it is paid as an
ordinary or rest day, and only the holiday itself at the holiday rate.

##### 📊 Reports

###### Cost Summary Report
```
Employee Cost Summary
Period: January 2024

Employee          Regular Hours    OT Hours    Total Cost
John Doe          160             10          $3,450.00
Jane Smith        155             15          $3,875.00
Department Total  315             25          $7,325.00
```

###### Detailed Analysis
- Hourly breakdown
- Cost center allocation
- Overtime analysis
- Attendance patterns vs cost

##### 🔌 API Reference

###### Cost Calculation
```python
#### Get employee hourly cost
employee = self.env['hr.employee'].browse(employee_id)
attendance = self.env['hr.attendance'].browse(attendance_id)

#### Calculate cost for attendance period
regular_cost = attendance.worked_hours * employee.hourly_cost
overtime_cost = attendance.overtime_hours * employee.hourly_cost * 1.5
total_cost = regular_cost + overtime_cost
```

###### Bulk Processing
```python
#### Process monthly costs
attendances = self.env['hr.attendance'].search([
    ('check_in', '>=', month_start),
    ('check_in', '<', month_end)
])
attendances.calculate_hourly_costs()
```

##### 🐛 Troubleshooting

###### Common Issues

1. **Costs not calculating**
   - Check employee hourly rate is set
   - Verify attendance records exist
   - Ensure work schedule is configured

2. **Wrong cost amounts**
   - Verify hourly rates
   - Check overtime rules
   - Review calculation settings

3. **Missing in reports**
   - Check date filters
   - Verify employee is active
   - Ensure proper permissions

##### ⚙️ Advanced Features

###### Custom Cost Rules
```python
class HrAttendanceExtra(models.Model):
    _inherit = 'hr.attendance'
    
    def _compute_hourly_cost(self):
        # Add custom logic
        if self.is_holiday:
            return self.worked_hours * self.employee_id.hourly_cost * 2
        return super()._compute_hourly_cost()
```

###### Multi-Currency Support
- Configure rates per currency
- Automatic conversion
- Historical rate tracking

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

###### Maintainer
- [Polimex](https://polimex.co)

##### 🌐 Links

- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_attendace_rfid_hr_hourly_cost/)
- [Support](https://polimex.co/support)

---

For more information, visit [polimex.co](https://polimex.co)


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_attendace_rfid_hr_hourly_cost --stop-after-init
```

> **Auto-install**: Odoo installs it by itself only in an operation that installs `hr_attendance_late`. Its other dependencies (`mail_tracking`) do not trigger it; Odoo installs them along with it. A database that already has `hr_attendance_late` does not get it by itself - not on an upgrade (`-u`), not on Update Apps List: install it once from Apps or with the command above.


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `hr.attendance.extra` <a id='model-hr-attendance-extra'></a>
Python class `HrAttendanceExtraCost` in `models/hr_attendance_extra.py:20`.  Model.  Inherits: `hr.attendance.extra`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `currency_id` | Many2one → \`res.currency\` | Currency |  | - | Currency for cost calculations (derived from employee). • Source: Automatically inherited from employee's currency • Purpose: Ensures consistent currency for all cost calculations • Read-only: Cannot be changed directly Note: All monetary fields use this currency for proper formatting and calculations. |
| `hourly_cost` | Monetary | Hourly Cost |  | ✓ | The employee's hourly cost on this day. • Source: The employee's hourly cost and the history of its changes • Access: Visible to HR users only • Usage: Base rate for calculating actual work time costs Note: A new hourly cost of the employee applies from the day it is entered, but a day already calculated keeps its own. Days before there was any get the first one entered. |
| `actual_work_time_cost` | Monetary | Actual Work Time Cost |  | ✓ | Total labour cost for the day: regular hours plus overtime and rest-day/holiday premiums, plus the night-shift supplement. Uses the legal rates effective on this date, so past days keep their historical coefficients. |
| `cost_regular` | Monetary | Regular Cost |  | ✓ | Cost of hours worked inside the schedule at the base rate (hourly cost × actual work time). |
| `cost_overtime` | Monetary | Overtime Cost |  | ✓ | Cost of overtime worked on a working day, at the КТ чл. 262 working-day multiplier. |
| `cost_extra` | Monetary | Rest-day / Holiday Cost |  | ✓ | Cost of work performed on a rest day or official holiday, at the КТ чл. 262 rest-day or holiday multiplier (holiday detected from Public Holidays). |
| `cost_night_supplement` | Monetary | Night Supplement |  | ✓ | Additive night-shift supplement (НСОРЗ чл. 8) applied to every night hour worked — regular, overtime or holiday — on top of the rates above. |

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - super-split (super `create`): pre=- · post=`sudo`
  - effects: `sudo`
- **`unlink(self)`** - decorators: -
  - A day measured anew in one go is often deleted and made again: a day off has no row while its stay is being replaced. Its rate waits here.
  - calls `super() `unlink``
- **`_compute_hourly_cost(self)`** - decorators: `@api.depends`
  - Core keeps one hourly cost per employee, with no dates to it but those in the chatter (hr.employee.hourly_cost, tracked): the day keeps its own.
- **`_compute_actual_work_time_cost(self)`** - decorators: `@api.depends`
  - touches: `hr.legal.rate`

### `hr.employee` <a id='model-hr-employee'></a>
Python class `HrEmployee` in `models/hr_employee.py:10`.  Model.  Inherits: `hr.employee`.

#### Notable methods

- **`write(self, vals)`** - decorators: -
  - The first hourly cost is also that of the days that had none.
  - super-split (super `write`): pre=- · post=`sudo`
  - effects: `sudo`
  - touches: `hr.attendance.extra`
- **`update_extra_attendance_data(self, from_datetime, to_datetime=None, overwrite_existing=False)`** - decorators: -
  - super-split (super `update_extra_attendance_data`): pre=`sudo`, `with_context` · post=-
  - effects: `sudo`, `with_context`
  - touches: `hr.attendance.extra`

### `hr.attendance.extra.wizard` <a id='model-hr-attendance-extra-wizard'></a>
Python class `HrAttendanceExtraWizard` in `wizards/hr_attendance_extra_wizard.py:8`.  TransientModel (wizard).  Inherits: `hr.attendance.extra.wizard`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `at_present_cost` | Boolean | At Present Hourly Cost |  | ✓ | On: the days in the period that have no row yet cost what the hour of the employee costs today. Off: each of them costs what the hour cost on that day. Days that already have a row keep their cost. |

#### Notable methods

- **`execute(self)`** - decorators: -
  - Past days cost what the hour cost then, unless asked otherwise.
  - super-split (super `execute`): pre=`with_context` · post=-
  - effects: `with_context`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_attendance_extra.py`

- **`RATE_OVERTIME_WORKDAY`** *(scalar)* = `'overtime_workday'`  - line 5
- **`RATE_OVERTIME_WEEKEND`** *(scalar)* = `'overtime_weekend'`  - line 6
- **`RATE_OVERTIME_HOLIDAY`** *(scalar)* = `'overtime_holiday'`  - line 7
- **`RATE_NIGHT_SUPPLEMENT`** *(scalar)* = `'night_supplement'`  - line 8
- **`RATES_OF_DELETED_DAYS`** *(scalar)* = `'hr_attendance_extra_rates_of_deleted_days'`  - line 11
- **`AT_THE_PRESENT_COST`** *(scalar)* = `'hourly_cost_of_today'`  - line 15
- **`KNOWN_CHANGES`** *(scalar)* = `'hourly_cost_changes'`  - line 17


## Module Helpers & Hooks <a id='helpers'></a>

No module-level helper functions or install hooks are declared.


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `view_hr_attendance_extra_form_inherit` | `hr.attendance.extra` | - | hr_attendance_late.hr_attendance_extra_view_form | `views/hr_attendance_extra.xml` |
| `view_hr_attendance_extra_pivot_inherit` | `hr.attendance.extra` | - | hr_attendance_late.hr_attendance_extra_view_pivot | `views/hr_attendance_extra.xml` |
| `view_hr_attendance_extra_list_inherit` | `hr.attendance.extra` | - | hr_attendance_late.hr_attendance_extra_view_tree | `views/hr_attendance_extra.xml` |

#### Sample XPath operations

- In `view_hr_attendance_extra_form_inherit`:
  - `//field[@name='actual_work_time_night'] [after]`

- In `view_hr_attendance_extra_pivot_inherit`:
  - `//field[@name='shift_number'] [after]`

- In `view_hr_attendance_extra_list_inherit`:
  - `//field[@name='shift_number'] [after]`



## Security <a id='security'></a>

This module does not declare any access rules, record rules or groups of its own. It relies entirely on permissions inherited from its dependencies.


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `hr.attendance.extra`: 5 record(s)
- `hr.employee`: 2 record(s)


## UI & Frontend <a id='assets'></a>

This module ships no frontend assets (no JavaScript, SCSS, OWL components or QWeb templates).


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
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (3)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [FIX] drop test-framework import from module __init__ (A1)

Commit `d392540045` (2026-06-01): [FIX] drop test-framework import from module __init__ (A1)

#### Fix: fix license

Commit `6e49a3ef0c` (2024-09-09): fix license


## Source provenance <a id='provenance'></a>

- Module: `hr_attendace_rfid_hr_hourly_cost`
- Source digest: `sha256:42aeddb14167d07fdb18df5e0fb3cdf8954143f163c90757a103e7e878e9841b`
- Generated at: `2027-01-01T23:06:51+00:00`
- Generator: `polimex_module_knowledge`
