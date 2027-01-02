import { registry } from "@web/core/registry";

/**
 * E2E tours - the vending money of an employee is changed from the form.
 *
 * An operator adds to the balance, sets it and sets the personal one with the
 * three buttons on top of the employee. A customer has none of the three,
 * keeps the history, and reads the money without being able to type in it.
 *
 * The HttpCase opens the form of the employee; the url carries the record id.
 */
const BUTTONS = [
    "hr_employee_vending_balance_btn",
    "hr_employee_vending_balance_fixed_btn",
    "hr_employee_vending_own_balance_btn",
];
const openMoreButtons = [
    {
        content: "The employee is on the screen",
        trigger: ".o_form_view .o-form-buttonbox",
    },
    {
        content: "Open the buttons that did not fit, if any",
        trigger: ".o_form_view .o-form-buttonbox",
        run: () => {
            document.querySelector(".o_form_view .o_button_more")?.click();
        },
    },
    {
        content: "Every button is on the screen",
        trigger:
            ".o_dropdown_more, .o_form_view .o-form-buttonbox:not(:has(.o_button_more))",
    },
];
const openVendingPage = {
    content: "Open the Vending page",
    trigger: ".o_notebook_headers .nav-link[name='vending']",
    run: "click",
};
const shows = (field, amount) => ({
    content: `The form shows ${amount}`,
    trigger: `.o_field_widget[name='${field}']:contains(${amount})`,
});
const change = (button, amount, confirm) => [
    ...openMoreButtons,
    { content: "Press the button", trigger: `button#${button}`, run: "click" },
    {
        content: `Type ${amount}`,
        trigger: ".modal .o_field_widget[name='value'] input",
        run: `edit ${amount}`,
    },
    {
        content: "Confirm",
        trigger: `.modal button[name='${confirm}']`,
        run: "click",
    },
    { content: "The window closed", trigger: "body:not(:has(.modal))" },
];

registry.category("web_tour.tours").add("hr_rfid_vending_operator_balance_tour", {
    steps: () => [
        ...change(BUTTONS[0], 20, "add_value"),
        openVendingPage,
        shows("hr_rfid_vending_balance", "20.00"),
        ...change(BUTTONS[1], 7, "set_value"),
        shows("hr_rfid_vending_balance", "7.00"),
        ...change(BUTTONS[2], 4, "set_value"),
        shows("hr_rfid_vending_recharge_balance", "4.00"),
        {
            content: "An operator types the credit limit",
            trigger: ".o_field_widget[name='hr_rfid_vending_limit'] input",
        },
    ],
});

registry.category("web_tour.tours").add("hr_rfid_vending_customer_balance_tour", {
    steps: () => [
        ...openMoreButtons,
        {
            content: "The history stays",
            trigger: "button#hr_employee_vending_balance_history_btn",
        },
        ...BUTTONS.map((button) => ({
            content: "No button that would only be refused",
            trigger: `body:not(:has(button#${button}))`,
        })),
        openVendingPage,
        ...[
            "hr_rfid_vending_negative_balance",
            "hr_rfid_vending_limit",
            "hr_rfid_vending_daily_limit",
            "hr_rfid_vending_auto_refill",
        ].map((field) => ({
            content: `${field} is read, not typed`,
            trigger: `.o_field_widget[name='${field}'].o_readonly_modifier`,
        })),
    ],
});
