/** @odoo-module **/

import {expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame} from "@odoo/hoot-mock";
import {KeepLast} from "@web/core/utils/concurrency";
import {Component, proxy, t, useProps, xml} from "@odoo/owl";
import {
    mountWithCleanup,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import {user} from "@web/core/user";
import {mockBusService} from "./bus_service_mock";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

class FakeModel {
    constructor() {
        this.loadCount = 0;
        this.root = {records: [{resId: 11}, {resId: 12}]};
    }
    async load() {
        this.loadCount += 1;
        expect.step("load");
    }
}

class HostComponent extends Component {
    static template = xml`<div class="host"/>`;
    props = useProps({
        resModel: t.string(),
        model: t.object(),
        reloadOnAnyChange: t.boolean().optional(),
        minInterval: t.number().optional(),
        reload: t.any().optional(),
    });
    setup() {
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.props.model,
            reloadOnAnyChange: this.props.reloadOnAnyChange,
            minInterval: this.props.minInterval,
            reload: this.props.reload,
        });
    }
}

test("record_changed triggers reload only when visible id matches", async () => {
    const sendNotice = mockBusService();
    const model = new FakeModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [99],
    });
    expect(model.loadCount).toBe(0);

    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await expect.waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});

test("record_changed reloads when any of the changed records is visible", async () => {
    const sendNotice = mockBusService();
    const model = new FakeModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    // One write on several records is one notice; the visible one is not first.
    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [99, 12],
    });
    await expect.waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);

    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [98, 99],
    });
    await animationFrame();
    expect(model.loadCount).toBe(1);
});

test("record_created skips when payload company_id differs", async () => {
    const sendNotice = mockBusService();
    const model = new FakeModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    sendNotice("polimex.hr.rfid.card.record_created", {
        company_id: 99999,
    });
    expect(model.loadCount).toBe(0);
});

test("record_created honours the multi-company list of a shared record", async () => {
    const sendNotice = mockBusService();
    patchWithCleanup(user, {activeCompanies: [{id: 3}, {id: 7}]});
    const model = new FakeModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    // The record concerns other companies only -> no reload.
    sendNotice("polimex.hr.rfid.card.record_created", {
        company_id: 5,
        company_ids: [5, 6],
    });
    expect(model.loadCount).toBe(0);

    // Shared with one of the active companies -> reload, even though the legacy
    // single company_id points elsewhere.
    sendNotice("polimex.hr.rfid.card.record_created", {
        company_id: 5,
        company_ids: [5, 7],
    });
    await expect.waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});

test("a notice during a filtered load waits for it, then reloads with the filter", async () => {
    // The user turns a filter on; the list loads with the new domain. A notice
    // that arrives meanwhile must not start a reload of its own on the old
    // configuration (it would be the LAST load and win - the unfiltered list
    // under the filter): it waits, then reloads what the user asked for.
    const sendNotice = mockBusService();
    const model = new FakeModel();
    const searching = Promise.withResolvers();
    model.load = async function (params = {}) {
        this.loadCount += 1;
        if (params.domain) {
            expect.step("load with the filter");
            await searching.promise;
            this.domain = params.domain;
        } else {
            expect.step(`reload on ${JSON.stringify(this.domain || [])}`);
        }
    };
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    const filtered = model.load({domain: [["active", "=", true]]});
    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    await expect.waitForSteps(["load with the filter"]);

    searching.resolve();
    await filtered;
    await expect.waitForSteps([`reload on ${JSON.stringify([["active", "=", true]])}`]);
});

test("reloadOnAnyChange forces reload regardless of visible ids", async () => {
    const sendNotice = mockBusService();
    const model = new FakeModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.site", model, reloadOnAnyChange: true},
    });

    sendNotice("polimex.hr.rfid.site.record_changed", {
        record_ids: [9999],
    });
    await expect.waitForSteps(["load"]);
    expect(model.loadCount).toBe(1);
});

