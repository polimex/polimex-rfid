import { registry } from "@web/core/registry";

/**
 * E2E tours - the person who works with the money of the vending machines.
 *
 * Every tour runs on a computer and on a phone. Smart buttons that do not fit
 * are in the "More" dropdown, so it is opened first. Buttons are found by the
 * ids and names of the view, never by their labels.
 *
 * The HttpCase builds the records, opens the form by url and reads the
 * database after the tour.
 */
const smartButtons = [
    {
        content: "Open the smart buttons that did not fit, if any",
        trigger: ".o_form_view .o-form-buttonbox",
        run: () => {
            document.querySelector(".o_form_view .o_button_more")?.click();
        },
    },
];

const openPrices = [
    ...smartButtons,
    {
        content: "Open the Prices window",
        trigger: "button#hr_rfid_vending_settings_btn",
        run: "click",
    },
];

const firstSlot = ".modal .o_data_row:first td[name='item1']";

// A record offered for a field: under it on a computer, in a window of its own
// on a phone.
const inTheList = (name) =>
    `.o-autocomplete--dropdown-item:contains(${name}), .modal .o_kanban_record:contains(${name})`;

/**
 * Process: the operator replaces the coffee in the first slot with a tea at
 * 1.12, which the machine cannot show. Save is refused, the message is read and
 * the window is closed. Opened again, it still has the coffee: a refused Save
 * leaves nothing behind.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_price_refused_and_closed_tour", {
    steps: () => [
        ...openPrices,
        {
            content: "The coffee is in the first slot",
            trigger: `${firstSlot}:contains(MoneyTour Coffee)`,
            run: "click",
        },
        {
            content: "Look for the tea",
            trigger: `${firstSlot} input`,
            run: "edit MoneyTour Tea",
        },
        {
            content: "Choose it",
            trigger: inTheList("MoneyTour Tea"),
            run: "click",
        },
        {
            content: "It is in the slot",
            trigger: `${firstSlot} input:value(MoneyTour Tea)`,
        },
        {
            content: "Save",
            trigger: ".modal button[name='save_settings']",
            run: "click",
        },
        {
            content: "Read which price the machine cannot show, and close the message",
            trigger:
                ".modal:contains(cannot show):contains(MoneyTour Tea):contains(1.12) .modal-footer button",
            run: "click",
        },
        {
            content: "Close the window without saving",
            trigger: ".modal:not(:contains(cannot show)) button[special='cancel']",
            run: "click",
        },
        {
            content: "The window closed",
            trigger: "body:not(:has(.modal))",
        },
        ...openPrices,
        {
            content: "The coffee is still in the first slot",
            trigger: `${firstSlot}:contains(MoneyTour Coffee)`,
        },
    ],
});

/**
 * Process: the operator chooses the price list of the machine in the Prices
 * window and presses Save. Opened again, the window shows the price list.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_price_list_tour", {
    steps: () => [
        ...openPrices,
        {
            content: "Look for the price list",
            trigger: ".modal div[name='pricelist_id'] input",
            run: "edit MoneyTour",
        },
        {
            content: "Choose it",
            trigger: inTheList("MoneyTour Staff"),
            run: "click",
        },
        {
            content: "It is chosen",
            trigger: ".modal div[name='pricelist_id'] input:value(MoneyTour Staff)",
        },
        {
            content: "Save",
            trigger: ".modal button[name='save_settings']",
            run: "click",
        },
        {
            content: "The window closed: the prices are sent",
            trigger: "body:not(:has(.modal))",
        },
        {
            content: "Look at the page of the machine",
            trigger: ".o_form_view .nav-link[name='vending']",
            run: "click",
        },
        {
            content: "The price list is there too",
            trigger: ".o_form_view .tab-pane div[name='pricelist_id']:contains(MoneyTour Staff)",
        },
        ...openPrices,
        {
            content: "The machine has the price list",
            trigger: ".modal div[name='pricelist_id'] input:value(MoneyTour Staff)",
        },
    ],
});

/**
 * Process: the operator empties the machine. More than there is is refused, and
 * the message says how much there is; that amount is accepted, and the machine
 * holds nothing to collect.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_collect_cash_tour", {
    steps: () => [
        {
            // On a phone the buttons of the header are behind one button.
            content: "Open the buttons of the header that did not fit, if any",
            trigger: ".o_form_view .o_statusbar_buttons",
            run: () => {
                document
                    .querySelector(".o_form_view .o_statusbar_buttons .o-dropdown.dropdown-toggle")
                    ?.click();
            },
        },
        {
            content: "Press Collect cash",
            trigger: "button:contains(Collect cash)",
            run: "click",
        },
        {
            content: "The amount in the machine is offered; write a larger one",
            trigger: ".modal div[name='value'] input:value(0.80)",
            run: "edit 0.90",
        },
        {
            content: "Collect it",
            trigger: ".modal button[name='collect']",
            run: "click",
        },
        {
            content: "Read how much there is, and close the message",
            trigger:
                ".modal:contains(more than the amount in the machine):contains(0.80) .modal-footer button",
            run: "click",
        },
        {
            content: "Write that amount",
            trigger:
                ".modal:not(:contains(more than the amount in the machine)) div[name='value'] input",
            run: "edit 0.80",
        },
        {
            content: "Collect it",
            trigger: ".modal button[name='collect']",
            run: "click",
        },
        {
            content: "The window closed",
            trigger: "body:not(:has(.modal))",
        },
        {
            content: "There is nothing more to collect",
            trigger: ".o_form_view:not(:has(button:contains(Collect cash)))",
        },
    ],
});

/**
 * Process: the operator saves the Prices window with a coffee at 1.12 on a
 * machine that counts in 0.05. The machine cannot show it: the message names
 * the coffee, its price and the step. The operator does what it advises -
 * another Scale Factor - and Save goes through.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_price_refused_tour", {
    steps: () => [
        ...openPrices,
        {
            content: "The machine counts in steps of 5 cents",
            trigger: ".modal div[name='scale_factor'] input:value(5)",
        },
        {
            content: "Save",
            trigger: ".modal button[name='save_settings']",
            run: "click",
        },
        {
            content: "The item, its price and the step are in the message; read it and close it",
            trigger:
                ".modal:contains(MoneyTour Coffee):contains(1.12):contains(0.05):contains(Scale Factor 5) " +
                ".modal-footer button",
            run: "click",
        },
        {
            content: "The window is still open: choose another Scale Factor",
            trigger: ".modal:not(:contains(cannot show)) div[name='scale_factor'] input",
            run: "edit 1",
        },
        {
            content: "Save again",
            trigger: ".modal button[name='save_settings']",
            run: "click",
        },
        {
            content: "The window closed: the prices are saved",
            trigger: "body:not(:has(.modal))",
        },
    ],
});

/**
 * Process: the operator limits what a person spends in a day to 4.00 and
 * chooses that every purchase counts for 24 hours. Without a limit there is
 * nothing to choose.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_daily_limit_tour", {
    steps: () => [
        {
            content: "Open the Vending page",
            trigger: ".o_form_view .nav-link[name='vending']",
            run: "click",
        },
        {
            content: "There is no limit, so nothing to choose; write a limit",
            trigger:
                ".tab-pane:not(:has(div[name='daily_limit_type'])) " +
                "div[name='hr_rfid_vending_daily_limit'] input",
            run: "edit 4 && press Tab",
        },
        {
            content: "It counts since midnight until somebody chooses otherwise",
            trigger: "div[name='daily_limit_type'] input:value(Since midnight)",
            run: "click",
        },
        {
            content: "Choose the last 24 hours",
            trigger: ".o_select_menu_item:contains(Last 24 hours)",
            run: "click",
        },
        {
            content: "It is chosen",
            trigger: "div[name='daily_limit_type'] input:value(Last 24 hours)",
        },
        {
            content: "Save",
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            content: "Saved, and still there",
            trigger:
                ".o_form_saved:has(div[name='daily_limit_type'] input:value(Last 24 hours))",
        },
    ],
});

/**
 * Process: the operator sets the balance of a person. The window starts from
 * the present balance, and the history then says what changed.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_set_balance_tour", {
    steps: () => [
        ...smartButtons,
        {
            content: "Open Set balance",
            trigger: "button#hr_employee_vending_balance_fixed_btn",
            run: "click",
        },
        {
            content: "The present balance is in the window",
            trigger: ".modal div[name='value'] input:value(12.35)",
            run: "edit 10",
        },
        {
            content: "Set it",
            trigger: ".modal button[name='set_value']",
            run: "click",
        },
        {
            content: "The window closed",
            trigger: "body:not(:has(.modal))",
        },
        ...smartButtons,
        {
            content: "Open the balance history",
            trigger: "button#hr_employee_vending_balance_history_btn",
            run: "click",
        },
        {
            content: "2.35 were taken, none of it the person's own, and 10.00 are left",
            trigger:
                ".o_list_view .o_data_row" +
                ":has(td[name='balance_change']:contains(-2.35))" +
                ":has(td[name='recharge_balance_change']:contains(0.00))" +
                ":has(td[name='balance_result']:contains(10.00))",
        },
    ],
});

/**
 * Process: the operator reverses a purchase of 3.00 paid with 1.00 of the
 * company and 2.00 of the person's own money. The history that opens shows
 * both lines, each with the person's own part.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_reverse_tour", {
    steps: () => [
        {
            content: "Press Reverse on the sale",
            trigger: ".o_form_view .o_statusbar_buttons button.btn-primary",
            run: "click",
        },
        {
            content: "Write the reason",
            trigger: ".modal div[name='reason'] textarea",
            run: "edit The item stayed in the machine",
        },
        {
            content: "Confirm",
            trigger: ".modal button[name='action_reverse']",
            run: "click",
        },
        {
            content: "3.00 came back, 2.00 of them to the person's own balance",
            trigger:
                ".o_list_view .o_data_row" +
                ":has(td[name='kind']:contains(/^Reversal$/))" +
                ":has(td[name='balance_change']:contains(/^3.00$/))" +
                ":has(td[name='recharge_balance_change']:contains(/^2.00$/))",
        },
        {
            content: "The purchase still says what it cost",
            trigger:
                ".o_list_view .o_data_row" +
                ":has(td[name='kind']:contains(/^Purchase$/))" +
                ":has(td[name='balance_change']:contains(/^-3.00$/))" +
                ":has(td[name='recharge_balance_change']:contains(/^-2.00$/))",
        },
    ],
});

// A rule of a price list is edited in a window of its own, on the page of the
// price list and on the page of the product alike.
const changeRule = (rules, field, value) => [
    {
        content: "Open the rule",
        trigger: `.o_form_view div[name='${rules}'] :is(.o_data_row td[name='price'], .o_kanban_record)`,
        run: "click",
    },
    {
        content: `Write ${value}`,
        trigger: `.modal div[name='${field}'] input`,
        run: `edit ${value} && press Tab`,
    },
    {
        content: "Keep the rule",
        trigger: ".modal .o_form_button_save",
        run: "click",
    },
    {
        content: "Save",
        trigger: "body:not(:has(.modal)) .o_form_button_save",
        run: "click",
    },
];

// The product form keeps its fixed prices in rows that are edited in place.
const changeFixedPrice = (value) => [
    {
        content: "Go to the price",
        trigger:
            ".o_form_view div[name='fixed_pricelist_rule_ids'] .o_data_row td[name='fixed_price']",
        run: "click",
    },
    {
        content: `Write ${value}`,
        trigger:
            "div[name='fixed_pricelist_rule_ids'] .o_selected_row td[name='fixed_price'] input",
        run: `edit ${value} && click body`,
    },
    {
        content: "It is in the row",
        trigger: `div[name='fixed_pricelist_rule_ids'] .o_data_row:not(.o_selected_row) td[name='fixed_price']:contains(${value})`,
    },
    {
        content: "Save",
        trigger: "body:not(:has(.modal)) .o_form_button_save",
        run: "click",
    },
];

const savedStep = {
    content: "It is saved",
    trigger: "body:not(:has(.modal)) .o_form_saved",
};

const readTheRefusal = {
    content: "Read which price which machine cannot show, and close the message",
    trigger:
        ".modal:contains(Machine 558801 cannot show):contains(MoneyTour Coffee):contains(1.12) " +
        ".modal-footer button",
    run: "click",
};

const openProductPrices = {
    content: "Open the prices of the product",
    trigger: ".o_form_view .nav-link[name='sales_price']",
    run: "click",
};

/**
 * Process: whoever keeps the prices, and has no rights for the machines,
 * changes a rule on the page of the price list and saves it.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_rule_of_price_list_tour", {
    steps: () => [...changeRule("item_ids", "price_discount", 25), savedStep],
});

/**
 * Process: the same person writes a discount that makes the coffee 1.12. The
 * message names the machine, the item and the price; another discount goes
 * through.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_rule_of_price_list_refused_tour", {
    steps: () => [
        ...changeRule("item_ids", "price_discount", 7),
        readTheRefusal,
        ...changeRule("item_ids", "price_discount", 25),
        savedStep,
    ],
});

/**
 * Process: the same person changes the price of the rule on the page of the
 * product and saves it.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_rule_of_product_tour", {
    steps: () => [openProductPrices, ...changeFixedPrice("0.90"), savedStep],
});

/**
 * Process: the same, but the machine cannot show the first price written.
 */
registry.category("web_tour.tours").add("hr_rfid_vending_rule_of_product_refused_tour", {
    steps: () => [
        openProductPrices,
        ...changeFixedPrice("1.12"),
        readTheRefusal,
        ...changeFixedPrice("0.90"),
        savedStep,
    ],
});
