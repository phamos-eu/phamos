/**
 * Pointing at times in the calendar grid (#2483): clicking on free time, dragging over it, moving an
 * appointment and changing its length. Minutes count from midnight, Dates are local. Free of Vue and
 * the DOM, so it can be unit-tested.
 */
import { addDays, fromIso } from "../configurator/weeks.js"
import { DAY_MINUTES } from "./layout.js"

/** Dragging goes in quarters of an hour, a click takes the half hour it is in. */
export const STEP = 15
const CLICK_STEP = 30
const CLICK_LENGTH = 60
/** Pixels the mouse may tremble before a click becomes a drag. */
export const THRESHOLD = 4

const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
const snap = (minute) => Math.round(minute / STEP) * STEP

/** The Date at a minute of a day. By the clock, so it is right on the days the clocks change too. */
export function timeAt(day, minute) {
	const date = fromIso(day)
	return new Date(date.getFullYear(), date.getMonth(), date.getDate(), 0, minute)
}

/** A click on free time: one hour from the half hour clicked. */
export function clickRange(day, minute) {
	const from = clamp(Math.floor(minute / CLICK_STEP) * CLICK_STEP, 0, DAY_MINUTES - CLICK_STEP)
	return { start: timeAt(day, from), end: timeAt(day, Math.min(from + CLICK_LENGTH, DAY_MINUTES)) }
}

/** Dragging over free time, up or down. */
export function dragRange(day, from, to) {
	const [a, b] = [snap(from), snap(to)].sort((x, y) => x - y)
	const first = clamp(a, 0, DAY_MINUTES - STEP)
	return { start: timeAt(day, first), end: timeAt(day, clamp(b, first + STEP, DAY_MINUTES)) }
}

/** An appointment moved by whole days and by minutes; its length by the clock stays. */
export function moved({ start, end }, days, minutes) {
	const by = snap(minutes)
	const shift = (date) =>
		new Date(date.getFullYear(), date.getMonth(), date.getDate() + days, date.getHours(), date.getMinutes() + by, date.getSeconds())
	return { start: shift(start), end: shift(end) }
}

/** The lower edge dragged to a minute of `day`; at least a quarter of an hour stays. */
export function resized({ start }, day, minute) {
	const end = timeAt(day, clamp(snap(minute), 0, DAY_MINUTES))
	const shortest = new Date(start.getTime() + STEP * 60000)
	return { start, end: end > shortest ? end : shortest }
}

/** The next half hour of today when it is in view, else 09:00 on the first day in view. */
export function nextFreeStart(days, today, nowMinute) {
	if (!days.includes(today) || nowMinute >= DAY_MINUTES - CLICK_STEP) return clickRange(days[0], 9 * 60)
	return clickRange(today, Math.ceil(nowMinute / CLICK_STEP) * CLICK_STEP)
}

/** Whole days: `end` is midnight after the last one, as everywhere in the grid. */
export function wholeDay(day) {
	return { start: fromIso(day), end: addDays(fromIso(day), 1), allDay: true }
}
