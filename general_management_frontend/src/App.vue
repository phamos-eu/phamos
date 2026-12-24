<template>
	<CockpitShell :title="pageTitle" :subtitle="pageSubtitle">
		<template #sidebar>
			<CockpitSidebar label="General Management" storage-key="general-management-spa-sidebar-collapsed" :items="navItems" />
		</template>
	</CockpitShell>
</template>

<script setup>
import { computed, ref } from "vue"
import { useRoute } from "vue-router"
import { call } from "frappe-ui"
import CockpitShell from "@spa/components/CockpitShell.vue"
import CockpitSidebar from "@spa/components/CockpitSidebar.vue"

const route = useRoute()

const baseNavItems = [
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
	// Company appointments (#1949)
	{
		name: "Appointments",
		label: "Appointments",
		icon: "calendar",
		match: ["Appointments"],
	},
	// Contracts: AVV, NDA, ... (#2148)
	{
		name: "Contracts",
		label: "Contracts",
		icon: "file-text",
		match: ["Contracts"],
	},
	// The cockpit's chat: one Raven channel for the cockpit
	{
		name: "Chat",
		label: "Chat",
		icon: "message-circle",
		match: ["Chat"],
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
]

// The Issue Assistant's learning shows for trainers and System Managers only (#2226)
const showIssueAssistant = ref(false)
call("phamos.api.ai_skills.can_see_learning", { doctype: "Issue" })
	.then((ok) => (showIssueAssistant.value = !!ok))
	.catch(() => (showIssueAssistant.value = false))
const navItems = computed(() =>
	showIssueAssistant.value
		? [...baseNavItems, { name: "IssueAssistant", label: "Issue Assistant", icon: "cpu", match: ["IssueAssistant"] }]
		: baseNavItems
)

const pageTitle = computed(() => {
	if (route.name === "IssueAssistant") return "Issue Assistant"
	if (route.name === "Appointments") return "Appointments"
	if (route.name === "Contracts") return "Contracts"
	if (route.name === "Chat") return "Chat"
	if (route.name === "Tasks" || route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "Tasks"
	}
	if (["ChecklistsHome", "Checklists", "ChecklistDetail"].includes(route.name)) return "Checklists"
	return "Issues"
})

const pageSubtitle = computed(() => {
	if (route.name === "IssueAssistant") return "What the assistant learns from corrections"
	if (route.name === "Appointments") return "Company-wide appointments, sent as calendar invites"
	if (route.name === "Contracts") return "AVVs, NDAs and other contracts"
	if (route.name === "Chat") return "The General Management chat in Raven"
	if (route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "General Management department tasks"
	}
	if (route.name === "Tasks") {
		return "General Management department tasks overview"
	}
	if (route.name === "ChecklistsHome") {
		return "General Management checklist activity and workload"
	}
	if (route.name === "Checklists" || route.name === "ChecklistDetail") {
		return "Checklists linked to General Management issues and tasks"
	}
	if (route.name === "IssuesList" || route.name === "IssueDetail") {
		return "General Management department issues"
	}
	return "General Management department issues overview"
})
</script>
