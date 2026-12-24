// When the "Today" menu reminds me of my timesheet timer (#2494), without Vue. It only ever says
// something; starting, pausing and stopping take a click.
import { secondsBetween } from "@spa/utils/focusRules.js"
import { liveElapsed } from "@spa/utils/timerClock.js"

export const IDLE_SECONDS = 30 * 60
// "Well over" the expected time: a quarter of it, and never less than this.
export const OVER_SECONDS = 15 * 60
export const OVER_SHARE = 0.25
// The menu asks the server every 5 minutes. An older state means the computer slept: it could be about
// yesterday, so nothing is said until the next answer.
export const STALE_SECONDS = 15 * 60

/**
 * The one reminder that fits now, or null.
 *
 * @param {object} situation
 * @param {boolean} situation.on  my switch
 * @param {object|null} situation.state  the timer state of the server (get_timer_state)
 * @param {number} situation.sinceLoad  seconds since that state was loaded
 * @param {object|null} situation.status  my status on the map: { kind, until, since }
 * @param {Date} situation.now
 * @param {string[]} situation.answered  keys of the moments I already reacted to
 * @param {{day: string, kinds: string[]}|null} situation.putAway  "Not now", see putAwayToday()
 * @returns {{kind: "idle"|"away"|"over", action: "start"|"pause"|"stop", key: string, seconds: number}|null}
 *   key: the same as long as the moment lasts; seconds: without a timer, or over the expected time
 */
export function timerReminder({ on, state, sinceLoad = 0, status = null, now, answered = [], putAway = null }) {
	if (!on || !state?.available || sinceLoad > STALE_SECONDS) return null
	const moment = currentMoment(state, sinceLoad, status, now)
	if (!moment || answered.includes(moment.key)) return null
	return isPutAway(putAway, moment.kind, now) ? null : moment
}

function currentMoment(state, sinceLoad, status, now) {
	const session = state.session
	if (!session) {
		// Away or right back: I am not there to start one.
		if (!state.can_start || !state.idle_since || status?.kind) return null
		const seconds = secondsBetween(state.idle_since, state.server_now) + Math.floor(sinceLoad)
		return seconds >= IDLE_SECONDS ? { kind: "idle", action: "start", key: `idle:${state.idle_since}`, seconds } : null
	}
	// Paused, or waiting for the decision about the implementation's time limit: nothing is lost.
	if (session.state !== "running") return null
	if (status?.kind === "away") {
		// A break does not last until another day.
		const action = backOnAnotherDay(status, now) ? "stop" : "pause"
		return { kind: "away", action, key: `away:${status.since}:${session.name}`, seconds: 0 }
	}
	const seconds = liveElapsed(session, sinceLoad) - (session.expected_time || 0)
	if (!session.expected_time || seconds < Math.max(OVER_SECONDS, session.expected_time * OVER_SHARE)) return null
	return { kind: "over", action: "stop", key: `over:${session.name}`, seconds }
}

function backOnAnotherDay(status, now) {
	const until = new Date(status.until || NaN)
	return !Number.isNaN(until.getTime()) && until > now && dayOf(until) !== dayOf(now)
}

/** What the break is for and how long it takes, from my status; the server wants at least a minute. */
export function breakFrom(status, now, fallback) {
	const seconds = Math.round((new Date(status?.until || NaN) - now) / 1000)
	return { goal: status?.note?.trim() || fallback, seconds: Math.max(60, seconds || 0) }
}

/** The day on my own clock, as "2026-12-24". */
export function dayOf(date) {
	const pad = (n) => String(n).padStart(2, "0")
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function isPutAway(putAway, kind, now) {
	return putAway?.day === dayOf(now) && putAway.kinds.includes(kind)
}

/** "Not now": this kind for the rest of the day, with what was put away today already. */
export function putAwayToday(putAway, kind, now) {
	const day = dayOf(now)
	const before = putAway?.day === day ? putAway.kinds : []
	return { day, kinds: [...new Set([...before, kind])] }
}

/** What is stored in the browser; anything that is not ours counts as nothing. */
export function parsePutAway(text) {
	try {
		const value = JSON.parse(text)
		return typeof value?.day === "string" && Array.isArray(value.kinds) ? { day: value.day, kinds: value.kinds } : null
	} catch {
		return null
	}
}
