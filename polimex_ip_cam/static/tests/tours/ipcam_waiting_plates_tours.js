import { registry } from "@web/core/registry";

/**
 * E2E tours - a plate was stopped and its camera did not take the change.
 *
 * The CCTV manager: the form of the camera says what is not in it yet, the list
 * shows which plates, and one press sends them once the camera is back. A user
 * who only looks: the same warning, no button that sends. When the camera
 * refused, both read its words in the list and on the command, and the form
 * says what goes by itself and what waits for a person. Reload Whitelist tells
 * the manager when it could not look at the whole list. All of them work on a
 * computer, a tablet and a phone.
 */
const WARNING = ".alert[name='waiting_plates']";
const ROW = ".o_list_view .o_data_row:contains(Remove Plate):contains(CB1001AA)";

registry.category("web_tour.tours").add("ipcam_waiting_plates_tour", {
    steps: () => [
        {
            content: "The camera says how many plates it does not have yet",
            trigger: `${WARNING}:contains(1 plate(s)):contains(does not answer since):contains(sent by themselves when it does)`,
        },
        {
            content: "Look which plates these are",
            trigger: `${WARNING} button[name='action_show_waiting_plates']`,
            run: "click",
        },
        {
            content: "The plate that waits is in the list, and why",
            trigger: `${ROW}:contains(did not answer)`,
        },
        {
            content: "Back to the camera",
            trigger: ".o_back_button",
            run: "click",
        },
        {
            content: "The camera is on again: send now",
            trigger: `${WARNING} button[name='action_send_waiting_plates']`,
            run: "click",
        },
        {
            content: "Nothing waits any more",
            trigger: `.o_form_view:not(:has(${WARNING})) .o_field_widget[name='name']`,
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_not_ready_tour", {
    steps: () => [
        {
            content: "The camera answers, only it is not ready yet",
            trigger: `${WARNING}:contains(not ready since):contains(HTTP 503 still starting):contains(sent by themselves when it is ready):not(:contains(does not answer)):not(:contains(when it does))`,
        },
        {
            content: "It is ready: send now",
            trigger: `${WARNING} button[name='action_send_waiting_plates']`,
            run: "click",
        },
        {
            content: "Nothing waits any more",
            trigger: `.o_form_view:not(:has(${WARNING})) .o_field_widget[name='name']`,
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_wrong_address_tour", {
    steps: () => [
        {
            content: "The camera says that it could not be asked, and why",
            trigger: `${WARNING}:contains(could not be asked since):contains(192.168..10):contains(Check its address and port):not(:contains(error in the program))`,
        },
        {
            content: "Correct the address",
            trigger: ".o_field_widget[name='ip_address'] input",
            run: "edit 192.0.2.11",
        },
        {
            content: "And send",
            trigger: `${WARNING} button[name='action_send_waiting_plates']`,
            run: "click",
        },
        {
            content: "Nothing waits any more",
            trigger: `.o_form_view:not(:has(${WARNING})) .o_field_widget[name='name']`,
        },
    ],
});

registry.category("web_tour.tours").add("ipcam_waiting_plates_look_tour", {
    steps: () => [
        {
            content: "Who only looks sees the warning and cannot send",
            trigger: `${WARNING}:not(:has(button[name='action_send_waiting_plates'])) button[name='action_show_waiting_plates']`,
            run: "click",
        },
        {
            content: "The plate that waits is in the list",
            trigger: ROW,
        },
    ],
});

/** From the warning to the words of the camera, in the list and on the command. */
const readWhatTheCameraAnswered = () => [
    {
        content: "Look why",
        trigger: `${WARNING} button[name='action_show_waiting_plates']`,
        run: "click",
    },
    {
        content: "The list shows the plate and the words of the camera",
        trigger: `${ROW}:contains(badParameters) td[name='camera_id']`,
        run: "click",
    },
    {
        content: "The command shows the plate",
        trigger: ".o_form_view .o_field_widget[name='plate_numbers']:contains(CB1001AA)",
    },
    {
        content: "And the words of the camera",
        trigger: ".o_form_view .o_field_widget[name='plates_answer']:contains(badParameters)",
    },
];

registry.category("web_tour.tours").add("ipcam_refused_plate_tour", {
    steps: () => [
        {
            content: "Refused for the last time: nobody sends it but the manager",
            trigger: `${WARNING}:contains(not sent by themselves any more):contains(press Send Now):not(:contains(They are sent by themselves)):not(:contains(The others))`,
        },
        ...readWhatTheCameraAnswered(),
    ],
});

registry.category("web_tour.tours").add("ipcam_refused_plate_look_tour", {
    steps: () => [
        {
            content: "Of two plates one waits for a person, whom he has to ask",
            trigger: `${WARNING}:contains(2 plate(s)):contains(1 of them):contains(Ask a CCTV manager):contains(The others are sent by themselves):not(:contains(press Send Now))`,
        },
        ...readWhatTheCameraAnswered(),
    ],
});

registry.category("web_tour.tours").add("ipcam_reload_whitelist_tour", {
    steps: () => [
        {
            content: "Open the actions of the camera",
            trigger: ".o_form_view .o_cp_action_menus button[aria-label='Actions menu']",
            run: "click",
        },
        {
            content: "Reload its list",
            trigger: ".o-dropdown--menu .o_menu_item:contains(Reload Whitelist)",
            run: "click",
        },
        {
            content: "The list was not read to its end, and the person is told",
            trigger: ".o_notification:contains(could not be read to its end)",
        },
        {
            content: "He is still on the camera",
            trigger: ".o_form_view .o_field_widget[name='name']",
        },
    ],
});