test("a view with its own reload gets every changed id, visible or not", async () => {
    // A map has no root.records: it decides itself what a number means to it.
    const sendNotice = mockBusService();
    const model = new FakeModel();
    delete model.root;
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model,
            reload: async (recordIds) => expect.step(JSON.stringify(recordIds)),
        },
    });
    const notify = (kind, payload) =>
        sendNotice(`polimex.fleet.vehicle.${kind}`, payload);

    notify("record_changed", {record_ids: [99, 98]});
    await expect.waitForSteps(["[99,98]"]);
    notify("record_created", {record_ids: [100]});
    await expect.waitForSteps(["null"]);
    expect(model.loadCount).toBe(0);
});

test("numbers that arrive during a reload are read together after it", async () => {
    const sendNotice = mockBusService();
    const reading = Promise.withResolvers();
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            reload: async (recordIds) => {
                expect.step(JSON.stringify(recordIds));
                await reading.promise;
            },
        },
    });
    const notify = (...ids) =>
        sendNotice("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await expect.waitForSteps(["[1]"]);
    notify(2, 3);
    notify(3, 4);
    await animationFrame();
    await expect.waitForSteps([]);

    reading.resolve();
    await expect.waitForSteps(["[2,3,4]"]);
});

test("minInterval holds a stream back and does not lose its last change", async () => {
    const sendNotice = mockBusService();
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            minInterval: 5000,
            reload: async (recordIds) => expect.step(JSON.stringify(recordIds)),
        },
    });
    const notify = (...ids) =>
        sendNotice("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await expect.waitForSteps(["[1]"]);
    notify(2);
    await advanceTime(3000);
    notify(3);
    await expect.waitForSteps([]);
    await advanceTime(2000);
    await expect.waitForSteps(["[2,3]"]);

    await advanceTime(20000);
    await expect.waitForSteps([]);
    notify(4);
    await expect.waitForSteps(["[4]"]);
});

test("a view closed while a change is held back is not reloaded", async () => {
    const sendNotice = mockBusService();
    class Parent extends Component {
        static components = {HostComponent};
        static template = xml`<HostComponent t-if="this.state.open" t-props="this.hostProps"/>`;
        setup() {
            this.state = proxy({open: true});
            this.hostProps = {
                resModel: "fleet.vehicle",
                model: new FakeModel(),
                minInterval: 5000,
            };
        }
    }
    const parent = await mountWithCleanup(Parent);
    const notify = () =>
        sendNotice(
            "polimex.fleet.vehicle.record_changed",
            {record_ids: [11]}
        );

    notify();
    await expect.waitForSteps(["load"]);
    notify();
    parent.state.open = false;
    await animationFrame();
    await advanceTime(20000);
    await expect.waitForSteps([]);
});

test("after a reload that failed the next one reads everything", async () => {
    expect.errors(1);
    const sendNotice = mockBusService();
    let broken = true;
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            reload: async (recordIds) => {
                expect.step(JSON.stringify(recordIds));
                if (broken) {
                    broken = false;
                    throw new Error("no connection");
                }
            },
        },
    });
    const notify = (...ids) =>
        sendNotice("polimex.fleet.vehicle.record_changed", {
            record_ids: ids,
        });

    notify(1);
    await expect.waitForSteps(["[1]"]);
    await animationFrame();
    expect.verifyErrors(["no connection"]);
    notify(2);
    await expect.waitForSteps(["null"]);
    notify(3);
    await expect.waitForSteps(["[3]"]);
});

/**
 * Loads as the models of core do (RelationalModel, HierarchyModel): of two
 * loads that overlap only the last one lands, the promise of the first never
 * settles.
 */
class KeepLastModel extends FakeModel {
    keepLast = new KeepLast();
    answers = [];
    async load() {
        this.loadCount += 1;
        const answer = Promise.withResolvers();
        this.answers.push(answer);
        await this.keepLast.add(answer.promise);
    }
    async answerAll() {
        this.answers.splice(0).forEach((answer) => answer.resolve());
        await animationFrame();
    }
}

