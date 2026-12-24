<template>
	<CockpitShell :title="pageTitle" :subtitle="pageSubtitle">
		<template #sidebar>
			<CockpitSidebar label="Software Development" storage-key="software-development-spa-sidebar-collapsed" :items="navItems" />
		</template>
	</CockpitShell>
</template>

<script setup>
import { computed } from "vue"
import { useRoute } from "vue-router"
import CockpitShell from "@spa/components/CockpitShell.vue"
import CockpitSidebar from "@spa/components/CockpitSidebar.vue"

const route = useRoute()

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
]

const pageTitle = computed(() => {
	if (route.name === "Chat") return "Chat"
	if (route.name === "Tasks" || route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "Tasks"
	}
	if (["ChecklistsHome", "Checklists", "ChecklistDetail"].includes(route.name)) return "Checklists"
	return "Issues"
})

const pageSubtitle = computed(() => {
	if (route.name === "Chat") return "The Software Development chat"
	if (route.name === "TasksGantt" || route.name === "TaskDetail") {
		return "Software Development department tasks"
	}
	if (route.name === "Tasks") {
		return "Software Development department tasks overview"
	}
	if (route.name === "ChecklistsHome") {
		return "Software Development checklist activity and workload"
	}
	if (route.name === "Checklists" || route.name === "ChecklistDetail") {
		return "Checklists linked to Software Development issues and tasks"
	}
	if (route.name === "IssuesList" || route.name === "IssueDetail") {
		return "Software Development department issues"
	}
	return "Software Development department issues overview"
})
</script>
