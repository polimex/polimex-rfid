# -*- coding: utf-8 -*-
{
    'name': 'RFID Andromeda Data Import',
    'version': '19.0.1.4.3',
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
        'security/ir.model.access.csv',
        'security/ir_rule.xml',
        'views/welcome_wizard.xml',
        'views/import_wizard.xml',
    ],

    'demo': [ ],

    "images": [
        'static/images/main_screenshot.png',
    ],

    'assets': {
        'web.assets_tests': [
            'hr_rfid_andromeda_import/static/tests/tours/andromeda_import_tour.js',
        ],
    },

    'installable': True,
    'application': False,
    'auto_install': False,
}
