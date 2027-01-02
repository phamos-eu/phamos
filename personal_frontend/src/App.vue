<template>
	<CockpitShell :title="pageTitle">
		<template #sidebar>
			<div class="relative flex h-full">
				<div
					class="flex h-full transition-opacity"
					:class="locked ? 'pointer-events-none opacity-40' : ''"
					:inert="locked || undefined"
					:aria-hidden="locked || undefined"
				>
					<CockpitSidebar :label="__('Personal Cockpit')" storage-key="personal-cockpit-sidebar-collapsed" :items="navItems" />
				</div>
				<div
					v-if="locked"
					class="absolute inset-x-2 top-14 rounded-md bg-surface-gray-7 px-3 py-2 text-xs text-ink-white shadow"
					role="status"
				>
					{{ lockLabel }}
				</div>
			</div>
		</template>
		<template #header-actions>
			<PageSearch />
			<TimerControl :start-button="false" />
			<CheckinButton />
			<CreateMenu ref="createMenu" :before-checkout="beforeCheckout" />
			<CockpitShortcuts @create="createMenu?.open()" />
			<CheckoutGuardDialog v-model="showGuard" @choose="onGuardChoice" />
		</template>
	</CockpitShell>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import CockpitShell from "@spa/components/CockpitShell.vue"
import CockpitSidebar from "@spa/components/CockpitSidebar.vue"
import { useUserRealtime } from "@spa/composables/useUserRealtime.js"
import { parseServerTime } from "@spa/utils/focusRules.js"
import { clockTime } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { IDEA_ICON } from "@spa/utils/icons.js"
import { focus, loadFocus } from "./focusStore.js"
import { checkin, loadCheckin } from "./checkinStore.js"
import { hasContracts, loadMyContracts } from "./contractStore.js"
import { hasLeaveAccess, loadMyLeave } from "./leaveStore.js"
import { hasEstimates, loadEstimates } from "./estimatesStore.js"
import { hasReceiptAccess, loadMyReceipts } from "./receiptsStore.js"
import { hasChat, loadChat } from "./chatStore.js"
import CheckinButton from "./components/CheckinButton.vue"
import CheckoutGuardDialog from "./components/CheckoutGuardDialog.vue"
import CockpitShortcuts from "./components/CockpitShortcuts.vue"
import CreateMenu from "./components/CreateMenu.vue"
import PageSearch from "@spa/components/PageSearch.vue"
import TimerControl from "@spa/components/timesheet/TimerControl.vue"
import { activeSession, loadTimer, requestTimerStop } from "@spa/timerStore.js"

const route = useRoute()
const router = useRouter()
const createMenu = ref(null)

// Focus mode (#1556): while a session runs, the sidebar is dimmed and unreachable.
const locked = computed(() => Boolean(focus.session))
const lockLabel = computed(() => {
	const end = parseServerTime(focus.session?.planned_end)
	if (!end) return __("In focus. Leave from the focus view.")
	return __("In focus until {0}. Leave from the focus view.", [clockTime(end)])
})

useUserRealtime("cockpit_focus_changed", loadFocus, { debounceMs: 200 })

// A session started in another tab locks this one too.
watch(
	() => focus.session?.name,
	(name) => {
		if (name && route.name && route.name !== "TodosFocus") router.push({ name: "TodosFocus" })
	}
)

// Check-ins (#1571) and the timesheet timer (#1572): live from other tabs, the HRMS app, the
// Action Panels and Desk, and again when the tab returns.
useUserRealtime("cockpit_checkin_changed", loadCheckin, { debounceMs: 300 })
useUserRealtime("cockpit_timer_changed", loadTimer, { debounceMs: 300 })

function onVisible() {
	if (document.visibilityState !== "visible") return
	loadCheckin()
	loadTimer()
}

// Checking out while a timer runs offers to stop it first (decision of 2026-10-16).
const showGuard = ref(false)
let guardResolve = null

async function beforeCheckout() {
	await loadTimer()
	if (!activeSession()) return true
	showGuard.value = true
	return new Promise((resolve) => (guardResolve = resolve))
}

async function onGuardChoice(choice) {
	const resolve = guardResolve
	guardResolve = null
	if (!resolve) return
	if (choice === "anyway") return resolve(true)
	if (choice === "stop") return resolve(await requestTimerStop())
	resolve(false)
}

onMounted(() => {
	loadFocus()
	loadCheckin()
	loadMyContracts()
	loadMyLeave()
	loadMyReceipts()
	loadEstimates()
	loadChat()
	loadTimer()
	document.addEventListener("visibilitychange", onVisible)
})
onBeforeUnmount(() => document.removeEventListener("visibilitychange", onVisible))

