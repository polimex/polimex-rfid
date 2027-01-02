{
    'name': "RFID Hourly Cost",

    'summary': """
        RFID attendance hourly cost plugin
    """,

    'author': "Polimex Dev Team",
    'website': "https://polimex.co",
    'license': 'AGPL-3',

    'category': "Human Resources",
    'version': '20.0.1.3.7',

    # mail_tracking keeps the past hourly costs, which Odoo 20 no longer does
    # by itself (hr.employee._hourly_cost_changes).
    'depends': ['hr_attendance_late', 'mail_tracking'],

    'data': [
        'views/hr_attendance_extra.xml',
        'wizards/hr_attendance_extra_wizard.xml',
    ],
    'demo': [
        'demo/hr_attendace_rfid_hr_hourly_cost_demo_showcase.xml',
    ],
    # 'images': ['static/images/main_screenshot.png'],
    'application': False,
    'auto_install': ['hr_attendance_late'],
}
