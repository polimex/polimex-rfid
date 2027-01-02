# -*- coding: utf-8 -*-
{
    'name': 'RFID Andromeda Data Import',
    'version': '20.0.1.4.7',
    'category': 'HR',
    'summary': 'Import access control data from Polimex Andromeda Database',
    'author': 'Polimex',
    'license': 'AGPL-3',

    'website': 'https://polimex.co',

    'depends': ['hr_rfid'],

    'external_dependencies': {
        'python': ['fdb']
    },

    'data': [
        'views/welcome_wizard.xml',
        'views/import_wizard.xml',
        'security/ir.access.csv',
    ],

    'demo': [ ],

    'assets': {
        'web.assets_tests': [
            'hr_rfid_andromeda_import/static/tests/tours/*.js',
        ],
    },

    "images": [
        'static/images/main_screenshot.png',
    ],

    'installable': True,
    'application': False,
    'auto_install': False,
}
