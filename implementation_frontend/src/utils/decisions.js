// The Decisions page's logic without Vue or the DOM (#2242), so Vitest covers it: grouping the
// plan changes of get_changes (#2241) by who must act, showing their values, where a change's
// record lives in the cockpit, and which decisions need a reason.

import dayjs from "dayjs"
import { formatHours } from "./hours.js"

export const AWAITING = "Applied – awaiting customer"
// Still open: a proposal, one both agreed that waits for its meeting, a direct edit the customer
// hasn't confirmed, a dispute not settled yet.
const OPEN_STATUSES = ["Proposed", "Agreed", AWAITING, "Disputed"]

// The whitelisted decisions (implementation_change.py), what each asks of the viewer (#2219
// decision 13), its button text (translated where it shows, actionLabel) and whether it is the
// row's main button.
export const ACTIONS = {
	agree: { method: "agree_change", reason: null, label: "Agree", primary: true },
	reject: { method: "reject_change", reason: "required", label: "Reject" },
	withdraw: { method: "withdraw_change", reason: "optional", label: "Withdraw" },
	confirm: { method: "confirm_change", reason: null, label: "Confirm", primary: true },
	dispute: { method: "dispute_change", reason: "required", label: "Dispute" },
}

/** A decision's button text. `translate` is `__`. */
export function actionLabel(action, translate) {
	return translate(ACTIONS[action]?.label || action)
}

/** The button style of a decision: the one that moves the change forward stands out. */
export function actionVariant(action) {
	return ACTIONS[action]?.primary ? "solid" : "subtle"
}
export const CHANGE_API = "phamos.phamos.doctype.implementation_change.implementation_change"

/**
 * The page's three groups: what waits for the viewer's side, what is open for the other side
 * (or waits for its meeting), and the history. Each keeps get_changes' order (newest first).
 */
export function groupChanges(changes, side) {
	const groups = { mine: [], others: [], history: [] }
	for (const change of changes || []) {
		if (side && change.waiting_for === side) groups.mine.push(change)
		else if (OPEN_STATUSES.includes(change.status)) groups.others.push(change)
		else groups.history.push(change)
	}
	return groups
}

const LEVEL_FIELDS = ["target_level", "current_level"]
const HOUR_FIELDS = ["estimate_from", "estimate_to"]

/** A date value as get_changes sends it ("2026-07-31", or a datetime). */
function isDateString(value) {
	return typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value)
}

/** One value as people read it: a date, a level, a list, or "—". */
export function formatValue(field, value) {
	if (value === null || value === undefined || value === "") return "—"
	if (Array.isArray(value)) return value.join(", ")
	if (LEVEL_FIELDS.includes(field)) return `L${value}`
	// 0 is a chapter without an estimate (#2553)
	if (HOUR_FIELDS.includes(field)) return Number(value) ? `${formatHours(value)} h` : "—"
	if (isDateString(value)) return dayjs(value).format("D MMM YYYY")
	return String(value)
}

/** Days a date value moves (new − old), for "+7 d"; null when either side isn't a date. */
export function shiftDays(oldValue, newValue) {
	if (!isDateString(oldValue) || !isDateString(newValue)) return null
	return dayjs(newValue.slice(0, 10)).diff(dayjs(oldValue.slice(0, 10)), "day")
}

/**
 * A change's values as lines: label, old → new as text, and the shift of a date. A value that
 * only repeats what the row already names (a new feature's title: "— → its title") is left out.
 */
export function valueLines(change) {
	const label = change?.target?.label
	return (change?.values || [])
		.filter((v) => !((v.old === null || v.old === undefined || v.old === "") && label && v.new === label))
		.map((v) => ({
			field: v.field,
			label: v.label || v.field,
			old: formatValue(v.field, v.old),
			new: formatValue(v.field, v.new),
			shift: shiftDays(v.old, v.new),
		}))
}

/** "+7 d" / "−3 d" for a shift, "" for none. `translate` is `__`. */
export function shiftLabel(days, translate = (text, args) => text.replace(/\{(\d+)\}/g, (_, i) => args?.[i] ?? "")) {
	if (!days) return ""
	return days > 0 ? translate("+{0} d", [days]) : translate("{0} d", [days])
}

/** What a change is about, as the row and the dialog name it. */
export function targetName(change) {
	return change?.target?.label || change?.target?.name || ""
}

/** Where the changed record lives in the cockpit: a chapter on the Roadmap, a feature in its panel,
 * an order on the Milestones page. */
export function targetRoute(change, implementation) {
	const { doctype, name } = change?.target || {}
	const params = { implementation }
	// an order of chapters or milestones (#2552)
	if (change?.change_type === "Rank" && doctype !== "Implementation Release") return { name: "Milestones", params }
	if (doctype === "Implementation Chapter" && name) return { name: "Roadmap", params, query: { chapter: name } }
	if (doctype === "Implementation Feature" && name) return { name: "FeatureDetail", params: { ...params, feature: name } }
	if (doctype === "Implementation Release") return { name: "Features", params }
	return { name: "Overview", params }
}

/** Whether a decision needs a reason ("required"), may have one ("optional") or asks none (null). */
export function reasonFor(action) {
	return ACTIONS[action]?.reason ?? null
}

/** The decision's text to show after it went through, from the status the server returns. */
export function doneMessage(action, status, translate = (text) => text) {
	if (action === "agree") {
		return status === "Applied"
			? translate("Agreed. The change is applied.")
			: translate("Agreed. It is applied when its Planning meeting is submitted.")
	}
	return {
		reject: translate("Rejected."),
		withdraw: translate("Withdrawn."),
		confirm: translate("Confirmed."),
		dispute: translate("Disputed. It goes on the next meeting's agenda."),
	}[action]
}

/** Whether a change is an order of chapters or milestones (#2552) that was applied. */
export function isOrderInForce(change) {
	return change.change_type === "Rank" && change.target.doctype !== "Implementation Release" && Boolean(change.applied_on)
}
