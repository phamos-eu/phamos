import { createSpaRouter } from "@spa/router.js"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import spaConfig from "./config"
import PmImplementationsHub from "./views/PmImplementationsHub.vue"
import PmWeeklyMonitoring from "./views/PmWeeklyMonitoring.vue"
import PmWeeklyMonitoringDetail from "./views/PmWeeklyMonitoringDetail.vue"

export default createSpaRouter({
	config: spaConfig,
	routes: [
		// The cockpit's chat: one Raven channel for the cockpit (#2470)
		{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "project-management" } },
		{
			path: "/implementations",
			name: "ImplementationsHub",
			component: PmImplementationsHub,
		},
		{
			path: "/implementations/weekly-monitoring",
			name: "WeeklyMonitoring",
			component: PmWeeklyMonitoring,
		},
		{
			path: "/implementations/weekly-monitoring/:name",
			name: "WeeklyMonitoringDetail",
			component: PmWeeklyMonitoringDetail,
			props: true,
		},
	],
})
