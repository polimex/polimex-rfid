/** @odoo-module **/

import {describe, expect, test} from "@odoo/hoot";
import {advanceTime, animationFrame, freezeTime} from "@odoo/hoot-mock";
import {ConnectionLostError} from "@web/core/network/rpc";
import {KeepLast, Mutex} from "@web/core/utils/concurrency";
import {Component, proxy, t, useProps, xml} from "@odoo/owl";
import {
    mockOffline,
    mountWithCleanup,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import {browser} from "@web/core/browser/browser";
import {user} from "@web/core/user";
import {mockBusService} from "./bus_service_mock";
import {useBusRefresh} from "@refresh_mixin/js/use_bus_refresh";

describe.current.tags("desktop", "refresh_mixin");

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
        // At once, unless a test is about the waiting itself.
        minInterval: t.number().optional(0),
        reload: t.any().optional(),
        retriesItself: t.boolean().optional(),
    });
    setup() {
        useBusRefresh({
            resModel: this.props.resModel,
            model: this.props.model,
            reloadOnAnyChange: this.props.reloadOnAnyChange,
            minInterval: this.props.minInterval,
            reload: this.props.reload,
            retriesItself: this.props.retriesItself,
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

/**
 * A screen that chose no interval of its own, as the lists and cards do.
 * `random` stands for the part of the spread this screen drew.
 */
async function mountWithDefaults(random) {
    const sendNotice = mockBusService();
    patchWithCleanup(Math, {random: () => random});
    class DefaultsComponent extends HostComponent {
        props = useProps({
            resModel: t.string(),
            model: t.object(),
            minInterval: t.number().optional(),
            reload: t.any().optional(),
        });
    }
    await mountWithCleanup(DefaultsComponent, {
        props: {
            resModel: "hr.rfid.door",
            model: new FakeModel(),
            reload: async (recordIds) => expect.step(JSON.stringify(recordIds)),
        },
    });
    return (...ids) =>
        sendNotice("polimex.hr.rfid.door.record_changed", {record_ids: ids});
}

test("screens that hear the same notice do not all reload at once", async () => {
    const notify = await mountWithDefaults(0.4);
    notify(1);
    await advanceTime(300);
    await expect.waitForSteps([]);
    await advanceTime(200);
    await expect.waitForSteps(["[1]"]);
});

test("a stream of notices reloads a screen no more than once in two seconds", async () => {
    const notify = await mountWithDefaults(0.5);
    freezeTime();
    notify(1);
    await advanceTime(500);
    expect.verifySteps(["[1]"]);

    // A notice every fifth of a second, for almost two seconds.
    for (let id = 2; id < 11; id++) {
        notify(id);
        await advanceTime(200);
    }
    expect.verifySteps([]);
    await advanceTime(600);
    expect.verifySteps([]); // 2400 after the first one started
    await advanceTime(100);
    // 2000 after the first one started, and this screen's own 500.
    expect.verifySteps(["[2,3,4,5,6,7,8,9,10]"]);
});

test("the last change of a stream is shown, also when nothing follows it", async () => {
    const notify = await mountWithDefaults(0);
    notify(1);
    await advanceTime(0);
    await expect.waitForSteps(["[1]"]);
    notify(2);
    await advanceTime(1800);
    await expect.waitForSteps([]);
    await advanceTime(200);
    await expect.waitForSteps(["[2]"]);
    await advanceTime(20000);
    await expect.waitForSteps([]);
});

test("a view that chose its own interval gets nothing added to it", async () => {
    const sendNotice = mockBusService();
    freezeTime();
    patchWithCleanup(Math, {random: () => 0.9});
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            minInterval: 1000,
            reload: async (recordIds) => expect.step(JSON.stringify(recordIds)),
        },
    });
    const notify = (...ids) =>
        sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: ids});

    notify(1);
    await animationFrame();
    expect.verifySteps(["[1]"]);
    notify(2);
    await advanceTime(1000);
    expect.verifySteps(["[2]"]);
});

