{
    'name': "RFID Hourly Cost",

    'summary': """
        RFID attendance hourly cost plugin
    """,

    'author': "Polimex Dev Team",
    'website': "https://polimex.co",
    'license': 'AGPL-3',

    'category': "Human Resources",
    'version': '19.0.1.3.5',

    'depends': ['hr_hourly_cost', 'hr_attendance_late'],

    'data': [
        'views/hr_attendance_extra.xml',
        'wizards/hr_attendance_extra_wizard.xml',
    ],
    'demo': [
        'demo/hr_attendace_rfid_hr_hourly_cost_demo_showcase.xml',
    ],
    # 'images': ['static/images/main_screenshot.png'],
    'application': False,
    'auto_install': True,
}
