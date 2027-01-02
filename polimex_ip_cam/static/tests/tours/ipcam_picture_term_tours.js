import { registry } from "@web/core/registry";

/**
 * E2E tours - say how many days the pictures of the cameras are kept.
 *
 * A manager does it in the settings of the access control or on the company,
 * beside the days of the events. A negative number typed by mistake is refused
 * and the message says what to enter. All of them work on a computer, a tablet
 * and a phone.
 *
 * Pre-conditions (HttpCase fixture): the company keeps its pictures 30 days.
 */
const SETTING = "#s_event_snapshot_lifetime";
const IN_SETTINGS = `${SETTING} .o_field_widget[name='event_snapshot_lifetime'] input`;
const ON_COMPANY = ".o_form_view .o_field_widget[name='event_snapshot_lifetime'] input";

function refusedOnce(field) {
    return [
        {
            content: "A negative number, by mistake",
            trigger: field,
            run: "edit -5",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "It is refused, with what to enter instead",
            trigger: ".modal:contains(Enter 0 to keep each picture as long as its event)",
        },
        {
            content: "Close the message",
            trigger: ".modal footer button.btn-primary",
            run: "click",
        },
    ];
}

/** On a phone the applications are in a menu, on a wide screen - beside the settings. */
function openAccessControl(content) {
    return [
        {
            content,
            isActive: ["desktop"],
            trigger: ".settings_tab .tab[data-key='hr_rfid']",
            run: "click",
        },
        {
            content: "Open the list of applications",
            isActive: ["mobile"],
            trigger: ".settings_tab .o-dropdown-caret",
            run: "click",
        },
        {
            content,
            isActive: ["mobile"],
            trigger: ".o-dropdown--menu .o-dropdown-item:contains(RFID System)",
            run: "click",
        },
    ];
}

registry.category("web_tour.tours").add("ipcam_picture_term_settings_tour", {
    steps: () => [
        ...openAccessControl("Open the settings of the access control"),
        {
            content: "The days of the pictures are under the days of the events",
            trigger: `#s_event_lifetime + ${SETTING}:contains(only the picture is deleted)`,
        },
        {
            content: "30 days until somebody says otherwise",
            trigger: `${IN_SETTINGS}:value(/^30$/)`,
        },
        ...refusedOnce(IN_SETTINGS),
        {
            content: "45 days",
            trigger: `body:not(:has(.modal)) ${IN_SETTINGS}`,
            run: "edit 45",
        },
        {
            content: "Save again",
            trigger: ".o_form_button_save",
            run: "click",
            expectUnloadPage: true,
        },
        ...openAccessControl("The page is loaded again: back to the access control"),
        {
            content: "The new value is there",
            trigger: `${IN_SETTINGS}:value(/^45$/)`,
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_picture_term_company_tour", {
    steps: () => [
        {
            content: "Open what is set for the access control",
            trigger: ".o_notebook .nav-link[name='rfid']",
            run: "click",
        },
        {
            content: "30 days until somebody says otherwise",
            trigger: `${ON_COMPANY}:value(/^30$/)`,
        },
        ...refusedOnce(ON_COMPANY),
        {
            content: "As long as the events",
            trigger: `body:not(:has(.modal)) ${ON_COMPANY}`,
            run: "edit 0",
        },
        {
            content: "Save again",
            trigger: ".o_form_button_save",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "The page is loaded again: back to the access control",
            trigger: ".o_notebook .nav-link[name='rfid']",
            run: "click",
        },
        {
            content: "The new value is there",
            trigger: `${ON_COMPANY}:value(/^0$/)`,
        },
    ],
});

/**
 * An event of two years ago, after the clean-up took its picture: it is found
 * in the list and opened, and its plate, time and confidence are there.
 *
 * Pre-conditions (HttpCase fixture): one event of the camera "Barrier Of The
 * Tour" on 14.05.2024 09:30, without a picture.
 */
const NO_ERROR = "body:not(:has(.o_error_dialog, .modal, .o_notification))";

function readOldEvent(timeField) {
    return [
        {
            content: "The events of today are shown",
            trigger: ".o_list_view .o_data_row",
        },
        {
            content: "The oldest first: a database that worked has pages of newer ones",
            trigger: `.o_list_view th[data-name='${timeField}']`,
            run: "click",
        },
        {
            content: "They are in that order",
            trigger: `.o_list_view th[data-name='${timeField}'] [data-icon='arrow_upward']`,
        },
        {
            content: "On a phone the search is behind a button",
            isActive: ["mobile"],
            trigger: ".o_control_panel button:has([data-icon='search'])",
            run: "click",
        },
        {
            content: "All events, not only those of today",
            trigger: ".o_searchview_facet:contains(Events from today) .o_facet_remove",
            run: "click",
        },
        {
            content: "Open the old one",
            trigger: ".o_data_row:contains(2024) td[name='door_id']:contains(Barrier Of The Tour)",
            run: "click",
        },
        {
            content: "The plate is there",
            trigger: `${NO_ERROR} .o_form_view .o_field_widget[name='license_plate']:contains(CB7001AA)`,
        },
        {
            content: "The confidence is there",
            trigger: ".o_form_view .o_field_widget[name='anpr_confidence']:contains(97)",
        },
        {
            content: "The time is there",
            trigger: `.o_form_view .o_field_widget[name='${timeField}']:contains(2024)`,
        },
        {
            content: "In the place of the picture is the sign for no picture, and no error",
            trigger: `${NO_ERROR} .o_form_view .o_field_widget[name='snapshot'] img[data-src*='placeholder'], ${NO_ERROR} .o_form_view .o_field_widget[name='snapshot'] img[src*='placeholder']`,
        },
    ];
}

registry.category("web_tour.tours").add("ipcam_passage_without_picture_tour", {
    steps: () => readOldEvent("event_time"),
});

registry.category("web_tour.tours").add("ipcam_system_event_without_picture_tour", {
    steps: () => readOldEvent("timestamp"),
});
