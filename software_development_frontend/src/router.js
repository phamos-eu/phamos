import { createSpaRouter } from "@spa/router.js"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import ChecklistsHome from "@spa/views/ChecklistsHome.vue"
import spaConfig from "./config"

export default createSpaRouter({
	config: spaConfig,
	routes: [
		// The cockpit's chat: one Raven channel for the cockpit (#2470)
		{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "software-development" } },
		{
			path: "/checklists/home",
			name: "ChecklistsHome",
			component: ChecklistsHome,
		},
	],
})
