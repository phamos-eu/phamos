/** Words of the shared calendar (#2479): times, dates, and links inside descriptions. */
import { fromIso, toIso } from "../configurator/weeks.js"
import { userLocale } from "../utils/datetime.js"
import { __ } from "../utils/i18n.js"

const pad = (n) => String(n).padStart(2, "0")

/** "09:05" of a local Date. */
export function hourMinute(date) {
	return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function dateText(date, options) {
	return new Intl.DateTimeFormat(userLocale(), options).format(date)
}

/** Heading of the days shown: "21 – 27 December 2026", or one day in full. */
export function daysTitle(days) {
	const first = fromIso(days[0])
	const last = fromIso(days[days.length - 1])
	if (days.length === 1) return dateText(first, { weekday: "long", day: "numeric", month: "long", year: "numeric" })
	return new Intl.DateTimeFormat(userLocale(), { day: "numeric", month: "long", year: "numeric" }).formatRange(first, last)
}

/** When an item takes place, for the side panel and for screen readers. */
export function whenText(item) {
	const day = { weekday: "short", day: "numeric", month: "long", year: "numeric" }
	const first = dateText(item.start, day)
	if (item.allDay) {
		const last = dateText(new Date(item.end.getTime() - 1), day)
		return first === last ? `${first}, ${__("all day")}` : `${first} – ${last}`
	}
	const from = hourMinute(item.start)
	if (!(item.end > item.start)) return `${first}, ${from}`
	const last = dateText(item.end, day)
	const until = hourMinute(item.end)
	return first === last ? `${first}, ${from}–${until}` : `${first}, ${from} – ${last}, ${until}`
}

/** "Updated 2 minutes ago". Both Dates are in the same time zone. */
export function updatedText(updated, now) {
	const minutes = Math.floor((now - updated) / 60000)
	if (minutes < 1) return __("Updated just now")
	if (minutes === 1) return __("Updated 1 minute ago")
	if (minutes < 60) return __("Updated {0} minutes ago", [minutes])
	return __("Updated at {0}", [hourMinute(updated)])
}

/** Splits text into plain parts and web links: [{ text, href? }]. Only http and https become links. */
export function splitLinks(value) {
	const text = String(value || "")
	const parts = []
	let rest = 0
	for (const match of text.matchAll(/https?:\/\/[^\s<>"]+/g)) {
		// a full stop or bracket after an address belongs to the sentence
		const href = match[0].replace(/[.,;:!?)\]]+$/, "")
		if (match.index > rest) parts.push({ text: text.slice(rest, match.index) })
		parts.push({ text: href, href })
		rest = match.index + href.length
	}
	if (rest < text.length) parts.push({ text: text.slice(rest) })
	return parts
}

/** Title of an appointment. Of a busy time SOGo tells nothing but when it is (#2480). */
export function entryTitle(entry) {
	if (entry.state === "draft") return entry.title.trim() || __("New appointment")
	return entry.busy_only ? __("Busy") : entry.title || __("No title")
}

/** What sets an appointment apart, in words. */
export function entryFlags(entry) {
	const flags = []
	if (entry.cancelled) flags.push(__("Cancelled"))
	if (entry.private) flags.push(__("Private appointment"))
	if (entry.free) flags.push(__("Shown as free"))
	return flags
}

/** Where an appointment is on its way to Mailcow (#2483), in words; "" once it has arrived. */
export function stateText(entry) {
	const states = { sending: __("Sending…"), asking: __("Waiting for your answer"), failed: __("Not saved") }
	return states[entry.state] || (entry.sync_error && !entry.state ? __("The last change did not reach Mailcow") : "")
}

/** Why I can't change an appointment here; the words are those of READ_ONLY in phamos/api/shared_calendar.py. */
export function readOnlyText(entry) {
	const reasons = {
		invitation: __("Someone else invited to this appointment. Only they can change it."),
		repeating: __("Repeating appointments can only be changed in SOGo."),
		record: __("This appointment was made from another record. Please change it there."),
		unavailable: __("This appointment can be changed once Mailcow answers again."),
	}
	return reasons[entry.read_only] || ""
}

/** SOGo's own calendar at that day. An address it doesn't know opens its current week. */
export function sogoDayUrl(sogoUrl, date) {
	return `${sogoUrl}#!/calendar/day/${toIso(date).replace(/-/g, "")}`
}
