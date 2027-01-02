import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import {
    Component,
    onWillStart,
    signal,
    useOnChange,
    usePlugin,
    useProps,
} from "@odoo/owl";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";

export class SiteChart extends Component {
    static template = "hr_rfid_site_manager.SiteChart";
    props = useProps(standardWidgetProps);
    action = usePlugin(ActionPlugin);
    hierarchy = signal({});
    lastRequest = 0;

    setup() {
        this.orm = useService("orm");
        onWillStart(() => this.fetchHierarchy());
        // A saved name or parent changes the chart of the same site.
        useOnChange(
            () => [this.props.record.resId, this.props.record.dirty],
            (resId, dirty) => {
                if (!dirty) {
                    this.fetchHierarchy();
                }
            },
            { initialRun: false }
        );
    }

    /** Only the answer to the last request is shown. */
    async fetchHierarchy() {
        const request = ++this.lastRequest;
        const hierarchy = await this.orm.call("hr.rfid.site", "get_site_hierarchy", [
            this.props.record.resId,
        ]);
        if (request === this.lastRequest) {
            this.hierarchy.set(hierarchy);
        }
    }

    async openSiteDoors(siteId) {
        const action = await this.orm.call("hr.rfid.site", "open_door_list_action", [[siteId]]);
        await this.action.doAction(action);
    }

    async openSite(siteId) {
        await this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "hr.rfid.site",
            res_id: siteId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

export const siteChart = {
    component: SiteChart,
};
registry.category("view_widgets").add("site_chart", siteChart);
