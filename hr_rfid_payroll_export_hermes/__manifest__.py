{
    "name": "RFID Payroll Export - HeRMeS",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "The passes through the doors as the HeRMeS import file "
    "IMP_PA_CHECKINS.TXT - entries and exits with the person's number, "
    "replaced on every run",
    "author": "Polimex Dev Team",
    "website": "https://polimex.co",
    "license": "AGPL-3",
    "depends": ["hr_rfid_payroll_export"],
    "data": [
        "views/hr_rfid_payroll_export_views.xml",
    ],
    "assets": {
        "web.assets_tests": [
            "hr_rfid_payroll_export_hermes/static/tests/tours/*.js",
        ],
    },
    "installable": True,
    "auto_install": False,
}
