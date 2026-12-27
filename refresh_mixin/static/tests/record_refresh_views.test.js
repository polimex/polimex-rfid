/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame, freezeTime} from "@odoo/hoot-mock";
import {
    MockServer,
    contains,
    defineModels,
    fields,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
    toggleMenuItem,
    toggleSearchBarMenu,
    webModels,
} from "@web/../tests/web_test_helpers";
import {mockBusService} from "./bus_service_mock";
import "@refresh_mixin/js/kanban_refresh_view";
import "@refresh_mixin/js/list_refresh_view";

describe.current.tags("desktop", "refresh_mixin");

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
        await advanceTime(1000); // within a second of the change
        await animationFrame();
        await animationFrame();
        expect(`${record}:contains(Back door)`).toHaveCount(1);
        expect(`${record}:contains(Garage)`).toHaveCount(0);

        MockServer.env["x.door"].create({name: "Roof"});
        notify("polimex.x.door.record_created", {company_ids: []});
        await advanceTime(3000); // two seconds after the last reload, one more
        await animationFrame();
        await animationFrame();
        expect(record).toHaveCount(3);
    });

    test(`a stream of changes makes an open ${type} read once in two seconds`, async () => {
        const notify = mockBusService();
        onRpc("x.door", "web_search_read", () => expect.step("read"));
        await mountView({type, resModel: "x.door", arch});
        expect.verifySteps(["read"]);
        freezeTime();
        patchWithCleanup(Math, {random: () => 0});

        for (let turn = 1; turn < 10; turn++) {
            MockServer.env["x.door"].write([2], {name: `Door ${turn}`});
            notify("polimex.x.door.record_changed", {record_ids: [2]});
            await advanceTime(200);
        }
        expect.verifySteps(["read"]); // the first change; 1800 ms have passed
        await advanceTime(500);
        await advanceTime(100); // the wait of this screen's own, here zero
        await animationFrame();
        await animationFrame();
        expect.verifySteps(["read"]);
        expect(`${record}:contains(Door 9)`).toHaveCount(1);
    });

    test(`an open ${type} catches up by itself when the server is back`, async () => {
        expect.errors(1);
        const notify = mockBusService();
        let isDown = false;
        onRpc("/web/dataset/call_kw/x.door/web_search_read", () => {
            if (isDown) {
                return new Response("Bad Gateway", {status: 502});
            }
        });
        await mountView({type, resModel: "x.door", arch});
        MockServer.env["x.door"].write([2], {name: "Back door"});
        isDown = true;
        notify("polimex.x.door.record_changed", {record_ids: [2]});
        await advanceTime(1000);
        await animationFrame();
        expect.verifyErrors([/couldn't be established/]);
        expect(`${record}:contains(Back door)`).toHaveCount(0);

        // Nothing else changes and nobody touches the screen.
        isDown = false;
        await advanceTime(4000);
        await animationFrame();
        await animationFrame();
        expect(`${record}:contains(Back door)`).toHaveCount(1);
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
    await advanceTime(1000);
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
    await advanceTime(1000);
    firstAnswer.resolve();
    await opened;
    await animationFrame();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

/** Holds back the next answer of the list, read at once from the database. */
function holdNextAnswer() {
    const release = Promise.withResolvers();
    let isNext = true;
    onRpc("x.door", "web_search_read", async ({parent}) => {
        const answer = await parent();
        if (isNext) {
            isNext = false;
            await release.promise;
        }
        return answer;
    });
    return release.resolve;
}

test("a record on the page being turned to is shown as it is now", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: `<list js_class="list_refresh_view" limit="1"><field name="name"/></list>`,
    });
    expect(".o_data_row:contains(Entrance)").toHaveCount(1);

    const answer = holdNextAnswer();
    await contains(".o_pager_next").click();
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    answer();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a page turned while the list refreshes stays turned", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: `<list js_class="list_refresh_view" limit="1"><field name="name"/></list>`,
    });
    const answer = holdNextAnswer();
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(".o_pager_next").click();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    answer();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    expect(".o_pager_value").toHaveText("2");

    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(3000);
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a group opened while the list refreshes stays open and shows the change", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
        groupBy: ["name"],
    });
    const answer = Promise.withResolvers();
    let isNext = true;
    onRpc("x.door", "web_read_group", async ({parent}) => {
        const groups = await parent();
        if (isNext) {
            isNext = false;
            await answer.promise;
        }
        return groups;
    });
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    expect(isNext).toBe(false);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(1);
    MockServer.env["x.door"].create({name: "Garage"});
    answer.resolve();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row").toHaveCount(1);

    await advanceTime(3000); // the reload that gave way, once more
    await animationFrame();
    await animationFrame();
    expect(".o_data_row").toHaveCount(2);

    const secondAnswer = Promise.withResolvers();
    onRpc("x.door", "web_read_group", async ({parent}) => {
        const groups = await parent();
        await secondAnswer.promise;
        return groups;
    });
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(0);
    secondAnswer.resolve();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row").toHaveCount(0);
});

test("a search during a change keeps its filter and shows the change", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
        searchViewArch: `
            <search><filter name="second" string="Second" domain="[('id', '=', 2)]"/></search>`,
    });
    const answer = holdNextAnswer();
    await toggleSearchBarMenu();
    await toggleMenuItem("Second");
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    answer();
    await animationFrame();
    await animationFrame();
    await animationFrame();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a record that moves to another group while its own is closed is shown there", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
        groupBy: ["name"],
    });
    await contains(".o_group_header:contains(Entrance)").click();
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(2);

    const answer = Promise.withResolvers();
    onRpc("x.door", "web_read_group", async ({parent}) => {
        const groups = await parent();
        await answer.promise;
        return groups;
    });
    MockServer.env["x.door"].write([2], {name: "Entrance"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(1);
    answer.resolve();
    await advanceTime(3000);
    await animationFrame();
    await animationFrame();
    expect(".o_data_row:contains(Entrance)").toHaveCount(2);
});
