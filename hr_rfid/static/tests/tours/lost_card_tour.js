import { registry } from "@web/core/registry";

/**
 * E2E tours - a lost card.
 *
 * 1. The officer opens the card of the person who lost it and reports it lost:
 *    the form says so and offers only "Card Found".
 * 2. The card is back: "Card Found", and it works again.
 *
 * Pre-conditions: tests/test_a_lost_card.py, and the leave tests of
 * hr_rfid_leave_block.
 */
registry.category("web_tour.tours").add("hr_rfid_report_lost_tour", {
    steps: () => [
        {
            content: "The person lost the card",
            trigger: ".o_statusbar_buttons button[name='action_report_lost']",
            run: "click",
        },
        {
            content: "It says what will happen, and the officer agrees",
            trigger: ".modal:contains(Card Found) .modal-footer .btn-primary",
            run: "click",
        },
        {
            content: "The form says that the card is lost",
            trigger: ".o_form_view .ribbon:contains(Lost)",
        },
        {
            content: "It is reported once",
            trigger:
                ".o_statusbar_buttons:not(:has(button[name='action_report_lost'])) button[name='action_found']",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_card_found_tour", {
    steps: () => [
        {
            content: "The card is lost",
            trigger: ".o_form_view .ribbon:contains(Lost)",
        },
        {
            content: "It is back",
            trigger: ".o_statusbar_buttons button[name='action_found']",
            run: "click",
        },
        {
            content: "It works again, and may be reported lost",
            trigger:
                ".o_form_view:not(:has(.ribbon:visible)) .o_statusbar_buttons button[name='action_report_lost']",
        },
    ],
});
