// Weeks for the configurator's calendar (#2379). Weeks start on Monday and are numbered by ISO 8601.
// Dates are "YYYY-MM-DD" strings read and written in local time, so a visitor's time zone never moves a day.

const DAY = 24 * 60 * 60 * 1000

/** "YYYY-MM-DD" → a local Date at midnight, or null. */
export function fromIso(value) {
	const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "")
	if (!match) return null
	const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
	return Number.isNaN(date.getTime()) ? null : date
}

/** A local Date → "YYYY-MM-DD". */
export function toIso(date) {
	const pad = (n) => String(n).padStart(2, "0")
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** `days` days after `date` (before, if negative); counts calendar days, so daylight saving can't shift it. */
export function addDays(date, days) {
	return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)
}

/** The same day `months` months later, at most the last day of that month (31 Jan + 1 → 28 Feb). */
export function addMonths(date, months) {
	const last = new Date(date.getFullYear(), date.getMonth() + months + 1, 0).getDate()
	return new Date(date.getFullYear(), date.getMonth() + months, Math.min(date.getDate(), last))
}

/** The Monday of the week `date` lies in. */
export function mondayOf(date) {
	return addDays(date, -((date.getDay() + 6) % 7))
}

/** "YYYY-MM-DD" → the Monday of its week as "YYYY-MM-DD"; "" for anything else. */
export function mondayIso(value) {
	const date = fromIso(value)
	return date ? toIso(mondayOf(date)) : ""
}

/** The ISO 8601 week of `date`: {year, week}. The week belongs to the year its Thursday is in. */
export function isoWeek(date) {
	const thursday = addDays(mondayOf(date), 3)
	const firstThursday = addDays(mondayOf(new Date(thursday.getFullYear(), 0, 4)), 3)
	return { year: thursday.getFullYear(), week: 1 + Math.round((thursday - firstThursday) / (7 * DAY)) }
}

/** Whole weeks from the start week to the go-live week (Mondays as "YYYY-MM-DD"), or null. */
export function weeksBetween(start, end) {
	const a = fromIso(start)
	const b = fromIso(end)
	if (!a || !b) return null
	return Math.round((mondayOf(b) - mondayOf(a)) / (7 * DAY))
}

/** A week is in the past once its Monday is before this week's Monday; this week can still be chosen. */
export function isPastWeek(monday, today = new Date()) {
	const date = fromIso(monday)
	return !date || mondayOf(date) < mondayOf(today)
}

/**
 * The months the calendar shows, from the month of `today` on: [{year, month, weeks}], each week
 * {monday, week, main, days: [{iso, day, inMonth}]}. A week that spans two months appears in both. `main` is true in
 * the month that has four or more of its days, and only there is it marked when it is chosen (#2615). At both ends
 * of the calendar, where that month isn't shown, the week is marked in the month that is.
 */
export function calendarMonths(today = new Date(), count = 19) {
	const months = []
	for (let i = 0; i < count; i++) {
		const first = new Date(today.getFullYear(), today.getMonth() + i, 1)
		const last = new Date(first.getFullYear(), first.getMonth() + 1, 0)
		const weeks = []
		for (let monday = mondayOf(first); monday <= last; monday = addDays(monday, 7)) {
			const days = []
			for (let d = 0; d < 7; d++) {
				const day = addDays(monday, d)
				days.push({ iso: toIso(day), day: day.getDate(), inMonth: day.getMonth() === first.getMonth() })
			}
			// the month with most of the days is the one the Thursday is in
			const thursday = addDays(monday, 3)
			const main = thursday < first ? i === 0 : thursday > last ? i === count - 1 : true
			weeks.push({ monday: toIso(monday), week: isoWeek(monday).week, main, days })
		}
		months.push({ year: first.getFullYear(), month: first.getMonth(), weeks })
	}
	return months
}

/** Which of the two a click sets when the visitor hasn't chosen: the start first, then the go-live. */
export function nextTarget({ start = "" }) {
	return start ? "goLive" : "start"
}

/**
 * The start and go-live weeks after a click on the week of `monday`; `target` is "start" or "goLive".
 * Setting the start keeps a go-live that is still later, otherwise the go-live goes. Setting the go-live on or
 * before the start (or with no start) moves the start there instead, since a go-live can't come first.
 */
export function pickWeek({ start = "", goLive = "" }, monday, target = nextTarget({ start })) {
	if (target === "start" || !start || monday <= start) {
		return { start: monday, goLive: goLive > monday ? goLive : "" }
	}
	return { start, goLive: monday }
}

/**
 * The months the calendar shows, as {first, count} (indexes into `calendarMonths`), so that every chosen date is
 * in view at once (#2615). `dates` are the month indexes of the chosen weeks, `focus` the one being changed or -1.
 * Nothing moves while all dates are in view. If they span more than `max` months, the one being changed is shown.
 */
export function monthWindow({ first = 0, count = 0 }, dates, focus, { min, max, total }) {
	const clamp = (value, size) => Math.max(0, Math.min(value, total - size))
	const size = Math.max(min, Math.min(count, max))
	const start = clamp(first, size)
	const inView = (month) => month >= start && month < start + size
	if (dates.every(inView)) return { first: start, count: size }

	const low = Math.min(...dates)
	const span = Math.max(...dates) - low + 1
	if (span <= max) {
		// either the small or the large calendar, never an odd number of months in between
		const fitted = span > min ? max : min
		return { first: clamp(low, fitted), count: fitted }
	}
	if (focus < 0 || (focus >= start && focus < start + max)) return { first: clamp(start, max), count: max }
	return { first: clamp(focus < start ? focus : focus - max + 1, max), count: max }
}

/**
 * A colour number (from 0) for every key, as a Map. A key keeps the number it had in `previous`, so a module never
 * changes its colour because another one got or lost a date; a new key takes the lowest free number (#2615).
 */
export function keepColors(previous, keys) {
	const kept = new Map(keys.filter((key) => previous.has(key)).map((key) => [key, previous.get(key)]))
	const used = new Set(kept.values())
	for (const key of keys) {
		if (kept.has(key)) continue
		let free = 0
		while (used.has(free)) free++
		used.add(free)
		kept.set(key, free)
	}
	return kept
}
