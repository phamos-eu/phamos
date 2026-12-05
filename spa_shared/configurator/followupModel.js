// Follow-up questions (#1787): which questions show and which are still missing. The server checks the same
// rules again (phamos/configurator/followups/__init__.py clean_answers); this only keeps the page honest.

/** The answer's key: "question" for set-level questions, "question|item" inside a block. */
export function answerKey(question) {
	return question.item ? `${question.key}|${question.item}` : question.key
}

function empty(value) {
	return value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)
}

/** Whether `question` shows, given its show_if ({key: value or [values]}) and the answers so far. */
export function isShown(question, values) {
	const rules = question.show_if || {}
	return Object.entries(rules).every(([key, allowed]) => {
		const value = question.item && values[`${key}|${question.item}`] !== undefined ? values[`${key}|${question.item}`] : values[key]
		const options = Array.isArray(allowed) ? allowed : [allowed]
		// a multi answer is a list: one of its options is enough
		return (Array.isArray(value) ? value : [value]).some((one) => options.includes(one))
	})
}

function filled(cell) {
	return cell !== undefined && cell !== null && String(cell).trim() !== ""
}

/** The rows of a table with at least one cell filled. */
export function tableRows(question, value) {
	return (Array.isArray(value) ? value : []).filter((row) => row && question.columns.some((c) => filled(row[c.key])))
}

/** A table row lacking a required cell. */
function incomplete(question, row) {
	return question.columns.some((c) => c.required && !filled(row[c.key]))
}

/** The questions that show and still need an answer, in page order: required and empty, or a table row half filled. */
export function missingRequired(sections, values) {
	const missing = []
	for (const section of sections || []) {
		for (const question of section.questions || []) {
			if (!isShown(question, values)) continue
			const value = values[answerKey(question)]
			if (question.type === "table") {
				const rows = tableRows(question, value)
				if (rows.some((row) => incomplete(question, row)) || (question.required && !rows.length)) missing.push(question)
			} else if (question.required && empty(value)) missing.push(question)
		}
	}
	return missing
}

/** "{0} … {1}" with the values filled in. */
export function fill(text, args) {
	return String(text || "").replace(/\{(\d+)\}/g, (match, i) => (args[i] !== undefined ? args[i] : match))
}

/** For a question with sum_of: the message when its answered parts do not add up to it, else "". */
export function sumMismatch(question, values) {
	if (!question.sum_of) return ""
	const number = (v) => (filled(v) && Number.isFinite(Number(v)) ? Number(v) : null)
	const total = number(values[answerKey(question)])
	const parts = question.sum_of.map((key) => number(values[question.item ? `${key}|${question.item}` : key]))
	if (total === null || parts.some((p) => p === null)) return ""
	const added = parts.reduce((a, b) => a + b, 0)
	return Math.abs(added - total) > 0.001 ? fill(question.sum_message, [added, total]) : ""
}

/** The first question that shows and whose parts do not add up to it, with its message; null when all fit. */
export function firstSumMismatch(sections, values) {
	for (const section of sections || []) {
		for (const question of section.questions || []) {
			const message = isShown(question, values) ? sumMismatch(question, values) : ""
			if (message) return { question, message }
		}
	}
	return null
}

/** The answers of the questions that show; hidden answers are not sent. */
export function visibleAnswers(sections, values) {
	const result = {}
	for (const section of sections || []) {
		for (const question of section.questions || []) {
			const key = answerKey(question)
			if (!isShown(question, values) || empty(values[key])) continue
			result[key] = question.type === "table" ? tableRows(question, values[key]) : values[key]
		}
	}
	return result
}

/** "Set 2 of 5 · part 1 of 3", or less when there is less to say. */
export function progressLabel(page, __) {
	const parts = []
	if (page.set_number && page.set_count) parts.push(__("Set {0} of {1}", [page.set_number, page.set_count]))
	if (page.part_count > 1) parts.push(__("part {0} of {1}", [page.part, page.part_count]))
	return parts.join(" · ")
}

/** "About a minute" or "About 3 minutes". */
export function aboutMinutes(minutes, __) {
	return Number(minutes) === 1 ? __("About a minute") : __("About {0} minutes", [minutes])
}
