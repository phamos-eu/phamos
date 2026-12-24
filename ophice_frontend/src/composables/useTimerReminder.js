// The reminder of my timesheet timer on the timer's menu (#2494): what it says now, and what its two
// buttons do. The rules are in utils/timerReminder.js. That I was reminded stays in this browser:
// nothing about it goes to the server.
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { formatMinutes } from "@spa/utils/timerClock.js"
import { requestTimerStop, setTimer, timer } from "@spa/timerStore.js"
import spaConfig from "@/config"
import { breakFrom, parsePutAway, putAwayToday, timerReminder } from "../utils/timerReminder.js"

export const PUT_AWAY_KEY = "phamos_ophice_timer_reminders_put_away"

function readPutAway() {
	try {
		return parsePutAway(localStorage.getItem(PUT_AWAY_KEY))
	} catch {
		return null // private window
	}
}

/**
 * @param {object} options
 * @param {() => boolean} options.on  my switch
 * @param {() => object|null} options.status  my status on the map
 * @param {() => boolean} options.busy  a step of the timer is open: I am at it already
 * @param {import("vue").Ref<number>} options.tick  the clock, ms
 * @param {() => void|Promise<void>} options.start  opens the start form
 */
export function useTimerReminder({ on, status, busy, tick, start }) {
	const answered = ref([])
	const putAway = ref(readPutAway())
	const pausing = ref(false)

	const reminder = computed(() =>
		busy()
			? null
			: timerReminder({
					on: on(),
					state: timer.state,
					sinceLoad: (tick.value - timer.loadedAt) / 1000,
					status: status(),
					now: new Date(tick.value),
					answered: answered.value,
					putAway: putAway.value,
				})
	)
	// Plain values: they change once a minute, not with every tick.
	const action = computed(() => reminder.value?.action || "")
	const text = computed(() => {
		const { kind, seconds } = reminder.value || {}
		if (kind === "idle") return __("No timer for {0}", [formatMinutes(seconds)])
		if (kind === "away") return __("You are away, the timer is running")
		return kind === "over" ? __("{0} over the expected time", [formatMinutes(seconds)]) : ""
	})
	const button = computed(() => ({ start: __("Start"), pause: __("Pause"), stop: __("Stop") })[action.value] || "")

	/** The one button. Start and stop open their step below the timer; a break needs nothing more. */
	async function react() {
		const { action: wanted, key } = reminder.value || {}
		if (wanted === "pause") return pause()
		if (!wanted) return
		// Cancelled there, it does not come back for this moment.
		answered.value = [...answered.value, key]
		if (wanted === "start") await start()
		else await requestTimerStop()
	}

	async function pause() {
		if (pausing.value) return
		pausing.value = true
		const { goal, seconds } = breakFrom(status(), new Date(), __("Away"))
		try {
			setTimer(await call(`${spaConfig.api}.pause_timer`, { name: timer.state.session.name, break_goal: goal, break_expected_seconds: seconds }))
		} catch (e) {
			notify.error(e?.messages?.[0] || e?.message || __("Could not pause the timer"))
		} finally {
			pausing.value = false
		}
	}

	function notNow() {
		if (!reminder.value) return
		// Another window may have put one away meanwhile.
		putAway.value = putAwayToday(readPutAway() || putAway.value, reminder.value.kind, new Date())
		try {
			localStorage.setItem(PUT_AWAY_KEY, JSON.stringify(putAway.value))
		} catch {
			// private window: until the next reload
		}
	}

	// Put away in another window of mine: here too.
	const onStorage = (event) => event.key === PUT_AWAY_KEY && (putAway.value = readPutAway())
	onMounted(() => window.addEventListener("storage", onStorage))
	onBeforeUnmount(() => window.removeEventListener("storage", onStorage))

	return { text, action, button, pausing, react, notNow }
}
