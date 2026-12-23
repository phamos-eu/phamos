<template>
	<!--
		"Today" (#2489): my timer and today's priorities, always in view on the map. Folded or as a
		strip it still shows the running time. The priorities are "My Day" of the Personal Cockpit;
		planning, sorting and closing the day stay there. Starting, pausing and stopping happen in here
		too: nothing opens on top of the map (PM, 2026-12-23).
	-->
	<FloatingMenu class="ophice-today flex-shrink-0" :class="{ 'ophice-today--reminds': reminder }" name="today" icon="check-square" :title="size === 'icon' && reminder ? `${__('Today')}: ${reminder}` : __('Today')" :size="size" :docked="docked" :on-card="onCard" @update:size="(next) => $emit('size', next)">
		<template v-if="session" #icon>
			<span class="px-2 font-mono text-sm tabular-nums" :class="clockClass" data-testid="today-clock">{{ clock }}</span>
		</template>
		<template #default="{ open }">
			<!-- A strip: the time and how far I am; a click shows the rest. -->
			<div v-if="!open" class="flex flex-col items-center gap-1" data-testid="today-strip">
				<button v-if="timer.state?.available" type="button" class="ophice-today__tile" :title="reminder || (session ? session.project_name : __('Start timer'))" @click="$emit('size', 'open')">
					<span v-if="session" class="font-mono text-sm tabular-nums" :class="clockClass" data-testid="today-clock">{{ clock }}</span>
					<FeatherIcon v-else name="play" class="h-4 w-4" />
				</button>
				<button type="button" class="ophice-today__tile" :title="__('Priorities')" data-testid="today-progress" @click="$emit('size', 'open')">
					<FeatherIcon name="check-square" class="h-4 w-4" />
					<span v-if="today.items.length" class="text-[11px] tabular-nums">{{ __("{0} of {1}", [doneCount, today.items.length]) }}</span>
				</button>
			</div>
			<div v-else class="px-3 text-sm">
				<template v-if="timer.state?.available">
					<div class="-mx-1 pb-2" data-testid="today-timer"><TimerControl narrow :start-button="reminderAction !== 'start'" @step="(open) => (stepOpen = open)" /></div>
					<TimerReminder v-if="reminder" :text="reminder" :button="reminderButton" :busy="pausing" @act="react" @not-now="notNow" />
				</template>
				<!-- Never just missing: say why there is no timer. -->
				<p v-else-if="timer.loaded" class="pb-2 text-xs text-ink-gray-5" data-testid="today-no-timer">
					{{ timer.state ? __("Timers need an active Employee linked to your user.") : __("The timer could not be loaded.") }}
				</p>
				<section :class="{ 'border-t border-outline-gray-1 pt-2': timer.loaded }" :aria-label="__('Priorities')">
					<div class="flex items-center gap-2 text-xs text-ink-gray-5">
						<span class="flex-1 font-medium">{{ __("Priorities") }}</span>
						<span
							v-if="today.items.length"
							class="tabular-nums"
							:class="{ 'text-ink-amber-4': openCount > (today.cap || 6) }"
							:title="__('{0} of at most {1} ToDos', [openCount, today.cap || 6])"
							data-testid="today-progress"
						>{{ __("{0} of {1} done", [doneCount, today.items.length]) }}</span>
					</div>
					<ul class="pt-1">
						<li
							v-for="item in today.items"
							:key="item.todo"
							class="group flex items-center gap-2 rounded-md px-1.5 py-1"
							:class="isRunningFor(item, session) ? 'bg-surface-blue-2' : 'hover:bg-surface-gray-2'"
							data-testid="today-item"
						>
							<input
								type="checkbox"
								class="rounded border-outline-gray-4"
								:class="{ 'bg-surface-white': !item.done }"
								:checked="item.done"
								:disabled="Boolean(busy)"
								:aria-label="item.done ? __('Open again: {0}', [item.summary]) : __('Done: {0}', [item.summary])"
								@change="act(item.todo, () => setDone(item.todo, $event.target.checked), $event)"
							/>
							<span class="min-w-0 flex-1 truncate" :class="item.done ? 'text-ink-gray-4 line-through' : 'text-ink-gray-9'" :title="item.summary">{{ item.summary }}</span>
							<span v-if="item.overdue && !item.done" class="flex-shrink-0 text-xs text-ink-red-4">{{ __("overdue") }}</span>
							<span v-if="isRunningFor(item, session)" class="flex-shrink-0 text-xs text-ink-blue-3" data-testid="today-running">{{ session.state === "paused" ? __("paused") : __("running") }}</span>
							<button
								v-else-if="timer.state?.available && !item.done"
								type="button"
								class="ophice-today__button"
								:title="__('Start the timer for this')"
								:aria-label="__('Start the timer for {0}', [item.summary])"
								data-testid="today-play"
								@click="play(item)"
							>
								<FeatherIcon name="play" class="h-3.5 w-3.5" />
							</button>
						</li>
					</ul>
					<p v-if="today.loaded && !today.items.length" class="py-1 text-xs text-ink-gray-5" data-testid="today-empty">{{ emptyText }}</p>
					<template v-if="today.loaded && !today.closed">
						<!-- Always there: typing finds one of my ToDos below, Enter adds a new one. -->
						<form class="py-1" @submit.prevent="add">
							<input
								v-model="text"
								type="text"
								maxlength="140"
								class="form-input w-full rounded border-outline-gray-2 bg-surface-gray-2 text-sm text-ink-gray-9"
								:placeholder="__('Find or add a ToDo')"
								:aria-label="__('Find or add a ToDo')"
								:readonly="busy === 'add'"
								data-testid="today-add-input"
								@keydown.esc.stop.prevent="$event.target.blur()"
							/>
						</form>
						<!-- My other open ToDos, one click away, also once something is planned (PM, 2026-12-23). -->
						<div v-if="today.suggestions.length" class="pt-1" data-testid="today-others">
							<div class="flex items-center gap-2 text-xs text-ink-gray-5">
								<span class="flex-1 font-medium">{{ __("Open ToDos") }}</span>
								<span class="tabular-nums">{{ found.length }}</span>
							</div>
							<p v-if="!found.length" class="py-1 text-xs text-ink-gray-5">{{ __("None found. Enter adds it as a new one.") }}</p>
							<div class="-mx-1 max-h-44 overflow-y-auto px-1">
								<button
									v-for="todo in found"
									:key="todo.todo"
									type="button"
									class="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-gray-2"
									:title="`${__('Put it on today')}: ${todo.summary}`"
									:disabled="Boolean(busy)"
									data-testid="today-suggestion"
									@click="pick(todo)"
								>
									<FeatherIcon name="plus" class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" />
									<span class="min-w-0 flex-1 truncate text-ink-gray-7">{{ todo.summary }}</span>
									<span v-if="todo.reason" class="flex-shrink-0 text-xs text-ink-gray-5">{{ reasons[todo.reason] }}</span>
								</button>
							</div>
						</div>
					</template>
					<p v-if="today.failed" class="py-1 text-xs text-ink-red-4">{{ __("Your priorities could not be loaded.") }}</p>
				</section>
			</div>
		</template>
	</FloatingMenu>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { FeatherIcon } from "frappe-ui"
import TimerControl from "@spa/components/timesheet/TimerControl.vue"
import { useUserRealtime } from "@spa/composables/useUserRealtime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { countdown, liveBreak, liveElapsed } from "@spa/utils/timerClock.js"
import { activeSession, loadTimer, requestTimerStartFor, requestTimerStop, timer } from "@spa/timerStore.js"
import FloatingMenu from "./FloatingMenu.vue"
import TimerReminder from "./TimerReminder.vue"
import { useTimerReminder } from "../composables/useTimerReminder.js"
import { addPriority, loadToday, planToday, setDone, today } from "../todayStore.js"
import { isRunningFor, matching, sameAs, shortClock, timerPreset } from "../utils/today.js"

const props = defineProps({
	/** "icon", "strip" or "open" */
	size: { type: String, required: true },
	docked: { type: Boolean, default: false },
	onCard: { type: Function, default: () => {} },
	/** Remind me to start, pause or stop my timer (#2494), and my status on the map for it */
	remind: { type: Boolean, default: false },
	status: { type: Object, default: null },
})
defineEmits(["size"])

// The clock as in TimerControl: down from the expected time, or the break's while paused.
const tick = ref(Date.now())
const session = computed(() => activeSession())
const clockState = computed(() => {
	const s = session.value
	if (!s) return { text: "", over: false }
	const since = (tick.value - timer.loadedAt) / 1000
	return s.state === "paused" ? countdown(s.break_expected, liveBreak(s, timer.state?.server_now, since)) : countdown(s.expected_time, liveElapsed(s, since))
})
const clock = computed(() => shortClock(clockState.value.text))
const clockClass = computed(() => {
	if (clockState.value.over) return "text-ink-red-4"
	return session.value?.state === "running" ? "text-ink-green-3" : "text-ink-amber-3"
})

// A soft colour and one line when the timer needs me (#2494).
const stepOpen = ref(false)
const { text: reminder, action: reminderAction, button: reminderButton, pausing, react, notNow } = useTimerReminder({
	on: () => props.remind,
	status: () => props.status,
	busy: () => stepOpen.value,
	tick,
})

const doneCount = computed(() => today.items.filter((item) => item.done).length)
const openCount = computed(() => today.items.length - doneCount.value)
const reasons = {
	leftovers: __("left over"),
	overdue: __("overdue"),
	due_today: __("due today"),
	important: __("important"),
	this_week: __("this week"),
}
const emptyText = computed(() => (today.closed ? __("Done for the day.") : __("Nothing planned for today yet.")))

const busy = ref("")
async function act(key, work, event) {
	busy.value = key
	try {
		await work()
		return true
	} catch (e) {
		// The box shows what is stored, not what was clicked.
		if (event) event.target.checked = !event.target.checked
		notify.error(e?.messages?.[0] || e?.message || __("That did not work."))
		return false
	} finally {
		busy.value = ""
	}
}

// The field keeps the keyboard, so the next one can follow at once.
const text = ref("")
const found = computed(() => matching(today.suggestions, text.value))
async function add() {
	const wanted = text.value.trim()
	if (!wanted) return
	const existing = sameAs(today.suggestions, wanted)
	if (await act("add", () => (existing ? planToday(existing.todo) : addPriority(wanted)))) text.value = ""
}
async function pick(todo) {
	if (await act(todo.todo, () => planToday(todo.todo))) text.value = ""
}

/** Start on this one; what runs is stopped first, in the same place. */
async function play(item) {
	if (session.value && !(await requestTimerStop())) return
	requestTimerStartFor(timerPreset(item))
}

// Changed in the Personal Cockpit, in Desk or in another window: follow it here. My Day itself sends
// no event, so coming back to the window reads it too, and a slow clock turns the page at midnight.
useUserRealtime("cockpit_timer_changed", loadTimer, { debounceMs: 300 })
useUserRealtime("cockpit_checkin_changed", loadTimer, { debounceMs: 300 })
useUserRealtime("cockpit_todos_changed", loadToday, { debounceMs: 500 })
function reload() {
	if (document.hidden) return
	loadToday()
	loadTimer()
}
defineExpose({ reload })
const RELOAD_MS = 5 * 60 * 1000
let ticker = null
let reloader = null
onMounted(() => {
	reload()
	ticker = setInterval(() => (tick.value = Date.now()), 1000)
	reloader = setInterval(reload, RELOAD_MS)
	document.addEventListener("visibilitychange", reload)
})
onBeforeUnmount(() => {
	clearInterval(ticker)
	clearInterval(reloader)
	document.removeEventListener("visibilitychange", reload)
})
</script>

<style scoped>
/* A tint, no blinking: it comes and goes slowly. */
.ophice-today {
	transition: background-color 600ms ease, border-color 600ms ease;
}
.ophice-today--reminds {
	border-color: var(--outline-amber-2);
	background-color: color-mix(in srgb, var(--surface-amber-2) 65%, var(--surface-white));
}
.ophice-today__button {
	display: flex;
	flex-shrink: 0;
	align-items: center;
	justify-content: center;
	width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-6);
}
.ophice-today__button:hover {
	background: var(--surface-gray-3);
	color: var(--ink-gray-9);
}
.ophice-today__tile {
	display: flex;
	min-width: 2.75rem;
	flex-direction: column;
	align-items: center;
	gap: 0.125rem;
	border-radius: 0.5rem;
	padding: 0.375rem 0.25rem;
	color: var(--ink-gray-7);
}
.ophice-today__tile:hover {
	background: var(--surface-gray-2);
}
</style>
