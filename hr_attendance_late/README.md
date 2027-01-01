# Late Attendance

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.0.0-green.svg)](https://apps.odoo.com)

Advanced attendance calculations with late arrival tracking and department-based rules.

## 🎯 Overview

Late Attendance extends Odoo's attendance system with sophisticated late arrival tracking, grace periods, overtime calculations, and department-specific attendance rules. It provides comprehensive reporting on attendance patterns and helps enforce attendance policies.

## ✨ Key Features

### Late Tracking
- **Automatic Detection**: Identifies late arrivals based on work schedules
- **Grace Periods**: Configurable tolerance before marking as late
- **Department Rules**: Different late policies per department
- **Excuse Management**: Track and approve late arrival reasons

### Calculations
- **Work Hours**: Accurate worked time calculations
- **Overtime**: Automatic overtime detection and calculation
- **Break Time**: Configurable break deductions
- **Shift Differential**: Support for different shift timings

### Reporting
- **Late Summary**: Daily/monthly late arrival reports
- **Department Analytics**: Compare attendance across departments
- **Individual Reports**: Employee attendance history
- **Export Options**: Excel and PDF export capabilities

### Integration
- **RFID Events**: Works with hr_attendance_multi_rfid
- **Payroll Ready**: Late deductions for payroll
- **Email Alerts**: Automated notifications for violations
- **Manager Dashboard**: Real-time attendance monitoring

## 📋 Requirements

- Odoo 18.0+
- hr_attendance module
- hr module
- Python 3.8+

### Optional Dependencies
- hr_attendance_multi_rfid (for RFID integration)
- hr_payroll (for salary deductions)

## 🛠️ Installation

1. Install the module:
```bash
./odoo-bin -d your_database -i hr_attendance_late
```

2. Configure attendance rules in Settings

## 🔧 Configuration

### Global Settings

Navigate to Settings → Attendance → Late Attendance:

```python
# Attendance parameters
late_attendance_grace_minutes = 5  # Grace period in minutes
late_attendance_minimum_minutes = 15  # Minimum late to count
late_attendance_round_to = 15  # Round late minutes to
```

### Department Configuration

1. **Go to**: Employees → Departments
2. **Edit Department**: Set attendance rules
   - Grace period (minutes)
   - Late penalty rules
   - Specific work schedules
   - Notification settings

### Work Schedules

Configure in Settings → Technical → Resource Calendar:
- Set exact work hours
- Define break times
- Configure holidays
- Set each employee's **Timezone** (employee form, *Settings* tab): every daily figure is read in it. A stay belongs, whole, to the day it began on there; night work (22:00-06:00) is counted by that day's own clock; a day with no badge is an absence only once it is over for the person
- A stay nobody badged out of (marked **Forgotten Badge**) is counted up to the end the company's Forgotten Badge setting credits, never past the end of the schedule; hours the system estimated after a schedule are not overtime until the real check-out is entered

## 📖 Usage

### Employee View

Employees can:
1. View their attendance history
2. See late arrival records
3. Submit late excuses
4. Check accumulated late time

### Manager Functions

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

### HR Functions

1. **Policy Management**
   - Set attendance rules
   - Configure penalties
   - Define grace periods

2. **Bulk Operations**
   - Approve multiple excuses
   - Export attendance data
   - Generate payroll deductions

## Legal coefficients (Legal Rates)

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

## 📊 Reports

### Who sees the daily figures

The daily figures (**Attendances -> Reporting**, with the list of people who
left early) are read with the attendance rights of the person:

- **Officer: Manage attendances** - the days of the employees they are the
  attendance approver of (employee form, *Settings* tab, *Approvers* -
  *Attendance*);
- **Officer: Manage all attendances** and **Administrator** - every employee;
- the figures are the system's own: only the administrator deletes them, and
  nobody edits them by hand.

### Which day a figure belongs to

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

### Time off for a part of the day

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

### A day nobody badged out of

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

### Standard Reports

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

### Custom Reports

Create custom reports using:
```python
# Get late attendance data
late_records = self.env['hr.attendance'].search([
    ('employee_id', '=', employee_id),
    ('late_minutes', '>', 0),
    ('check_in', '>=', date_from),
    ('check_in', '<=', date_to)
])
```

## 🔧 Advanced Configuration

### Calculation Methods

```python
# In attendance settings
class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'
    
    attendance_calculation_method = fields.Selection([
        ('actual', 'Actual Time'),
        ('scheduled', 'Scheduled Time'),
        ('flexible', 'Flexible Hours')
    ])
```

### Notifications

Configure automated emails:
```xml
<!-- Email template for late arrival -->
<record id="email_template_late_arrival" model="mail.template">
    <field name="name">Late Arrival Notification</field>
    <field name="model_id" ref="hr_attendance.model_hr_attendance"/>
    <field name="subject">Late Arrival on ${object.check_in}</field>
</record>
```

### Integration Hooks

```python
# Override to add custom logic
class HrAttendance(models.Model):
    _inherit = 'hr.attendance'
    
    def _compute_late_minutes(self):
        # Custom late calculation
        super()._compute_late_minutes()
        # Add your logic here
```

## 🐛 Troubleshooting

### Common Issues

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

### Debug Mode

Enable detailed logging:
```python
# In Odoo config
log_handler = hr_attendance_late:DEBUG
```

## 📈 Best Practices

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

## 🤝 Contributing

We welcome contributions:
1. Fork the repository
2. Create feature branch
3. Add tests for new features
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

- [Documentation](https://polimex.co/docs/late-attendance)
- [Support](https://polimex.co/support)
- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_attendance_late/)

---

For more information, visit [polimex.co](https://polimex.co)