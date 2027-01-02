/** @odoo-module **/

import {beforeEach, describe, expect, test} from "@odoo/hoot";
import {waitForNone} from "@odoo/hoot-dom";
import {animationFrame} from "@odoo/hoot-mock";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    editSearch,
    fields,
    models,
    mountView,
    onRpc,
    validateSearch,
} from "@web/../tests/web_test_helpers";
import {registry} from "@web/core/registry";
import {listView} from "@web/views/list/list_view";
import {ListController} from "@web/views/list/list_controller";

describe.current.tags("desktop", "hr_rfid");

/**
 * The banner belongs to the action, not to a view class.
 *
 * It used to be a view class of its own, and a view carries exactly one
 * js_class - so the day a second module claimed one on the same view, the
 * banner vanished with no error anywhere. That is what happened on every
 * database carrying hr_rfid_refresh_views, which is auto-installed: it writes
 * js_class="list_refresh_view" over the User Events list and the banner was
 * simply never built. The last test here is the one that would have caught it.
 */

class HrRfidWebstack extends models.Model {
    _name = "hr.rfid.webstack";

    name = fields.Char();
    last_ip = fields.Char();

    _records = [
        {id: 1, name: "Webstack #1", last_ip: "192.168.1.50"},
        {id: 2, name: "Webstack #2", last_ip: "192.168.1.51"},
    ];

    _views = {
        list: /* xml */ `
            <list>
                <field name="name"/>
                <field name="last_ip"/>
            </list>
        `,
        "list,2": /* xml */ `
            <list js_class="some_other_view_class">
                <field name="name"/>
                <field name="last_ip"/>
            </list>
        `,
        kanban: /* xml */ `
            <kanban>
                <templates><t t-name="card"><field name="name"/></t></templates>
            </kanban>
        `,
        form: /* xml */ `<form><field name="name"/></form>`,
    };
}

class OnboardingOnboarding extends models.Model {
    _name = "onboarding.onboarding";
}

const PANEL = `<div class="o_onboarding_main">
    <div class="o_onboarding_steps d-flex">
        <div class="o_onboarding_step">
            <h5 class="o_onboarding_step_title">Add a webstack</h5>
        </div>
    </div>
 </div>`;

// The same with the cross that hides the steps.
const CLOSABLE = PANEL.replace(
    `<div class="o_onboarding_steps d-flex">`,
    `<a href="#" class="o_onboarding_btn_close">x</a><div class="o_onboarding_steps d-flex">`,
);

defineMailModels();
defineModels([HrRfidWebstack, OnboardingOnboarding]);

beforeEach(() => {
    // Stands in for any module that claims the view class for its own purpose -
    // hr_rfid_refresh_views does exactly this to keep the list up to date.
    registry.category("views").add(
        "some_other_view_class",
        {...listView, Controller: class extends ListController {}},
        {force: true},
    );
});

test("the banner is shown above the records when the action asks for it", async () => {
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => PANEL);

    await mountView({
        type: "list",
        resModel: "hr.rfid.webstack",
        context: {onboarding_route_name: "hr_rfid_setup"},
    });
    await animationFrame();

    expect(".o_list_view .o_onboarding_main").toHaveCount(1);
    expect(".o_onboarding_step_title").toHaveText("Add a webstack");
});

test("no banner when the setup has already been put away", async () => {
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => false);

    await mountView({
        type: "list",
        resModel: "hr.rfid.webstack",
        context: {onboarding_route_name: "hr_rfid_setup"},
    });
    await animationFrame();

    expect(".o_onboarding_main").toHaveCount(0);
    expect(".o_list_view").toHaveCount(1);
});

test("no banner on a screen that never asked for one", async () => {
    let asked = false;
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => {
        asked = true;
        return PANEL;
    });

    await mountView({type: "list", resModel: "hr.rfid.webstack"});
    await animationFrame();

    expect(".o_onboarding_main").toHaveCount(0);
    expect(".o_list_view").toHaveCount(1);
    expect(asked).toBe(false, {
        message: "a screen without onboarding must not even ask the server",
    });
});