test("a change that met no connection is read when the server is back", async () => {
    expect.errors(8);
    const sendNotice = mockBusService();
    freezeTime();
    let isDown = true;
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            reload: async (recordIds) => {
                expect.step(JSON.stringify(recordIds));
                if (isDown) {
                    throw new ConnectionLostError("/web/dataset/call_kw");
                }
            },
        },
    });
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [1]});
    await animationFrame();
    expect.verifySteps(["[1]"]);

    // Later and later, but at least once a minute.
    for (const wait of [2000, 4000, 8000, 16000, 32000, 60000]) {
        await advanceTime(wait - 10);
        expect.verifySteps([]);
        await advanceTime(10);
        await animationFrame();
        expect.verifySteps(["[1]"]);
    }
    isDown = false;
    await advanceTime(60000);
    expect.verifySteps(["[1]"]);
    await advanceTime(200000);
    expect.verifySteps([]);

    // The next loss starts from the shortest wait again.
    isDown = true;
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [2]});
    await animationFrame();
    expect.verifySteps(["[2]"]);
    expect.verifyErrors(Array(8).fill(/couldn't be established/));
    isDown = false;
    await advanceTime(2000);
    expect.verifySteps(["[2]"]);
});

test("a change that waited for a search which lost the connection is read later", async () => {
    const setOffline = mockOffline();
    const sendNotice = mockBusService();
    const model = new FakeModel();
    const search = Promise.withResolvers();
    model.load = () => search.promise;
    freezeTime();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "fleet.vehicle", model},
    });
    const searched = model.load().catch(() => expect.step("search failed"));
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [11]});
    await animationFrame();
    model.load = () => {
        expect.step("load");
    };
    await setOffline(true);
    search.reject(new ConnectionLostError("/web/dataset/call_kw"));
    await searched;
    await animationFrame();
    await advanceTime(1000);
    expect.verifySteps(["search failed"]);

    await setOffline(false);
    await advanceTime(2000);
    await animationFrame();
    expect.verifySteps(["load"]);
});

test("a change is read also when another search was shown from the cache meanwhile", async () => {
    const setOffline = mockOffline();
    const sendNotice = mockBusService();
    const model = new FakeModel();
    freezeTime();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "fleet.vehicle", model},
    });
    await setOffline(true);
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [11]});
    await animationFrame();
    model.root = {records: [{resId: 40}]};
    await setOffline(false);
    await advanceTime(2000);
    await animationFrame();
    expect.verifySteps(["load"]);

    // Once read, the usual rule holds again.
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [11]});
    await advanceTime(2000);
    await animationFrame();
    expect.verifySteps([]);
});

test("a notice after the connection is back reads what a cached search left old", async () => {
    const setOffline = mockOffline();
    const sendNotice = mockBusService();
    const model = new FakeModel();
    freezeTime();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "fleet.vehicle", model},
    });
    await setOffline(true);
    await model.load(); // the user searches
    expect.verifySteps(["load"]);
    await setOffline(false);
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [99]});
    await animationFrame();
    expect.verifySteps(["load"]);
});

test("a screen closed before its lost reload is known does not try again", async () => {
    expect.errors(1);
    const sendNotice = mockBusService();
    freezeTime();
    const answer = Promise.withResolvers();
    class Parent extends Component {
        static components = {HostComponent};
        static template = xml`<HostComponent t-if="this.state.open" t-props="this.hostProps"/>`;
        setup() {
            this.state = proxy({open: true});
            this.hostProps = {
                resModel: "fleet.vehicle",
                model: new FakeModel(),
                minInterval: 7000,
                reload: () => {
                    expect.step("reload");
                    return answer.promise;
                },
            };
        }
    }
    const parent = await mountWithCleanup(Parent);
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [1]});
    await animationFrame();
    expect.verifySteps(["reload"]);
    parent.state.open = false;
    await animationFrame();
    patchWithCleanup(browser, {
        setTimeout(callback, delay) {
            if (delay === 7000) {
                expect.step("one more try"); // core has timers of its own
            }
            return super.setTimeout(callback, delay);
        },
    });
    answer.reject(new ConnectionLostError("/web/dataset/call_kw"));
    await animationFrame();
    expect.verifyErrors([/couldn't be established/]);
    expect.verifySteps([]);
});

