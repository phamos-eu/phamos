// The user's timesheet timer (#1572), shared by the top-bar control and other parts of the
// cockpit (the check-out guard). Loaded at start, refreshed on `cockpit_timer_changed`, when
// the tab becomes visible, and after every action.
import { reactive } from "vue"
import { call } from "frappe-ui"
import spaConfig from "@/config"

export const timer = reactive({
	state: null,
	loaded: false,
	loadedAt: 0,
	// Set by requestTimerStop(): the control opens its stop dialog and resolves when done.
	stopRequest: null,
	// Bumped by requestTimerStart(): the control opens its start dialog (e.g. from a Create menu).
	startRequest: 0,
	// What that dialog is filled in with, or null: { project, project_name, task, goal, minutes,
	// gitlab_issue, issue_id, todo }. The last three: the GitLab issue the time is booked on (#2492)
	// and the ToDo it was started from (#2495).
	startPreset: null,
})

let inflight = null

export function setTimer(state) {
	timer.state = state || null
	timer.loaded = true
	timer.loadedAt = Date.now()
}

export async function loadTimer() {
	if (!inflight) {
		inflight = call(`${spaConfig.api}.get_timer_state`)
			.then(setTimer)
			// What is known stays: a failed read must not take away a running timer, or a half-written form.
			.catch(() => timer.state || setTimer(null))
			.finally(() => (inflight = null))
	}
	return inflight
}

export function activeSession(state = timer.state) {
	const session = state?.session
	return session && ["running", "paused"].includes(session.state) ? session : null
}

// Ask the top-bar control to stop the running timer. Resolves true once it is stopped and
// submitted, false when the user cancels.
export function requestTimerStop() {
	return new Promise((resolve) => {
		timer.stopRequest = { resolve }
	})
}

export function requestTimerStart() {
	timer.startPreset = null
	timer.startRequest += 1
}

/** The start dialog for a piece of work (a ToDo on the ophice's "Today" menu, #2489), filled in. */
export function requestTimerStartFor(preset) {
	timer.startPreset = preset
	timer.startRequest += 1
}
