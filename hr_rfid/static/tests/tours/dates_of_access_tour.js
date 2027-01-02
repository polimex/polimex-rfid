import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

/**
 * E2E tours - the dates of a card and of an access.
 *
 * 1. A card that begins later: the officer issues it with a start in the
 *    future and no end; the form says it does not work yet.
 * 2. The number of a lost card is corrected: the card stays stopped.
 * 3. A card that waits for its start is lost: it is archived from the list.
 * 4. The default group applied to everyone in a department: the manager is
 *    told whose access has expired, and gives it for good with "Mass
 *    Add/Remove" and no date.
 * 5. A zone with anti-passback: a door is added, the other one taken out, and
 *    the zone is deleted.
 *
 * Pre-conditions: tests/test_dates_of_access_tours.py.
 */
const later = luxon.DateTime.now().plus({ days: 2 }).toFormat("MM/dd/yyyy HH:mm:ss");

registry.category("web_tour.tours").add("hr_rfid_card_begins_later_tour", {
    steps: () => [
        {
            content: "New card",
            trigger: ".o_list_button_add",
            run: "click",
        },
        {
            content: "Its number",
            trigger: ".o_field_widget[name='number'] input",
            run: "edit 0717300001",
        },
        {
            content: "Its owner",
            trigger: ".o_field_widget[name='contact_id'] input",
            run: "edit DatesTour Visitor",
        },
        {
            content: "Choose the owner",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(DatesTour Visitor)",
            run: "click",
        },
        {
            content: "It works from now, unless told otherwise",
            trigger: ".o_form_view:not(:has(.ribbon:visible))",
        },
        {
            content: "Its start",
            trigger: ".o_field_widget[name='activate_on'] [data-field='activate_on']",
            run: "click",
        },
        {
            content: "It begins the day after tomorrow",
            trigger: "input[data-field='activate_on']",
            run: `edit ${later} && press Enter`,
        },
        {
            content: "The form says that it does not work yet",
            trigger: ".o_form_view .ribbon:contains(Archived)",
        },
        ...stepUtils.saveForm(),
        {
            content: "Still so when saved",
            trigger: ".o_form_view .ribbon:contains(Archived)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_lost_card_number_tour", {
    steps: () => [
        {
            content: "The lost card does not work",
            trigger: ".o_form_view .ribbon:contains(Archived)",
        },
        {
            content: "Somebody stopped it, and the card says so",
            trigger: ".o_field_widget[name='stopped_by']:contains(By hand)",
        },
        {
            content: "Its number was wrong",
            trigger: ".o_field_widget[name='number'] input",
            run: "edit 0717300012 && press Tab",
        },
        ...stepUtils.saveForm(),
        {
            content: "It still does not work",
            trigger: ".o_form_view .ribbon:contains(Archived)",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_waiting_card_archive_tour", {
    steps: () => [
        {
            content: "The cards that do not work now",
            trigger: ".o_searchview_dropdown_toggler",
            run: "click",
        },
        {
            content: "Archived",
            trigger: ".o_filter_menu .dropdown-item:contains(/^Archived$/)",
            run: "click",
        },
        {
            content: "Select the card",
            trigger:
                ".o_list_renderer:not(:has(.o_data_row:contains(0717300022))) .o_data_row:contains(0717300021) .o_list_record_selector input",
            run: "click",
        },
        {
            content: "The card is selected",
            trigger: ".o_data_row_selected:contains(0717300021)",
        },
        {
            content: "Actions",
            trigger: ".o_cp_action_menus button[data-hotkey='u']",
            run: "click",
        },
        {
            content: "Archive",
            trigger: ".o-dropdown--menu .dropdown-item:contains(/^Archive$/)",
            run: "click",
        },
        {
            content: "Yes, archive it",
            trigger: ".modal .modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "Done",
            trigger: "body:not(:has(.modal))",
        },
    ],
});

const menuOfTheDepartment = (item) => [
    {
        content: "Actions of the department",
        trigger: ".o_form_view .o_cp_action_menus .dropdown-toggle:has([data-icon='more_vert'])",
        run: "click",
    },
    {
        content: item,
        trigger: `.o-dropdown--menu .dropdown-item:contains(${item})`,
        run: "click",
    },
];

registry.category("web_tour.tours").add("hr_rfid_expired_access_tour", {
    steps: () => [
        ...menuOfTheDepartment("Change Default Access Group"),
        {
            content: "The group",
            trigger: ".modal .o_field_widget[name='def_acc_gr'] input",
            run: "edit DatesTour Hall",
        },
        {
            content: "Choose the group",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(DatesTour Hall)",
            run: "click",
        },
        {
            content: "For everyone",
            trigger: ".modal button[name='change_and_apply_def_acc_gr']",
            run: "click",
        },
        {
            content: "Told whose access has expired and what to do",
            trigger:
                ".o_notification:contains(DatesTour Worker):contains(Mass Add/Remove)",
        },
        {
            content: "The window is closed",
            trigger: "body:not(:has(.modal))",
        },
        ...menuOfTheDepartment("Mass Add/Remove"),
        {
            content: "The group",
            trigger: ".modal .o_field_widget[name='acc_gr_ids'] input",
            run: "edit DatesTour Hall",
        },
        {
            content: "Choose the group",
            trigger: ".o-autocomplete--dropdown-menu li a:contains(DatesTour Hall)",
            run: "click",
        },
        {
            content: "No date: for good",
            trigger:
                ".modal .o_field_widget[name='expiration']:not(:contains(/[0-9]/))",
        },
        {
            content: "Give it",
            trigger: ".modal button[name='add_acc_grs']",
            run: "click",
        },
        {
            content: "Done",
            trigger: "body:not(:has(.modal))",
        },
    ],
});

const chooseDoorOfTheZone = (door, button) => [
    {
        content: "The doors of the zone",
        trigger: ".o_form_view button[id='hr_rfid_zone_doors_btn']",
        run: "click",
    },
    {
        content: `Look for ${door}`,
        trigger: ".modal .o_field_widget[name='door_ids'] input",
        run: `edit ${door}`,
    },
    {
        content: `Choose ${door}`,
        trigger: `.modal .o-autocomplete--dropdown-menu li a:contains(${door})`,
        run: "click",
    },
    {
        content: "It is chosen",
        trigger: `.modal .o_field_widget[name='door_ids'] .o_tag:contains(${door})`,
    },
    {
        content: "Add it or take it out",
        trigger: `.modal-footer button[name='${button}']`,
        run: "click",
    },
];

registry.category("web_tour.tours").add("hr_rfid_zone_doors_tour", {
    steps: () => [
        ...chooseDoorOfTheZone("DatesTour Second", "add_doors"),
        {
            content: "The zone has it now",
            trigger:
                "body:not(:has(.modal)) .o_field_widget[name='door_ids'] .o_tag:contains(DatesTour Second)",
        },
        ...chooseDoorOfTheZone("DatesTour Second", "remove_doors"),
        {
            content: "And no more",
            trigger:
                "body:not(:has(.modal)) .o_field_widget[name='door_ids']:not(:contains(DatesTour Second))",
        },
        {
            content: "The actions of the zone",
            trigger: ".o_form_view .o_cp_action_menus button:has([data-icon='more_vert'])",
            run: "click",
        },
        {
            content: "Delete the zone",
            trigger: ".o-dropdown--menu .o_menu_item:contains(Delete)",
            run: "click",
        },
        {
            content: "Yes",
            trigger: ".modal-footer .btn-danger",
            run: "click",
        },
        {
            content: "It is gone",
            trigger: "body:not(:has(.modal)) .o_control_panel:not(:contains(DatesTour Zone))",
        },
    ],
});