test("a screen closed while it waits leaves no timer behind", async () => {
    const sendNotice = mockBusService();
    freezeTime();
    patchWithCleanup(Math, {random: () => 0.5});
    const waiting = new Set();
    patchWithCleanup(browser, {
        setTimeout(callback, delay) {
            const timer = super.setTimeout(callback, delay);
            if (delay === 500) {
                waiting.add(timer);
            }
            return timer;
        },
        clearTimeout(timer) {
            waiting.delete(timer);
            return super.clearTimeout(timer);
        },
    });
    class DefaultsHost extends Component {
        static template = xml`<div class="host"/>`;
        setup() {
            useBusRefresh({resModel: "fleet.vehicle", model: new FakeModel()});
        }
    }
    class Parent extends Component {
        static components = {DefaultsHost};
        static template = xml`<DefaultsHost t-if="this.state.open"/>`;
        setup() {
            this.state = proxy({open: true});
        }
    }
    const parent = await mountWithCleanup(Parent);
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [11]});
    expect(waiting.size).toBe(1);
    parent.state.open = false;
    await animationFrame();
    expect(waiting.size).toBe(0);
    await advanceTime(20000);
    expect.verifySteps([]);
});

test("a change of a record the first load did not bring reads nothing", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    let isReady = false;
    model.isReady = () => isReady;
    model.whenReady = {resolve: () => (isReady = true)};
    model.root = {records: []};
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    model.load().then(() => {
        model.root = {records: [{resId: 11}]};
        model.whenReady.resolve();
    });
    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [99]});
    await model.answerAll();
    expect(model.loadCount).toBe(1);
});

test("a reload replaced by a search that hides the record is not repeated", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await animationFrame();
    model.load().then(() => (model.root = {records: [{resId: 5}]}));
    await model.answerAll();
    expect(model.loadCount).toBe(2);
});

test("a page turned after the reload is on the screen does not repeat it", async () => {
    // Core still finishes the load: a board reads its progress bars then.
    const sendNotice = mockBusService();
    const finished = Promise.withResolvers();
    class RecordsModel extends KeepLastModel {
        mutex = new Mutex();
        _getNextConfig = () => ({});
        _updateConfig() {}
        async load() {
            await super.load();
            this.root = {records: [{resId: 11}, {resId: 12}]};
            await finished.promise;
        }
    }
    const model = new RecordsModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await animationFrame();
    await model.answerAll();
    await model.mutex.exec(() => model._updateConfig());
    finished.resolve();
    await animationFrame();
    expect(model.loadCount).toBe(1);
});

test("a row opened while the reload waits is not lost, then it is read at once", async () => {
    const sendNotice = mockBusService();
    patchWithCleanup(Math, {random: () => 0.5});
    const model = new FakeModel();
    model.mutex = new Mutex();
    const screen = proxy({drawn: 1});
    class ListComponent extends Component {
        static template = xml`<div class="host" t-out="this.screen.drawn"/>`;
        setup() {
            this.screen = screen;
            useBusRefresh({resModel: "hr.rfid.card", model});
        }
    }
    await mountWithCleanup(ListComponent);
    const saving = Promise.withResolvers();
    model.mutex.exec(() => saving.promise);
    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await advanceTime(500);
    model.root.editedRecord = model.root.records[0];
    saving.resolve();
    await advanceTime(5000);
    expect.verifySteps([]);

    model.root.editedRecord = null;
    screen.drawn++;
    await animationFrame();
    await animationFrame();
    expect.verifySteps(["load"]);
});

test("a branch opened while a view reloads in its own way does not stop it", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    model.mutex = new Mutex();
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "hr.rfid.card",
            model,
            reload: (recordIds) => {
                expect.step(JSON.stringify(recordIds));
                return model.load();
            },
        },
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await expect.waitForSteps(["[12]"]);
    await model.mutex.exec(() => {});
    await model.answerAll();
    await animationFrame();
    expect.verifySteps([]);
});

