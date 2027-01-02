{
    'name': "RFID Portal Access",

    'summary': """
        RFID System Portal plugin
    """,

    'author': "Polimex Dev Team",
    'website': "https://polimex.co",
    'license': 'AGPL-3',

    'category': "Generic Modules/Property Management System",
    'version': '20.0.0.1.8',

    'depends': ['hr_rfid', 'portal'],

    'data': [
        'data/portal_entry_data.xml',
        'views/hr_rfid_card.xml',
        'views/hr_rfid_portal.xml',
    ],
    'demo': [
        'demo/hr_rfid_portal_demo_showcase.xml',
    ],
    'assets': {
        'web.assets_tests': [
            'hr_rfid_portal/static/tests/tours/*.js',
        ],
    },
    # 'images': ['static/images/main_screenshot.png'],
    'application': False,
    'auto_install': True,
}
