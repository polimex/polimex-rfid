/** @odoo-module **/

import {onPatched, onWillDestroy, status, toRaw, useComponent} from "@odoo/owl";
import {ConnectionLostError} from "@web/core/network/rpc";
import {browser} from "@web/core/browser/browser";
import {patch} from "@web/core/utils/patch";
import {Deferred, delay} from "@web/core/utils/concurrency";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

const DEFAULT_INTERVAL = 2000;
const DEFAULT_SPREAD = 1000;
const MAX_RETRY_INTERVAL = 60000;

/** The settings of the groups of a list, at every level. */
function copyGroups(groups) {
    return Object.fromEntries(
        Object.entries(groups).map(([value, group]) => {
            const list = {...group.list};
            if (list.groups) {
                list.groups = copyGroups(list.groups);
            }
            return [value, {...group, list}];
        })
    );
}

/**
 * The records on the screen by their place: the groups each is in and its id. A
 * reload makes new records; and grouped by a field with many values, the same
 * record is on the screen several times.
 */
function recordsByPlace(list, path = [], places = new Map()) {
    if (list.groups) {
        for (const group of list.groups.filter(({isFolded}) => !isFolded)) {
            recordsByPlace(group.list, [...path, group.value], places);
        }
    } else {
        for (const record of list.records) {
            places.set(JSON.stringify([...path, record.resId]), record);
        }
    }
    return places;
}

/**
 * The record ticked or unticked last on the screen of a model. A refresh puts there
 * the one it read again: only the records of now are held, however many refreshes.
 */
const lastTicked = new WeakMap();

/** Where a range (Shift) begins: at the record ticked last, if it is on the screen. */
export function startOfRange(list) {
    const last = lastTicked.get(toRaw(list.model));
    return list.records.find(({id}) => id === last?.id) || null;
}

export function rememberTicked(list, record) {
    lastTicked.set(toRaw(list.model), toRaw(record));
}

/**
 * The number of the chosen records is from before the refresh. It is shown until they
 * are counted again and forgotten once they are unselected, so the next choice of all
 * counts them. Core asks the server for a number before it unselects too; here it
 * does not, or "Unselect All" would wait for the server and fail with it.
 */
function showOldCount(root, count) {
    root._nbRecordsMatchingDomain = count;
    patch(root, {
        selectDomain(value) {
            return value
                ? super.selectDomain(value)
                : this.model.mutex.exec(() => this._selectDomain(value));
        },
        _selectDomain(value) {
            super._selectDomain(value);
            if (!value) {
                this._nbRecordsMatchingDomain = null;
            }
        },
    });
}

/**
 * What the user has ticked stays ticked on the records read again; a record that
 * has moved to another group is ticked there. A range begins where it did.
 */
function keepTicked(before, after) {
    if (!before.records) {
        return; // a form
    }
    if (before.isDomainSelected) {
        after._selectDomain(true);
        if (!after.isRecordCountTrustable) {
            showOldCount(after, before.recordCount);
        }
    }
    const last = lastTicked.get(toRaw(after.model));
    const places = recordsByPlace(after);
    for (const [place, record] of recordsByPlace(before)) {
        const isLast = toRaw(record) === last;
        if (!record.selected && !isLast) {
            continue;
        }
        const again =
            places.get(place) || after.records.find(({resId}) => resId === record.resId);
        if (again && record.selected) {
            again._toggleSelection(true);
        }
        if (isLast) {
            rememberTicked(after, again);
        }
    }
}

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
 * While the user writes in a row of a list or in a new card of a board nothing
 * is reloaded: that would throw away what is not saved yet. The reload comes once
 * the row is saved or discarded, the card closed. The ticked records that are still
 * on the screen stay ticked.
 *
 * A reload of `model.load()` that found no connection is tried again by itself, later and later up
 * to MAX_RETRY_INTERVAL: nobody announces the change it was for a second time.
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
 *  - retriesLostConnection: true for a view with its own `reload` that is to be
 *    tried again too; without it such a view tries again by itself.
 *
 * Option of a view where the user writes outside the records of the model:
 *  - isWriting(): true while a reload would throw away what is not saved. It
 *    reads a state of the component (`useState`), so that its end is noticed. The
 *    answer of a reload already on its way is forgotten only on a list or a board
 *    without a `reload` of its own; any other view ignores it by itself.
 */
