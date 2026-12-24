/**
 * Times at which everybody shown is free (#2481): Monday to Friday, 08:00 to 18:00 in the reader's
 * time zone, without public holidays and without what is over already.
 *
 * A calendar one can't read, or not completely, is not free. So ask `unreadable` first and mark
 * nothing while it names someone. Free of Vue and the DOM, so it can be unit-tested.
 */
import { fromIso, toIso } from "../configurator/weeks.js"
import { minuteOfDay } from "../utils/timelineLayout.js"
import { DAY_MINUTES } from "./layout.js"

export const FROM = 8 * 60
export const UNTIL = 18 * 60
/** Shorter gaps are no time for a meeting, and only make the calendar restless. */
export const MIN_FREE = 30

/** The people whose calendar isn't there as a whole, so nothing can be said about common times. */
export function unreadable(people) {
	return people.filter((person) => !person.available || !person.complete)
}

/**
 * @param {Array<{entry, start: Date, end: Date}>} items  everybody's appointments, as in layout.js
 * @param {string[]} days  "YYYY-MM-DD"
 * @param {{now: Date, daysOff?: string[]}} options
 * @returns {Object<string, Array<{top: number, bottom: number}>>} per day, in minutes of the day
 */
export function commonFreeTimes(items, days, { now, daysOff = [] }) {
	const busy = items.filter(({ entry, start, end }) => !entry.free && !entry.cancelled && end > start)
	return Object.fromEntries(days.map((day) => [day, isWorkday(day, daysOff) ? gaps(busy, day, now) : []]))
}

function isWorkday(day, daysOff) {
	return ![0, 6].includes(fromIso(day).getDay()) && !daysOff.includes(day)
}

function gaps(busy, day, now) {
	const today = toIso(now)
	if (day < today) return []
	// from the next quarter of an hour on, today
	let from = day === today ? Math.max(FROM, Math.ceil(minuteOfDay(now) / 15) * 15) : FROM
	const taken = busy
		.filter(({ start, end }) => toIso(start) <= day && toIso(end) >= day)
		.map(({ start, end }) => ({
			top: toIso(start) < day ? 0 : minuteOfDay(start),
			bottom: toIso(end) > day ? DAY_MINUTES : minuteOfDay(end),
		}))
		.sort((a, b) => a.top - b.top)
	const free = []
	for (const { top, bottom } of [...taken, { top: UNTIL, bottom: UNTIL }]) {
		const until = Math.min(top, UNTIL)
		if (until - from >= MIN_FREE) free.push({ top: from, bottom: until })
		from = Math.max(from, bottom)
	}
	return free
}
