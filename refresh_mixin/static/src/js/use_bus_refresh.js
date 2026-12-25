/** @odoo-module **/

import {onWillDestroy, status, useComponent} from "@odoo/owl";
import {browser} from "@web/core/browser/browser";
import {patch} from "@web/core/utils/patch";
import {Deferred} from "@web/core/utils/concurrency";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

const DEFAULT_INTERVAL = 2000;
const DEFAULT_SPREAD = 1000;

/**
 * Subscribe a view controller to the `polimex.<resModel>` bus channel and reload
 * its model when records change or are created. Returns nothing — meant to be
 * called from a controller `setup()`.
 *
 * Behaviour:
 *  - record_changed: reload only when one of the visible records is affected
 *    (or always, when `reloadOnAnyChange` is true — for hierarchy where
 *    visible-id matching is unreliable across the tree).
 *  - record_created: reload when one of the active companies is in the payload.
 *
 * Concurrent notifications are serialized: a burst of bus events triggers at
 * most one extra reload after the current one completes.
 *
 * Options for a view that is not a list of records (a map, a dashboard):
 *  - minInterval: milliseconds between the starts of two reloads. What arrives
 *    earlier is held back and reloaded once, when the time is up. Without it a
 *    screen waits DEFAULT_INTERVAL between two reloads, and before each one up
 *    to DEFAULT_SPREAD more, different for every screen: all of them hear the
 *    same notice at once and must not all ask the server at once.
 *  - reload(recordIds): called instead of `model.load()` with the ids of all
 *    records changed since the last call, visible or not. `null` means "read
 *    everything": a record was created, or the previous reload failed. Its
 *    promise must settle; when it loads the model, it starts that load at once
 *    (before any await), so a search that replaces the load is noticed.
 */
export function useBusRefresh({
    resModel,
    model,
    reloadOnAnyChange = false,
    minInterval,
    reload = null,
}) {
    const interval = minInterval ?? DEFAULT_INTERVAL;
    // Who chose an interval decided how often: nothing is added to it.
    const spread = minInterval === undefined ? DEFAULT_SPREAD : 0;
    const component = useComponent();
    const busService = useService("bus_service");
    const channelName = `polimex.${resModel}`;

    // What the notices asked for and no reload has started on yet.
    let wanted = null;
    let running = false;
    let holdBack = null;
    let spreadIsOver = false;
    let previousFailed = false;

    const isAlive = () => status(component) !== "destroyed";

    // The last read of the model, not only ours. The search loads it with a new
    // domain, and core runs only the LAST read started (keepLast) while it
    // takes the new configuration only once the data is back
    // (RelationalModel.load). A reload started in between runs on the old
    // configuration and wins: the unfiltered list under an active filter.
    // The promise of a read that a newer one replaced never settles, so a read
    // is over when it lands OR when the next one starts.
    let lastRead = null;
    const startRead = (isLoad) => {
        lastRead?.replaced.resolve(true);
        lastRead = {isLoad, landed: null, replaced: new Deferred()};
        return lastRead;
    };
    const unpatches = [
        patch(model, {
            load(...args) {
                const read = startRead(true);
                read.landed = super.load(...args);
                return read.landed;
            },
        }),
    ];
    if (model.keepLast) {
        // Counting the records or opening a branch of a hierarchy also
        // replaces the read before it.
        unpatches.push(
            patch(model.keepLast, {
                add(promise) {
                    const landed = super.add(promise);
                    if (lastRead?.isLoad) {
                        lastRead.isLoad = false; // the data of that load
                    } else {
                        startRead(false).landed = landed;
                    }
                    return landed;
                },
            })
        );
    }

    const isReplaced = ({replaced}, reloaded) =>
        Promise.race([Promise.resolve(reloaded).then(() => false), replaced]);

    const runAfter = (delay) => {
        holdBack = browser.setTimeout(() => {
            holdBack = null;
            run();
        }, delay);
    };

    const run = async () => {
        if (running || holdBack || !wanted) {
            return;
        }
        if (spread && !spreadIsOver) {
            spreadIsOver = true;
            runAfter(Math.random() * spread);
            return;
        }
        spreadIsOver = false;
        running = true;
        try {
            // Whatever is already on its way lands first, so the reload
            // starts from what the user asked for last.
            for (let read = null; read !== lastRead; ) {
                read = lastRead;
                await Promise.allSettled([Promise.race([read.landed, read.replaced])]);
            }
            if (!isAlive()) {
                return;
            }
            const recordIds =
                wanted.everything || previousFailed ? null : [...wanted.ids];
            wanted = null;
            if (interval) {
                runAfter(interval);
            }
            previousFailed = true;
            const before = lastRead;
            const reloaded = reload ? reload(recordIds) : model.load();
            if (lastRead === before) {
                await reloaded;
            } else if (await isReplaced(lastRead, reloaded)) {
                // Its data never came: once more, after the read that won.
                request(recordIds);
            }
            previousFailed = false;
        } finally {
            running = false;
            if (isAlive()) {
                run();
            }
        }
    };

    /** @param {number[]|null} recordIds null: read everything */
    const request = (recordIds) => {
        wanted ??= {everything: false, ids: new Set()};
        if (recordIds) {
            recordIds.forEach((id) => wanted.ids.add(id));
        } else {
            wanted.everything = true;
        }
        run();
    };

    const onRecordUpdate = (payload) => {
        if (!isAlive()) {
            return;
        }
        const changedIds = payload.record_ids || [];
        if (!reload && !reloadOnAnyChange) {
            // One write on several records is one notice.
            // Nothing is shown yet during the first load: read after it.
            const shown = model.root?.records;
            if (shown && !shown.some((r) => changedIds.includes(r.resId))) {
                return;
            }
        }
        request(changedIds.length ? changedIds : null);
    };

    const onRecordCreate = (payload) => {
        if (!isAlive()) {
            return;
        }
        const allowed =
            payload.company_ids || (payload.company_id ? [payload.company_id] : []);
        const sameCompany =
            !allowed.length ||
            user.activeCompanies.some((company) => allowed.includes(company.id));
        if (sameCompany) {
            request(null);
        }
    };

    busService.addChannel(channelName);
    busService.subscribe(`${channelName}.record_changed`, onRecordUpdate);
    busService.subscribe(`${channelName}.record_created`, onRecordCreate);

    onWillDestroy(() => {
        browser.clearTimeout(holdBack);
        unpatches.forEach((unpatch) => unpatch());
        busService.unsubscribe(`${channelName}.record_changed`, onRecordUpdate);
        busService.unsubscribe(`${channelName}.record_created`, onRecordCreate);
        busService.deleteChannel(channelName);
    });
}