const ownReloads = {
    "the list's reload": () => null,
    "a reload of its own": (model) => () => model.load(),
};
for (const [name, ownReload] of Object.entries(ownReloads)) {
    test(`${name} replaced by a search does not stop the refresh`, async () => {
        const sendNotice = mockBusService();
        const model = new KeepLastModel();
        await mountWithCleanup(HostComponent, {
            props: {resModel: "hr.rfid.card", model, reload: ownReload(model)},
        });
        const notify = () =>
            sendNotice("polimex.hr.rfid.card.record_changed", {
                record_ids: [12],
            });

        notify();
        await animationFrame();
        expect(model.loadCount).toBe(1);
        model.load(); // the user searches before the answer is back
        await animationFrame();
        expect(model.loadCount).toBe(2);
        await model.answerAll();
        expect(model.loadCount).toBe(3); // the replaced reload, once more
        await model.answerAll();
        expect(model.loadCount).toBe(3);

        notify();
        await animationFrame();
        expect(model.loadCount).toBe(4);
        await model.answerAll();
    });
}

test("two quick searches do not stop the refresh", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = () =>
        sendNotice("polimex.hr.rfid.card.record_changed", {
            record_ids: [12],
        });

    model.load();
    model.load();
    notify();
    await animationFrame();
    // The notice waits for the last search, as before.
    expect(model.loadCount).toBe(2);
    await model.answerAll();
    expect(model.loadCount).toBe(3);
    await model.answerAll();

    notify();
    await animationFrame();
    expect(model.loadCount).toBe(4);
    await model.answerAll();
});

test("a reload replaced by another read is repeated after that read", async () => {
    // Counting the records, opening a branch: they go through keepLast as well.
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.site", model, reloadOnAnyChange: true},
    });

    sendNotice("polimex.hr.rfid.site.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    const branch = Promise.withResolvers();
    model.keepLast.add(branch.promise).then(() => expect.step("branch opened"));
    await model.answerAll();
    expect(model.loadCount).toBe(1);

    branch.resolve();
    await expect.waitForSteps(["branch opened"]);
    await animationFrame();
    expect(model.loadCount).toBe(2);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
});

test("a change during the first load is read after it", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    delete model.root;
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load();
    sendNotice("polimex.hr.rfid.card.record_changed", {
        record_ids: [12],
    });
    await animationFrame();
    expect(model.loadCount).toBe(1);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
    await model.answerAll();
});

test("a record that a search brings is read again when it changes meanwhile", async () => {
    // The answer with record 5 is on its way; the screen still holds 11 and 12.
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [id]});

    model.load().then(() => (model.root = {records: [{resId: 5}]}));
    notify(5);
    await model.answerAll();
    expect(model.loadCount).toBe(2);
    await model.answerAll();

    model.load();
    notify(99); // on neither screen
    await model.answerAll();
    expect(model.loadCount).toBe(3);
});

test("after a failed reload a change of another record brings the missed one", async () => {
    expect.errors(1);
    const sendNotice = mockBusService();
    const model = new FakeModel();
    let broken = true;
    model.load = async () => {
        expect.step("load");
        if (broken) {
            broken = false;
            throw new Error("no connection");
        }
    };
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [id]});

    notify(12);
    await expect.waitForSteps(["load"]);
    await animationFrame();
    expect.verifyErrors(["no connection"]);
    notify(99);
    await expect.waitForSteps(["load"]);
    notify(99);
    await animationFrame();
    await expect.waitForSteps([]);
});

test("records read after a first load that failed are shown", async () => {
    const sendNotice = mockBusService();
    const model = new FakeModel();
    let isReady = false;
    model.isReady = () => isReady;
    model.whenReady = {resolve: () => (isReady = true)};
    model.root = {records: []}; // what core puts there before the first answer
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await expect.waitForSteps(["load"]);
    await animationFrame();
    expect(isReady).toBe(true);
});

test("a view closed during a reload does not read again", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    class Parent extends Component {
        static components = {HostComponent};
        static template = xml`<HostComponent t-if="this.state.open" t-props="this.hostProps"/>`;
        setup() {
            this.state = proxy({open: true});
            this.hostProps = {resModel: "fleet.vehicle", model};
        }
    }
    const parent = await mountWithCleanup(Parent);
    const notify = () =>
        sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [11]});

    notify();
    await animationFrame();
    expect(model.loadCount).toBe(1);
    notify();
    parent.state.open = false;
    await animationFrame();
    await model.answerAll();
    expect(model.loadCount).toBe(1);
});