test("another module claiming the view class does not take the banner away", async () => {
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => PANEL);

    await mountView({
        type: "list",
        resModel: "hr.rfid.webstack",
        viewId: 2,
        context: {onboarding_route_name: "hr_rfid_setup"},
    });
    await animationFrame();

    expect(".o_list_view .o_onboarding_main").toHaveCount(1, {
        message: "the banner follows the action, so any view class may be used",
    });
});

test("the banner is shown above the cards too", async () => {
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => PANEL);

    await mountView({
        type: "kanban",
        resModel: "hr.rfid.webstack",
        context: {onboarding_route_name: "hr_rfid_setup"},
    });
    await animationFrame();

    expect(".o_kanban_view .o_onboarding_main").toHaveCount(1);
    expect(".o_kanban_record:contains(Webstack)").toHaveCount(2);
});

test("the steps are read again once the window of a step is closed", async () => {
    const step = `<a type="action" data-reload-on-close="true" href="#"
        data-model="onboarding.onboarding.step" data-method="open_step">Add</a>`;
    let isDone = false;
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () =>
        PANEL.replace("Add a webstack", isDone ? "All done!" : "Add a webstack").replace(
            "</h5>",
            `</h5>${step}`,
        ),
    );
    onRpc("onboarding.onboarding.step", "open_step", () => ({
        type: "ir.actions.act_window",
        res_model: "hr.rfid.webstack",
        views: [[false, "form"]],
        target: "new",
    }));
    await mountView({
        type: "list",
        resModel: "hr.rfid.webstack",
        context: {onboarding_route_name: "hr_rfid_setup"},
    });
    expect(".o_onboarding_step_title").toHaveText("Add a webstack");

    await contains(".o_onboarding_step a[type='action']").click();
    await contains(".o_dialog .o_form_view .o_field_widget[name='name'] input").edit("Gate");
    isDone = true;
    await contains(".o_dialog .btn-close").click();
    await waitForNone(".o_dialog");
    await animationFrame();

    expect(".o_onboarding_step_title").toHaveText("All done!");
});

/** The answers of the panel wait for the test: gives the way to send each. */
function holdPanel() {
    const answers = [];
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => {
        const {promise, resolve} = Promise.withResolvers();
        answers.push(resolve);
        return promise;
    });
    return answers;
}

async function searchTheList() {
    await editSearch("Webstack");
    await validateSearch();
    await animationFrame();
}

async function mountTheListWithItsBanner() {
    onRpc("onboarding.onboarding", "get_onboarding_panel_html", () => CLOSABLE);
    await mountView({
        type: "list",
        resModel: "hr.rfid.webstack",
        context: {onboarding_route_name: "hr_rfid_setup"},
        searchViewArch: `<search><field name="name"/></search>`,
    });
    await animationFrame();
    expect(".o_onboarding_main").toHaveCount(1);
}

test("steps read before a newer reading do not replace it", async () => {
    await mountTheListWithItsBanner();
    const answers = holdPanel();
    await searchTheList();
    await searchTheList();
    expect(answers.length).toBeGreaterThan(1);

    answers.pop()(CLOSABLE.replace("Add a webstack", "Read controllers"));
    await animationFrame();
    expect(".o_onboarding_step_title").toHaveText("Read controllers");

    answers.forEach((answer) => answer(CLOSABLE));
    await animationFrame();
    await animationFrame();
    expect(".o_onboarding_step_title").toHaveText("Read controllers");
});

test("the records do not wait for the steps to be read", async () => {
    await mountTheListWithItsBanner();
    expect(".o_data_row").toHaveCount(2);
    const answers = holdPanel();
    await editSearch("Webstack #1");
    await validateSearch();
    await animationFrame();
    expect(answers).not.toBeEmpty();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_onboarding_main").toHaveCount(1);
});

test("a hidden banner does not come back with an answer that was on its way", async () => {
    onRpc("onboarding.onboarding", "close_onboarding_panel", () => true);
    await mountTheListWithItsBanner();
    const answers = holdPanel();
    await searchTheList();
    expect(answers).not.toBeEmpty();

    await contains(".o_onboarding_btn_close").click();
    await contains(".o_dialog .btn-primary").click();
    await waitForNone(".o_onboarding_main");

    answers.forEach((answer) => answer(CLOSABLE));
    await animationFrame();
    await animationFrame();
    expect(".o_onboarding_main").toHaveCount(0);
    expect(".o_list_view").toHaveCount(1);
});
