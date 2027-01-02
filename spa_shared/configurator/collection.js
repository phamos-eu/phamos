// What a visitor collects on the website (#2609). It is the configurator's own saved progress (model.js), so
// website and configurator always show one list. Pure functions; `storage` is localStorage.

import { addFromLink, emptyAnswers, loadProgress, saveProgress, setDepth } from "./model.js"

/** The collected entries the configurator offers, in the order they were added. */
export function collected(storage, offered) {
	const byName = new Map(offered.map((entry) => [entry.name, entry]))
	return (loadProgress(storage)?.answers.modules || []).map((row) => byName.get(row.module)).filter(Boolean)
}

/** Whether anything was collected, known before the server was asked what it offers. */
export function hasCollected(storage) {
	return Boolean(loadProgress(storage)?.answers.modules.length)
}

// Every change starts from what is stored now, so two open tabs don't undo each other. The answers given in
// the configurator, and the question the visitor stopped at, stay as they are.
function change(storage, update) {
	const saved = loadProgress(storage)
	const answers = saved?.answers || emptyAnswers()
	update(answers)
	return saveProgress(storage, answers, saved?.screen || "intro")
}

/** @returns {boolean} false when it is not offered, or the browser refuses to store it */
export function collect(storage, name, offered) {
	let entry = null
	const stored = change(storage, (answers) => (entry = addFromLink(answers, name, offered)))
	return Boolean(entry) && stored
}

export function discard(storage, name) {
	return change(storage, (answers) => setDepth(answers, name, 0))
}
