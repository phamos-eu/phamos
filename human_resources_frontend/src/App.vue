<template>
	<CockpitShell :title="pageTitle" :subtitle="pageSubtitle">
		<template #sidebar>
			<CockpitSidebar label="Human Resources" storage-key="human-resources-spa-sidebar-collapsed" :items="visibleNavItems" />
		</template>
		<template #header-actions>
			<PrivacyToggle />
		</template>
	</CockpitShell>
</template>

<script setup>
import { computed, onMounted } from "vue"
import { useRoute } from "vue-router"
import { call } from "frappe-ui"
import CockpitShell from "@spa/components/CockpitShell.vue"
import CockpitSidebar from "@spa/components/CockpitSidebar.vue"
import PrivacyToggle from "@spa/components/PrivacyToggle.vue"
import { enablePrivacyMode } from "@spa/composables/usePrivacyMode.js"
import { useContractAccess } from "./contracts/useContractAccess.js"

const route = useRoute()
const { access } = useContractAccess()

// Privacy mode for screen sharing (#1839): figures start hidden on every HR page. It is on even
// if the setting can't be read; then the default time applies.
enablePrivacyMode()
onMounted(async () => {
	try {
		const settings = await call("phamos.api.human_resources_spa.get_privacy_settings")
		enablePrivacyMode(settings?.reveal_seconds)
	} catch {
		// keep the default
	}
})

const navItems = [
	// The cockpit's chat: one Raven channel for the cockpit (#2470)
	{ name: "Chat", label: "Chat", icon: "message-circle", match: ["Chat"] },
	{
		name: "Issues",
		label: "Issues",
		icon: "inbox",
		match: ["Issues"],
		children: [
			{ name: "IssuesList", label: "List", icon: "list", match: ["IssuesList", "IssueDetail"] },
		],
	},
	{
		name: "Tasks",
		label: "Tasks",
		icon: "check-square",
		match: ["Tasks"],
		children: [
			{ name: "TasksGantt", label: "Gantt", icon: "bar-chart-2", match: ["TasksGantt", "TaskDetail"] },
		],
	},
	{
		name: "ChecklistsHome",
		label: "Checklists",
		icon: "list",
		match: ["ChecklistsHome"],
		children: [
			{
				name: "Checklists",
				label: "Checklists",
				icon: "list",
				match: ["Checklists", "ChecklistDetail"],
			},
		],
	},
	// Every HR user; sick days and contract figures inside are limited per role (#1833).
	{ name: "Employees", label: "Employees", icon: "users", match: ["Employees"] },
	// Absences without leave type, for every HR user (#1838).
	{ name: "TeamCalendar", label: "Team Calendar", icon: "calendar", match: ["TeamCalendar"] },
]

// Contracts hold salary, so the section only appears for users who may read them (HR Manager).
const CONTRACT_ROUTES = ["Contracts", "ContractsList", "ContractDetail"]
const contractsNavItem = {
	name: "Contracts",
	label: "Contracts",
	icon: "file-text",
	match: ["Contracts"],
	children: [
		{ name: "ContractsList", label: "List", icon: "list", match: ["ContractsList", "ContractDetail"] },
	],
}
const visibleNavItems = computed(() => (access.value.can_read ? [...navItems, contractsNavItem] : navItems))

const pageTitle = computed(() => {
	if (route.name === "Chat") return "Chat"
	if (route.name === "Tasks" || route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "Tasks"
	}
	if (["ChecklistsHome", "Checklists", "ChecklistDetail"].includes(route.name)) return "Checklists"
	if (CONTRACT_ROUTES.includes(route.name)) return "Employment Contracts"
	if (route.name === "Employees") return "Employees"
	if (route.name === "TeamCalendar") return "Team Calendar"
	return "Issues"
})

const pageSubtitle = computed(() => {
	if (route.name === "Chat") return "The Human Resources chat"
	if (route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "HR department tasks"
	}
	if (route.name === "Tasks") {
		return "HR department tasks overview"
	}
	if (route.name === "ChecklistsHome") {
		return "HR checklist activity and workload"
	}
	if (route.name === "Checklists" || route.name === "ChecklistDetail") {
		return "Checklists linked to HR issues and tasks"
	}
	if (route.name === "Employees") {
		return "Leave and HR figures for every employee"
	}
	if (route.name === "TeamCalendar") {
		return "Who is away when: leave, requests, birthdays and holidays"
	}
	if (route.name === "Contracts") {
		return "Working time and pay agreed with employees and externals"
	}
	if (route.name === "ContractsList" || route.name === "ContractDetail") {
		return "Contracts per employee; a change is a new contract"
	}
	if (route.name === "IssuesList" || route.name === "IssueDetail") {
		return "HR department issues"
	}
	return "HR department issues overview"
})
</script>
