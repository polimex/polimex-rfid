/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {click, queryAllTexts} from "@odoo/hoot-dom";
import {animationFrame} from "@odoo/hoot-mock";
import {defineMailModels} from "@mail/../tests/mail_test_helpers";
import {
    contains,
    defineModels,
    fields,
    mockService,
    models,
    mountView,
    onRpc,
} from "@web/../tests/web_test_helpers";

describe.current.tags("desktop", "hr_rfid_site_manager");

class HrRfidSite extends models.Model {
    _name = "hr.rfid.site";

    name = fields.Char();
    parent_id = fields.Many2one({relation: "hr.rfid.site"});

    _records = [{id: 1, name: "Main Building", parent_id: false}];

    _views = {
        form: /* xml */ `
            <form>
                <field name="name"/>
                <widget name="site_chart"/>
            </form>
        `,
    };
}

defineMailModels();
defineModels([HrRfidSite]);

test("site_chart widget loads and renders the hierarchy", async () => {
    onRpc("hr.rfid.site", "get_site_hierarchy", () => ({
        self: {id: 1, name: "Main Building", doors: 4},
        parent: false,
        children: [
            {id: 2, name: "Floor 1", doors: 2},
            {id: 3, name: "Floor 2", doors: 2},
        ],
    }));

    await mountView({type: "form", resModel: "hr.rfid.site", resId: 1});
    await animationFrame();

    expect(".o_site_chart").toHaveCount(1);
    expect(queryAllTexts(".site_name")).toEqual(["Main Building", "Floor 1", "Floor 2"]);
});

test("site_chart parent block appears when parent is set", async () => {
    onRpc("hr.rfid.site", "get_site_hierarchy", () => ({
        self: {id: 2, name: "Floor 1", doors: 2},
        parent: {id: 1, name: "Main Building", doors: 4},
        children: [],
    }));

    HrRfidSite._records = [
        {id: 1, name: "Main Building", parent_id: false},
        {id: 2, name: "Floor 1", parent_id: 1},
    ];

    await mountView({type: "form", resModel: "hr.rfid.site", resId: 2});
    await animationFrame();

    expect(".o_site_chart_parent").toHaveCount(1);
    expect(".o_site_chart_self").toHaveCount(1);
});

test("clicking site name dispatches a form-view action", async () => {
    onRpc("hr.rfid.site", "get_site_hierarchy", () => ({
        self: {id: 1, name: "Main Building", doors: 4},
        parent: false,
        children: [{id: 2, name: "Floor 1", doors: 2}],
    }));

    mockService("action", {
        async doAction(action) {
            expect.step(`doAction:${action.res_model}:${action.res_id}`);
            return true;
        },
    });

    await mountView({type: "form", resModel: "hr.rfid.site", resId: 1});
    await animationFrame();

    await click(".o_site_chart_children .site_name a");
    await expect.waitForSteps(["doAction:hr.rfid.site:2"]);
});

test("site_chart follows the site the form goes to and what is saved on it", async () => {
    HrRfidSite._records = [
        {id: 1, name: "Main Building", parent_id: false},
        {id: 2, name: "Warehouse", parent_id: false},
    ];
    onRpc("hr.rfid.site", "get_site_hierarchy", function ({args}) {
        const [site] = this.env["hr.rfid.site"].browse(args[0]);
        return {
            self: {id: site.id, name: site.name, doors: 1},
            parent: false,
            children: [],
        };
    });

    await mountView({type: "form", resModel: "hr.rfid.site", resId: 1, resIds: [1, 2]});
    expect(queryAllTexts(".site_name")).toEqual(["Main Building"]);

    await contains(".o_pager_next").click();
    await animationFrame();
    expect(queryAllTexts(".site_name")).toEqual(["Warehouse"]);

    await contains(".o_field_widget[name='name'] input").edit("Cold Store");
    await contains(".o_form_button_save").click();
    await animationFrame();
    expect(queryAllTexts(".site_name")).toEqual(["Cold Store"]);
});
