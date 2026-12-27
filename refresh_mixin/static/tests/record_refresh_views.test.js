/** @odoo-module **/

import {describe, expect, keyDown, keyUp, press, test} from "@odoo/hoot";
import {advanceTime, animationFrame, freezeTime} from "@odoo/hoot-mock";
import {Component, useState, xml} from "@odoo/owl";
import {
    MockServer,
    contains,
    defineModels,
    discardKanbanRecord,
    editKanbanRecordQuickCreateInput,
    fields,
    makeMockServer,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
    quickCreateKanbanRecord,
    toggleKanbanColumnActions,
    toggleMenuItem,
    toggleSearchBarMenu,
    validateKanbanRecord,
    webModels,
} from "@web/../tests/web_test_helpers";
import {SelectionBox} from "@web/views/view_components/selection_box";
import {mockBusService} from "./bus_service_mock";
import "@refresh_mixin/js/kanban_refresh_view";
import "@refresh_mixin/js/list_refresh_view";

describe.current.tags("desktop", "refresh_mixin");

class Zone extends models.Model {
    _name = "x.zone";

    name = fields.Char();

    _records = [
        {id: 1, name: "First"},
        {id: 2, name: "Second"},
    ];
}

class Door extends models.Model {
    _name = "x.door";

    name = fields.Char();
    place = fields.Char();
    zones = fields.Many2many({relation: "x.zone"});
    state = fields.Selection({selection: [["open", "Open"]]});

    _records = [
        {id: 1, name: "Entrance", place: "House"},
        {id: 2, name: "Garage", place: "Yard"},
    ];
    _views = {
        "form,x_door_new": `<form><field name="name" required="1"/><field name="place"/></form>`,
    };
}

const {ResCompany, ResPartner, ResUsers} = webModels;
defineModels([Door, Zone, ResCompany, ResPartner, ResUsers]);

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
function holdNextAnswer(method = "web_search_read") {
    const release = Promise.withResolvers();
    let isNext = true;
    onRpc("x.door", method, async ({parent}) => {
        const answer = await parent();
        if (isNext) {
            isNext = false;
            await release.promise;
        }
        return answer;
    });
    return release.resolve;
}

/** Long enough for the answers that are here to be drawn. */
async function draw() {
    await animationFrame();
    await animationFrame();
    await animationFrame();
}

const onePerPage = {
    type: "list",
    resModel: "x.door",
    arch: `<list js_class="list_refresh_view" limit="1"><field name="name"/></list>`,
};
const byName = {
    type: "list",
    resModel: "x.door",
    arch: screens.list.arch,
    groupBy: ["name"],
};
const board = {
    type: "kanban",
    resModel: "x.door",
    arch: screens.kanban.arch,
    groupBy: ["place"],
};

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

test("a change of a record in a group that is being opened is shown", async () => {
    const notify = mockBusService();
    await mountView({...byName, groupBy: ["place"]});
    const answer = holdNextAnswer();
    await contains(".o_group_header:contains(Yard)").click();
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    answer();
    await draw();
    await advanceTime(3000);
    await draw();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a card moved to another column while the board refreshes stays there", async () => {
    const notify = mockBusService();
    await mountView(board);
    const answer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    const saving = Promise.withResolvers();
    onRpc("x.door", "web_save", async ({parent}) => {
        await saving.promise;
        return parent();
    });
    await contains(".o_kanban_group:eq(1) .o_kanban_record").dragAndDrop(
        ".o_kanban_group:eq(0)"
    );
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);
    answer(); // read before the card was moved
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);
    saving.resolve();
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);

    MockServer.env["x.door"].write([1], {name: "Front door"});
    await advanceTime(3000); // the reload that gave way, once more
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);
    expect(".o_kanban_group:eq(0) .o_kanban_record:contains(Front door)").toHaveCount(1);
});

test("a card still being moved when the board is about to refresh stays there", async () => {
    const notify = mockBusService();
    await mountView(board);
    const saving = Promise.withResolvers();
    onRpc("x.door", "web_save", async ({parent}) => {
        await saving.promise;
        return parent();
    });
    await contains(".o_kanban_group:eq(1) .o_kanban_record").dragAndDrop(
        ".o_kanban_group:eq(0)"
    );
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);
    saving.resolve();
    await draw();
    await advanceTime(3000);
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(2);
    expect(".o_kanban_group:eq(0) .o_kanban_record:contains(Front door)").toHaveCount(1);
});

