/**
 * Where appointments sit in the week and day grid of the shared calendar (#2479): whole-day bars in
 * lanes above the hours, timed boxes side by side where they overlap.
 *
 * Works on items `{ entry, start, end, allDay }`; `start` and `end` are local Dates in the reader's
 * time zone, for a whole-day entry midnight of the first and midnight after the last day. Days are
 * "YYYY-MM-DD". Free of Vue and the DOM, so it can be unit-tested.
 */
import { addDays, fromIso, toIso } from "../configurator/weeks.js"
import { minuteOfDay } from "../utils/timelineLayout.js"

export const DAY_MINUTES = 24 * 60
/** Shorter appointments are drawn this long, so their title can be read and clicked. */
export const MIN_MINUTES = 20
const DAY_MS = DAY_MINUTES * 60 * 1000

/** Whether `iso` is a real date; "2026-02-31" is not. */
export function isIsoDate(iso) {
	const date = fromIso(iso)
	return Boolean(date) && toIso(date) === iso
}

export function shiftDays(iso, days) {
	return toIso(addDays(fromIso(iso), days))
}

/** The seven days of the week around `iso`. `firstDay`: 0 = Sunday … 6 = Saturday. */
export function weekOf(iso, firstDay = 1) {
	const back = (fromIso(iso).getDay() - firstDay + 7) % 7
	return Array.from({ length: 7 }, (_, i) => shiftDays(iso, i - back))
}

/** Whole-day entries, and timed ones of 24 hours or more, are bars above the hours. */
export function isBar(item) {
	return item.allDay || item.end - item.start >= DAY_MS
}

/** The last day an item touches; an end at midnight belongs to the day before. */
function lastDay(item) {
	return toIso(item.end > item.start ? new Date(item.end.getTime() - 1) : item.start)
}

/**
 * Bars for the row above the hours.
 * @returns {Array<{item, lane, from, span, before, after}>} `from` is the index of the first day
 *   shown, `before` / `after` say that it goes on outside the days shown
 */
export function layoutBars(items, days) {
	const bars = []
	const final = days.length - 1
	for (const item of items) {
		if (!isBar(item)) continue
		const first = toIso(item.start)
		const last = lastDay(item)
		if (last < days[0] || first > days[final]) continue
		const before = first < days[0]
		const after = last > days[final]
		const from = before ? 0 : days.indexOf(first)
		const to = after ? final : days.indexOf(last)
		bars.push({ item, from, span: to - from + 1, before, after })
	}
	bars.sort((a, b) => a.from - b.from || b.span - a.span)
	const laneEnds = []
	for (const bar of bars) {
		const free = laneEnds.findIndex((end) => end <= bar.from)
		bar.lane = free === -1 ? laneEnds.length : free
		laneEnds[bar.lane] = bar.from + bar.span
	}
	return bars
}

/**
 * Timed boxes of one day.
 * @returns {Array<{item, top, bottom, left, width}>} `top` and `bottom` in minutes of the day,
 *   `left` and `width` as fractions of the column
 */
export function layoutDay(items, day) {
	const dayStart = fromIso(day)
	const dayEnd = addDays(dayStart, 1)
	const boxes = []
	for (const item of items) {
		if (isBar(item)) continue
		// an end at midnight does not touch the new day, an appointment without length does
		if (item.start >= dayEnd || (item.end <= dayStart && item.start < dayStart)) continue
		const start = item.start < dayStart ? 0 : minuteOfDay(item.start)
		const end = item.end >= dayEnd ? DAY_MINUTES : minuteOfDay(item.end)
		const top = Math.min(start, DAY_MINUTES - MIN_MINUTES)
		boxes.push({ item, top, bottom: Math.max(end, top + MIN_MINUTES) })
	}
	boxes.sort((a, b) => a.top - b.top || b.bottom - a.bottom)

	let group = []
	let groupEnd = -1
	for (const box of boxes) {
		if (box.top >= groupEnd) {
			spread(group)
			group = []
		}
		group.push(box)
		groupEnd = Math.max(groupEnd, box.bottom)
	}
	spread(group)
	return boxes
}

/** Columns for boxes that overlap directly or through others; each also takes free space to its right. */
function spread(group) {
	const columns = []
	const placed = group.map((box) => {
		let column = columns.findIndex((boxes) => boxes[boxes.length - 1].bottom <= box.top)
		if (column === -1) column = columns.push([]) - 1
		columns[column].push(box)
		return { box, column }
	})
	for (const { box, column } of placed) {
		let next = column + 1
		while (next < columns.length && !columns[next].some((b) => b.top < box.bottom && b.bottom > box.top)) next++
		box.left = column / columns.length
		box.width = (next - column) / columns.length
	}
}
