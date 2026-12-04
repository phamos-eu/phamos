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
		return (Array.isArray(allowed) ? allowed : [allowed]).includes(value)
	})
}

/** The required questions that show and have no answer yet, in page order. */
export function missingRequired(sections, values) {
	const missing = []
	for (const section of sections || []) {
		for (const question of section.questions || []) {
			if (question.required && isShown(question, values) && empty(values[answerKey(question)])) missing.push(question)
		}
	}
	return missing
}

/** The answers of the questions that show; hidden answers are not sent. */
export function visibleAnswers(sections, values) {
	const result = {}
	for (const section of sections || []) {
		for (const question of section.questions || []) {
			const key = answerKey(question)
			if (isShown(question, values) && !empty(values[key])) result[key] = values[key]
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
