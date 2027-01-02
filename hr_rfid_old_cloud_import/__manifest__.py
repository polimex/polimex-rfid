# -*- coding: utf-8 -*-
{
    'name': 'RFID Polimex Old Cloud Import',
    'version': '20.0.1.3.4',
    'category': 'HR',
    'summary': 'Import access control data from my.polimex.online and schoolsafety.online',
    'author': 'Polimex',
    'license': 'AGPL-3',

    'website': 'https://polimex.co',

    'depends': ['hr_rfid'],

    'external_dependencies': {
        # 'python': ['fdb']
    },

    'data': [
        'views/welcome_wizard.xml',
        'views/import_wizard.xml',
        'security/ir.access.csv',
    ],

    'assets': {
        'web.assets_tests': [
            'hr_rfid_old_cloud_import/static/tests/tours/*.js',
        ],
    },

    "images": [
        'static/images/main_screenshot.png',
    ],

    'installable': True,
    'application': False,
    'auto_install': False,
}
