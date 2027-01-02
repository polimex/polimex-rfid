import { registry } from "@web/core/registry";

/**
 * The receptionist opens a reservation for "Room T-101" and scans a card.
 * The first one is with a guest who is still in: the message says with whom,
 * and the form stays open with what was typed. The second one is the card of a
 * guest who has left: it is encoded.
 * Runs at a desk's and at a phone's width.
 */
registry.category("web_tour.tours").add("rfid_pms_base_encode_a_used_card", {
    steps: () => [
        {
            content: "New reservation for the room",
            trigger: ".o_kanban_record:contains(Room T-101) button:contains(New)",
            run: "click",
        },
        {
            content: "Scan a card a guest still uses",
            trigger: ".modal .o_field_widget[name='card_number'] input",
            run: "edit 1234599",
        },
        {
            content: "Encode it",
            trigger: ".modal button[name='write_card']",
            run: "click",
        },
        {
            content: "The message names the guest and says what to do",
            trigger:
                ".modal .modal-body:contains(Guest Still In):contains(another card)",
        },
        {
            content: "Close the message",
            trigger: ".modal:contains(Guest Still In) .modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "The form is still there: scan the card of a guest who left",
            trigger:
                "body:not(:has(.modal:contains(Guest Still In))) .modal .o_field_widget[name='card_number'] input",
            run: "edit 1234567",
        },
        {
            content: "Encode it",
            trigger: ".modal button[name='write_card']",
            run: "click",
        },
        {
            content: "The form is closed: the card is encoded",
            // The checklist above the rooms has a hidden .modal of its own.
            trigger: "body:not(:has(.o_dialog)) .o_kanban_record:contains(Room T-101)",
        },
    ],
});
