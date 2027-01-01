# -*- coding: utf-8 -*-
# Part of Polimex RFID Pack. See LICENSE file for full copyright and licensing details.

{
    'name': 'RFID Elections',
    'summary': 'HR RFID Vertical Elections',
    'author': "Polimex Dev Team",
    'website': "https://polimex.co",
    'category': 'Human Resources',
    'version': '19.0.1.8.11',
    'license': 'AGPL-3',
    'depends': ['hr_rfid', 'bus', 'onboarding'],
    'data': [
        'security/hr_rfid_voting_security.xml',
        'views/vote_session_views.xml',
        'views/voting_participants_views.xml',
        'views/voting_item_views.xml',
        'views/voting_vote_views.xml',
        'views/voting_display_views.xml',
        'views/vote_menus.xml',
        'views/voting_display_templates_frontend.xml',
        'reports/voting_session_reports.xml',
        'security/ir.model.access.csv',
        'security/ir_rule.xml',
        'data/onboarding_data.xml',
    ],
    'demo': [
        'demo/hr_rfid_vertical_elections_demo_showcase.xml',
    ],
    # 'images': ['static/images/main_screenshot.png'],
    'installable': True,
    'application': True,
    'assets': {
    #     'web.assets_backend': [
        # ],
        'hr_rfid_vertical_elections.assets_display': [
            # 1 Define room variables (takes priority)
            "hr_rfid_vertical_elections/static/src/display/primary_variables.scss",
            "hr_rfid_vertical_elections/static/src/display/bootstrap_overridden.scss",

            #2 Load variables, Bootstrap and UI icons bundles
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_backend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            ('include', 'web._assets_bootstrap_backend'),
            "web/static/src/libs/fontawesome/css/font-awesome.css",
            "web/static/lib/odoo_ui_icons/*",
            'web/static/src/scss/base_frontend.scss',

            # Display's specific assets
            'hr_rfid_vertical_elections/static/src/display/**/*',
        ],
        'web.assets_unit_tests': [
            'hr_rfid_vertical_elections/static/src/display/**/*.js',
            'hr_rfid_vertical_elections/static/src/display/**/*.xml',
            'hr_rfid_vertical_elections/static/tests/**/*.test.js',
        ],
        'web.assets_tests': [
            'hr_rfid_vertical_elections/static/tests/tours/*.js',
        ],
    },
}
