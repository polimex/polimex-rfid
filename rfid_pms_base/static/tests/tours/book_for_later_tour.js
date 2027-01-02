import { registry } from "@web/core/registry";

const { DateTime } = luxon;

const inDays = (days) => DateTime.now().plus({ days }).toFormat("MM/dd/yyyy HH:mm:ss");

/** Type a moment in a field with date and time, which shows an input once touched. */
const fillIn = (field, days) => [
    {
        content: `Open ${field}`,
        trigger: `.modal .o_field_widget[name='${field}'] :is(button)`,
        run: "click",
    },
    {
        content: `Fill in ${field}`,
        trigger: `.modal .o_field_widget[name='${field}'] input`,
        run: `edit ${inDays(days)} && press Tab`,
    },
];

/**
 * "Guest Still In" is in "Room T-101" for five days. The receptionist opens a
 * reservation for the next guest, who comes in two days, and reads whose stay
 * ends earlier because of it. Runs at a desk's and at a phone's width.
 */
registry.category("web_tour.tours").add("rfid_pms_base_book_for_later", {
    steps: () => [
        {
            content: "New reservation for the room",
            trigger: ".o_kanban_record:contains(Room T-101) button:contains(New)",
            run: "click",
        },
        {
            content: "Scan the card of the next guest",
            trigger: ".modal .o_field_widget[name='card_number'] input",
            run: "edit 1234567",
        },
        ...fillIn("checkout_date", 4),
        ...fillIn("checkin_date", 2),
        {
            content: "Encode it",
            trigger: ".modal button[name='write_card']",
            run: "click",
        },
        {
            content: "The result names the guest whose stay became shorter",
            trigger: ".o_notification:contains(Guest Still In):contains(Room T-101)",
        },
        {
            content: "The form is closed",
            // The checklist above the rooms has a hidden .modal of its own.
            trigger: "body:not(:has(.o_dialog)) .o_kanban_record:contains(Room T-101)",
        },
    ],
});

/**
 * Somebody is in "Room T-101", and "R-Comes-Later" is booked after them. The
 * receptionist encodes one more card for the later reservation.
 */
registry.category("web_tour.tours").add("rfid_pms_base_add_to_a_later_reservation", {
    steps: () => [
        {
            content: "One more card for the room",
            trigger: ".o_kanban_record:contains(Room T-101) button:contains(Add)",
            run: "click",
        },
        {
            content: "Scan the card",
            trigger: ".modal .o_field_widget[name='card_number'] input",
            run: "edit 1234567",
        },
        {
            content: "It is not for the guests who are in",
            trigger: ".modal .o_field_widget[name='booked_reservation_id'] input",
            run: "click",
        },
        {
            // A phone shows the choice as a window of its own.
            isActive: ["mobile"],
            content: "It is for those who come later",
            trigger: ".modal .o_kanban_record:contains(R-Comes-Later)",
            run: "click",
        },
        {
            isActive: ["desktop"],
            content: "It is for those who come later",
            trigger: ".o-autocomplete--dropdown-item a:contains(R-Comes-Later)",
            run: "click",
        },
        {
            content: "The reservation is chosen",
            trigger: ".modal .o_field_widget[name='booked_reservation_id'] input:value(R-Comes-Later)",
        },
        {
            content: "Encode it",
            trigger: ".modal button[name='write_card']",
            run: "click",
        },
        {
            content: "The form is closed",
            trigger: "body:not(:has(.o_dialog)) .o_kanban_record:contains(Room T-101)",
        },
    ],
});
