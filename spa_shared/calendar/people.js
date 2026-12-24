/**
 * Several people in the shared calendar (#2481): their colours, how many still fit in a week, and
 * what to say about each. Rows are those of phamos.api.people_calendars.get_calendars.
 */
import { __ } from "../utils/i18n.js"

export const MAX_PEOPLE = 10
/** Up to this many calendars share the days of a week; more get one day with a column each. */
export const WEEK_PEOPLE = 3

// Blue is always me, so "Show mine" doesn't change anybody's colour.
const MINE = "var(--chart-series-1)"
const OTHERS = ["var(--chart-series-2)", "var(--chart-series-3)", MINE]

export function viewFor(count) {
	return count > WEEK_PEOPLE ? "people" : "week"
}

/**
 * The calendars shown, for `people` of CalendarView; mine comes first.
 * @param {Array} rows  the others
 * @param {object|null} mine  { id, label, image, available } while my own is shown
 */
export function shownPeople(rows, mine = null) {
	const others = rows.map((row, index) => ({
		id: row.calendar,
		label: row.full_name || row.calendar,
		image: row.image || "",
		// in columns the name is above it, so the colour only tells me from the others
		color: rows.length + (mine ? 1 : 0) > WEEK_PEOPLE ? OTHERS[0] : OTHERS[index],
		available: row.available,
		complete: row.complete,
		loading: row.loading,
		status: statusText(row),
		row,
	}))
	return mine ? [{ complete: true, status: "", ...mine, color: MINE, mine: true }, ...others] : others
}

/** What to know about a person's calendar, "" when everything is there. */
export function statusText(row) {
	if (row.available) {
		if (!row.complete) return __("Some appointments are hidden")
		return row.level === "busy" ? __("Busy times only") : ""
	}
	if (row.loading) return __("Loading…")
	return {
		not_shared: __("Not shared with you"),
		no_calendar: __("Calendar not connected"),
		slow: __("Mailcow is slow to answer"),
		not_connected: __("Connect your calendar first"),
	}[row.reason] || __("Mailcow is not answering")
}

/** The oldest copy on screen counts; "" while there is none. Times are "YYYY-MM-DD HH:MM:SS". */
export function oldestUpdate(times) {
	return times.filter(Boolean).sort()[0] || ""
}

/** "Ben", "Ben and Carla", "Ben, Carla and 2 more". */
export function namesText(names) {
	if (names.length < 2) return names[0] || ""
	if (names.length === 2) return __("{0} and {1}", names)
	if (names.length === 3) return __("{0}, {1} and {2}", names)
	return __("{0}, {1} and {2} more", [names[0], names[1], names.length - 2])
}

/** A remembered selection of mailboxes; [] when it is not one. */
export function parsePeople(text) {
	try {
		const people = JSON.parse(text || "[]")
		return Array.isArray(people) ? people.filter((id) => id && typeof id === "string").slice(0, MAX_PEOPLE) : []
	} catch {
		return []
	}
}
