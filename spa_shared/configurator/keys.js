// Keyboard of the configurator (#2246): 1–9 choose, Enter continue, ← back, S skip, ? why we ask,
// Esc closes. Only Esc works while the focus is in a text field, so typing is never an answer.

const NOT_TEXT_INPUTS = new Set(["button", "checkbox", "radio", "submit", "reset", "file", "range", "color"])

/** Whether typing in `target` would type text (inputs, textareas, selects, contenteditable). */
export function isTextField(target) {
	if (!target || !target.tagName) return false
	const tag = target.tagName.toLowerCase()
	if (tag === "textarea" || tag === "select") return true
	if (tag === "input") return !NOT_TEXT_INPUTS.has((target.type || "text").toLowerCase())
	return Boolean(target.isContentEditable)
}

/**
 * The configurator action for a keydown event, or null.
 * @returns {{action: "choose", index: number} | {action: "next"|"back"|"skip"|"why"|"escape"} | null}
 */
export function shortcut(event) {
	if (event.altKey || event.ctrlKey || event.metaKey) return null
	const target = event.target
	// An open dialog (a module's details, #2375) keeps its keys: Esc closes it natively, nothing acts behind it.
	if (target?.closest?.("dialog[open]")) return null
	if (event.key === "Escape") return { action: "escape" }
	if (isTextField(target)) return null
	if (/^[1-9]$/.test(event.key)) return { action: "choose", index: Number(event.key) - 1 }
	switch (event.key) {
		case "Enter": {
			// A focused button or link does its own thing on Enter.
			const tag = target?.tagName?.toLowerCase()
			return tag === "button" || tag === "a" ? null : { action: "next" }
		}
		case "ArrowLeft":
			// in a radio group the arrows move between the choices (#2378), on a slider they change it (#2381)
			return target?.type === "radio" || target?.type === "range" ? null : { action: "back" }
		case "s":
		case "S":
			return { action: "skip" }
		case "?":
			return { action: "why" }
		default:
			return null
	}
}

/**
 * Whether the page consumes the key of `hit` (preventDefault). Every action but Esc does: a digit that adds a
 * special date must not also type into the date field the choice focuses, and Enter or S must not reach the
 * next screen's field. Esc stays native, so it still closes dialogs and leaves fields.
 */
export function consumesKey(hit) {
	return Boolean(hit) && hit.action !== "escape"
}