test("a view with its own reload gets the same ids after a replaced one", async () => {
    const sendNotice = mockBusService();
    const model = new KeepLastModel();
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "hr.rfid.card",
            model,
            reload: (recordIds) => {
                expect.step(JSON.stringify(recordIds));
                return model.load();
            },
        },
    });

    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [12]});
    await expect.waitForSteps(["[12]"]);
    model.load();
    await model.answerAll();
    await expect.waitForSteps(["[12]"]);
    await model.answerAll();
});

test("a view that tries again by itself is not read twice", async () => {
    expect.errors(1);
    const sendNotice = mockBusService();
    await mountWithCleanup(HostComponent, {
        props: {
            resModel: "fleet.vehicle",
            model: new FakeModel(),
            retriesItself: true,
            reload: async () => {
                expect.step("reload");
                throw new ConnectionLostError("/web/dataset/call_kw");
            },
        },
    });
    sendNotice("polimex.fleet.vehicle.record_changed", {record_ids: [1]});
    await expect.waitForSteps(["reload"]);
    await advanceTime(120000);
    expect.verifySteps([]);
    expect.verifyErrors([/couldn't be established/]);
});

/** Answers its first load from what core kept, as RelationalModel does. */
class CachedModel extends FakeModel {
    isOpened = false;
    _getCacheParams() {
        const noCache = this.isOpened;
        this.isOpened = true;
        return {noCache, callback: async () => expect.step("server answered")};
    }
    async load() {
        const params = this._getCacheParams();
        if (params.noCache) {
            params.callback();
        } else {
            this.serverAnswers = params.callback;
        }
        await super.load();
    }
}

test("a list opened from the cache is read again until the server has answered", async () => {
    const sendNotice = mockBusService();
    const model = new CachedModel();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });
    const notify = (id) =>
        sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [id]});

    await model.load();
    await expect.waitForSteps(["load"]);
    notify(5); // new since the last visit
    await expect.waitForSteps(["server answered", "load"]);
    notify(5); // that was the answer of the server
    await animationFrame();
    expect.verifySteps([]);

    model.isOpened = false;
    await model.load();
    await model.serverAnswers();
    expect.verifySteps(["load", "server answered"]);
    notify(5);
    await animationFrame();
    expect.verifySteps([]);
});

test("a search that failed on a list from the server does not make it read all", async () => {
    const sendNotice = mockBusService();
    const model = new CachedModel();
    let isBroken = false;
    const loadCached = model.load;
    model.load = async function () {
        if (isBroken) {
            this._getCacheParams();
            throw new Error("no answer");
        }
        await loadCached.call(this);
    };
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    await model.load();
    await model.serverAnswers();
    isBroken = true;
    await model.load().catch((error) => expect.step(error.message));
    isBroken = false;
    expect.verifySteps(["load", "server answered", "no answer"]);
    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [5]});
    await animationFrame();
    expect.verifySteps([]);
});

test("a list from the cache whose search failed is still read again", async () => {
    const sendNotice = mockBusService();
    const model = new CachedModel();
    let isBroken = false;
    const loadCached = model.load;
    model.load = async function () {
        if (isBroken) {
            isBroken = false;
            throw new Error("no answer");
        }
        await loadCached.call(this);
    };
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    await model.load();
    isBroken = true;
    await model.load().catch((error) => expect.step(error.message));
    expect.verifySteps(["load", "no answer"]);
    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [5]});
    await expect.waitForSteps(["server answered", "load"]);
});

test("a list from the cache that lost the connection is read when it is back", async () => {
    expect.errors(1);
    const sendNotice = mockBusService();
    const model = new CachedModel();
    let isLost = false;
    const loadCached = model.load;
    model.load = async function () {
        if (isLost) {
            isLost = false;
            expect.step("lost");
            throw new ConnectionLostError("/web/dataset/call_kw");
        }
        await loadCached.call(this);
    };
    freezeTime();
    await mountWithCleanup(HostComponent, {
        props: {resModel: "hr.rfid.card", model},
    });

    await model.load();
    expect.verifySteps(["load"]);
    isLost = true;
    sendNotice("polimex.hr.rfid.card.record_changed", {record_ids: [5]});
    await animationFrame();
    expect.verifySteps(["lost"]);
    await advanceTime(2000);
    expect.verifySteps(["server answered", "load"]);
    expect.verifyErrors([/couldn't be established/]);
});
