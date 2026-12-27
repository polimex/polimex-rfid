/** @odoo-module **/

import {Component, proxy, toRaw, xml} from "@odoo/owl";
import {describe, expect, keyDown, keyUp, press, test} from "@odoo/hoot";
import {advanceTime, animationFrame, freezeTime} from "@odoo/hoot-mock";
import {
    MockServer,
    contains,
    defineModels,
    discardKanbanRecord,
    editKanbanRecordQuickCreateInput,
    fields,
    getService,
    makeMockServer,
    mockOffline,
    mockService,
    models,
    mountView,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
    quickCreateKanbanRecord,
    toggleKanbanColumnActions,
    toggleKanbanRecordDropdown,
    toggleMenuItem,
    toggleSearchBarMenu,
    validateKanbanRecord,
    webModels,
} from "@web/../tests/web_test_helpers";
import {download} from "@web/core/network/download";
import {registry} from "@web/core/registry";
import {RelationalModel} from "@web/model/relational_model/relational_model";
import {formView} from "@web/views/form/form_view";
import {SelectionBox} from "@web/views/view_components/selection_box";
import {WebClient} from "@web/webclient/webclient";
import {mockBusService} from "./bus_service_mock";
import "@refresh_mixin/js/kanban_refresh_view";
import "@refresh_mixin/js/list_refresh_view";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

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
    is_watched = fields.Boolean();
    active = fields.Boolean({default: true});

    _records = [
        {id: 1, name: "Entrance", place: "House"},
        {id: 2, name: "Garage", place: "Yard"},
    ];
    _views = {
        "form,x_door_new": `<form><field name="name" required="1"/><field name="place"/></form>`,
    };
}

/** The saved column sets the export dialog offers. */
class ExportTemplate extends models.Model {
    _name = "ir.exports";

    name = fields.Char();
    resource = fields.Char();
}

/** The export dialog offers to choose the language of the file. */
class Language extends models.Model {
    _name = "res.lang";

    name = fields.Char();
    code = fields.Char();
    active = fields.Boolean();
}

