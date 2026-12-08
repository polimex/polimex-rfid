{
    "name": "RFID Payroll Export",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "Hand the passes through the doors or the attendance of each day "
    "to a payroll system as a file - kept for download, written to a folder "
    "or sent over SFTP, by hand or every day at a set hour",
    "author": "Polimex Dev Team",
    "website": "https://polimex.co",
    "license": "AGPL-3",
    "depends": ["hr_rfid", "hr_attendance_multi_rfid"],
    "data": [
        "security/ir.model.access.csv",
        "security/hr_rfid_payroll_export_security.xml",
        "data/ir_cron.xml",
        "views/hr_rfid_payroll_export_run_views.xml",
        "views/hr_rfid_payroll_export_views.xml",
    ],
    "installable": True,
    "auto_install": False,
}
