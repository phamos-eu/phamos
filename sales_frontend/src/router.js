import { createSpaRouter } from "@spa/router.js"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import spaConfig from "./config"
import ConfiguratorFunnel from "./views/ConfiguratorFunnel.vue"
import LeadsFollowUps from "./views/LeadsFollowUps.vue"
import LeadsOverview from "./views/LeadsOverview.vue"

const salesRoutes = [
	// The cockpit's chat: one Raven channel for the cockpit (#2470)
	{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "sales" } },
	// The Leads nav group opens the overview (#1758).
	{ path: "/leads", name: "Leads", redirect: { name: "LeadsOverview" } },
	{ path: "/leads/overview", name: "LeadsOverview", component: LeadsOverview },
	// How far visitors get in the configurator, the source of many leads (#2544)
	{ path: "/leads/configurator", name: "ConfiguratorFunnel", component: ConfiguratorFunnel },
	{ path: "/leads/follow-ups", name: "LeadsFollowUps", component: LeadsFollowUps },
	{ path: "/leads/follow-ups/:name", name: "LeadDetail", component: LeadsFollowUps, props: true },
]

export default createSpaRouter({ config: spaConfig, routes: salesRoutes })
