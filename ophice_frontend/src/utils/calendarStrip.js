// The strip in the dialog on a chip (#2481): one person's day from 08:00 to 18:00, and in words how
// free they are now. Works on items as in spa_shared/calendar/layout.js, without Vue.
import { toIso } from "@spa/configurator/weeks.js"
import { FROM, UNTIL } from "@spa/calendar/freeTimes.js"
import { DAY_MINUTES } from "@spa/calendar/layout.js"
import { entryTitle, hourMinute } from "@spa/calendar/text.js"
import { __ } from "@spa/utils/i18n.js"
import { minuteOfDay } from "@spa/utils/timelineLayout.js"
import { freeUntil } from "./today.js"

const percent = (minute) => (100 * (minute - FROM)) / (UNTIL - FROM)

/** Where a minute of the day is on the strip in percent, null when it is outside. */
export function onStrip(minute) {
	return minute >= FROM && minute <= UNTIL ? percent(minute) : null
}

/** What touches that day and takes time. */
function busyItems(items, day) {
	return items.filter(({ entry, start, end }) => !entry.free && !entry.cancelled && toIso(start) <= day && toIso(new Date(end - 1)) >= day)
}

/** The busy parts of the strip: [{ left, width }] in percent. */
export function busyParts(items, day) {
	return busyItems(items, day)
		.map(({ start, end }) => {
			const from = Math.max(FROM, toIso(start) < day ? 0 : minuteOfDay(start))
			const until = Math.min(UNTIL, toIso(end) > day ? DAY_MINUTES : minuteOfDay(end))
			return { left: percent(from), width: percent(until) - percent(from) }
		})
		.filter((part) => part.width > 0)
}

/**
 * "Free until 14:00". `complete` false: some appointments are hidden from me, so "free" can't be said.
 * @param {Date} now  in the reader's time zone, like the items
 */
export function stripText(items, now, complete = true) {
	const today = busyItems(items, toIso(now))
	const whole = today.find((item) => item.allDay)
	if (whole) return __("{0}, all day", [entryTitle(whole.entry)])
	const rows = today.map(({ start, end }) => ({ start, end })).sort((a, b) => a.start - b.start)
	const { kind, until } = freeUntil(rows, now)
	if (kind === "busy") return toIso(until) > toIso(now) ? __("Busy for the rest of the day") : __("Busy until {0}", [hourMinute(until)])
	if (!complete) return __("Some appointments are hidden")
	return kind === "free" ? __("Free until {0}", [hourMinute(until)]) : __("Free for the rest of the day")
}
