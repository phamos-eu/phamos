import { createSpaRouter } from "@spa/router.js"
import CockpitChatPage from "@spa/views/CockpitChatPage.vue"
import ChecklistsHome from "@spa/views/ChecklistsHome.vue"
import ContractsInbox from "./contracts/ContractsInbox.vue"
import ContractsOverview from "./contracts/ContractsOverview.vue"
import EmployeesList from "./employees/EmployeesList.vue"
import TeamCalendar from "./calendar/TeamCalendar.vue"
import spaConfig from "./config"

export default createSpaRouter({
	config: spaConfig,
	routes: [
		// The cockpit's chat: one Raven channel for the cockpit (#2470)
		{ path: "/chat", name: "Chat", component: CockpitChatPage, props: { cockpit: "human-resources" } },
		{
			path: "/checklists/home",
			name: "ChecklistsHome",
			component: ChecklistsHome,
		},
		{
			path: "/employees",
			name: "Employees",
			component: EmployeesList,
		},
		{
			path: "/team-calendar",
			name: "TeamCalendar",
			component: TeamCalendar,
		},
		{
			path: "/contracts",
			name: "Contracts",
			component: ContractsOverview,
		},
		{
			path: "/contracts/list",
			name: "ContractsList",
			component: ContractsInbox,
		},
		{
			path: "/contracts/list/:name",
			name: "ContractDetail",
			component: ContractsInbox,
			props: true,
		},
	],
})