test("two cards moved one after the other before the board refreshes both stay", async () => {
    const notify = mockBusService();
    await mountView(board);
    const saving = [Promise.withResolvers(), Promise.withResolvers()];
    const turns = saving.map(({promise}) => promise);
    onRpc("x.door", "web_save", async ({parent}) => {
        await turns.shift();
        return parent();
    });
    const [house, yard] = [".o_kanban_group:eq(0)", ".o_kanban_group:eq(1)"];
    await contains(`${yard} .o_kanban_record`).dragAndDrop(house);
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(`${house} .o_kanban_record:contains(Entrance)`).dragAndDrop(yard);
    saving[0].resolve();
    await draw();
    expect(`${yard} .o_kanban_record`).toHaveCount(1);
    saving[1].resolve();
    await draw();
    await advanceTime(3000);
    await draw();
    expect(`${house} .o_kanban_record:contains(Garage)`).toHaveCount(1);
    expect(`${yard} .o_kanban_record:contains(Front door)`).toHaveCount(1);
});

test("a column folded while the board refreshes stays folded", async () => {
    const notify = mockBusService();
    await mountView(board);
    const answer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    const choose = await toggleKanbanColumnActions(1);
    await choose("Fold");
    expect(".o_kanban_group:eq(1)").toHaveClass("o_column_folded");
    answer();
    await draw();
    expect(".o_kanban_group:eq(1)").toHaveClass("o_column_folded");

    MockServer.env["x.door"].write([1], {name: "Front door"});
    await advanceTime(3000); // the reload that gave way, once more
    await draw();
    expect(".o_kanban_group:eq(1)").toHaveClass("o_column_folded");
    expect(".o_kanban_record:contains(Front door)").toHaveCount(1);
});

test("a group inside a group closed while the list refreshes stays closed", async () => {
    const notify = mockBusService();
    await mountView({...byName, groupBy: ["name", "place"]});
    await contains(".o_group_header:contains(Garage)").click();
    await contains(".o_group_header:contains(Yard)").click();
    expect(".o_data_row").toHaveCount(1);

    const answer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await contains(".o_group_header:contains(Yard)").click();
    expect(".o_data_row").toHaveCount(0);
    MockServer.env["x.door"].create({name: "Roof", place: "House"});
    answer();
    await draw();
    expect(".o_data_row").toHaveCount(0);

    await advanceTime(3000);
    await draw();
    expect(".o_group_header:contains(Roof)").toHaveCount(1); // it was read again
    expect(".o_group_header:contains(Yard)").toHaveCount(1);
    expect(".o_data_row").toHaveCount(0);
});

test("an order chosen while the list refreshes stays chosen", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    const answer = holdNextAnswer();
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains("th.o_column_sortable[data-name=name]").click();
    await contains("th.o_column_sortable[data-name=name]").click();
    expect(".o_data_row:first").toHaveText("Garage");
    MockServer.env["x.door"].write([1], {name: "Front door"});
    answer();
    await draw();
    expect(".o_data_row:first").toHaveText("Garage");

    await advanceTime(3000); // the reload that gave way, once more
    await draw();
    expect(".o_data_row:first").toHaveText("Garage");
    expect(".o_data_row:last").toHaveText("Front door");
});

test("a row saved while the list refreshes shows what was saved", async () => {
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: `
            <list js_class="list_refresh_view" editable="bottom"><field name="name"/></list>`,
    });
    const saving = Promise.withResolvers();
    onRpc("x.door", "web_save", async ({parent}) => {
        await saving.promise;
        return parent();
    });
    const answer = holdNextAnswer();
    let isReading = false;
    onRpc("x.door", "web_search_read", () => {
        isReading = true;
    });
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    expect(isReading).toBe(true);
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(".o_data_row [name=name] input").edit("Back door", {confirm: false});
    await contains(".o_list_button_save").click();
    answer(); // read before the row was saved
    await draw();
    saving.resolve();
    await advanceTime(3000);
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Garage)").toHaveCount(0);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

const inRows = {
    type: "list",
    resModel: "x.door",
    arch: `<list js_class="list_refresh_view" editable="bottom"><field name="name"/></list>`,
};

const typed = ".o_data_row [name=name] input";

/** Somebody else changes the first door while the user writes in a row. */
async function changeWhileWriting(notify) {
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(5000);
    await draw();
}

