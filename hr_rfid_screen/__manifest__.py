{
    "name": "RFID Messages on the Screen Next to a Door",
    "version": "19.0.1.0.1",
    "category": "Human Resources",
    "summary": "Why a card was refused, a note for the person, attendance recorded",
    "author": "Polimex Dev Team",
    "website": "https://polimex.co",
    "license": "AGPL-3",
    "depends": ["hr_rfid"],
    "data": [
        "security/ir.model.access.csv",
        "security/hr_rfid_screen_rules.xml",
        "views/hr_rfid_screen_views.xml",
        "views/hr_rfid_screen_note_views.xml",
        "views/hr_rfid_screen_message_views.xml",
        "views/hr_employee_views.xml",
        "views/res_partner_views.xml",
        "views/hr_rfid_screen_menus.xml",
    ],
    "assets": {
        "web.assets_tests": [
            "hr_rfid_screen/static/tests/tours/*.js",
        ],
    },
    "installable": True,
}
