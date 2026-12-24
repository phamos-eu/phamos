/** Words and list changes of the Sharing panel (#2480). Data as phamos.api.calendar_access returns it. */
import { __ } from "../utils/i18n.js"

/** What a person sees of my calendar. */
export function shareText(share) {
	if (share.may_change) return __("May change appointments")
	return share.level === "details" ? __("Sees details") : __("Sees busy times")
}

/** Everyone without a share of their own sees something: a warning, or "" when they see nothing. */
export function everyoneText(level) {
	if (level === "details") return __("Everyone with a mailbox sees your appointments with title and place.")
	return level === "busy" ? __("Everyone with a mailbox sees when you are busy.") : ""
}

const CHOICES = [
	{ decision: "details", label: "Approve", variant: "solid" },
	{ decision: "busy", label: "Busy times only", variant: "outline" },
	{ decision: "decline", label: "Decline", variant: "outline" },
]

/** A request in words with the answers to choose from. Who sees busy times already asks for details. */
export function requestRow(request, access) {
	if (request.calendar_name) {
		return { text: __("{0} asks to see the calendar of {1}", [request.full_name, request.calendar_name]), choices: CHOICES }
	}
	const share = access.shares.find((row) => row.person === request.person)
	const seesBusy = (share?.level || access.everyone) === "busy"
	return {
		text: seesBusy
			? __("{0} asks to see details of your calendar", [request.full_name])
			: __("{0} asks to see your calendar", [request.full_name]),
		choices: CHOICES.filter((choice) => !(seesBusy && choice.decision === "busy")),
	}
}

/** What I see of a colleague's calendar. */
export function calendarText(calendar) {
	if (!calendar.connected) return __("Calendar not connected")
	return {
		details: __("You see details"),
		busy: __("You see busy times"),
		none: __("Not shared with you"),
	}[calendar.level] || __("SOGo did not answer")
}

/** Label of the button that asks for (more) access, "" when there is nothing to ask for. */
export function askLabel(calendar) {
	if (!calendar.connected || calendar.requested) return ""
	return { none: __("Ask for access"), busy: __("Ask to see details") }[calendar.level] || ""
}

export function matches(row, query) {
	const words = String(query || "").trim().toLowerCase().split(/\s+/)
	const text = `${row.full_name} ${row.calendar || ""}`.toLowerCase()
	return words.every((word) => text.includes(word))
}

/**
 * My list with one person's new row, or without them when `share` is empty. Same order as the server's.
 * With `calendar`, the list of that team or department (#2482).
 */
export function withShare(access, person, share, calendar = "") {
	if (calendar) {
		const groups = access.groups.map((group) => (group.calendar === calendar ? withShare(group, person, share) : group))
		return { ...access, groups }
	}
	const shares = access.shares.filter((row) => row.person !== person)
	if (share) shares.push(share)
	shares.sort(
		(a, b) => (a.set_by === "busy_times") - (b.set_by === "busy_times") || a.full_name.localeCompare(b.full_name)
	)
	return { ...access, shares }
}

/** Calendars of teams and departments I decide about, with somebody whose access I can withdraw. */
export function groupsWithShares(access) {
	return (access.groups || []).filter((group) => group.shares.length)
}

export function withoutRequest(access, name) {
	return { ...access, requests: access.requests.filter((request) => request.name !== name) }
}

export function asRequested(access, calendar) {
	const calendars = access.calendars.map((row) => (row.calendar === calendar ? { ...row, requested: true } : row))
	return { ...access, calendars }
}
