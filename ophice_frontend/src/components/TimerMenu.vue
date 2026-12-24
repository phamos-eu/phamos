<template>
	<!--
		My timesheet timer (#2489), a menu of its own above "Today" (PM, 2026-12-24): always in view,
		folded or as a strip it still shows the running time. Starting, pausing and stopping happen in
		here: nothing opens on top of the map (PM, 2026-12-23).
	-->
	<FloatingMenu class="ophice-timer" :class="{ 'ophice-timer--reminds': reminder }" name="timer" icon="clock" :title="size === 'icon' && reminder ? `${__('Timer')}: ${reminder}` : __('Timer')" :size="size" :docked="docked" :on-card="onCard" @update:size="(next) => $emit('size', next)" @keydown="spacePresses" @click="letGo">
		<template v-if="session" #icon>
			<span class="px-2 font-mono text-sm tabular-nums" :class="clockClass" data-testid="timer-clock">{{ clock }}</span>
		</template>
		<template #default="{ open }">
			<!-- A strip: the time, or play, which opens the start form. -->
			<div v-if="!open" class="flex flex-col items-center" data-testid="timer-strip">
				<button type="button" class="ophice-timer__tile" :title="reminder || (session ? session.project_name : noTimer || __('Start timer'))" data-testid="timer-strip-button" @click="openTimer">
					<span v-if="session" class="font-mono text-sm tabular-nums" :class="clockClass" data-testid="timer-clock">{{ clock }}</span>
					<FeatherIcon v-else name="play" class="h-4 w-4" :class="{ 'opacity-40': noTimer }" />
				</button>
			</div>
			<div v-else class="px-3 text-sm">
				<template v-if="timer.state?.available">
					<div class="-mx-1" :class="{ 'pb-2': reminder || fitting }" data-testid="timer-control"><TimerControl narrow :start-button="reminderAction !== 'start'" @step="(isOpen) => (stepOpen = isOpen)" @started="(project) => $emit('started', project)" /></div>
					<TimerReminder v-if="reminder" :text="reminder" :button="reminderButton" :busy="pausing" @act="react" @not-now="putAway" />
					<!-- The project of the place I stand in (#2493); never beside a reminder. -->
					<div v-else-if="fitting" class="flex items-center gap-2 px-1.5" role="note" :title="__('Fits this place: {0}', [fitting.project_name])" data-testid="timer-place">
						<FeatherIcon name="map-pin" class="h-3.5 w-3.5 flex-shrink-0 text-ink-gray-5" />
						<span class="min-w-0 flex-1 truncate text-ink-gray-7">{{ fitting.project_name }}</span>
						<button type="button" class="ophice-timer__button" :title="__('Start the timer for this')" :aria-label="__('Start the timer for {0}', [fitting.project_name])" data-testid="timer-place-play" @click="startFor(timerPreset(fitting))">
							<FeatherIcon name="play" class="h-3.5 w-3.5" />
						</button>
					</div>
				</template>
				<!-- Never just missing: say why there is no timer. -->
				<p v-else-if="noTimer" class="text-xs text-ink-gray-5" data-testid="timer-none">{{ noTimer }}</p>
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
import { countdown, liveBreak, liveElapsed } from "@spa/utils/timerClock.js"
import { activeSession, loadTimer, requestTimerStart, requestTimerStartFor, requestTimerStop, timer } from "@spa/timerStore.js"
import FloatingMenu from "./FloatingMenu.vue"
import TimerReminder from "./TimerReminder.vue"
import { useTimerReminder } from "../composables/useTimerReminder.js"
import { letGo, spacePresses } from "../utils/cardKeys.js"
import { shortClock, timerPreset } from "../utils/today.js"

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
// started: (project) I started a timer in here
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
/** Why there is no timer; nothing while it loads. */
const noTimer = computed(() => {
	if (!timer.loaded || timer.state?.available) return ""
	return timer.state ? __("Timers need an active Employee linked to your user.") : __("The timer could not be loaded.")
})

// A soft colour and one line when the timer needs me (#2494).
const stepOpen = ref(false)
// Folded, the step is gone with the control: nothing else says that it closed.
watch(
	() => props.size,
	(size) => size !== "open" && (stepOpen.value = false)
)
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
async function start() {
	if (props.offer) await startFor(timerPreset(props.offer))
	else requestTimerStart()
}

/** The steps are only there once the menu is open. */
async function unfold() {
	emit("size", "open")
	await nextTick()
}

/** From the strip: the whole menu, with the start form open when nothing runs. */
async function openTimer() {
	await unfold()
	if (!timer.state?.available || timer.state.session) return
	// While the menu reminds me, this is its Start button.
	if (reminderAction.value === "start") await start()
	else requestTimerStart()
}

/** Play on a ToDo ("Today"), a GitLab issue (my own chip) or the place: the start form for it; what
    runs is stopped first, in here too. */
async function startFor(preset) {
	await unfold()
	if (session.value && !(await requestTimerStop())) return
	requestTimerStartFor(preset)
}

// Changed in the Personal Cockpit, in Desk or in another window: follow it here.
useUserRealtime("cockpit_timer_changed", loadTimer, { debounceMs: 300 })
useUserRealtime("cockpit_checkin_changed", loadTimer, { debounceMs: 300 })
function reload() {
	if (!document.hidden) loadTimer()
}
defineExpose({ reload, startFor })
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
/* Low windows: "Today" below gives way first. A tint, no blinking: it comes and goes slowly. */
.ophice-timer {
	min-height: 2.5rem;
	transition: background-color 600ms ease, border-color 600ms ease;
}
.ophice-timer--reminds {
	border-color: var(--outline-amber-2);
	background-color: color-mix(in srgb, var(--surface-amber-2) 65%, var(--surface-white));
}
.ophice-timer__button {
	display: flex;
	flex-shrink: 0;
	align-items: center;
	justify-content: center;
	width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-6);
}
.ophice-timer__button:hover {
	background: var(--surface-gray-3);
	color: var(--ink-gray-9);
}
.ophice-timer__tile {
	display: flex;
	min-width: 2.75rem;
	align-items: center;
	justify-content: center;
	border-radius: 0.5rem;
	padding: 0.375rem 0.25rem;
	color: var(--ink-gray-7);
}
.ophice-timer__tile:hover {
	background: var(--surface-gray-2);
}
</style>