const {ResCompany, ResPartner, ResUsers} = webModels;
defineModels([
    Door,
    Zone,
    ExportTemplate,
    Language,
    ResCompany,
    ResPartner,
    ResUsers,
]);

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
        const badGateway = () => new Response("Bad Gateway", {status: 502});
        onRpc("/web/dataset/call_kw/x.door/web_search_read", () => {
            expect.step("read");
            if (isDown) {
                return badGateway();
            }
        });
        onRpc("/web/webclient/version_info", () => (isDown ? badGateway() : {}), {
            pure: true,
        });
        await mountView({type, resModel: "x.door", arch});
        MockServer.env["x.door"].write([2], {name: "Back door"});
        isDown = true;
        notify("polimex.x.door.record_changed", {record_ids: [2]});
        await advanceTime(1000);
        await animationFrame();
        expect.verifyErrors([/couldn't be established/]);
        expect(`${record}:contains(Back door)`).toHaveCount(0);
        expect.verifySteps(["read", "read"]);

        // Core would answer from its cache now, so nothing is read.
        for (let second = 0; second < 30; second++) {
            await advanceTime(1000);
        }
        expect.verifySteps([]);

        // Nothing else changes and nobody touches the screen.
        isDown = false;
        for (let second = 0; second < 62; second++) {
            await advanceTime(1000);
        }
        expect.verifySteps(["read"]);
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

test("a record on the page being turned to is shown as it is now", async () => {
    const notify = mockBusService();
    await mountView(onePerPage);
    expect(".o_data_row:contains(Entrance)").toHaveCount(1);

    const answer = holdNextAnswer();
    await contains(".o_pager_next").click();
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    answer();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a page turned while the list refreshes stays turned", async () => {
    const notify = mockBusService();
    await mountView(onePerPage);
    const answer = holdNextAnswer();
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(".o_pager_next").click();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    answer();
    await draw();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    expect(".o_pager_value").toHaveText("2");

    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(3000);
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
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

test("all groups opened just before the list refreshes stay open", async () => {
    const notify = mockBusService();
    await mountView(byName);
    const answer = holdNextAnswer("web_read_group");
    await keyDown("alt");
    await animationFrame();
    await contains(".o_group_header:contains(Garage)").click();
    await keyUp("alt");
    MockServer.env["x.door"].create({name: "Garage"});
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    answer();
    await draw();
    await advanceTime(3000);
    await draw();
    expect(".o_data_row").toHaveCount(3);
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

test("a change is shown after a search although a page never came", async () => {
    const notify = mockBusService();
    await mountView({
        ...onePerPage,
        searchViewArch: `
            <search><filter name="second" string="Second" domain="[('id', '=', 2)]"/></search>`,
    });
    holdNextAnswer(); // never given
    await contains(".o_pager_next").click();
    await toggleSearchBarMenu();
    await toggleMenuItem("Second");
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    MockServer.env["x.door"].write([2], {name: "Back door"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

test("a change that waits for a page is shown when a search comes instead", async () => {
    const notify = mockBusService();
    await mountView({
        ...onePerPage,
        searchViewArch: `
            <search><filter name="second" string="Second" domain="[('id', '=', 2)]"/></search>`,
    });
    holdNextAnswer(); // never given
    await contains(".o_pager_next").click();
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await toggleSearchBarMenu();
    const answer = holdNextAnswer();
    await toggleMenuItem("Second");
    MockServer.env["x.door"].write([2], {name: "Back door"});
    answer();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
});

const board = {
    type: "kanban",
    resModel: "x.door",
    arch: screens.kanban.arch,
    groupBy: ["place"],
};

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

test("a group opened while the list refreshes stays open and shows the change", async () => {
    const notify = mockBusService();
    await mountView(byName);
    const answer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(1000);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(1);
    MockServer.env["x.door"].create({name: "Garage"});
    answer();
    await draw();
    expect(".o_data_row").toHaveCount(1);

    await advanceTime(3000); // the reload that gave way, once more
    await draw();
    expect(".o_data_row").toHaveCount(2);

    const secondAnswer = holdNextAnswer("web_read_group");
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(0);
    secondAnswer();
    await draw();
    expect(".o_data_row").toHaveCount(0);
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

test("a record that moves to another group while its own is closed is shown there", async () => {
    const notify = mockBusService();
    await mountView(byName);
    await contains(".o_group_header:contains(Entrance)").click();
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(2);

    const answer = holdNextAnswer("web_read_group");
    MockServer.env["x.door"].write([2], {name: "Entrance"});
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await contains(".o_group_header:contains(Garage)").click();
    expect(".o_data_row").toHaveCount(1);
    answer();
    await advanceTime(3000);
    await draw();
    expect(".o_data_row:contains(Entrance)").toHaveCount(2);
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
    await draw();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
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
    await contains(".o_data_row:contains(Garage) .o_data_cell").click();
    await contains(".o_data_row [name=name] input").edit("Back door", {confirm: false});
    const answer = holdNextAnswer();
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(".o_list_button_save").click();
    answer(); // read before the row was saved
    await draw();
    saving.resolve();
    await draw();
    expect(".o_data_row:contains(Back door)").toHaveCount(1);
    expect(".o_data_row:contains(Garage)").toHaveCount(0);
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

test("a search after a reload that failed is not lost when the order changes", async () => {
    expect.errors(1);
    const notify = mockBusService();
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
        searchViewArch: `
            <search><filter name="second" string="Second" domain="[('id', '=', 2)]"/></search>`,
    });
    let isBroken = true;
    onRpc("x.door", "web_search_read", () => {
        if (isBroken) {
            isBroken = false;
            throw new Error("no answer");
        }
    });
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    await draw();
    expect.verifyErrors([/no answer|RPC_ERROR/]);

    const answer = holdNextAnswer();
    await toggleSearchBarMenu();
    await toggleMenuItem("Second");
    await contains("th.o_column_sortable[data-name=name]").click();
    answer();
    await draw();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
});

test("a list opened again shows a change of a record it did not hold", async () => {
    // Core shows what it kept from the last visit and asks the server meanwhile.
    const notify = mockBusService();
    const doors = {
        type: "ir.actions.act_window",
        res_model: "x.door",
        cache: true, // as an action of the server has it by default
        views: [[false, "list"]],
        domain: [["place", "=", "Yard"]],
    };
    Door._views = {list: screens.list.arch, search: `<search/>`};
    await mountWithCleanup(WebClient);
    await getService("action").doAction(doors);
    expect(".o_data_row").toHaveCount(1);

    const answer = holdNextAnswer();
    await getService("action").doAction(doors, {clearBreadcrumbs: true});
    await draw();
    expect(".o_data_row").toHaveCount(1);
    MockServer.env["x.door"].write([1], {place: "Yard"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await draw();
    expect(".o_data_row").toHaveCount(2);
    answer(); // read before the change
    await draw();
    expect(".o_data_row").toHaveCount(2);
});

test("a page shown without a connection is read again at the next change", async () => {
    expect.errors(1);
    const setOffline = mockOffline();
    const notify = mockBusService();
    await mountView(onePerPage);
    await contains(".o_pager_next").click();
    await contains(".o_pager_previous").click();
    await setOffline(true);
    await contains(".o_pager_next").click();
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    expect.verifyErrors([/couldn't be established/]);

    // The bus was away too: that the second door is gone, nobody says again.
    MockServer.env["x.door"].create({name: "Roof"});
    MockServer.env["x.door"].unlink([2]);
    await setOffline(false);
    notify("polimex.x.door.record_changed", {record_ids: [3]});
    await advanceTime(3000);
    await draw();
    expect(".o_data_row:contains(Roof)").toHaveCount(1);
});

test("a change of a record that is not on the screen reads nothing", async () => {
    const notify = mockBusService();
    onRpc("x.door", "web_search_read", () => expect.step("read"));
    const answer = holdNextAnswer();
    const opened = mountView(onePerPage);
    await draw();
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(1000);
    answer();
    await opened;
    await draw();
    await advanceTime(3000);
    expect(".o_data_row:contains(Entrance)").toHaveCount(1);
    expect.verifySteps(["read"]);

    await contains(".o_pager_next").click();
    expect.verifySteps(["read"]);
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(3000);
    await draw();
    expect.verifySteps([]);
});

const ticked = ".o_data_row_selected";
const box = (name) => `.o_data_row:contains(${name}) .o_list_record_selector`;
const selected = {list: ticked, kanban: ".o_record_selected"};

/** Ticks a row or a card, with Shift all from the last one to it. */
async function tick(type, name, {isRange = false} = {}) {
    if (type === "kanban") {
        // Without Alt the first card ticked would be opened.
        const card = contains(`${screens.kanban.record}:contains(${name})`);
        await card.click({altKey: true, shiftKey: isRange});
        return;
    }
    if (isRange) {
        await keyDown("shift");
    }
    await contains(`${box(name)} input`).click();
    if (isRange) {
        await keyUp("shift");
    }
}

/** Somebody else changes a door, and the screen reads it again. */
async function changeAndRefresh(notify, id, values) {
    MockServer.env["x.door"].write([id], values);
    notify("polimex.x.door.record_changed", {record_ids: [id]});
    await advanceTime(3000);
    await draw();
}

/** A third door comes, and the screen shows it. */
async function showThirdDoor(notify) {
    MockServer.env["x.door"].create({name: "Roof", place: "Yard"});
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await draw();
}

test("the rows that are ticked stay ticked when the list refreshes", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    await contains(`${box("Garage")} input`).click();
    expect(ticked).toHaveCount(1);
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
    expect(ticked).toHaveCount(1);
    expect(`${ticked}:contains(Garage)`).toHaveCount(1);
});

test("a record ticked in an open group stays ticked", async () => {
    const notify = mockBusService();
    await mountView({...byName, groupBy: ["place"]});
    await contains(".o_group_header:contains(House)").click();
    await contains(".o_group_header:contains(Yard)").click();
    await contains(`${box("Garage")} input`).click();
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
    expect(ticked).toHaveCount(1);
    expect(`${ticked}:contains(Garage)`).toHaveCount(1);
});

test("a row ticked while the list refreshes stays ticked", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    const answer = holdNextAnswer();
    MockServer.env["x.door"].write([1], {name: "Front door"});
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    await contains(`${box("Garage")} input`).click();
    answer(); // asked for before the row was ticked
    await draw();
    await advanceTime(3000);
    await draw();
    expect(".o_data_row:contains(Front door)").toHaveCount(1);
    expect(`${ticked}:contains(Garage)`).toHaveCount(1);
});

test("a search made while the list refreshes begins with nothing ticked", async () => {
    const notify = mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].write([2], {state: "open"});
    await mountView({
        type: "list",
        resModel: "x.door",
        arch: screens.list.arch,
        searchViewArch: `<search><searchpanel><field name="state"/></searchpanel></search>`,
    });
    await contains(`${box("Garage")} input`).click();
    const answer = holdNextAnswer();
    notify("polimex.x.door.record_changed", {record_ids: [1]});
    await advanceTime(1000);
    // Core hides the search bar while something is ticked, not this panel.
    await contains(".o_search_panel_category_value:contains(Open) header").click();
    answer();
    await draw();
    expect(".o_data_row").toHaveCount(1);
    expect(".o_data_row:contains(Garage)").toHaveCount(1);
    expect(ticked).toHaveCount(0);
});

test("all records of the search chosen on one page stay chosen", async () => {
    const notify = mockBusService();
    await mountView(onePerPage);
    await contains("thead .o_list_record_selector input").click();
    await contains(".o_select_domain").click();
    expect(".o_selection_box").toHaveText(/2/);
    MockServer.env["x.door"].create({name: "Roof"});
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(`${ticked}:contains(Front door)`).toHaveCount(1);
    expect(".o_selection_box").toHaveText(/3/);
    expect(".o_select_domain").toHaveCount(0);

    await contains(".o_unselect_all").click();
    expect(ticked).toHaveCount(0);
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
    expect(".o_selection_box").toHaveText(/2/);
    await showThirdDoor(notify);
    expect(".o_selection_box").toHaveText(/3/);

    isBroken = true; // the count alone fails
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await draw();
    expect.verifySteps(["count"]);
    expect.verifyErrors([/not counted/]);
    expect(".o_selection_box").toHaveCount(1);
    isBroken = false;

    await contains(".o_unselect_all").click();
    expect(".o_selection_box").toHaveCount(0);
});

test("a count that lost the connection is made again by itself", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isDown = false;
    const badGateway = () => new Response("Bad Gateway", {status: 502});
    onRpc("/web/dataset/call_kw/x.door/search_count", () => {
        if (isDown) {
            return badGateway();
        }
    });
    onRpc("/web/webclient/version_info", () => (isDown ? badGateway() : {}), {pure: true});
    await mountView({
        ...byName,
        arch: `<list js_class="list_refresh_view" groups_limit="1"><field name="name"/></list>`,
    });
    await contains("thead .o_list_record_selector input").click();
    expect(".o_selection_box").toHaveText(/2/);
    isDown = true;
    await showThirdDoor(notify);
    expect.verifyErrors([/couldn't be established/]);
    expect(".o_selection_box").toHaveCount(1); // still chosen
    isDown = false;
    for (let second = 0; second < 62; second++) {
        await advanceTime(1000);
    }
    await draw();
    expect(".o_selection_box").toHaveText(/3/);
});

test("the cards that are ticked stay ticked, and a range begins at the last one", async () => {
    const notify = mockBusService();
    await mountView({type: "kanban", resModel: "x.door", arch: screens.kanban.arch});
    await showThirdDoor(notify);
    await contains(".o_kanban_record:contains(Entrance)").click({altKey: true});
    await changeAndRefresh(notify, 2, {name: "Back door"});
    expect(".o_kanban_record:contains(Back door)").toHaveCount(1);
    expect(".o_record_selected").toHaveCount(1);
    expect(".o_record_selected:contains(Entrance)").toHaveCount(1);
    expect(".o_selection_box").toHaveText(/^1/);

    await contains(".o_kanban_record:contains(Roof)").click({shiftKey: true});
    expect(".o_record_selected").toHaveCount(3);
    expect(".o_selection_box").toHaveText(/^3/);
    await contains(".o_unselect_all").click();
    expect(".o_record_selected").toHaveCount(0);
});

test("a range of rows begins at the last one ticked before the list refreshed", async () => {
    const notify = mockBusService();
    await mountView({type: "list", resModel: "x.door", arch: screens.list.arch});
    await contains(`${box("Entrance")} input`).click();
    await showThirdDoor(notify);
    expect(".o_data_row").toHaveCount(3);
    await keyDown("shift");
    await contains(`${box("Roof")} input`).click();
    await keyUp("shift");
    expect(ticked).toHaveCount(3);
});

/** Entrance is in both zones, Garage in the first one, Roof in the second one. */
async function makeZones() {
    const {env} = await makeMockServer();
    env["x.door"].write([1], {zones: [1, 2]});
    env["x.door"].write([2], {zones: [1]});
    env["x.door"].create({name: "Roof", zones: [2]});
}

async function mountZones() {
    await makeZones();
    await mountView({...board, groupBy: ["zones"]});
}

for (const [zone, other, neighbour] of [
    ["First", "Second", "Garage"],
    ["Second", "First", "Roof"],
]) {
    test(`a door in two zones ticked in the ${zone} is ticked only there, and begins a range`, async () => {
        const notify = mockBusService();
        await mountZones();
        const here = `.o_kanban_group:contains(${zone})`;
        const there = `.o_kanban_group:contains(${other})`;
        expect(`${here} .o_kanban_record`).toHaveCount(2);
        await contains(`${here} .o_kanban_record:contains(Entrance)`).click({altKey: true});
        await changeAndRefresh(notify, 1, {name: "Front door"});
        expect(`${there} .o_kanban_record:contains(Front door)`).toHaveCount(1);
        expect(`${here} .o_record_selected`).toHaveCount(1);
        expect(`${there} .o_record_selected`).toHaveCount(0);

        await contains(`${here} .o_kanban_record:contains(${neighbour})`).click({
            shiftKey: true,
        });
        expect(`${here} .o_record_selected`).toHaveCount(2);
        expect(`${there} .o_record_selected`).toHaveCount(0);
    });
}

test("a card ticked in a column that is folded now is not ticked in another", async () => {
    const notify = mockBusService();
    await mountZones();
    const [first, second] = [":contains(First)", ":contains(Second)"].map(
        (name) => `.o_kanban_group${name}`
    );
    await contains(`${second} .o_kanban_record:contains(Entrance)`).click({altKey: true});
    await contains(`${first} .o_kanban_record:contains(Garage)`).click();
    const choose = await toggleKanbanColumnActions(1);
    await choose("Fold");
    expect(".o_column_folded").toHaveCount(1);
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_kanban_record:contains(Front door)").toHaveCount(1);
    expect(".o_record_selected").toHaveCount(1);
    expect(".o_record_selected:contains(Garage)").toHaveCount(1);
});

test("a ticked card stays ticked in the column somebody else moved it to", async () => {
    const notify = mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Roof", place: "House"});
    env["x.door"].create({name: "Shed", place: "House"});
    await mountView(board);
    await contains(".o_kanban_record:contains(Garage)").click({altKey: true});
    await changeAndRefresh(notify, 2, {place: "House"});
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
    await showThirdDoor(notify);
    await contains(".o_kanban_record:contains(Entrance)").click({altKey: true});
    await contains(".o_kanban_record:contains(Garage)").click();
    expect(".o_record_selected").toHaveCount(2);
    MockServer.env["x.door"].unlink([2]);
    notify("polimex.x.door.record_changed", {record_ids: [2]});
    await advanceTime(3000);
    await draw();
    expect(screens.kanban.record).toHaveCount(2);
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
    await changeAndRefresh(notify, 1, {name: "Front door"});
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
    await contains(`${box("Entrance")} input`).click();
    await contains(".o_data_row:contains(Entrance) .o_data_cell").click();
    expect(typed).toHaveCount(1);
    await contains(box("Roof")).click();
    expect(typed).toHaveCount(1);
    expect(ticked).toHaveCount(1);
    await press("Escape");
    await animationFrame();
    expect(typed).toHaveCount(0);
    await keyDown("shift");
    await contains(`${box("Roof")} input`).click();
    await keyUp("shift");
    expect(ticked).toHaveCount(3);
});

/** The doors as groups, more than one page of them, and a panel to search by state. */
const pagesOfGroups = {
    ...byName,
    arch: `<list js_class="list_refresh_view" groups_limit="1"><field name="name"/></list>`,
    searchViewArch: `<search><searchpanel><field name="state"/></searchpanel></search>`,
};
const inPanel = (name) => `.o_search_panel_category_value:contains(${name}) header`;
const allRows = "thead .o_list_record_selector input";

/** All doors are chosen; a third one came, and the screen is still counting them. */
async function chooseAllAndCount(notify) {
    const {env} = await makeMockServer();
    env["x.door"].write([1, 2], {state: "open"});
    await mountView({...pagesOfGroups, ...withMenu});
    await contains(allRows).click();
    expect(".o_selection_box").toHaveText(/2/);
    const answer = holdNextAnswer("search_count");
    await showThirdDoor(notify);
    return answer;
}

/** The menu with the actions on what is ticked. */
const withMenu = {
    info: {
        actionMenus: {action: [{id: 44, name: "Lock", target: "new"}], print: []},
    },
    actionMenus: {},
};

/** The records an action of the menu is run on; when it is over, core reads again. */
function followActions() {
    mockService("action", {
        doAction(id, {additionalContext, onClose}) {
            expect.step(additionalContext.active_ids);
            onClose();
        },
    });
}

async function chooseInMenu(name) {
    await contains(".o_cp_action_menus .dropdown-toggle").click();
    await toggleMenuItem(name);
}

test("a search made while the chosen records are counted begins with nothing chosen", async () => {
    const notify = mockBusService();
    const answer = await chooseAllAndCount(notify);
    await contains(inPanel("Open")).click();
    await draw();
    expect(".o_group_header").toHaveCount(1);
    expect(".o_selection_box").toHaveCount(0);
    answer();
    await draw();
    expect(".o_selection_box").toHaveCount(0);
    expect(`${allRows}:checked`).toHaveCount(0);
});

test("what core reads after an action, while the chosen records are counted, has nothing chosen", async () => {
    const notify = mockBusService();
    followActions();
    const answer = await chooseAllAndCount(notify);
    await chooseInMenu("Lock");
    await draw();
    expect.verifySteps([[1, 2, 3]]);
    expect(".o_selection_box").toHaveCount(0);
    answer();
    await draw();
    expect(".o_selection_box").toHaveCount(0);
});

test("the box says how many were chosen until they are counted again", async () => {
    const notify = mockBusService();
    const answer = await chooseAllAndCount(notify);
    expect(".o_selection_box").toHaveText(/2/);
    answer();
    await draw();
    expect(".o_selection_box").toHaveText(/3/);
});

test("Unselect All does not wait for the chosen records to be counted", async () => {
    const notify = mockBusService();
    const answer = await chooseAllAndCount(notify);
    await contains(".o_unselect_all").click();
    expect(".o_selection_box").toHaveCount(0);
    answer();
    await draw();
    expect(".o_selection_box").toHaveCount(0);
});

test("Unselect All works also while the records cannot be counted", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isBroken = false;
    onRpc("x.door", "search_count", () => {
        if (isBroken) {
            throw new Error("not counted");
        }
    });
    await mountView(pagesOfGroups);
    await contains(allRows).click();
    isBroken = true;
    await showThirdDoor(notify);
    expect.verifyErrors([/not counted/]);
    await contains(".o_unselect_all").click();
    await draw();
    expect(".o_selection_box").toHaveCount(0);
});

test("after a count that failed the next choice of all is counted again", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isBroken = false;
    onRpc("x.door", "search_count", () => {
        if (isBroken) {
            throw new Error("not counted");
        }
    });
    await mountView(pagesOfGroups);
    await contains(allRows).click();
    expect(".o_selection_box").toHaveText(/2/);
    isBroken = true;
    await showThirdDoor(notify);
    expect.verifyErrors([/not counted/]);
    isBroken = false;
    await contains(".o_unselect_all").click();
    await contains(allRows).click();
    await draw();
    expect(".o_selection_box").toHaveText(/3/);
});

test("Unselect All with an open group works while the records cannot be counted", async () => {
    expect.errors(1);
    const notify = mockBusService();
    let isBroken = false;
    onRpc("x.door", "search_count", () => {
        if (isBroken) {
            throw new Error("not counted");
        }
    });
    await mountView(pagesOfGroups);
    await contains(".o_group_header:contains(Entrance)").click();
    await contains(allRows).click();
    await contains(".o_select_domain").click();
    isBroken = true;
    await showThirdDoor(notify);
    expect.verifyErrors([/not counted/]);
    expect(ticked).toHaveCount(1);
    await contains(".o_unselect_all").click();
    await draw();
    expect(ticked).toHaveCount(0);
    expect(".o_selection_box").toHaveCount(0);

    isBroken = false;
    await contains(allRows).click();
    await contains(".o_select_domain").click();
    await draw();
    expect(".o_selection_box").toHaveText(/All 3/);
});

test("chosen groups that fit on one page after the refresh are counted on it", async () => {
    const notify = mockBusService();
    await mountView(pagesOfGroups);
    await contains(allRows).click();
    expect(".o_selection_box").toHaveText(/2/);
    onRpc("x.door", "search_count", () => expect.step("count"));
    MockServer.env["x.door"].create([{name: "Garage"}, {name: "Garage"}]);
    MockServer.env["x.door"].unlink([1]);
    notify("polimex.x.door.record_created", {company_ids: []});
    await advanceTime(3000);
    await draw();
    expect(".o_group_header").toHaveCount(1);
    expect(".o_selection_box").toHaveText(/3/);
    expect.verifySteps([]); // the page itself says how many they are
});

test("the records are not counted when nothing is chosen", async () => {
    const notify = mockBusService();
    onRpc("x.door", "search_count", () => expect.step("count"));
    await mountView(pagesOfGroups);
    await showThirdDoor(notify);
    expect(".o_pager_limit").toHaveText("3");
    expect.verifySteps([]);
});

test("cards unselected while the board waits for its progress bar stay unselected", async () => {
    const notify = mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Shed", place: "House"});
    await mountView({
        ...board,
        arch: `
            <kanban js_class="kanban_refresh_view" limit="1">
                <progressbar field="state" colors='{"open": "success"}'/>
                <templates><t t-name="card">
                    <field name="name"/>
                    <field name="is_watched" widget="boolean_favorite" nolabel="1"/>
                </t></templates>
            </kanban>`,
    });
    await contains(".o_kanban_record:contains(Entrance)").click({altKey: true});
    await contains(".o_kanban_record:contains(Garage)").click();
    await contains(".o_select_domain").click();
    const progress = holdNextAnswer("read_progress_bar");
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_record_selected").toHaveCount(2);

    const saved = holdNextAnswer("web_save");
    await contains(".o_kanban_record:contains(Garage) .o_favorite").click();
    await contains(".o_unselect_all").click(); // core does it after the card is saved
    progress();
    await draw();
    saved();
    await draw();
    expect(MockServer.env["x.door"].browse(2)[0].is_watched).toBe(true);
    expect(".o_record_selected").toHaveCount(0);
    expect(".o_selection_box").toHaveCount(0);
});

const yard = [["place", "=", "Yard"]];

/** What each file that is downloaded is asked to hold. */
function followExports() {
    onRpc("/web/export/formats", () => [{tag: "csv", label: "CSV"}]);
    onRpc("/web/export/get_fields", () => [
        {id: "name", string: "Name", field_type: "char", value: "name", params: {}},
    ]);
    onRpc("has_group", () => true);
    patchWithCleanup(download, {
        _download: ({data}) => {
            const {ids, domain} = JSON.parse(data.data);
            expect.step({ids, domain});
        },
    });
}

/** The records Delete and Archive are done with. */
function followDeleteAndArchive() {
    for (const method of ["web_unlink", "action_archive"]) {
        onRpc("x.door", method, ({args}) => expect.step([method, ...args[0]]));
    }
}

const confirmButton = {Delete: ".modal .btn-danger", Archive: ".modal .btn-primary"};

/** All doors of the search are chosen; one more comes while the question is open. */
async function chooseAllAndDo(type, action) {
    const notify = mockBusService();
    followDeleteAndArchive();
    const arch = screens[type].arch.replace("js_class", `limit="1" js_class`);
    await mountView({type, resModel: "x.door", arch, ...withMenu});
    await tick(type, "Entrance");
    await contains(".o_select_domain").click();
    expect(".o_selection_box").toHaveText(/All 2/);
    await chooseInMenu(action);
    await showThirdDoor(notify);
    expect(".o_selection_box").toHaveText(/All 3/);
    await contains(confirmButton[action]).click();
    await draw();
    expect(screens[type].record).toHaveCount(0);
}

/** A door is ticked; the screen refreshes behind the question, then the connection is lost. */
async function doWithoutConnection(type, action) {
    const notify = mockBusService();
    let isDown = false;
    const answer = () => (isDown ? new Response("Bad Gateway", {status: 502}) : undefined);
    onRpc("/web/dataset/call_kw/x.door/*", answer);
    onRpc("/web/webclient/version_info", () => answer() || {}, {pure: true});
    followDeleteAndArchive();
    await mountView({type, resModel: "x.door", arch: screens[type].arch, ...withMenu});
    await tick(type, "Garage");
    await chooseInMenu(action);
    await showThirdDoor(notify);
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(selected[type]).toHaveCount(1);
    isDown = true;
    await contains(confirmButton[action]).click();
    await draw();
    expect(`${screens[type].record}:contains(Garage)`).toHaveCount(1); // waits to be done
    expect(selected[type]).toHaveCount(0);
    expect(".o_selection_box").toHaveCount(0);
}

/** Unselect All, with or without refreshes around it, then a range (Shift). */
async function rangeAfterUnselectAll(type, {before = false, after = false}) {
    const notify = mockBusService();
    await mountView({type, resModel: "x.door", arch: screens[type].arch});
    await showThirdDoor(notify);
    await tick(type, "Entrance");
    if (before) {
        await changeAndRefresh(notify, 2, {name: "Back door"});
    }
    await contains(".o_unselect_all").click();
    if (after) {
        await changeAndRefresh(notify, 2, {name: "Side door"});
    }
    expect(selected[type]).toHaveCount(0);
    await tick(type, "Roof", {isRange: true});
    expect(selected[type]).toHaveCount(3);
}

for (const [type, {arch}] of Object.entries(screens)) {
    test(`an action on a ${type} that refreshed gets the records that are ticked`, async () => {
        const notify = mockBusService();
        followActions();
        onRpc("x.door", "web_unlink", ({args}) => expect.step(["deleted", ...args[0]]));
        await mountView({type, resModel: "x.door", arch, ...withMenu});
        await tick(type, "Garage");
        await showThirdDoor(notify);
        await changeAndRefresh(notify, 1, {name: "Front door"});
        await chooseInMenu("Lock");
        expect.verifySteps([[2]]);
        await draw(); // core has read again and forgotten the tick

        await tick(type, "Garage");
        await changeAndRefresh(notify, 1, {name: "Entrance"});
        await chooseInMenu("Delete");
        await contains(".modal .btn-danger").click();
        await draw();
        expect.verifySteps([["deleted", 2]]);
        expect(screens[type].record).toHaveCount(2);
    });

    test(`all records chosen on a ${type}: an action gets as many as the box says`, async () => {
        const notify = mockBusService();
        followActions();
        onRpc("x.door", "search_count", () => expect.step("count")); // never needed
        const onePage = arch.replace("js_class", `limit="1" js_class`);
        await mountView({type, resModel: "x.door", arch: onePage, ...withMenu});
        await tick(type, "Entrance");
        await contains(".o_select_domain").click();
        await showThirdDoor(notify);
        expect(screens[type].record).toHaveCount(1);
        expect(".o_selection_box").toHaveText(/All 3/);
        expect(".o_select_domain").toHaveCount(0);
        await chooseInMenu("Lock");
        expect.verifySteps([[1, 2, 3]]);
    });

    test(`what a ${type} asks about is done with the records ticked then`, async () => {
        // While the question is open, a ticked door leaves the search.
        const notify = mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].create({name: "Roof", place: "Yard"});
        onRpc("x.door", "web_unlink", ({args}) => expect.step(["deleted", ...args[0]]));
        await mountView({
            type,
            resModel: "x.door",
            arch,
            domain: [["place", "=", "Yard"]],
            ...withMenu,
        });
        await tick(type, "Garage");
        await chooseInMenu("Delete");
        await changeAndRefresh(notify, 2, {place: "House"});
        expect(`${screens[type].record}:contains(Garage)`).toHaveCount(0);
        await contains(".modal .btn-danger").click();
        await draw();
        expect.verifySteps([["deleted", 2]]);
        expect(`${screens[type].record}:contains(Roof)`).toHaveCount(1);
    });

    test(`the file exported from a ${type} has the records ticked when it was asked for`, async () => {
        const notify = mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].create({name: "Roof", place: "Yard"});
        followExports();
        await mountView({
            type,
            resModel: "x.door",
            arch,
            domain: [["place", "=", "Yard"]],
            ...withMenu,
        });
        await tick(type, "Garage");
        await chooseInMenu("Export");
        await draw();
        await changeAndRefresh(notify, 2, {place: "House"});
        await contains(".o_select_button").click();
        await draw();
        expect.verifySteps([{ids: [2], domain: yard}]);
    });

    test(`Archive on a ${type} is done with the records ticked when it was asked for`, async () => {
        const notify = mockBusService();
        followDeleteAndArchive();
        await mountView({type, resModel: "x.door", arch, domain: yard, ...withMenu});
        await showThirdDoor(notify);
        await tick(type, "Garage");
        await chooseInMenu("Archive");
        await changeAndRefresh(notify, 2, {place: "House"});
        expect(`${screens[type].record}:contains(Garage)`).toHaveCount(0);
        await contains(".modal .btn-primary").click();
        await draw();
        expect.verifySteps([["action_archive", 2]]);
    });

    test(`all records chosen on a ${type}: Delete takes also the one that came behind the question`, async () => {
        await chooseAllAndDo(type, "Delete");
        expect.verifySteps([["web_unlink", 1, 2, 3]]);
    });

    test(`all records chosen on a ${type}: Archive takes also the one that came behind the question`, async () => {
        await chooseAllAndDo(type, "Archive");
        expect.verifySteps([["action_archive", 1, 2, 3]]);
    });

    test(`all records chosen on a ${type}: the file has also the one that came behind the dialog`, async () => {
        const notify = mockBusService();
        followExports();
        const onePage = arch.replace("js_class", `limit="1" js_class`);
        const {env} = await makeMockServer();
        env["x.door"].create({name: "Shed", place: "Yard"});
        await mountView({
            type,
            resModel: "x.door",
            arch: onePage,
            domain: yard,
            ...withMenu,
        });
        await tick(type, "Garage");
        await contains(".o_select_domain").click();
        await chooseInMenu("Export");
        await draw();
        await showThirdDoor(notify);
        expect(".o_selection_box").toHaveText(/All 3/);
        await contains(".o_select_button").click();
        await draw();
        expect.verifySteps([{ids: false, domain: yard}]); // whatever the search finds now
    });

    test(`Delete on a ${type} that lost the connection after a refresh leaves nothing ticked`, async () => {
        await doWithoutConnection(type, "Delete");
    });

    test(`Archive on a ${type} that lost the connection after a refresh leaves nothing ticked`, async () => {
        await doWithoutConnection(type, "Archive");
    });

    test(`the whole ${type} is exported once, with what the search finds now`, async () => {
        const notify = mockBusService();
        followExports();
        await mountView({type, resModel: "x.door", arch, domain: yard, ...withMenu});
        const exportAll = async () => {
            await contains(".o_cp_action_menus .dropdown-toggle").click();
            await contains(".o_export_all_menu").click();
            await draw();
        };
        await showThirdDoor(notify);
        await exportAll(); // nothing was ever ticked
        expect.verifySteps([{ids: false, domain: yard}]);

        await tick(type, "Garage");
        await chooseInMenu("Export");
        await draw();
        await contains(".modal .o_form_button_cancel").click();
        await contains(".o_unselect_all").click();
        await changeAndRefresh(notify, 2, {name: "Back door"});
        await exportAll();
        expect.verifySteps([{ids: false, domain: yard}]);
    });

    test(`a ${type} left open does not hold the records of every refresh`, async () => {
        const notify = mockBusService();
        const roots = [];
        patchWithCleanup(RelationalModel.prototype, {
            _createRoot() {
                const root = super._createRoot(...arguments);
                roots.push(toRaw(root));
                return root;
            },
        });
        // A WeakMap holds a value for as long as its key is held.
        const links = [];
        patchWithCleanup(WeakMap.prototype, {
            set(key, value) {
                links.push([this, key]);
                return super.set(key, value);
            },
        });
        await mountView({type, resModel: "x.door", arch});
        await tick(type, "Entrance");
        const first = toRaw(roots.at(-1).records[0]);
        for (const name of ["Back door", "Side door", "Garage", "Gate"]) {
            await changeAndRefresh(notify, 2, {name});
        }
        const readAgain = roots
            .slice(roots.length - 4)
            .map((root) => toRaw(root.records[0]));
        expect(new Set([first, ...readAgain]).size).toBe(5);

        // The view holds the record that was clicked, and its model.
        const held = new Set([first, toRaw(first.model)]);
        for (const object of held) {
            for (const [map, key] of links) {
                if (toRaw(key) === object) {
                    const value = map.get(key);
                    const isPlain =
                        value && Object.getPrototypeOf(value) === Object.prototype;
                    for (const next of [value, ...(isPlain ? Object.values(value) : [])]) {
                        if (next && typeof next === "object") {
                            held.add(toRaw(next));
                        }
                    }
                }
            }
        }
        expect(readAgain.slice(0, -1).filter((record) => held.has(record))).toHaveLength(0);
    });

    test(`a range on a ${type} after a search ticks only the new one`, async () => {
        mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].write([1, 2], {state: "open"});
        env["x.door"].create({name: "Roof", state: "open"});
        await mountView({
            type,
            resModel: "x.door",
            arch,
            searchViewArch: pagesOfGroups.searchViewArch,
        });
        await tick(type, "Entrance");
        await contains(inPanel("Open")).click();
        await draw();
        expect(selected[type]).toHaveCount(0);
        await tick(type, "Roof", {isRange: true});
        expect(selected[type]).toHaveCount(1);
        expect(`${selected[type]}:contains(Roof)`).toHaveCount(1);
    });

    test(`a range on a ${type} after Unselect All begins at the last one clicked, as in core`, async () => {
        await rangeAfterUnselectAll(type, {});
    });

    test(`a range on a ${type} after a refresh and Unselect All begins at the last one clicked`, async () => {
        await rangeAfterUnselectAll(type, {before: true});
    });

    test(`a range on a ${type} after Unselect All and a refresh begins at the last one clicked`, async () => {
        await rangeAfterUnselectAll(type, {after: true});
    });

    test(`a range on a ${type} that did not refresh begins where core begins it`, async () => {
        mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].create({name: "Roof"});
        await mountView({type, resModel: "x.door", arch});
        await tick(type, "Entrance");
        await tick(type, "Entrance"); // not ticked any more, and still the last one
        expect(selected[type]).toHaveCount(0);
        await tick(type, "Roof", {isRange: true});
        expect(selected[type]).toHaveCount(3);
    });

    test(`a range on a ${type} begins at the last one ticked also after two refreshes`, async () => {
        const notify = mockBusService();
        await mountView({type, resModel: "x.door", arch});
        await showThirdDoor(notify);
        await tick(type, "Entrance");
        await changeAndRefresh(notify, 2, {name: "Back door"});
        await changeAndRefresh(notify, 2, {name: "Garage"});
        await tick(type, "Roof", {isRange: true});
        expect(selected[type]).toHaveCount(3);
    });

    test(`a range on a ${type} with several ticked begins at the one ticked last`, async () => {
        const notify = mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].create([{name: "Roof"}, {name: "Shed"}]);
        await mountView({type, resModel: "x.door", arch});
        await tick(type, "Shed");
        await tick(type, "Entrance");
        await changeAndRefresh(notify, 3, {name: "Attic"});
        await tick(type, "Garage", {isRange: true});
        expect(selected[type]).toHaveCount(3);
        expect(`${selected[type]}:contains(Attic)`).toHaveCount(0);
    });

    test(`a ${type} that does not use the module ticks as core does`, async () => {
        const notify = mockBusService();
        const {env} = await makeMockServer();
        env["x.door"].write([1, 2], {state: "open"});
        await mountView({
            type,
            resModel: "x.door",
            arch: arch.replace(/js_class="\w+"/, ""),
            searchViewArch: pagesOfGroups.searchViewArch,
        });
        await tick(type, "Garage");
        await changeAndRefresh(notify, 2, {name: "Back door"});
        expect(`${selected[type]}:contains(Garage)`).toHaveCount(1); // nothing is read

        await contains(inPanel("Open")).click();
        await draw();
        expect(`${screens[type].record}:contains(Back door)`).toHaveCount(1);
        expect(selected[type]).toHaveCount(0);
        expect(".o_selection_box").toHaveCount(0);

        await tick(type, "Entrance");
        expect(".o_selection_box").toHaveText(/^1/);
        await contains(".o_unselect_all").click();
        expect(selected[type]).toHaveCount(0);
        expect(".o_selection_box").toHaveCount(0);
    });
}

test("the box of a screen that does not use the module stays the one of core", async () => {
    // It reads the records it was opened with. Given to every screen, ours would
    // stop the box of Documents (Enterprise), which defines `root` too.
    const root = (count) => ({selection: [{}], records: [{}], count});
    class Parent extends Component {
        static components = {SelectionBox};
        static template = xml`<SelectionBox root="this.state.root"/>`;
        setup() {
            this.state = proxy({root: {...root(2), isDomainSelected: true}});
        }
    }
    const parent = await mountWithCleanup(Parent);
    expect(".o_selection_box").toHaveText(/2/);
    parent.state.root = {...root(5), isDomainSelected: true};
    await animationFrame();
    expect(".o_selection_box").toHaveText(/2/);
});

test("a range after another page was opened ticks only the new row", async () => {
    mockBusService();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Roof"});
    await mountView({
        ...onePerPage,
        arch: onePerPage.arch.replace(`limit="1"`, `limit="2"`),
    });
    await tick("list", "Entrance");
    await contains(".o_pager_next").click();
    await contains(".o_pager_previous").click();
    expect(ticked).toHaveCount(0);
    await tick("list", "Garage", {isRange: true});
    expect(ticked).toHaveCount(1);
    expect(`${ticked}:contains(Garage)`).toHaveCount(1);
});

test("a door in two zones ticked in a list is ticked only there, and begins a range", async () => {
    const notify = mockBusService();
    await makeZones();
    await mountView({...byName, groupBy: ["zones"]});
    await contains(".o_group_header:contains(First)").click();
    await contains(".o_group_header:contains(Second)").click();
    // First: Entrance, Garage; Second: Entrance, Roof
    await contains(`.o_data_row:eq(2) .o_list_record_selector input`).click();
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_data_row:contains(Front door)").toHaveCount(2);
    expect(ticked).toHaveCount(1);
    expect(".o_data_row:eq(2)").toHaveClass("o_data_row_selected");

    await tick("list", "Roof", {isRange: true});
    expect(ticked).toHaveCount(2);
    expect(".o_data_row:eq(3)").toHaveClass("o_data_row_selected");
});

test("a door ticked in a group inside a group is ticked only there", async () => {
    const notify = mockBusService();
    await makeZones();
    await mountView({...byName, groupBy: ["zones", "place"]});
    await contains(".o_group_header:contains(Second)").click();
    await contains(".o_group_header:contains(First)").click();
    await contains(".o_group_header:contains(House):eq(0)").click();
    await contains(".o_group_header:contains(House):eq(1)").click();
    expect(".o_data_row:contains(Entrance)").toHaveCount(2);
    await contains(`.o_data_row:eq(1) .o_list_record_selector input`).click();
    await changeAndRefresh(notify, 1, {name: "Front door"});
    expect(".o_data_row:contains(Front door)").toHaveCount(2);
    expect(ticked).toHaveCount(1);
    expect(".o_data_row:eq(1)").toHaveClass("o_data_row_selected");
});

test("an open form that uses the hook shows a change made by somebody else", async () => {
    // One record has nothing to tick.
    class FormRefreshController extends formView.Controller {
        setup() {
            super.setup();
            useBusRefresh({resModel: this.props.resModel, model: this.model});
        }
    }
    registry
        .category("views")
        .add("x_form_refresh", {...formView, Controller: FormRefreshController});
    const notify = mockBusService();
    await mountView({
        type: "form",
        resModel: "x.door",
        resId: 2,
        arch: `<form js_class="x_form_refresh"><field name="name"/></form>`,
    });
    await changeAndRefresh(notify, 2, {name: "Back door"});
    expect("[name=name] input").toHaveValue("Back door");
});

for (const action of ["Delete", "Export"]) {
    test(`${action} asked for while the rows are being sorted takes the ticked one`, async () => {
        mockBusService();
        followDeleteAndArchive();
        followExports();
        await mountView({
            type: "list",
            resModel: "x.door",
            arch: screens.list.arch,
            domain: yard,
            ...withMenu,
        });
        await tick("list", "Garage");
        const answer = holdNextAnswer();
        await contains("th[data-name=name]").click();
        await chooseInMenu(action);
        await draw();
        answer(); // core puts new rows in the same list, with nothing ticked
        await draw();
        expect(ticked).toHaveCount(0);
        await contains(action === "Delete" ? confirmButton.Delete : ".o_select_button").click();
        await draw();
        expect.verifySteps([
            action === "Delete" ? ["web_unlink", 2] : {ids: [2], domain: yard},
        ]);
    });
}

test("Delete in the menu of a card takes that card, not the ticked one", async () => {
    const notify = mockBusService();
    followDeleteAndArchive();
    await mountView({
        ...board,
        arch: `
            <kanban js_class="kanban_refresh_view">
                <templates>
                    <t t-name="menu"><a role="menuitem" type="delete" class="dropdown-item">Delete</a></t>
                    <t t-name="card"><field name="name"/></t>
                </templates>
            </kanban>`,
    });
    await tick("kanban", "Garage");
    await toggleKanbanRecordDropdown(0);
    await contains(".o-dropdown--menu .dropdown-item:contains(Delete)").click();
    await changeAndRefresh(notify, 1, {name: "Front door"});
    await contains(confirmButton.Delete).click();
    await draw();
    expect.verifySteps([["web_unlink", 1]]);
    expect(".o_kanban_record:contains(Garage)").toHaveCount(1);
});

test("Delete in a list with groups is done with the row ticked when it was asked for", async () => {
    const notify = mockBusService();
    followDeleteAndArchive();
    const {env} = await makeMockServer();
    env["x.door"].create({name: "Roof", place: "Yard"});
    await mountView({...byName, groupBy: ["place"], domain: yard, ...withMenu});
    await contains(".o_group_header:contains(Yard)").click();
    await tick("list", "Garage");
    await chooseInMenu("Delete");
    await changeAndRefresh(notify, 2, {place: "House"});
    expect(".o_data_row:contains(Garage)").toHaveCount(0);
    expect(".o_data_row:contains(Roof)").toHaveCount(1);
    await contains(confirmButton.Delete).click();
    await draw();
    expect.verifySteps([["web_unlink", 2]]);
});
