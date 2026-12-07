/** @odoo-module **/

import {onWillDestroy, status, useComponent} from "@odoo/owl";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";
import {user} from "@web/core/user";

/**
 * Subscribe a view controller to the `polimex.<resModel>` bus channel and reload
 * its model when records change or are created. Returns nothing — meant to be
 * called from a controller `setup()`.
 *
 * Behaviour:
 *  - record_changed: reload only when one of the visible records is affected
 *    (or always, when `reloadOnAnyChange` is true — for hierarchy where
 *    visible-id matching is unreliable across the tree).
 *  - record_created: reload when the active company matches the payload.
 *
 * Concurrent notifications are serialized through a single in-flight Promise
 * so a burst of bus events triggers at most one extra reload after the
 * current one completes.
 */
export function useBusRefresh({resModel, model, reloadOnAnyChange = false}) {
    const component = useComponent();
    const busService = useService("bus_service");
    const channelName = `polimex.${resModel}`;

    const state = {inFlight: null, pending: false};

    const isAlive = () => status(component) !== "destroyed";

    // Every load of the model, not only ours. The search loads it with a new
    // domain, and core runs only the LAST load started (keepLast) while it
    // takes the new configuration only once the data is back
    // (RelationalModel.load). A reload started in between runs on the old
    // configuration and wins: the unfiltered list under an active filter.
    const loading = new Set();
    const unpatch = patch(model, {
        load(...args) {
            const loaded = super.load(...args);
            loading.add(loaded);
            loaded.then(
                () => loading.delete(loaded),
                () => loading.delete(loaded)
            );
            return loaded;
        },
    });

    const reload = async () => {
        if (state.inFlight) {
            state.pending = true;
            return;
        }
        try {
            state.inFlight = (async () => {
                // Whatever is already on its way lands first, so the reload
                // starts from what the user asked for last.
                while (loading.size) {
                    await Promise.allSettled([...loading]);
                }
                if (isAlive()) {
                    await model.load();
                }
            })();
            await state.inFlight;
        } finally {
            state.inFlight = null;
            if (state.pending && isAlive()) {
                state.pending = false;
                await reload();
            }
        }
    };

    const onRecordUpdate = (payload) => {
        if (!isAlive()) {
            return;
        }
        if (reloadOnAnyChange) {
            reload();
            return;
        }
        const visibleIds = model.root.records.map((r) => r.resId);
        if (visibleIds.includes(payload.record_ids?.[0])) {
            reload();
        }
    };

    const onRecordCreate = (payload) => {
        if (!isAlive()) {
            return;
        }
        const allowed =
            payload.company_ids || (payload.company_id ? [payload.company_id] : []);
        const sameCompany =
            !allowed.length || allowed.includes(user.activeCompany?.id);
        if (sameCompany) {
            reload();
        }
    };

    busService.addChannel(channelName);
    busService.subscribe(`${channelName}.record_changed`, onRecordUpdate);
    busService.subscribe(`${channelName}.record_created`, onRecordCreate);

    onWillDestroy(() => {
        unpatch();
        busService.unsubscribe(`${channelName}.record_changed`, onRecordUpdate);
        busService.unsubscribe(`${channelName}.record_created`, onRecordCreate);
        busService.deleteChannel(channelName);
    });
}
