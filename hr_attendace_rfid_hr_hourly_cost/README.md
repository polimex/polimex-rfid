# RFID Hourly Cost

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Version](https://img.shields.io/badge/Version-18.0.1.0.0-green.svg)](https://apps.odoo.com)

Hourly cost tracking integration for RFID-based attendance records.

## 🎯 Overview

RFID Hourly Cost bridges RFID attendance tracking with hourly cost calculations, providing accurate labor cost analysis based on actual worked hours captured through RFID access control systems. It automatically calculates labor costs for projects, departments, and cost centers.

## ✨ Key Features

### Cost Tracking
- **Automatic Calculation**: Real-time hourly cost computation
- **Multi-rate Support**: Different rates for regular/overtime
- **Department Costs**: Track costs by department
- **Project Allocation**: Assign costs to projects

### Integration
- **RFID Attendance**: Seamless integration with RFID attendance
- **Payroll Ready**: Export data for payroll processing
- **Accounting Links**: Direct posting to accounting
- **Timesheet Sync**: Update timesheets automatically

### Reporting
- **Cost Analytics**: Detailed cost breakdowns
- **Department Comparison**: Compare labor costs
- **Project Profitability**: Track project labor costs
- **Budget vs Actual**: Monitor cost overruns

## 📋 Requirements

- Odoo 20.0
- The employee hourly cost of Odoo (Employees, in the core of Odoo 20)
- mail_tracking: the history of the hourly cost
- hr_attendance_late module
- Python 3.8+

### Dependencies
```python
'depends': ['hr_attendance_late', 'mail_tracking']
'auto_install': True  # Installs automatically when both dependencies are present
```

## 🛠️ Installation

This module auto-installs when both dependencies are installed:

```bash
# Install dependencies first
./odoo-bin -d your_database -i hr_attendace_rfid_hr_hourly_cost

# Module will auto-install
```

## 🔧 Configuration

### Employee Setup

1. **Navigate to**: Employees → Employee → HR Settings tab
2. **Configure**:
   - Hourly Cost: Base hourly rate
   - Overtime Rate: Overtime multiplier
   - Currency: Cost currency
   - Cost Center: Default allocation

### Attendance Configuration

Set up in hr_attendance_late module:
- Work schedules
- Overtime rules
- Break deductions
- Shift differentials

### Cost Rules

Configure in Settings → Attendance → Hourly Cost:
```python
# Example configuration
regular_hours_limit = 40  # Weekly regular hours
overtime_multiplier = 1.5  # Overtime rate multiplier
include_breaks = False  # Include breaks in cost
```

## 📖 Usage

### Automatic Calculation

Costs are calculated automatically when:
1. Employee checks in/out via RFID
2. Attendance records are created
3. Late attendance is processed

### View Costs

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

### After a raise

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

### Which days are paid at the holiday rate

A day is an official holiday when a public holiday covers that day as the
employee lives it, in their own **Timezone** (employee form, *Settings*
tab). A holiday begins at midnight in Sofia, which is the evening before
in UTC: work on the eve of a holiday and on the day after it is paid as an
ordinary or rest day, and only the holiday itself at the holiday rate.

## 📊 Reports

### Cost Summary Report
```
Employee Cost Summary
Period: January 2024

Employee          Regular Hours    OT Hours    Total Cost
John Doe          160             10          $3,450.00
Jane Smith        155             15          $3,875.00
Department Total  315             25          $7,325.00
```

### Detailed Analysis
- Hourly breakdown
- Cost center allocation
- Overtime analysis
- Attendance patterns vs cost

## 🔌 API Reference

### Cost Calculation
```python
# Get employee hourly cost
employee = self.env['hr.employee'].browse(employee_id)
attendance = self.env['hr.attendance'].browse(attendance_id)

# Calculate cost for attendance period
regular_cost = attendance.worked_hours * employee.hourly_cost
overtime_cost = attendance.overtime_hours * employee.hourly_cost * 1.5
total_cost = regular_cost + overtime_cost
```

### Bulk Processing
```python
# Process monthly costs
attendances = self.env['hr.attendance'].search([
    ('check_in', '>=', month_start),
    ('check_in', '<', month_end)
])
attendances.calculate_hourly_costs()
```

## 🐛 Troubleshooting

### Common Issues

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

## ⚙️ Advanced Features

### Custom Cost Rules
```python
class HrAttendanceExtra(models.Model):
    _inherit = 'hr.attendance'
    
    def _compute_hourly_cost(self):
        # Add custom logic
        if self.is_holiday:
            return self.worked_hours * self.employee_id.hourly_cost * 2
        return super()._compute_hourly_cost()
```

### Multi-Currency Support
- Configure rates per currency
- Automatic conversion
- Historical rate tracking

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

### Maintainer
- [Polimex](https://polimex.co)

## 🌐 Links

- [Odoo Apps Store](https://apps.odoo.com/apps/modules/18.0/hr_attendace_rfid_hr_hourly_cost/)
- [Support](https://polimex.co/support)

---

For more information, visit [polimex.co](https://polimex.co)