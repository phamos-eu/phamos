<template>
	<!--
		"Today" (#2489): my timer and today's priorities, always in view on the map. Folded or as a
		strip it still shows the running time. The priorities are "My Day" of the Personal Cockpit;
		planning, sorting and closing the day stay there. Starting, pausing and stopping happen in here
		too: nothing opens on top of the map (PM, 2026-12-23).
	-->
	<FloatingMenu class="ophice-today flex-shrink-0" :class="{ 'ophice-today--reminds': reminder }" name="today" icon="check-square" :title="size === 'icon' && reminder ? `${__('Today')}: ${reminder}` : __('Today')" :size="size" :docked="docked" :on-card="onCard" @update:size="(next) => $emit('size', next)" @keydown="spacePresses" @click="letGo">
		<template v-if="session" #icon>
			<span class="px-2 font-mono text-sm tabular-nums" :class="clockClass" data-testid="today-clock">{{ clock }}</span>
		</template>
		<template #default="{ open }">
			<!-- A strip: the time (or play, which opens the start form) and how far I am. -->
			<div v-if="!open" class="flex flex-col items-center gap-1" data-testid="today-strip">
				<button v-if="timer.state?.available" type="button" class="ophice-today__tile" :title="reminder || (session ? session.project_name : __('Start timer'))" data-testid="today-strip-timer" @click="openTimer">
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
					<div class="-mx-1 pb-2" data-testid="today-timer"><TimerControl narrow :start-button="reminderAction !== 'start'" @step="(open) => (stepOpen = open)" @started="(project) => $emit('started', project)" /></div>
					<TimerReminder v-if="reminder" :text="reminder" :button="reminderButton" :busy="pausing" @act="react" @not-now="putAway" />
					<!-- The project of the place I stand in (#2493); never beside a reminder. -->
					<div v-else-if="fitting" class="flex items-center gap-2 px-1.5 pb-2.5" role="note" :title="__('Fits this place: {0}', [fitting.project_name])" data-testid="today-place">
						<FeatherIcon name="map-pin" class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" />
						<span class="min-w-0 flex-1 truncate text-ink-gray-7">{{ fitting.project_name }}</span>
						<button type="button" class="ophice-today__button" :title="__('Start the timer for this')" :aria-label="__('Start the timer for {0}', [fitting.project_name])" data-testid="today-place-play" @click="play(fitting)">
							<FeatherIcon name="play" class="h-3.5 w-3.5" />
						</button>
					</div>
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
							:class="item.todo === running ? 'bg-surface-blue-2' : 'hover:bg-surface-gray-2'"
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
							<div class="min-w-0 flex-1">
								<div class="truncate" :class="item.done ? 'text-ink-gray-4 line-through' : 'text-ink-gray-9'" :title="item.summary">{{ item.summary }}</div>
								<!-- What it belongs to and my own time on it (#2495); no line without either. -->
								<div v-if="belongsTo(item) || spent(item)" class="flex gap-2 text-xs text-ink-gray-5" data-testid="today-work">
									<span v-if="belongsTo(item)" class="truncate" :title="belongsTo(item)">{{ belongsTo(item) }}</span>
									<span v-if="spent(item)" class="flex-shrink-0 tabular-nums">{{ __("{0} today", [spent(item)]) }}</span>
								</div>
							</div>
							<span v-if="item.overdue && !item.done" class="flex-shrink-0 text-xs text-ink-red-4">{{ __("overdue") }}</span>
							<!-- One click put it here, so one click takes it off again. -->
							<button
								v-if="!item.done && !today.closed && item.todo !== running"
								type="button"
								class="ophice-today__button ophice-today__button--quiet"
								:title="__('Not today')"
								:aria-label="__('Take {0} off today', [item.summary])"
								:disabled="Boolean(busy)"
								data-testid="today-unplan"
								@click="act(item.todo, () => unplanToday(item.todo))"
							>
								<FeatherIcon name="x" class="h-3.5 w-3.5" />
							</button>
							<span v-if="item.todo === running" class="flex-shrink-0 text-xs text-ink-blue-3" data-testid="today-running">{{ session.state === "paused" ? __("paused") : __("running") }}</span>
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
						<!-- Always there: typing finds one of my ToDos below, the arrows pick it, Enter adds a new one. -->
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
								:aria-activedescendant="marked ? `today-todo-${marked.todo}` : undefined"
								@keydown.esc.stop.prevent="$event.target.blur()"
								@keydown.down.prevent="mark(1)"
								@keydown.up.prevent="mark(-1)"
							/>
						</form>
						<!-- My other open ToDos, one click away, also once something is planned (PM, 2026-12-23). -->
						<div v-if="today.suggestions.length" class="pt-1" data-testid="today-others">
							<div class="flex items-center gap-2 text-xs text-ink-gray-5">
								<span class="flex-1 font-medium">{{ __("Open ToDos") }}</span>
								<span class="tabular-nums" data-testid="today-others-count">{{ text.trim() ? found.length : today.others }}</span>
							</div>
							<p v-if="!found.length && !searching" class="py-1 text-xs text-ink-gray-5">{{ __("None found. Enter adds it as a new one.") }}</p>
							<div class="-mx-1 max-h-44 overflow-y-auto px-1">
								<div
									v-for="todo in found"
									:id="`today-todo-${todo.todo}`"
									:key="todo.todo"
									class="group flex items-center gap-2 rounded-md px-1.5 hover:bg-surface-gray-2"
									:class="{ 'bg-surface-gray-3': marked === todo }"
									data-testid="today-suggestion"
								>
								<button
									type="button"
									class="flex min-w-0 flex-1 items-center gap-2 py-1 text-left"
									:title="`${__('Put it on today')}: ${todo.summary}`"
									:disabled="Boolean(busy)"
									data-testid="today-plan"
									@click="pick(todo)"
								>
									<FeatherIcon name="plus" class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" />
									<span class="min-w-0 flex-1 truncate text-ink-gray-7">{{ todo.summary }}</span>
									<span v-if="todo.reason" class="flex-shrink-0 text-xs text-ink-gray-5">{{ reasons[todo.reason] }}</span>
								</button>
								<button
									v-if="timer.state?.available"
									type="button"
									class="ophice-today__button ophice-today__button--quiet"
									:title="__('Put it on today and start the timer')"
									:aria-label="__('Start the timer for {0}', [todo.summary])"
									:disabled="Boolean(busy)"
									data-testid="today-plan-play"
									@click="playNew(todo)"
								>
									<FeatherIcon name="play" class="h-3.5 w-3.5" />
								</button>
								</div>
								<p v-if="!text.trim() && today.others > today.suggestions.length" class="px-1.5 py-1 text-xs text-ink-gray-5" data-testid="today-more">
									{{ __("Type to find the other {0}.", [today.others - today.suggestions.length]) }}
								</p>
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
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import TimerControl from "@spa/components/timesheet/TimerControl.vue"
import { useUserRealtime } from "@spa/composables/useUserRealtime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { countdown, liveBreak, liveElapsed } from "@spa/utils/timerClock.js"
import { activeSession, loadTimer, requestTimerStart, requestTimerStartFor, requestTimerStop, timer } from "@spa/timerStore.js"
import FloatingMenu from "./FloatingMenu.vue"
import TimerReminder from "./TimerReminder.vue"
import { useTimerReminder } from "../composables/useTimerReminder.js"
import { addPriority, findTodos, loadToday, planToday, setDone, today, unplanToday } from "../todayStore.js"
import { letGo, spacePresses } from "../utils/cardKeys.js"
import { belongsTo, matching, runningTodo, shortClock, timerPreset, timeToday } from "../utils/today.js"

const props = defineProps({
	/** "icon", "strip" or "open" */
	size: { type: String, required: true },
	docked: { type: Boolean, default: false },
	onCard: { type: Function, default: () => {} },
	/** Remind me to start, pause or stop my timer (#2494), and my status on the map for it */
	remind: { type: Boolean, default: false },
	status: { type: Object, default: null },
	/** The project of the place I stand in (#2493): { project, project_name, place } or null */
	offer: { type: Object, default: null },
})
// started(project): I started a timer in here
const emit = defineEmits(["size", "started"])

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
	start,
})

// Where I stand says what I work on (#2493): offered, never started. Not while that timer runs, or
// nothing can be started.
const hushed = ref("")
const fitting = computed(() => {
	const offer = props.offer
	if (!offer || stepOpen.value || hushed.value === offer.place) return null
	const useful = session.value ? session.value.project !== offer.project : timer.state?.can_start
	return useful ? offer : null
})
// "Not now" to starting a timer means this one too, as long as I stay.
watch(() => props.offer?.place, () => (hushed.value = ""))
function putAway() {
	if (reminderAction.value === "start") hushed.value = props.offer?.place || ""
	notNow()
}
/** The start form, with the project of the place when there is one. */
function start() {
	if (props.offer) play(props.offer)
	else requestTimerStart()
}

const running = computed(() => runningTodo(today.items, session.value))
// Whole minutes the timer adds to its ToDo's time today; one that began yesterday counts there.
const runningMinutes = computed(() => {
	const s = session.value
	if (!s?.todo || String(s.from_time).slice(0, 10) !== String(timer.state.server_now).slice(0, 10)) return 0
	return Math.floor(liveElapsed(s, (tick.value - timer.loadedAt) / 1000) / 60)
})
const spent = (item) => timeToday(item, item.todo === session.value?.todo ? runningMinutes.value : 0)
// Stopped, here or elsewhere: its time is booked now.
watch(() => session.value?.name, (_, before) => before && loadToday())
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
// The menu knows my first 100; with more than that the server looks through all of them.
const answer = ref({ text: "", rows: [] })
const searching = computed(() => Boolean(text.value.trim()) && today.others > today.suggestions.length && answer.value.text !== text.value.trim())
const found = computed(() => {
	const here = matching(today.suggestions, text.value)
	if (!answer.value.text || answer.value.text !== text.value.trim()) return here
	const known = new Set([...here, ...today.items].map((row) => row.todo))
	return [...here, ...answer.value.rows.filter((row) => !known.has(row.todo))]
})
let soon = null
async function search() {
	const wanted = text.value.trim()
	const rows = await findTodos(wanted).catch(() => [])
	if (wanted === text.value.trim()) answer.value = { text: wanted, rows }
}
/** The one the arrow keys are on; typing starts over. */
const at = ref(-1)
const marked = computed(() => found.value[at.value] || null)
watch(text, () => {
	at.value = -1
	clearTimeout(soon)
	if (searching.value) soon = setTimeout(search, 250)
})
function mark(step) {
	at.value = Math.min(Math.max(at.value + step, -1), found.value.length - 1)
	nextTick(() => marked.value && document.getElementById(`today-todo-${marked.value.todo}`)?.scrollIntoView({ block: "nearest" }))
}
async function add() {
	// A second Enter while the first is on its way would add it twice.
	if (busy.value) return
	if (marked.value) return pick(marked.value)
	const wanted = text.value.trim()
	if (!wanted) return
	// An open one with the same text is taken instead of a second one; the server knows them all.
	if (await act("add", () => addPriority(wanted))) text.value = ""
}
async function pick(todo) {
	const done = await act(todo.todo, () => planToday(todo.todo))
	if (done) text.value = ""
	return done
}
/** Put it on today and start on it, in one click. */
async function playNew(todo) {
	if (!(await pick(todo))) return
	const item = today.items.find((row) => row.todo === todo.todo)
	if (item) play(item)
}

/** From the strip: the whole menu, with the start form open when nothing runs. */
async function openTimer() {
	emit("size", "open")
	await nextTick()
	if (timer.state?.session) return
	// While the menu reminds me, this is its Start button.
	if (reminderAction.value === "start") start()
	else requestTimerStart()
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
defineExpose({ reload, play })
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
	clearTimeout(soon)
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
/* There with the pointer or the keyboard on the row; always where nothing can hover. */
@media (hover: hover) {
	.ophice-today__button--quiet {
		opacity: 0;
	}
	.group:hover > .ophice-today__button--quiet,
	.group:focus-within > .ophice-today__button--quiet {
		opacity: 1;
	}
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
