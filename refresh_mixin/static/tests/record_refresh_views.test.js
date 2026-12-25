/** @odoo-module **/

import {expect, test} from "@odoo/hoot";
import {animationFrame} from "@odoo/hoot-mock";
import {
    MockServer,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    webModels,
} from "@web/../tests/web_test_helpers";
import {mockBusService} from "./bus_service_mock";
import "@refresh_mixin/js/kanban_refresh_view";
import "@refresh_mixin/js/list_refresh_view";

class Door extends models.Model {
    _name = "x.door";

    name = fields.Char();

    _records = [
        {id: 1, name: "Entrance"},
        {id: 2, name: "Garage"},
    ];
}

const {ResCompany, ResPartner, ResUsers} = webModels;
defineModels([Door, ResCompany, ResPartner, ResUsers]);

const screens = {
    list: {
        arch: `<list js_class="list_refresh_view"><field name="name"/></list>`,
        record: ".o_data_row",
    },
    kanban: {
        arch: `
            <kanban js_class="kanban_refresh_view">
                <templates><t t-name="card"><field name="name"/></t></templates>
            </kanban>`,
        record: ".o_kanban_record:not(.o_kanban_ghost)",
    },
};

for (const [type, {arch, record}] of Object.entries(screens)) {
    test(`an open ${type} shows a change made by somebody else`, async () => {
        const notify = mockBusService();
        await mountView({type, resModel: "x.door", arch});
        expect(`${record}:contains(Garage)`).toHaveCount(1);

        MockServer.env["x.door"].write([2], {name: "Back door"});
        notify("polimex.x.door.record_changed", {record_ids: [2]});
        await animationFrame();
        await animationFrame();
        expect(`${record}:contains(Back door)`).toHaveCount(1);
        expect(`${record}:contains(Garage)`).toHaveCount(0);

        MockServer.env["x.door"].create({name: "Roof"});
        notify("polimex.x.door.record_created", {company_ids: []});
        await animationFrame();
        await animationFrame();
        expect(record).toHaveCount(3);
    });
}

test("a list whose first reading failed shows its records at the next change", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isBroken = true;
    onRpc("x.door", "web_search_read", () => {
        if (isBroken) {
            isBroken = false;
            throw new Error("no answer");
        }
    });
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    await animationFrame();
    expect.verifyErrors([/no answer|RPC_ERROR/]);
    expect(".o_data_row").toHaveCount(0);

    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await animationFrame();
    await animationFrame();
    expect(".o_data_row").toHaveCount(2);
});

test("a change during the first reading of the list is shown", async () => {
    const notify = mockBusService();
    const firstAnswer = Promise.withResolvers();
    let isFirst = true;
    onRpc("x.door", "web_search_read", async ({parent}) => {
        const answer = await parent();
        if (isFirst) {
            isFirst = false;
            await firstAnswer.promise;
        }
        return answer;
    });
    const opened = mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
    });
    await animationFrame();
    await animationFrame();
    expect(isFirst).toBe(false);
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    firstAnswer.resolve();
    await opened;
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});
