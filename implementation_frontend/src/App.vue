<template>
	<CockpitShell :title="pageTitle">
		<template #sidebar>
			<CockpitSidebar :label="__('Implementation Cockpit')" storage-key="implementation-cockpit-sidebar-collapsed" :items="navItems">
				<template #header="{ collapsed, toggle }">
					<ScopePicker :collapsed="collapsed" @toggle="toggle" />
				</template>
				<template #footer="{ collapsed }">
					<SidebarContact :collapsed="collapsed" />
				</template>
			</CockpitSidebar>
		</template>
	</CockpitShell>
</template>

<script setup>
import { computed, watch } from "vue"
import { useRoute } from "vue-router"
import CockpitShell from "@spa/components/CockpitShell.vue"
import CockpitSidebar from "@spa/components/CockpitSidebar.vue"
import { __ } from "@spa/utils/i18n.js"
import ScopePicker from "./components/ScopePicker.vue"
import SidebarContact from "./components/SidebarContact.vue"
import { current, loadImplementation } from "./implementationStore.js"
import { scope } from "./scopeStore.js"

const route = useRoute()

watch(
	() => route.params.implementation,
	(name) => loadImplementation(name),
	{ immediate: true }
)

// Without an implementation there is nothing to navigate to.
const navItems = computed(() =>
	route.params.implementation
		? [
				{ name: "Overview", label: __("Overview"), icon: "grid" },
				{ name: "Features", label: __("Features"), icon: "layers", match: ["Features", "FeatureDetail"] },
				{ name: "Milestones", label: __("Milestones"), icon: "flag" },
				// The Implementation's chat, for phamos staff (#2475)
				...(scope.isInternal ? [{ name: "Chat", label: __("Chat"), icon: "message-circle" }] : []),
				// Reports through Phriend are internal for now; customers follow with #1938.
				...(scope.isInternal ? [{ name: "Issues", label: __("Issues"), icon: "inbox", match: ["Issues", "IssueDetail"] }] : []),
				{ name: "Timesheets", label: __("Timesheets"), icon: "clock" },
				{ name: "Budget", label: __("Budget"), icon: "file-text" },
				{ name: "Roadmap", label: __("Roadmap"), icon: "calendar" },
				// plan changes for both sides to decide; the count is what waits for this viewer (#2242)
				{ name: "Decisions", label: __("Decisions"), icon: "check-square", count: current.data?.decisions_waiting || 0 },
				{ name: "Team", label: __("Contact & Team"), icon: "users" },
				{ name: "Links", label: __("Links"), icon: "link" },
			]
		: []
)

const pageTitle = computed(() => {
	const implementation = route.params.implementation
	const section = navItems.value.find((item) => (item.match || [item.name]).includes(route.name))
	if (!implementation) return __("Implementation Cockpit")
	return section && route.name !== "Overview" ? `${section.label} · ${implementation}` : implementation
})
</script>
