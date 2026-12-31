/** The keys of the shared calendar, for My Calendar and the calendar card of the ophice. */
import { isPlainKey, isTypingTarget } from "../utils/shortcuts.js"
import { shiftDays } from "./layout.js"

/**
 * ← → a week or day, T today, R refresh, N new appointment, Del deletes the open one, Esc closes.
 * @param {object} calendar  { day, step: days to go, goTo, refresh, begin, removeSelected, closeSelected }
 * @param {object} more  further keys of the page, or others for the same
 * @returns {boolean} whether the key did something
 */
export function onCalendarKey(event, calendar, more = {}) {
	// Nobody types into "Show mine": the keys go on working after a click on it.
	const typing = isTypingTarget(event.target) && event.target.type !== "checkbox"
	if (event.defaultPrevented || !isPlainKey(event) || event.shiftKey || typing) return false
	const actions = {
		ArrowLeft: () => calendar.goTo(shiftDays(calendar.day, -calendar.step)),
		ArrowRight: () => calendar.goTo(shiftDays(calendar.day, calendar.step)),
		t: () => calendar.goTo(""),
		r: calendar.refresh,
		n: calendar.begin,
		Delete: calendar.removeSelected,
		Backspace: calendar.removeSelected,
		Escape: calendar.closeSelected,
		...more,
	}
	const action = actions[event.key.length === 1 ? event.key.toLowerCase() : event.key]
	if (!action) return false
	event.preventDefault()
	action()
	return true
}
