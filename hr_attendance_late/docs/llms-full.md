---
id: hr_attendance_late
title: Late Attendance
module: hr_attendance_late
module_version: 19.0.2.4.10
odoo_version: '19.0'
odoo_edition: custom
doc_type: technical_reference
audience:
- administrator
- developer
companion_doc: llms.txt
summary: Enhances employee attendance tracking with additional work time calculations
last_updated: '2027-01-01'
source_digest: sha256:5345a24c29f8535dbcdf81cde9e267bb0b0605bca136a551f35eba800c4a67f3
depends:
- hr_attendance
- digest
- hr_attendance_multi_rfid
entities:
  primary: hr.attendance.extra
  related:
  - digest.digest
  - hr.attendance
  - hr.department
  - hr.employee
  - hr.legal.rate
  - resource.calendar
  - resource.calendar.leaves
  - hr.attendance.extra.wizard
keywords:
- additional
- attendance
- calculations
- department
- digest
- employee
- enhances
- extra
- late
- time
- tracking
- with
- work
license: AGPL-3
author: Polimex Dev Team
category: Human Resources
installable: true
application: false
auto_install: false
counts:
  models: 9
  views: 10
  access_rules: 5
  record_rules: 4
  crons: 0
  images: 2
images:
- path: static/description/icon.png
  sha256: sha256:1da3e289b3c9611cb3a184b90e7e1e994c898afd770aa5f940da21bdf49ad453
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
- path: static/description/icon.svg
  sha256: sha256:109f08db9d2e2414c1f67779ec3b313e7f294081c7ce652bb5af453f795fba3b
  alt: Icon
  caption_generated_by: noop
  caption_prompt_version: v1
chunking:
  target_tokens: 500
  overlap_tokens: 75
  contextual_prefix_template: This chunk belongs to section '{section_title}' in Odoo module '{module}'
    v{module_version} (Odoo {odoo_version}), documenting {entities_primary}.
---


# Late Attendance - `hr_attendance_late` v19.0.2.4.10

Enhances employee attendance tracking with additional work time calculations

> **Audience: system administrators and developers.** End users who only configure and use the module should read [`llms.txt`](llms.txt) instead.


## Overview <a id='overview'></a>

Technical overview - module identity, license, dependencies and entry points. The matching end-user guide lives in `llms.txt`; anything below this section is sysadmin / developer territory.

- **Technical name**: `hr_attendance_late`
- **Version**: `19.0.2.4.10`
- **Category**: Human Resources
- **License**: AGPL-3
- **Author**: Polimex Dev Team
- **Application**: no
- **Auto-install**: no
- **Installable**: yes
- **Depends on**: `hr_attendance`, `digest`, `hr_attendance_multi_rfid`

### README (verbatim)