test("what is written in a row stays, and the change is shown once it is saved", async () => {
    const notify = mockBusService();
    await mountView(inRows);
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(typed).edit("Back door", {confirm: false});
    await changeWhileWriting(notify);
    expect(typed).toHaveValue("Back door");
    expect(".o_data_row:contains(Entrance)").toHaveCount(1);

    await contains(".o_list_button_save").click();
    await draw(); // at once: nothing is waited for any more
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

test("a change is shown once the row being written is discarded", async () => {
    const notify = mockBusService();
    await mountView(inRows);
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(typed).edit("Back door", {confirm: false});
    await changeWhileWriting(notify);
    await contains(".o_list_button_discard").click();
    await draw();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

test("a change is shown once the new row being written is given up", async () => {
    const notify = mockBusService();
    await mountView(inRows);
    await contains(".o_list_button_add").click();
    await contains(typed).edit("Roof", {confirm: false});
    await changeWhileWriting(notify);
    expect(typed).toHaveValue("Roof");
    await contains(".o_list_button_discard").click();
    await draw();
    expect(".o_data_row").toHaveCount(2);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

test("going on from one row to the next is not interrupted by a change", async () => {
    const notify = mockBusService();
    await mountView(inRows);
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(typed).edit("Back door", {confirm: false});
    await changeWhileWriting(notify);
    await contains(".o_data_row:contains(Entrance) .o_data_cell").click();
    await advanceTime(5000);
    await draw();
    expect(typed).toHaveCount(1);
    await contains(".o_list_button_discard").click();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

test("a row opened while the list refreshes keeps what is written in it", async () => {
    const notify = mockBusService();
    await mountView(inRows);
    const answer = holdNextAnswer();
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(typed).edit("Back door", {confirm: false});
    answer();
    await draw();
    await changeWhileWriting(notify);
    expect(typed).toHaveValue("Back door");
    await contains(".o_list_button_save").click();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
});

test("what is written in a row of an open group stays", async () => {
    const notify = mockBusService();
    await mountView({...inRows, groupBy: ["place"]});
    await contains(".o_group_header:contains(Yard)").click();
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(typed).edit("Back door", {confirm: false});
    MockServer.env["x.door"].create({name: "Shed", place: "Yard"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(5000);
    await draw();
    expect(typed).toHaveValue("Back door");
    await contains(".o_list_button_save").click();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Shed)").toHaveCount(1);
});

const newCard = ".o_kanban_quick_create [name=display_name] input";

test("what is written in a new card stays, and the change is shown once it is closed", async () => {
    const notify = mockBusService();
    await mountView(board);
    await quickCreateKanbanRecord();
    await editKanbanRecordQuickCreateInput("display_name", "Roof");
    await changeWhileWriting(notify);
    expect(newCard).toHaveValue("Roof");
    expect(".o_kanban_record:contains(Entrance)").toHaveCount(1);

    await validateKanbanRecord();
    await draw();
    expect(newCard).toHaveValue(""); // ready for the next card
    await discardKanbanRecord();
    await draw(); // at once: nothing is waited for any more
    expect(".o_kanban_record:contains(Roof)").toHaveCount(1);
    expect(".o_kanban_record:contains(Front door)").toHaveCount(1);
});

test("a new card opened while the board refreshes keeps what is written in it", async () => {
    const notify = mockBusService();
    await mountView(board);
    const answer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await quickCreateKanbanRecord();
    await editKanbanRecordQuickCreateInput("display_name", "Roof");
    answer();
    await draw();
    expect(newCard).toHaveValue("Roof");
    await changeWhileWriting(notify);
    expect(newCard).toHaveValue("Roof");
    await discardKanbanRecord();
    await draw();
    expect(".o_kanban_record:contains(Front door)").toHaveCount(1);
});

test("a new card that went away with its column does not stop the board", async () => {
    const notify = mockBusService();
    await mountView({
        ...board,
        arch: `
            <kanban js_class="kanban_refresh_view" quick_create_view="x_door_new">
                <templates><t t-name="card"><field name="name"/></t></templates>
            </kanban>`,
        searchViewArch: `<search><filter name="yard" string="Yard" domain="[('place', '=', 'Yard')]"/></search>`,
    });
    await quickCreateKanbanRecord();
    await contains(".o_kanban_quick_create [name=place] input").edit("Roof", {
        confirm: "tab",
    });
    // Its name is missing, so core cannot save it and does not close it.
    await toggleSearchBarMenu();
    await toggleMenuItem("Yard");
    await draw();
    expect(".o_kanban_quick_create").toHaveCount(0);
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(5000);
    await draw();
    expect(".o_kanban_record:contains(Back door)").toHaveCount(1);
});


test("the rows that are ticked stay ticked when the list refreshes", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    await contains(".o_data_row:contains(Garage) .o_list_record_selector input").click();
    expect(".o_data_row_selected").toHaveCount(1);
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
    expect(".o_data_row_selected:contains(Garage)").toHaveCount(1);
});

test("a record ticked in an open group stays ticked", async () => {
    const notify = mockBusService();
    await mountView({...byName, groupBy: ["place"]});
    await contains(".o_group_header:contains(House)").click();
    await contains(".o_group_header:contains(Yard)").click();
    await contains(".o_data_row:contains(Garage) .o_list_record_selector input").click();
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
    expect(".o_data_row_selected").toHaveCount(1);
    expect(".o_data_row_selected:contains(Garage)").toHaveCount(1);
});

test("all records of the search chosen on one page stay chosen", async () => {
    const notify = mockBusService();
    await mountView(onePerPage);
    await contains("thead .o_list_record_selector input").click();
    await contains(".o_select_domain").click();
    expect(".o_selection_box").toHaveText(/2/);
    MockServer.env["x.door"].create({name: "Roof"});
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row_selected:contains(Front door)").toHaveCount(1);
    expect(".o_selection_box").toHaveText(/3/);
    expect(".o_select_domain").toHaveCount(0);

    await contains(".o_unselect_all").click();
    expect(".o_data_row_selected").toHaveCount(0);
    expect(".o_selection_box").toHaveCount(0);
});

test("the groups of the search chosen all together stay chosen", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isBroken = false;
    onRpc("x.door", "search_count", () => {
        if (isBroken) {
            expect.step("count");
            throw new Error("not counted");
        }
    });
    await mountView({
        ...byName,
        arch: `<list js_class="list_refresh_view" groups_limit="1"><field name="name"/></list>`,
    });
    await contains("thead .o_list_record_selector input").click();
    expect(".o_selection_box").toHaveText(/All 2/);
    MockServer.env["x.door"].create({name: "Roof"});
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await draw();
    expect(".o_selection_box").toHaveText(/All 3/);

    isBroken = true; // the count alone fails
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await draw();
    expect.verifySteps(["count"]);
    expect.verifyErrors([/not counted/]);
    expect(".o_selection_box").toHaveText(/^All/);
    isBroken = false;

    await contains(".o_unselect_all").click();
    expect(".o_selection_box").toHaveCount(0);
});

const threeDoors = () => MockServer.env["x.door"].create({name: "Roof", place: "Yard"});

test("the cards that are ticked stay ticked, and a range begins at the last one", async () => {
    const notify = mockBusService();
    await mountView({type: "kanban", resModel: "x.door", arch: screens.kanban.arch});
    threeDoors();
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await draw();
    await contains(".o_kanban_record:contains(Entrance)").click({altKey: true});
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(3000);
    await draw();
    expect(".o_kanban_record:contains(Back door)").toHaveCount(1);
    expect(".o_record_selected").toHaveCount(1);
    expect(".o_record_selected:contains(Entrance)").toHaveCount(1);
    expect(".o_selection_box").toHaveText(/^1/);

    await contains(".o_kanban_record:contains(Roof)").click({shiftKey: true});
    expect(".o_record_selected").toHaveCount(3);
    await contains(".o_unselect_all").click();
    expect(".o_record_selected").toHaveCount(0);
});

test("a range of rows begins at the last one ticked before the list refreshed", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    await contains(".o_data_row:contains(Entrance) .o_list_record_selector input").click();
    threeDoors();
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row").toHaveCount(3);
    await keyDown("shift");
    await contains(".o_data_row:contains(Roof) .o_list_record_selector input").click();
    await keyUp("shift");
    expect(".o_data_row_selected").toHaveCount(3);
});

test("the selection box of a screen that reads its own records still opens", async () => {
    // What DocumentsSelectionBox of Enterprise does on top of ours.
    class OwnSelectionBox extends SelectionBox {
        setup() {
            super.setup();
            Object.defineProperty(this, "root", {get: () => this.props.root});
        }
    }
    const root = (count) => ({selection: [{}], records: [{}, {}], count});
    class Parent extends Component {
        static components = {OwnSelectionBox};
        static props = {};
        static template = xml`<OwnSelectionBox root="state.root"/>`;
        setup() {
            this.state = useState({root: root(2)});
        }
    }
    const parent = await mountWithCleanup(Parent);
    parent.state.root = {...root(5), isDomainSelected: true};
    await animationFrame();
    expect(".o_selection_box").toHaveText(/All 5/);
});

test("a door in two zones: only the one ticked is ticked, and begins a range", async () => {
    const notify = mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].write([1], {zones: [1, 2]});
    env["x.door"].write([2], {zones: [1]});
    env["x.door"].create({name: "Roof", zones: [2]});
    await mountView({...board, groupBy: ["zones"]});
    const [first, second] = [":contains(First)", ":contains(Second)"].map(
        (name) => `.o_kanban_group${name}`
    );
    expect(`${first} .o_kanban_record`).toHaveCount(2);
    await contains(`${second} .o_kanban_record:contains(Entrance)`).click({altKey: true});
    env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await draw();
    expect(`${first} .o_kanban_record:contains(Back door)`).toHaveCount(1);
    expect(`${second} .o_record_selected`).toHaveCount(1);
    expect(`${first} .o_record_selected`).toHaveCount(0);

    await contains(`${second} .o_kanban_record:contains(Roof)`).click({shiftKey: true});
    expect(`${second} .o_record_selected`).toHaveCount(2);
    expect(`${first} .o_record_selected`).toHaveCount(0);
});

test("a ticked card stays ticked in the column somebody else moved it to", async () => {
    const notify = mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Roof", place: "House"});
    env["x.door"].create({name: "Shed", place: "House"});
    await mountView(board);
    await contains(".o_kanban_record:contains(Garage)").click({altKey: true});
    env["x.door"].write([2], {place: "House"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await draw();
    expect(".o_kanban_group:eq(0) .o_kanban_record").toHaveCount(4);
    expect(".o_record_selected").toHaveCount(1);
    expect(".o_record_selected:contains(Garage)").toHaveCount(1);

    // and a range begins at it: Garage, Roof, Shed
    await contains(".o_kanban_record:contains(Shed)").click({shiftKey: true});
    expect(".o_record_selected").toHaveCount(3);
});

test("a range after the card ticked last is gone ticks only the new one", async () => {
    const notify = mockBusService();
    await mountView({type: "kanban", resModel: "x.door", arch: screens.kanban.arch});
    threeDoors();
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await draw();
    await contains(".o_kanban_record:contains(Entrance)").click({altKey: true});
    await contains(".o_kanban_record:contains(Garage)").click();
    expect(".o_record_selected").toHaveCount(2);
    MockServer.env["x.door"].unlink([2]);
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(3000);
    await draw();
    expect(".o_kanban_record:not(.o_kanban_ghost)").toHaveCount(2);
    expect(".o_record_selected").toHaveCount(1);
    expect(".o_selection_box").toHaveText(/^1/);

    await contains(".o_kanban_record:contains(Roof)").click({shiftKey: true});
    expect(".o_record_selected").toHaveCount(2);
});

test("ticked cards do not wait for the progress bar of the board", async () => {
    const notify = mockBusService();
    await mountView({
        ...board,
        arch: `
            <kanban js_class="kanban_refresh_view">
                <progressbar field="state" colors='{"open": "success"}'/>
                <templates><t t-name="card"><field name="name"/></t></templates>
            </kanban>`,
    });
    await contains(".o_kanban_record:contains(Garage)").click({altKey: true});
    const answer = holdNextAnswer("read_progress_bar");
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_kanban_record:contains(Front door)").toHaveCount(1);
    expect(".o_record_selected:contains(Garage)").toHaveCount(1);
    answer();
    await draw();
    expect(".o_record_selected:contains(Garage)").toHaveCount(1);
});

test("a tick refused while a row is written in does not begin a range", async () => {
    mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Roof"});
    // Several rows written in at once: the one way to have ticks and an open row.
    await mountView({
        ...inRows,
        arch: `<list js_class="list_refresh_view" multi_edit="1"><field name="name"/></list>`,
    });
    const box = (name) => `.o_data_row:contains(${name}) .o_list_record_selector`;
    await contains(`${box("Entrance")} input`).click();
    await contains(".o_data_row:contains(Entrance) .o_data_cell").click();
    expect(typed).toHaveCount(1);
    await contains(box("Roof")).click();
    expect(typed).toHaveCount(1);
    expect(".o_data_row_selected").toHaveCount(1);
    await press("Escape");
    await animationFrame();
    expect(typed).toHaveCount(0);
    await keyDown("shift");
    await contains(`${box("Roof")} input`).click();
    await keyUp("shift");
    expect(".o_data_row_selected").toHaveCount(3);
});