export function useBusRefresh({
    resModel,
    model,
    reloadOnAnyChange = false,
    minInterval,
    reload = null,
    retriesLostConnection = !reload,
    isWriting = () => false,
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
    let lostConnections = 0;
    // The first load of a view is answered from the cache of core; this is the
    // answer of the server that is still on its way after it.
    let answerAfterCache = null;
    // Set while a reload reads, until its data takes the place of these records.
    let rootBeforeReload = null;
    // The same records, until those that take their place are made.
    let rootWithTicks = null;
    let gaveWay = false;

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
                const stillOnItsWay = answerAfterCache;
                answerAfterCache = null;
                read.landed = super.load(...args).catch((error) => {
                    // What is on the screen is still from the cache.
                    answerAfterCache ||= stillOnItsWay;
                    throw error;
                });
                return read.landed;
            },
        }),
    ];
    if (model._getCacheParams) {
        unpatches.push(
            patch(model, {
                _getCacheParams() {
                    const params = super._getCacheParams(...arguments);
                    if (!params) {
                        return params;
                    }
                    const callback = async (...answer) => {
                        await params.callback(...answer);
                        if (answerAfterCache === callback) {
                            answerAfterCache = null;
                        }
                    };
                    answerAfterCache = callback;
                    return {...params, callback};
                },
            })
        );
    }
    if (model.keepLast) {
        // Counting the records or opening a branch of a hierarchy also
        // replaces the read before it.
        unpatches.push(
            patch(model.keepLast, {
                add(promise) {
                    const landed = super.add(promise);
                    if (lastRead?.isLoad) {
                        lastRead.isLoad = false; // the data of that load
                        // From here on the new records take their place.
                        landed.then(
                            () => (rootBeforeReload = null),
                            () => {}
                        );
                    } else {
                        startRead(false).landed = landed;
                    }
                    return landed;
                },
            })
        );
    }

    const canGiveWay = Boolean(model.keepLast && model._updateConfig && !reload);
    // Turning a page, sorting, opening or closing a group and editing a row
    // change the records on the screen. A reload that began before them would
    // bring the old page back: core forgets it, and it is asked for once more.
    const giveWay = () => {
        if (canGiveWay && rootBeforeReload && model.root === rootBeforeReload) {
            rootBeforeReload = null;
            gaveWay = true;
            model.keepLast.add(Promise.resolve());
        }
    };
    if (canGiveWay) {
        unpatches.push(
            patch(model.mutex, {
                exec() {
                    giveWay();
                    return super.exec(...arguments);
                },
            }),
            patch(model, {
                _updateConfig() {
                    giveWay();
                    return super._updateConfig(...arguments);
                },
                // Core writes into the groups which of them are open as soon as
                // the answer is here, also when the answer is then forgotten.
                _getNextConfig() {
                    const config = super._getNextConfig(...arguments);
                    if (rootBeforeReload && config.groups) {
                        config.groups = copyGroups(config.groups);
                    }
                    return config;
                },
                // Before the new records are on the screen: what core does after
                // that (onRootLoaded) may ask the server once more, or fail.
                _createRoot() {
                    const root = super._createRoot(...arguments);
                    if (rootWithTicks) {
                        keepTicked(rootWithTicks, root);
                        rootWithTicks = null;
                    }
                    return root;
                },
            })
        );
    }

    // Read through the model of the component, so the view is drawn again, and
    // onPatched below called, when the row is saved or discarded.
    const isUnsaved = () => Boolean(model.root?.editedRecord) || isWriting();

    // Asked when the reload is about to start, after the reads on their way have
    // landed: until then the model holds the records of the search before.
    const isShown = (ids) => {
        const shown = model.root?.records;
        return (
            Boolean(reload) ||
            reloadOnAnyChange ||
            previousFailed ||
            answerAfterCache ||
            // The first load of the view failed: nothing is on the screen yet.
            model.isReady === false ||
            !shown ||
            shown.some((record) => ids.has(record.resId))
        );
    };

    const isReplaced = ({replaced}, reloaded) =>
        Promise.race([Promise.resolve(reloaded).then(() => false), replaced]);

    const runAfter = (milliseconds) => {
        holdBack = browser.setTimeout(() => {
            holdBack = null;
            run();
        }, milliseconds);
    };

    const runAfterLostConnection = () => {
        const later = DEFAULT_INTERVAL * 2 ** lostConnections;
        lostConnections++;
        browser.clearTimeout(holdBack);
        runAfter(Math.max(interval, Math.min(later, MAX_RETRY_INTERVAL)));
    };

    // Whatever is already on its way lands first, so the reload starts from
    // what the user asked for last. Turning a page or sorting is no load of the
    // model: core does it in the mutex.
    const readsLanded = async () => {
        let read = null;
        let wasBusy = false;
        do {
            read = lastRead;
            if (read) {
                await Promise.allSettled([Promise.race([read.landed, read.replaced])]);
            }
            wasBusy = Boolean(model.mutex?._unlockedProm);
            if (wasBusy) {
                await model.mutex.getUnlockedDef();
                // Core marks a group as open only after its records are here,
                // when the mutex is free again (Group.toggle).
                await delay(0);
            }
        } while (read !== lastRead || wasBusy);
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
        if (isUnsaved()) {
            return; // goes on at its end, at once: the spread is over
        }
        spreadIsOver = false;
        running = true;
        let recordIds = null;
        try {
            await readsLanded();
            if (!isAlive()) {
                return;
            }
            if (isUnsaved()) {
                spreadIsOver = true; // a row was opened meanwhile
                return;
            }
            if (!wanted.everything && !isShown(wanted.ids)) {
                wanted = null;
                lostConnections = 0;
                return;
            }
            recordIds = wanted.everything || previousFailed ? null : [...wanted.ids];
            wanted = null;
            if (interval) {
                runAfter(interval);
            }
            previousFailed = false;
            const before = lastRead;
            rootBeforeReload = model.root;
            // The empty root of a view whose first load failed has no records.
            rootWithTicks = model.isReady === false ? null : model.root;
            gaveWay = false;
            const reloaded = reload ? reload(recordIds) : model.load();
            if (lastRead === before) {
                await reloaded;
            } else if (await isReplaced(lastRead, reloaded)) {
                // Its data never came: once more, after the read that won. What
                // it gave way to read only a part of the screen, or nothing: the
                // record may be out of sight now and still belong on it.
                request(gaveWay ? null : recordIds);
                return;
            }
            lostConnections = 0;
            if (!reload && model.isReady === false) {
                // The first load of the view failed; core shows no records
                // before one has succeeded.
                model.whenReady.resolve();
            }
            const {root} = model;
            if (canGiveWay && root.isDomainSelected && root.isGrouped && root.count > root.limit) {
                recordIds = null; // if this fails, everything once more
                // Only the number, as _ensureCorrectRecordCount of core asks for it.
                // Not in the mutex and nothing is chosen again: what the user does
                // meanwhile, "Unselect All" first of all, neither waits nor is undone.
                root._nbRecordsMatchingDomain = await model.orm.searchCount(
                    root.resModel,
                    root.domain,
                    {limit: model.initialCountLimit}
                );
            }
        } catch (error) {
            if (error instanceof ConnectionLostError && retriesLostConnection && isAlive()) {
                runAfterLostConnection();
                request(recordIds);
            } else {
                previousFailed = true;
            }
            throw error;
        } finally {
            running = false;
            rootBeforeReload = null;
            rootWithTicks = null;
            if (isAlive()) {
                run();
            }
        }
    };

    onPatched(() => {
        if (isWriting()) {
            // What is opened while a reload reads is not in what it brings.
            giveWay();
        }
        run();
    });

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
        // One write on several records is one notice.
        const changedIds = payload.record_ids || [];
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
