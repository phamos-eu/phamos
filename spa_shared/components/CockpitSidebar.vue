<template>
	<aside
		class="flex h-full flex-none flex-col border-r border-outline-gray-2 bg-surface-white transition-[width] dark:bg-surface-gray-1"
		:class="collapsed ? 'w-14' : 'w-52'"
	>
		<!-- A cockpit can replace the label row (#1672: customer and implementation picker). -->
		<slot v-if="$slots.header" name="header" :collapsed="collapsed" :toggle="toggle" />
		<div
			v-else
			class="flex h-12 flex-shrink-0 items-center border-b border-outline-gray-2 px-3"
			:class="collapsed ? 'justify-center' : 'justify-between'"
		>
			<template v-if="!collapsed">
				<!-- The cockpit's name opens the way to the user's other cockpits (#1955). -->
				<Dropdown v-if="menu.length" :options="menu" placement="left">
					<button
						type="button"
						class="-ml-1 flex max-w-[9.5rem] items-center gap-1 rounded px-1 py-1 text-sm font-semibold text-ink-gray-9 hover:bg-surface-gray-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
						:title="__('Switch cockpit')"
					>
						<span class="truncate">{{ label }}</span>
						<FeatherIcon name="chevron-down" class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" />
					</button>
				</Dropdown>
				<span v-else class="truncate text-sm font-semibold text-ink-gray-9">
					{{ label }}
				</span>
			</template>
			<button
				type="button"
				class="rounded p-1.5 text-ink-gray-5 hover:bg-surface-gray-2 hover:text-ink-gray-8"
				:title="collapsed ? __('Expand') : __('Collapse')"
				@click="toggle"
			>
				<FeatherIcon :name="collapsed ? 'chevrons-right' : 'chevrons-left'" class="h-4 w-4" />
			</button>
		</div>

		<nav class="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto p-2">
			<template v-for="item in items" :key="item.name">
				<div>
					<router-link
						:to="{ name: item.name }"
						class="flex items-center gap-2 rounded-md px-2 py-2 text-sm font-medium transition"
						:class="
							isActive(item)
								? 'bg-surface-gray-7 text-ink-white'
								: 'text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9'
						"
						:title="collapsed ? (navCount(item.count) ? `${item.label} (${navCount(item.count)})` : item.label) : undefined"
					>
						<span class="relative flex-shrink-0">
							<CockpitIcon :name="item.icon" class="h-4 w-4" />
							<!-- folded: a dot says something waits there (#2242) -->
							<span
								v-if="collapsed && navCount(item.count)"
								class="absolute -right-1 -top-1 h-2 w-2 rounded-full bg-surface-red-5"
							/>
						</span>
						<span v-if="!collapsed" class="min-w-0 flex-1 truncate">{{ item.label }}</span>
						<!-- an optional count per item, e.g. decisions waiting for the viewer (#2242) -->
						<span
							v-if="!collapsed && navCount(item.count)"
							class="flex-shrink-0 rounded-full px-1.5 text-xs font-semibold leading-5"
							:class="isActive(item) ? 'bg-surface-white text-ink-gray-9' : 'bg-surface-red-5 text-ink-white'"
						><span aria-hidden="true">{{ navCount(item.count) }}</span><span class="sr-only">{{ __("{0} waiting", [navCount(item.count)]) }}</span></span>
						<FeatherIcon
							v-if="!collapsed && item.children?.length"
							:name="isGroupOpen(item) ? 'chevron-down' : 'chevron-right'"
							class="h-3.5 w-3.5 flex-shrink-0 opacity-70"
						/>
					</router-link>

					<div
						v-if="item.children?.length && isGroupOpen(item) && !collapsed"
						class="ml-2 mt-1 flex flex-col gap-1 border-l border-outline-gray-2 pl-2"
					>
						<router-link
							v-for="child in item.children"
							:key="child.name"
							:to="{ name: child.name }"
							class="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm font-normal transition"
							:class="
								isActive(child)
									? 'bg-surface-gray-7 text-ink-white'
									: 'text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9'
							"
						>
							<CockpitIcon :name="child.icon" class="h-3.5 w-3.5 flex-shrink-0" />
							<span class="truncate">{{ child.label }}</span>
						</router-link>
					</div>
				</div>
			</template>
			<slot :collapsed="collapsed" :expand="expand" />
			<!-- Every cockpit is its own desktop app (#1458); this explains how to install it (#1998).
			     Here rather than in a menu, because cockpits may replace the header and the footer. -->
			<button
				v-if="offerInstall"
				type="button"
				class="mt-auto flex items-center gap-2 rounded-md px-2 py-2 text-sm font-medium text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9"
				:class="collapsed ? 'justify-center' : ''"
				:title="collapsed ? __('Install as app') : undefined"
				@click="openInstallHint"
			>
				<FeatherIcon name="download" class="h-4 w-4 flex-shrink-0" />
				<span v-if="!collapsed" class="truncate">{{ __("Install as app") }}</span>
			</button>
		</nav>

		<!-- Website users have no Desk; their cockpit puts its own footer here (#1671). -->
		<slot v-if="$slots.footer" name="footer" :collapsed="collapsed" />
		<div v-else class="mt-auto flex-shrink-0 border-t border-outline-gray-2 p-2">
			<button
				type="button"
				class="flex w-full items-center gap-2 rounded-md px-2 py-2 text-sm font-medium text-ink-gray-6 hover:bg-surface-gray-2 hover:text-ink-gray-9"
				:class="collapsed ? 'justify-center' : ''"
				:title="collapsed ? __('Desk') : undefined"
				@click="openDesk()"
			>
				<FeatherIcon name="external-link" class="h-4 w-4 flex-shrink-0" />
				<span v-if="!collapsed" class="truncate">{{ __("Desk") }}</span>
			</button>
		</div>
	</aside>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue"
import { useRoute } from "vue-router"
import { Dropdown } from "frappe-ui"
import { openCockpit, openDesk } from "@spa/utils/appWindow.js"
import { canOfferInstall, installApp, openInstallHint } from "@spa/installApp.js"
import { otherCockpits } from "@spa/utils/cockpitSwitcher.js"
import { __ } from "@spa/utils/i18n.js"
import { navCount } from "@spa/utils/navCount.js"
import CockpitIcon from "./CockpitIcon.vue"

const props = defineProps({
	label: { type: String, required: true },
	storageKey: { type: String, required: true },
	// { name, label, icon, match?, children?, count? }; count: a number shown next to the label
	items: { type: Array, default: () => [] },
	// Menu groups a cockpit adds above the other cockpits ({ group, items: [{ label, onClick }] }),
	// e.g. the Team Cockpit's other teams.
	menuGroups: { type: Array, default: () => [] },
})

const route = useRoute()
const collapsed = ref(false)
// Read once the page is mounted: in dev the boot arrives after the modules load.
const cockpits = ref([])
const menu = computed(() => {
	const groups = props.menuGroups.filter((group) => group.items?.length)
	if (cockpits.value.length) {
		groups.push({
			group: __("Cockpits"),
			items: cockpits.value.map((cockpit) => ({
				label: __(cockpit.title),
				onClick: () => openCockpit(cockpit.route),
			})),
		})
	}
	return groups
})
const openGroups = ref({})
// installApp.installed is reactive, so the entry disappears once the app is installed.
const offerInstall = computed(() => !installApp.installed && canOfferInstall())

function isActive(item) {
	return (item.match || [item.name]).includes(route.name)
}

function groupRouteNames(item) {
	const names = new Set(item.match || [item.name])
	for (const child of item.children || []) {
		for (const n of child.match || [child.name]) names.add(n)
	}
	return names
}

function isGroupOpen(item) {
	if (!item.children?.length) return false
	if (groupRouteNames(item).has(route.name)) return true
	return !!openGroups.value[item.name]
}

watch(
	() => route.name,
	(name) => {
		for (const item of props.items) {
			if (item.children?.length && groupRouteNames(item).has(name)) {
				openGroups.value = { ...openGroups.value, [item.name]: true }
			}
		}
	},
	{ immediate: true }
)

function toggle() {
	collapsed.value = !collapsed.value
	try {
		localStorage.setItem(props.storageKey, collapsed.value ? "1" : "0")
	} catch (e) {
		/* ignore */
	}
}

function expand() {
	if (!collapsed.value) return
	collapsed.value = false
	try {
		localStorage.setItem(props.storageKey, "0")
	} catch (e) {
		/* ignore */
	}
}

onMounted(() => {
	cockpits.value = otherCockpits(window.frappe?.boot?.cockpits, window.location.pathname)
	try {
		collapsed.value = localStorage.getItem(props.storageKey) === "1"
	} catch (e) {
		/* ignore */
	}
})

defineExpose({ collapsed, expand, toggle })
</script>