// Check-ins (#1571) appear for users with an active Employee only.
const CHECKIN_ITEM = {
	name: "Checkins",
	label: "Check-ins",
	icon: "clock",
	match: ["Checkins"],
	children: [{ name: "CheckinsList", label: "List", icon: "list", match: ["CheckinsList"] }],
}
// My Contract (#1600) appears once HR has submitted at least one contract for this user.
const CONTRACT_ITEM = { name: "MyContract", label: "My Contract", icon: "file-text", match: ["MyContract"] }
// My Leave (#1714) appears for users with an active Employee record.
const LEAVE_ITEM = { name: "MyLeave", label: "My Leave", icon: "umbrella", match: ["MyLeave", "MyLeaveDetail"] }
// My Accounting Receipts (#2297) appear once switched on in Cockpit Settings, for users with an Employee.
const RECEIPT_ITEM = { name: "MyReceipts", label: "Accounting Receipt", icon: "file", match: ["MyReceipts", "MyReceiptDetail"] }
// Estimating past projects (#2571) appears while estimates are switched on, for users with an Employee.
const ESTIMATE_ITEM = { name: "Estimates", label: "Estimating", icon: "target", match: ["Estimates"] }
// Chat (#2473) appears once a channel is linked in Cockpit Settings; first, as in the other cockpits.
const CHAT_ITEM = { name: "Chat", label: "Chat", icon: "message-circle", match: ["Chat"] }
const navItems = computed(() => {
	const items = [...BASE_ITEMS]
	if (checkin.state?.available && checkin.state.employee) items.splice(1, 0, CHECKIN_ITEM)
	if (hasLeaveAccess()) items.push(LEAVE_ITEM)
	if (hasReceiptAccess()) items.push(RECEIPT_ITEM)
	if (hasContracts()) items.push(CONTRACT_ITEM)
	if (hasEstimates()) items.push(ESTIMATE_ITEM)
	if (hasChat.value) items.unshift(CHAT_ITEM)
	return items.map(translateItem)
})

function translateItem(item) {
	const translated = { ...item, label: __(item.label) }
	if (item.children) translated.children = item.children.map(translateItem)
	return translated
}

const BASE_ITEMS = [
	{
		name: "Todos",
		label: "ToDos",
		icon: "check-circle",
		match: ["Todos"],
		children: [
			{ name: "TodosPlan", label: "My Day", icon: "sun", match: ["TodosPlan"] },
			{ name: "TodosList", label: "List", icon: "list", match: ["TodosList", "TodoDetail"] },
			{ name: "TodosMatrix", label: "Matrix", icon: "grid", match: ["TodosMatrix"] },
		],
	},
	// My Calendar (#2479): my Mailcow appointments and my Events.
	{ name: "MyCalendar", label: "Calendar", icon: "calendar", match: ["MyCalendar"] },
	// Ideas (#1771): capture, write out, let them grow.
	{
		name: "Ideas",
		label: "Ideas",
		icon: IDEA_ICON,
		match: ["Ideas", "IdeaDetail", "IdeaWrite"],
		// Hand in for vote (#1842): everyone's ideas up for vote.
		children: [{ name: "IdeasVote", label: "For vote", icon: "thumbs-up", match: ["IdeasVote", "IdeaVoteDetail"] }],
	},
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
				label: "List",
				icon: "list",
				match: ["Checklists", "ChecklistDetail"],
			},
		],
	},
]

// Section and page, so the title says where you are without looking at the sidebar.
const PAGE_TITLES = {
	TodosFocus: ["Focus"],
	Estimates: ["Estimating"],
	Todos: ["My ToDos", "Dashboard"],
	TodosPlan: ["My ToDos", "My Day"],
	TodosList: ["My ToDos", "List"],
	TodoDetail: ["My ToDos", "List"],
	TodosMatrix: ["My ToDos", "Matrix"],
	MyCalendar: ["My Calendar"],
	Checkins: ["My Check-ins", "Dashboard"],
	CheckinsList: ["My Check-ins", "List"],
	MyContract: ["My Contract"],
	MyLeave: ["My Leave"],
	MyLeaveDetail: ["My Leave"],
	MyReceipts: ["Accounting Receipt"],
	MyReceiptDetail: ["Accounting Receipt"],
	Ideas: ["My Ideas"],
	IdeaDetail: ["My Ideas"],
	IdeaWrite: ["My Ideas", "Writing"],
	IdeasVote: ["Ideas for vote"],
	IdeaVoteDetail: ["Ideas for vote"],
	Issues: ["My Issues", "Dashboard"],
	IssuesList: ["My Issues", "List"],
	IssueDetail: ["My Issues", "List"],
	Tasks: ["My Tasks", "Dashboard"],
	TasksGantt: ["My Tasks", "Gantt"],
	TaskDetail: ["My Tasks", "Gantt"],
	ChecklistsHome: ["My Checklists", "Dashboard"],
	Checklists: ["My Checklists", "List"],
	ChecklistDetail: ["My Checklists", "List"],
}
const pageTitle = computed(
	() => (PAGE_TITLES[route.name] || (route.name === "Chat" ? ["Chat"] : ["Personal Cockpit"])).map((part) => __(part)).join(" · ")
)
</script>
