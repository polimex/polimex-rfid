{
    'name': "RFID Services Portal",

    'summary': """
        RFID Service System Portal plugin
    """,

    'author': "Polimex Dev Team",
    'website': "https://polimex.co",
    'license': 'AGPL-3',

    'category': "Generic Modules/Property Management System",
    'version': '20.0.0.2.8',

    'depends': ['rfid_service_base', 'hr_rfid_portal'],

    'data': [
        'data/portal_entry_data.xml',
        'views/hr_rfid_portal.xml',
        'views/rfid_service_sale_wiz.xml',
    ],
    'demo': [
        'demo/rfid_service_portal_demo_showcase.xml',
    ],
    'assets': {
        'web.assets_tests': [
            'rfid_service_portal/static/tests/tours/**/*',
        ],
    },
    # 'images': ['static/images/main_screenshot.png'],
    'application': False,
    'auto_install': True,
}