#### Late Attendance

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.0.0-green.svg)](https://apps.odoo.com)

Advanced attendance calculations with late arrival tracking and department-based rules.

##### 🎯 Overview

Late Attendance extends Odoo's attendance system with sophisticated late arrival tracking, grace periods, overtime calculations, and department-specific attendance rules. It provides comprehensive reporting on attendance patterns and helps enforce attendance policies.

##### ✨ Key Features

###### Late Tracking
- **Automatic Detection**: Identifies late arrivals based on work schedules
- **Grace Periods**: Configurable tolerance before marking as late
- **Department Rules**: Different late policies per department
- **Excuse Management**: Track and approve late arrival reasons

###### Calculations
- **Work Hours**: Accurate worked time calculations
- **Overtime**: Automatic overtime detection and calculation
- **Break Time**: Configurable break deductions
- **Shift Differential**: Support for different shift timings

###### Reporting
- **Late Summary**: Daily/monthly late arrival reports
- **Department Analytics**: Compare attendance across departments
- **Individual Reports**: Employee attendance history
- **Export Options**: Excel and PDF export capabilities

###### Integration
- **RFID Events**: Works with hr_attendance_multi_rfid
- **Payroll Ready**: Late deductions for payroll
- **Email Alerts**: Automated notifications for violations
- **Manager Dashboard**: Real-time attendance monitoring

##### 📋 Requirements

- Odoo 18.0+
- hr_attendance module
- hr module
- Python 3.8+

###### Optional Dependencies
- hr_attendance_multi_rfid (for RFID integration)
- hr_payroll (for salary deductions)

##### 🛠️ Installation

1. Install the module:
```bash
./odoo-bin -d your_database -i hr_attendance_late
```

2. Configure attendance rules in Settings

##### 🔧 Configuration

###### Global Settings

Navigate to Settings → Attendance → Late Attendance:

```python
#### Attendance parameters
late_attendance_grace_minutes = 5  # Grace period in minutes
late_attendance_minimum_minutes = 15  # Minimum late to count
late_attendance_round_to = 15  # Round late minutes to
```

###### Department Configuration

1. **Go to**: Employees → Departments
2. **Edit Department**: Set attendance rules
   - Grace period (minutes)
   - Late penalty rules
   - Specific work schedules
   - Notification settings

###### Work Schedules

Configure in Settings → Technical → Resource Calendar:
- Set exact work hours
- Define break times
- Configure holidays
- Set each employee's **Timezone** (employee form, *Settings* tab): every daily figure is read in it. A stay belongs, whole, to the day it began on there; night work (22:00-06:00) is counted by that day's own clock; a day with no badge is an absence only once it is over for the person
- A stay nobody badged out of (marked **Forgotten Badge**) is counted up to the end the company's Forgotten Badge setting credits, never past the end of the schedule; hours the system estimated after a schedule are not overtime until the real check-out is entered

##### 📖 Usage

###### Employee View

Employees can:
1. View their attendance history
2. See late arrival records
3. Submit late excuses
4. Check accumulated late time

###### Manager Functions

1. **Monitor Dashboard**
   - Real-time attendance status
   - Late arrivals alerts
   - Department overview

2. **Approve Excuses**
   - Review late reasons
   - Approve/reject excuses
   - Add manager notes

3. **Generate Reports**
   - Late attendance summary
   - Department comparison
   - Individual employee reports

###### HR Functions

1. **Policy Management**
   - Set attendance rules
   - Configure penalties
   - Define grace periods

2. **Bulk Operations**
   - Approve multiple excuses
   - Export attendance data
   - Generate payroll deductions

##### Legal coefficients (Legal Rates)

**Attendance -> Configuration -> Legal Rates** holds the statutory
coefficients used when attendance is costed: the overtime multipliers (working
day, rest day, public holiday) and the night-shift supplement per hour. An
attendance manager may edit them; they are grouped by code, and each one
carries a **Valid From** date.

**These are normally filled by the localisation module for your country - edit
them only to override.**

Two different things, which must not be confused:

- **The law changed.** Add a NEW row with the new Valid From date. A worked day
  is always costed with the coefficient in force on that day, so past periods
  keep what they were worth and nothing is recalculated behind your back.
- **The figure is simply wrong.** Correct it in place, on the row you already
  have. Do not add a second row for the same code and the same date - correcting
  is not a change in the law, and two rows would only make it unclear which one
  applies.

A coefficient is a multiplier of the hourly rate (1.5 = 150%, that is +50%).
The night supplement is not a multiplier but an amount per hour, in the
currency named on the row. It is shown to four decimal places, in the number
format of your language - 1,85 or 1.85 for the same figure.

A row without a company is the national one and applies everywhere; give it a
company only to override that company's figure. If nothing is configured for a
code, the cost calculation reads it as no premium at all rather than guessing.

##### 📊 Reports

###### Who sees the daily figures

The daily figures (**Attendances -> Reporting**, with the list of people who
left early) are read with the attendance rights of the person:

- **Officer: Manage attendances** - the days of the employees they are the
  attendance approver of (employee form, *Settings* tab, *Approvers* -
  *Attendance*);
- **Officer: Manage all attendances** and **Administrator** - every employee;
- the figures are the system's own: only the administrator deletes them, and
  nobody edits them by hand.

###### Which day a figure belongs to

Every daily row is the day as the employee lived it, in their own
**Timezone** (employee form, *Settings* tab). A stay belongs, whole, to the
day it began on there: in Sofia, a stay begun at 00:30 on Tuesday is
Tuesday's, measured against Tuesday's schedule, although the database
stores that moment with Monday's date.

A night shift is one row, on the day it began. On a schedule from 22:00 to
06:00 (entered as 22:00-24:00 and 00:00-06:00 the next morning) Monday's row
holds the whole night: eight hours of ordinary work, and whoever came at 00:30
is two and a half hours late for Monday. The day after the last night of the
week has no row of its own. A public holiday or a day off on the day the shift
begins takes the whole night; one on the next day takes only the hours after
midnight. On a schedule with **Daily Ranges Are Shifts** every
range is a shift, and the person is measured against the one they worked. The
night one, entered as 22:00-24:00 and 00:00-06:00, is one shift of eight hours,
also when nobody came for it. Two ranges that meet at midnight are one shift up
to 12 hours together; longer, they are two shifts that follow one another
(16:00-24:00 and 00:00-08:00). Whoever comes in during the night is counted on
the shift whose beginning is nearer: at 05:50 on the morning one, at 01:00 on
the night one. Where no other shift begins that day, they are on the night one at
any hour of it. Whoever has been there for most of the night stays on it, also
when they go out and come back.

Whoever comes up to an hour before a shift that begins at midnight is early for
it: in at 23:50 on Monday for 00:00-08:00 on Tuesday, the whole stay is
Tuesday's - eight hours of ordinary work, ten minutes of early arrival. Whoever
is still on the shift that ends at that midnight (16:00-24:00) and only badges
again stays on it: when they were there for most of the time since they came.
A forgotten badge is judged by the same day: who worked 00:00-08:00 on Monday and
comes back at 23:50 has the whole of Tuesday's shift ahead, and Automatic
Check-Out takes nothing off it for the hours of Monday. When that badge-out is
forgotten, they are credited a working day from the entry and no more than the
end of the shift they came for.

Where the rows of the schedule are shifts, whoever works two of them in a row and
badges out is paid for both. With Automatic Check-Out on, an entry for another
day of work ends a stay nobody badged out of, once the shift the person came for
and the one right after it are over by more than the tolerance: in at 23:50 on
Monday, no badge-out, in again at 23:50 on Tuesday are two stays, and the first
ends at 08:00 on Tuesday as a **Forgotten Badge**. Whoever stays for three shifts
in a row and badges in again during the third gets a new stay from that badge.

Whoever comes early for a shift is on it from that minute, also while the shift
before it is still on: in at 21:50 for 22:00-06:00 after a morning shift, with
no badge-out, they are credited until 06:00 and the morning takes nothing from
it. Somebody in at 05:50 for 06:00-14:00, out at 10:00 and back at 10:30 has
worked four hours and ten minutes of that shift already, and **Hours for a
Forgotten Badge** counts them. Whoever comes so early that Automatic Check-Out
closes the stay before the shift is over is credited a working day from the
entry.

Night work (22:00-06:00) is counted
by the clock of the day worked, also when a winter day is recomputed in
summer, and a day with no badge becomes an absence only once it is over
for the person - a night shift's day at midnight; whoever comes later that
night after all has the day counted again.

Every day is measured against the schedule the person was on that day, also
when they have moved to another one since.

###### Time off for a part of the day

Late arrival and early departure do not count approved time off. With the
morning off until eleven, whoever comes at eleven is on time and whoever comes
at noon is an hour late. A lunch break inside the time off is off as well: with
eleven to two off, somebody who comes at two missed the morning until eleven.
Overtime still begins where the schedule ends, and
work during one's own time off is ordinary work.

Time off approved, moved or refused after the day has passed changes the
figures of that day at once, and so does a public holiday entered or removed
later. This covers the days from the person's first calculated day until today
(until their last calculated day, for an archived employee). Absences that the
time off took away come back when it is refused, also when they were the first
ones the person had.

When a day could not be calculated, the time off is still approved. Whoever
approved it sees a message with the employees and the days to recompute.

Rows computed before this rule keep their figures until their day is
computed again (**Recompute Extra Attendance** for those days).

###### A day nobody badged out of

A stay the system had to close by itself (marked **Forgotten Badge**) is
counted only up to the end the company's Forgotten Badge setting credits, and
that is never past the end of the schedule the person came in under. The
lateness of that morning stays on the row. Somebody in at 09:07 on an
08:00-17:00 schedule who never badged out is late by 1:07, worked 6:53 and
has no overtime. Where the person came in after their schedule had ended - in
for the evening - every credited hour is the system's estimate, and none of
it is overtime: nobody is paid a premium for an estimate. Once somebody
enters the real check-out on the attendance record, the day is measured by
it, overtime included. Other stays of the same day, badged in and out, keep
their overtime. A stay measured before the scheduled task has closed it reads
the same way.

Rows computed before this rule keep their figures until their day is computed
again (**Recompute Extra Attendance** for those days).

###### Standard Reports

1. **Late Attendance Summary**
   - Employee name
   - Department
   - Late occurrences
   - Total late minutes
   - Excused/unexcused

2. **Department Analysis**
   - Average late per department
   - Trends over time
   - Comparison charts

3. **Individual Report**
   - Detailed attendance history
   - Late patterns
   - Excuse history

###### Custom Reports

Create custom reports using:
```python
#### Get late attendance data
late_records = self.env['hr.attendance'].search([
    ('employee_id', '=', employee_id),
    ('late_minutes', '>', 0),
    ('check_in', '>=', date_from),
    ('check_in', '<=', date_to)
])
```

##### 🔧 Advanced Configuration

###### Calculation Methods

```python
#### In attendance settings
class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'
    
    attendance_calculation_method = fields.Selection([
        ('actual', 'Actual Time'),
        ('scheduled', 'Scheduled Time'),
        ('flexible', 'Flexible Hours')
    ])
```

###### Notifications

Configure automated emails:
```xml
<!-- Email template for late arrival -->
<record id="email_template_late_arrival" model="mail.template">
    <field name="name">Late Arrival Notification</field>
    <field name="model_id" ref="hr_attendance.model_hr_attendance"/>
    <field name="subject">Late Arrival on ${object.check_in}</field>
</record>
```

###### Integration Hooks

```python
#### Override to add custom logic
class HrAttendance(models.Model):
    _inherit = 'hr.attendance'
    
    def _compute_late_minutes(self):
        # Custom late calculation
        super()._compute_late_minutes()
        # Add your logic here
```

##### 🐛 Troubleshooting

###### Common Issues

1. **Late not calculated**
   - Check work schedule configuration
   - Verify the employee's **Timezone** (Settings tab): it decides which day a stay belongs to
   - Ensure calendar is assigned to employee

2. **Wrong late minutes**
   - Check grace period settings
   - Verify break time configuration
   - Review calculation method

3. **Reports missing data**
   - Ensure attendance records exist
   - Check date range filters
   - Verify employee permissions

###### Debug Mode

Enable detailed logging:
```python
#### In Odoo config
log_handler = hr_attendance_late:DEBUG
```

##### 📈 Best Practices

1. **Set Realistic Grace Periods**
   - Consider commute variations
   - Account for clock synchronization
   - Balance strictness with fairness

2. **Regular Monitoring**
   - Review reports weekly
   - Address patterns early
   - Provide feedback to employees

3. **Clear Policies**
   - Document attendance rules
   - Communicate changes
   - Apply consistently

##### 🤝 Contributing

We welcome contributions:
1. Fork the repository
2. Create feature branch
3. Add tests for new features
4. Submit pull request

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

- [Documentation](https://polimex.co/docs/late-attendance)
- [Support](https://polimex.co/support)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_attendance_late/)

---

For more information, visit [polimex.co](https://polimex.co)


## Installation & Configuration <a id='install'></a>

Installation requirements and configuration entry points. Use this section to answer 'why won't the module install' questions.

```bash
./venv/bin/python odoo/odoo-bin -d DATABASE -i hr_attendance_late --stop-after-init
```


## Models <a id='models'></a>
Each model below is an atomic concept: one H3 per model. Inherited models (extending core) are marked explicitly.

### `digest.digest` <a id='model-digest-digest'></a>
Python class `Digest` in `models/digest.py:8`.  Model.  Inherits: `digest.digest`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `kpi_hr_rfid_att_early_come` | Boolean | Early come |  | ✓ | Include a 'Count of employees who arrived early today' KPI in the digest email. |
| `kpi_hr_rfid_att_late` | Boolean | Late |  | ✓ | Include a 'Count of late arrivals' KPI in the digest email. |
| `kpi_hr_rfid_att_leave` | Boolean | Early leave |  | ✓ | Include a 'Count of employees who left early' KPI in the digest email. |
| `kpi_hr_rfid_att_overtime` | Boolean | Overtime |  | ✓ | Include a 'Count of employees who stayed past contract hours' KPI in the digest email. |
| `kpi_hr_rfid_att_extra` | Boolean | Extra time |  | ✓ | Include a 'Count of employees with extra unrecorded time' KPI in the digest email. |
| `kpi_hr_rfid_att_no_show` | Boolean | No-show |  | ✓ | Include a 'Count of employees who were scheduled but did not show up' KPI in the digest email. |
| `kpi_hr_rfid_att_early_come_value` | Integer | Kpi Hr Rfid Att Early Come Value |  | - | Live count of employees who checked in before their schedule start during the digest window. |
| `kpi_hr_rfid_att_late_value` | Integer | Kpi Hr Rfid Att Late Value |  | - | Live count of employees who checked in after their schedule start during the digest window. |
| `kpi_hr_rfid_att_leave_value` | Integer | Kpi Hr Rfid Att Leave Value |  | - | Live count of employees who checked out before their schedule end during the digest window. |
| `kpi_hr_rfid_att_overtime_value` | Integer | Kpi Hr Rfid Att Overtime Value |  | - | Live count of employees with recorded overtime during the digest window. |
| `kpi_hr_rfid_att_extra_value` | Integer | Kpi Hr Rfid Att Extra Value |  | - | Live count of employees with extra unrecorded time during the digest window. |
| `kpi_hr_rfid_att_no_show_value` | Integer | Kpi Hr Rfid Att No Show Value |  | - | Live count of scheduled employees with no attendance (no-show) during the digest window. |

### `hr.attendance` <a id='model-hr-attendance'></a>
Python class `HrAttendance` in `models/hr_attendance.py:11`.  Model.  Inherits: `hr.attendance`.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``
- **`_days_of_whoever_badged_again(self, attendance)`** - decorators: `@api.model`
  - The two days a later stay may move between when this one changes.
- **`stay_is_not_credible(self)`** - decorators: -
  - The answer of the doors first: what they allow is always allowed.
  - super-split (super `stay_is_not_credible`): pre=`with_context` · post=-
  - effects: `with_context`

### `hr.attendance.extra` <a id='model-hr-attendance-extra'></a>
Python class `HrAttendanceExtra` in `models/hr_attendance_extra.py:6`.  Model.  Description: *Extra work time calculations*.  Default order: `for_date`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `for_date` | Date | Date | ✓ | ✓ | The specific date for which attendance calculations are performed. • Format: YYYY-MM-DD • Purpose: Groups all attendance records for a single working day • Effect: All time calculations are based on this date's attendance records Note: This is the primary date used for reporting and time calculations. |
| `employee_id` | Many2one → \`hr.employee\` | Employee | ✓ | ✓ | The employee for whom attendance calculations are performed. • Required: Must select an employee • Effect: All time calculations are specific to this employee • Cascade: Record is deleted if employee is deleted Note: Used to link attendance data with employee work schedules and department settings. |
| `department_id` | Many2one | Department |  | ✓ | The department of the employee (automatically filled). • Source: Copied from employee's department • Purpose: Used for department-specific attendance reports and calculations • Read-only: Updates automatically when employee's department changes Note: Stored for faster reporting and filtering by department. |
| `actual_work_time` | Float | Actual Work Time |  | ✓ | Hours worked inside the scheduled working time on this date (day and night together). • Format: Hours in decimal format (e.g., 8.5 = 8 hours 30 minutes) • Includes: Time present within the schedule, plus late arrival or early departure that the department tolerates • Does not include: Early arrival, overtime after the schedule and work on non-working days - each has its own column • Day and night: Actual Day Time + Actual Night Time = this value Note: When summing hours, add Early Arrival Time and Overtime Hours to this value, but never the night columns - they are parts of the values they belong to. |
| `actual_work_time_day` | Float | Actual Day Time |  | ✓ | Hours worked during standard daytime period. • Format: Hours in decimal format (e.g., 7.5 = 7 hours 30 minutes) • Period: 06:00-22:00 local time • Purpose: Separate day hours from night hours for different pay rates Note: Used for calculating regular pay rates vs. night shift premiums. |
| `actual_work_time_night` | Float | Actual Night Time |  | ✓ | Hours worked during night shift period - the night part of Actual Work Time, not added to it. • Format: Hours in decimal format (e.g., 1.0 = 1 hour) • Period: 22:00-06:00 local time • Premium: Usually paid at higher rate than day hours Note: Night hours often qualify for additional compensation per labor agreements. |
| `theoretical_work_time` | Float | Theoretical Work Time |  | ✓ | Expected work hours according to employee's work schedule. • Source: Based on employee's resource calendar for this date • Format: Hours in decimal format (e.g., 8.0 = 8 hours) • Purpose: Baseline for calculating overtime, late arrivals, and early departures Note: This is the scheduled work time, not necessarily what was actually worked. |
| `late_time` | Float | Late Arrival Time |  | ✓ | Hours the employee arrived late to work. • Calculation: Time between scheduled start and actual first check-in, without approved time off • Format: Hours in decimal format (e.g., 0.25 = 15 minutes late) • Threshold: Based on department's late arrival tolerance settings Note: May affect attendance bonuses or result in deductions depending on company policy. |
| `early_leave_time` | Float | Early Departure Time |  | ✓ | Hours the employee left work early. • Calculation: Time between actual last check-out and scheduled end time, without approved time off • Format: Hours in decimal format (e.g., 0.5 = 30 minutes early) • Impact: May result in reduced pay or attendance penalties Note: Early departures without approval may affect performance evaluations. |
| `early_come_time` | Float | Early Arrival Time |  | ✓ | Hours the employee arrived before scheduled start time. • Calculation: Time between actual first check-in and scheduled start • Format: Hours in decimal format (e.g., 0.25 = 15 minutes early) • Recognition: Shows employee punctuality and dedication Note: Early arrivals may qualify for recognition but typically don't count as overtime. |
| `first_in` | Float | First In |  | ✓ | Time of the first badge-in for the day, in the employee's local time. • Format: Hour as a decimal (e.g., 8.25 = 08:15) • Source: The earliest check-in of the day's attendance records • Usage: The classic "came at / left at" column on daily and monthly working-time reports, and averages on the Working Time dashboard. |
| `last_out` | Float | Last Out |  | ✓ | Time of the last badge-out for the day, in the employee's local time. • Format: Hour as a decimal (e.g., 17.5 = 17:30) • Source: The latest check-out of the day's attendance records • Usage: The classic "came at / left at" column on daily and monthly working-time reports, and averages on the Working Time dashboard. |
| `overtime` | Float | Overtime Hours |  | ✓ | Hours worked after the end of the scheduled work time on a working day. • Calculation: Time present after the scheduled end; it is not part of Actual Work Time • Night part: Night Overtime Hours is included in this value • Format: Hours in decimal format (e.g., 2.0 = 2 hours overtime) • Compensation: Usually paid at premium rate (1.5x or 2x base rate) • Forgotten badge: hours the system estimated after the end of the schedule are not overtime until the real check-out is entered Note: Overtime calculation may vary based on daily vs. weekly limits and labor agreements. |
| `overtime_night` | Float | Night Overtime Hours |  | ✓ | Overtime hours worked during night shift period - the night part of Overtime Hours, not added to it. • Period: Night hours (typically 22:00-06:00) after the scheduled end • Premium: Often paid at highest rate (night premium + overtime premium) • Format: Hours in decimal format (e.g., 1.5 = 1 hour 30 minutes) Note: Double premium may apply - both overtime and night shift bonuses. |
| `extra_time` | Float | Extra Time |  | ✓ | All hours worked on a day the work schedule has no working time (for example a weekend or a holiday). • On such a day: Actual Work Time, Early Arrival Time and Overtime Hours stay 0 - the whole presence is here • Night part: Extra Night Time is included in this value • Compensation: May have different pay rate than regular overtime Note: Classification depends on labor agreements and local regulations. |
| `extra_night` | Float | Extra Night Time |  | ✓ | Extra work time performed during night shift hours - the night part of Extra Time, not added to it. • Period: Night hours (typically 22:00-06:00) on a non-working day • Premium: May include both extra time and night shift bonuses • Format: Hours in decimal format Note: Used for weekend night work, holiday night shifts, or emergency calls. |
| `shift_number` | Integer | Shift Number |  | ✓ | Identifier for the work shift on this date. • Purpose: Distinguishes between multiple shifts in a day • Aggregation: Counts distinct shifts for reporting • Usage: Useful for companies with multiple daily shifts Note: Helps track shift patterns and identify shift-specific attendance issues. |
| `attendance_count` | Integer | Attendance Records |  | - | Number of check-in/check-out records for this date. • Computation: Automatically calculated from hr.attendance records • Purpose: Quick overview of attendance activity Note: Multiple records indicate breaks, lunch periods, or multiple shifts. |

#### Notable methods

- **`open_attendance_logs(self)`** - decorators: -
  - touches: `ir.actions.act_window`

### `hr.department` <a id='model-hr-department'></a>
Python class `Department` in `models/hr_department.py:5`.  Model.  Inherits: `hr.department`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `ignore_early_come_time` | Float | Ignore Early Come Time |  | ✓ | Times smaller than this will be ignored in the calculations on a daily basis. |
| `ignore_late_time` | Float | Ignore Late Time |  | ✓ | Times smaller than this will be ignored in the calculations on a daily basis. |
| `ignore_early_leave_time` | Float | Ignore Early Leave Time |  | ✓ | Times smaller than this will be ignored in the calculations on a daily basis. |
| `ignore_overtime` | Float | Ignore Overtime |  | ✓ | Times smaller than this will be ignored in the calculations on a daily basis. |
| `ignore_extra_time` | Float | Ignore Extra Time |  | ✓ | Times smaller than this will be ignored in the calculations on a daily basis. |

### `hr.employee` <a id='model-hr-employee'></a>
Python class `HrEmployee` in `models/hr_employee.py:67`.  Model.  Inherits: `hr.employee`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `attendance_extra_ids` | One2many → \`hr.attendance.extra\` | Attendance Extra |  | ✓ | Daily roll-up records computed for this employee by the Recompute Extra Attendance wizard or the nightly cron — late minutes, overtime, extra time per working day. |
| `day_off_measured_from` | Date | First Calculated Day Off |  | ✓ | The first scheduled day calculated with no daily figures because of time off or a public holiday. When the time off is refused, the figures come back from this day on. |
| `day_off_measured_to` | Date | Last Calculated Day Off |  | ✓ | The last scheduled day calculated with no daily figures because of time off or a public holiday. For an archived employee, no figures come back after it. |

#### Notable methods

- **`_total_time(self, time_ranges)`** - decorators: `@api.model`
  - Calculate total time from a list of time ranges.
- **`_intersection_time(self, time_ranges1, time_ranges2)`** - decorators: `@api.model`
  - Find intersections between two lists of time ranges.
- **`_day_period_ranges(self, for_date, day_period)`** - decorators: `@api.model`
  - The hours that are "day" (not night) around a date, day by day.
- **`_late_and_early_leave_ranges(self, work_time_ranges, owed_ranges, attendance_ranges)`** - decorators: `@api.model`
  - The time a person was missing from what they owed that day.
- **`_was_there_most(self, stays, began, moment)`** - decorators: `@api.model`
  - Whether these stays fill most of a shift since the person came on it.
- **`update_extra_attendance_data(self, from_datetime, to_datetime=None, overwrite_existing=False)`** - decorators: -
  - Update attendance extra records for employees in date range.
  - effects: `log_error`, `log_info`, `log_warn`, `sudo`
  - touches: `hr.attendance.extra`
- **`get_work_time_details(self, for_date, work_time_ranges, attendance_ranges, day_period=(time(6, 0), time(22, 0)), owed_ranges=None, overtime_ranges=None)`** - decorators: `@api.model`
  - Calculate detailed work time metrics for a specific date.
  - effects: `log_debug`

### `hr.legal.rate` <a id='model-hr-legal-rate'></a>
Python class `HrLegalRate` in `models/hr_legal_rate.py:6`.  Model.  Description: *Dated Legal Rate / Coefficient*.  Default order: `code, date_from desc`.

> Dated legal coefficient (labour-law rate or supplement).

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `code` | Char | Code | ✓ | ✓ | Stable identifier referenced by the cost calculation, e.g. 'overtime_workday', 'overtime_weekend', 'overtime_holiday', 'night_supplement', 'min_wage'. Free text so localisation modules can add their own coefficients. |
| `name` | Char | Name |  | ✓ | Human label for this coefficient, shown in the settings list (e.g. 'Overtime — rest day'). Optional; the code is the key. |
| `date_from` | Date | Valid From | ✓ | ✓ | Date this value takes legal effect. The cost calculation for a worked day uses the value with the latest Valid From on or before that day, so past periods are never recalculated with a newer coefficient. |
| `value` | Float | Value | ✓ | ✓ | Numeric coefficient. For overtime classes this is a multiplier of the hourly rate (1.5 = 150%, i.e. +50%); for additive supplements (night work) it is an amount per hour in the currency below. |
| `company_id` | Many2one → \`res.company\` | Company |  | ✓ | Leave empty for a national/global rate that applies to every company. Set a company only to override the statutory value for that company specifically. |
| `currency_id` | Many2one → \`res.currency\` | Currency |  | ✓ | Relevant only for additive amount coefficients (e.g. the night-shift supplement per hour). Multipliers ignore it. |

#### Notable methods

- **`_get_rate(self, code, date, company_id=None)`** - decorators: `@api.model`, `@tools.ormcache`
  - Return the coefficient for ``code`` effective on ``date``.
- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `resource.calendar` <a id='model-resource-calendar'></a>
Python class `ResourceCalendar` in `models/resource_calendar.py:3`.  Model.  Inherits: `resource.calendar`.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `daily_ranges_are_shifts` | Boolean | Daily Ranges Are Shifts |  | ✓ | Treat each daily time range as a separate shift for attendance calculations. • When enabled: Each time range (e.g., 9-12, 13-17) is considered a separate shift • When disabled: All time ranges for a day are treated as one continuous work period • Effect: Affects overtime and break calculations Note: Enable this for companies with formal shift systems or split work schedules. |

### `resource.calendar.leaves` <a id='model-resource-calendar-leaves'></a>
Python class `ResourceCalendarLeaves` in `models/resource_calendar_leaves.py:19`.  Model.  Inherits: `resource.calendar.leaves`.

> Time off decided after the day has passed changes the figures of that day.

#### Notable methods

- **`create(self, vals_list)`** - decorators: `@api.model_create_multi`
  - calls `super() `create``
- **`write(self, vals)`** - decorators: -
  - calls `super() `write``
- **`unlink(self)`** - decorators: -
  - calls `super() `unlink``

### `hr.attendance.extra.wizard` <a id='model-hr-attendance-extra-wizard'></a>
Python class `WizardHrEmployee` in `wizards/hr_attendance_extra_wizard.py:5`.  TransientModel (wizard).  Description: *Wizard for attendance extra calculations*.

#### Fields

| Name | Type | Label | Required | Store | Help |
|---|---|---|---|---|---|
| `employee_ids` | Many2many → \`hr.employee\` | Employees | ✓ | ✓ | Select employees for attendance calculation recalculation. • Selection: Choose one or multiple employees • Effect: Recalculates overtime, late arrivals, and extra time for selected employees • Default: Pre-selected based on current context Note: Large employee selections may take longer to process. |
| `start_date` | Date | Start Date |  | ✓ | Start date for the attendance calculation period. • Range: Beginning of the date range to recalculate • Default: 30 days ago or specific date from context • Effect: All attendance records from this date forward will be processed Note: Earlier dates will include more historical data in the calculation. |
| `end_date` | Date | End Date |  | ✓ | End date for the attendance calculation period. • Range: Final date of the calculation period • Default: Today or specific date from context • Effect: All attendance records up to this date will be processed Note: Future dates will be ignored even if selected. |
| `overwrite_existing` | Boolean | Overwrite Existing |  | ✓ | Control how existing attendance calculations are handled. • When enabled: Recalculates and overwrites all existing attendance extra records • When disabled: Only creates calculations for dates that don't have records yet • Effect: Determines whether to update or skip existing data Note: Enable this to fix calculation errors or update after policy changes. |

#### Notable methods

- **`execute(self)`** - decorators: -
  - touches: `hr.employee`, `ir.actions.act_window`


## Module Constants <a id='constants'></a>

UPPER_CASE module-level assignments - rates, mappings, priority tables, status maps. Answer 'what values does the module hard-code?' here.


### `models/hr_employee.py`

- **`A_SHIFT_ON_TWO_ROWS_IS_UP_TO`** *(scalar)* = `12`  - line 21
- **`EARLY_FOR_MIDNIGHT`** *(expression)* = `timedelta(minutes=60)`  - line 26
- **`JUDGED_BY_THE_CLOCK`** *(scalar)* = `'stay_judged_by_the_clock'`  - line 30
- **`ANSWERS_SO_FAR`** *(scalar)* = `'answers_about_stays_so_far'`  - line 33

### `models/resource_calendar_leaves.py`

- **`FIELDS_THAT_CHANGE_A_DAY`** *(collection)* = `('date_from', 'date_to', 'resource_id', 'calendar_id', 'company_id', 'time_type')`  - line 9


## Module Helpers & Hooks <a id='helpers'></a>

Top-level functions that sit outside any Odoo model class. Use this section to answer 'how do I call this programmatically' and 'what happens at install/uninstall'.


### Public helpers

- **`asked_once(method)`** - `models/hr_employee.py:44`
  - Answer the same question about a stay once while another is worked out.
  - effects: `with_context`


## Views & Inheritance <a id='views'></a>

List of `ir.ui.view` records created or extended by this module.

| XML id | Model | Type | Inherit | File |
|---|---|---|---|---|
| `digest_digest_view_form` | `digest.digest` | - | digest.digest_digest_view_form | `views/digest_views.xml` |
| `hr_attendance_extra_view_form` | `hr.attendance.extra` | - |  | `views/hr_attendance_extra.xml` |
| `hr_attendance_extra_view_pivot` | `hr.attendance.extra` | - |  | `views/hr_attendance_extra.xml` |
| `hr_attendance_extra_view_tree` | `hr.attendance.extra` | - |  | `views/hr_attendance_extra.xml` |
| `hr_attendance_extra_view_search` | `hr.attendance.extra` | - |  | `views/hr_attendance_extra.xml` |
| `view_department_form_extend` | `hr.department` | - | hr.view_department_form | `views/hr_department.xml` |
| `hr_legal_rate_view_list` | `hr.legal.rate` | - |  | `views/hr_legal_rate_views.xml` |
| `hr_legal_rate_view_form` | `hr.legal.rate` | - |  | `views/hr_legal_rate_views.xml` |
| `hr_legal_rate_view_search` | `hr.legal.rate` | - |  | `views/hr_legal_rate_views.xml` |
| `resource_calendar_form_inherit` | `resource.calendar` | - | resource.resource_calendar_form | `views/resource_calendar.xml` |

#### Sample XPath operations

- In `digest_digest_view_form`:
  - `//group[@name='kpi_general'] [after]`

- In `view_department_form_extend`:
  - `//group [after]`

- In `resource_calendar_form_inherit`:
  - `//field[@name='tz'] [after]`



## Security <a id='security'></a>

Who can do what. Answer access-related questions from this section.


### Access rights (ir.model.access; v20: ir.access rows with a group)

| CSV id | Model | Group | R | W | C | D |
|---|---|---|---|---|---|---|

| `hr_attendance_late.access_hr_attendance_extra` | `hr_attendance_late.model_hr_attendance_extra` | `hr_attendance.group_hr_attendance_manager` | ✓ |  |  | ✓ |

| `hr_attendance_late.access_hr_attendance_extra_wizard` | `hr_attendance_late.model_hr_attendance_extra_wizard` | `hr_attendance.group_hr_attendance_manager` | ✓ | ✓ | ✓ |  |

| `hr_attendance_late.access_hr_legal_rate_user` | `hr_attendance_late.model_hr_legal_rate` | `hr_attendance.group_hr_attendance_user` | ✓ |  |  |  |

| `hr_attendance_late.access_hr_legal_rate_manager` | `hr_attendance_late.model_hr_legal_rate` | `hr_attendance.group_hr_attendance_manager` | ✓ | ✓ | ✓ | ✓ |

| `hr_attendance_late.access_hr_attendance_extra_officer` | `hr_attendance_late.model_hr_attendance_extra` | `hr_attendance.group_hr_attendance_officer` | ✓ |  |  |  |


### Record rules (ir.rule)

- **`hr_attendance_extra_rule_officer_of_all`** on `model_hr_attendance_extra` - perms=`RWCD`, groups=`hr_attendance.group_hr_attendance_user`, domain=`[(1, '=', 1)]`
- **`hr_attendance_extra_rule_officer`** on `model_hr_attendance_extra` - perms=`RWCD`, groups=`hr_attendance.group_hr_attendance_officer`, domain=`[('employee_id.attendance_manager_id', '=', user.id)]`
- **`ir_rule_hr_attendance_late_multi_company`** on `model_hr_attendance_extra` - perms=`RWCD`, groups=`global`, domain=`[
                '|', ('employee_id.company_id', 'in', company_ids),
                ('employee_id.company_id', '=', False),
                ]
            `
- **`ir_rule_hr_legal_rate_multi_company`** on `model_hr_legal_rate` - perms=`RWCD`, groups=`global`, domain=`[
                '|', ('company_id', 'in', company_ids),
                ('company_id', '=', False),
                ]
            `


## Data & Automation <a id='data'></a>

XML records seeded at install and scheduled actions.


### Data records summary

- `ir.actions.act_window`: 7 record(s)
- `hr.attendance`: 6 record(s)
- `hr.legal.rate`: 4 record(s)
- `hr.department`: 1 record(s)
- `resource.calendar`: 1 record(s)
- `digest.digest`: 1 record(s)


## UI & Frontend <a id='assets'></a>

Frontend files shipped by this module, by kind.


**Asset bundles extended in the manifest**: `web.assets_tests` (tests only)


**Other static JS/SCSS loaded by these bundles** (3): `static/tests/tours/extra_period_tour.js`, `static/tests/tours/legal_rate_tour.js`, `static/tests/tours/self_leave_tour.js`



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

##### The legal rates (`hr.legal.rate`)

`_get_rate(code, date, company_id=None)`:
Returns the coefficient for ``code`` effective on ``date``. Company row
first, then global - NOT one ordered query, because in PostgreSQL
`ORDER BY company_id DESC` puts NULL (global) first and a global row would
shadow a company override. Missing = `0.0` (no premium), never a guessed
`1.0`.


###### Correcting a rate vs. superseding it

Two operations that look alike and must not be confused:

- **The law changed** -> CREATE a new row with the new `date_from`. The lookup
  takes the latest `date_from` on or before the worked day, so historical
  periods keep their historical coefficient.
- **The stored figure is wrong** -> WRITE on the existing row. This must NOT
  leave a second dated row for the same code: two rows effective on the same
  day make the lookup depend on which one wins. The partial unique indexes stop
  the exact duplicate (`(code, date_from, company_id) WHERE company_id IS NOT
  NULL` and `(code, date_from) WHERE company_id IS NULL` - a plain 3-column
  UNIQUE would NOT stop duplicate GLOBAL rows, because PostgreSQL treats NULL
  as distinct), and `test_legal_rate_edit_tour` asserts the count after an
  inline correction.

`create` / `write` / `unlink` all call `self.env.registry.clear_cache()`,
because the lookup is `ormcache`d on (code, date, company_id).

###### Presentation, and what a test may assert

`value` carries `digits=(16, 4)`, so it renders with four decimals AND with the
decimal mark of the user's language: **1,8500** in Bulgarian, **1.8500** in
English. A customer database typically has only `bg_BG` installed, and a
fixture that writes `admin.lang = 'en_US'` does NOT change that - core
`res.users.context_get` drops a language that is not installed and falls back
to the company's. So a UI test must assert the VALUE, not its rendering:
`:contains(/1[.,]85/)`, scoped to the edited row
(`.o_data_row:has(.o_data_cell[name='code']:contains(zz_tour_rate))`).

The tour `test_legal_rate_edit_tour` (`tests/test_tours.py`): an HR manager
corrects a wrong coefficient in the list, sees the corrected value on that rate
afterwards, and the correction lands on the rate they opened - without leaving
a second row for that code. It asserts both halves: `rate.value == 1.85` and
`search_count([('code', '=', 'zz_tour_rate')]) == 1`.

##### Overtime or extra time below the department's tolerance

When the overtime of a day is within `ignore_overtime` of the department, both
`overtime` and its night part `overtime_night` are 0 for that day; the same
holds for `extra_time` with `extra_night` and `ignore_extra_time`. The night
columns are parts of the values they belong to, so a value that is not counted
has no night part and earns no night premium (`hr_employee.py`,
`update_extra_attendance_data`). Days calculated before 19.0.2.4.4 keep their
old figures until they are recalculated.
Candidate entries collected automatically from the module's own code comments and bug-fix commit history. Nobody has reviewed them: treat each as a lead to check, not as a confirmed problem of the module.

### From `git_log` (18)

#### Fix: fix(demo): showcase demo files must be noupdate=1 - production -u ...

Commit `54843cfc81` (2026-07-22): fix(demo): showcase demo files must be noupdate=1 - production -u re-wrote them

#### Fix: [FIX] all: Replace deprecated self._context with self.env.context

Commit `c2b001ba20` (2026-02-16): [FIX] all: Replace deprecated self._context with self.env.context

#### Fix: [IMP][FIX] Optimize batch attendance processing and fix boolean ...

Commit `510764a4f8` (2025-10-22): [IMP][FIX] Optimize batch attendance processing and fix boolean comparisons

#### Fix: fix cascade delete

Commit `ab5dd522f3` (2024-10-11): fix cascade delete

#### Fix: fix menus

Commit `d564385ec6` (2024-09-18): fix menus

#### Fix: fix license

Commit `6e49a3ef0c` (2024-09-09): fix license

#### Fix: fix loading employee attendance ranges

Commit `01056ee397` (2024-08-29): fix loading employee attendance ranges

#### Fix: fix multi company

Commit `f3638b3316` (2024-06-12): fix multi company

#### Fix: fix multi company

Commit `a4902ccbea` (2024-06-12): fix multi company

#### Fix: FIX: Safe call for attendance calculations

Commit `5e4379b36a` (2023-12-05): FIX: Safe call for attendance calculations

#### Fix: v2.1 Added portal functionality, barcode generation and RFID ...

Commit `3c84986ac4` (2023-07-24): v2.1 Added portal functionality, barcode generation and RFID services. Many bugfixes

#### Fix: fix overtime calculation

Commit `669b737cce` (2023-06-28): fix overtime calculation

#### Fix: fixes from 14.0

Commit `34628f4853` (2023-06-23): fixes from 14.0

#### Fix: fixes from 14.0

Commit `679dec5fa4` (2023-06-16): fixes from 14.0

#### Fix: small fixes from 14.0

Commit `8f061ea7bc` (2023-06-09): small fixes from 14.0

#### Fix: re-write extra data calcs and fixes in attendance_multi

Commit `0b5798ff91` (2023-06-06): re-write extra data calcs and fixes in attendance_multi

#### Fix: attendance fix from 14.0

Commit `93171012f2` (2022-06-18): attendance fix from 14.0

#### Fix: fix from 14.0

Commit `8a074b5388` (2022-05-12): fix from 14.0


## Source provenance <a id='provenance'></a>

- Module: `hr_attendance_late`
- Source digest: `sha256:5345a24c29f8535dbcdf81cde9e267bb0b0605bca136a551f35eba800c4a67f3`
- Generated at: `2027-01-01T17:34:13+00:00`
- Generator: `polimex_module_knowledge`
