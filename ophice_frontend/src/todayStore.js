// Today's priorities (#2489), one state for the "Today" menu and the dialog on my own chip: an issue
// put on today there shows up here at once.
import { reactive } from "vue"
import { call } from "frappe-ui"

const API = "phamos.api.ophice_today"

export const today = reactive({ items: [], suggestions: [], others: 0, closed: false, loaded: false, failed: false })

// Only the answer to the newest request counts. A read that is served while a change is being saved
// may not know it yet: it is dropped, and the day is read again once everything is saved.
let asked = 0
let saving = 0
let readAgain = false

function show(day) {
	Object.assign(today, day, { loaded: true, failed: false })
}

export async function loadToday() {
	if (saving) {
		readAgain = true
		return
	}
	const mine = ++asked
	try {
		const day = await call(`${API}.get_today`)
		if (mine === asked) show(day)
	} catch {
		today.failed = !today.loaded
	}
}

async function change(method, args) {
	if (saving) readAgain = true
	const mine = ++asked
	saving += 1
	try {
		const day = await call(`${API}.${method}`, args)
		if (mine === asked) show(day)
		return day
	} catch (e) {
		readAgain = true
		throw e
	} finally {
		saving -= 1
		if (!saving && readAgain) {
			readAgain = false
			loadToday()
		}
	}
}

/** My open ToDos with these words, also those that are not among `suggestions`. */
export const findTodos = (text) => call(`${API}.find_todos`, { text })
export const addPriority = (description) => change("add_priority", { description })
export const planToday = (todo) => change("plan_today", { todo })
export const unplanToday = (todo) => change("unplan_today", { todo })
export const planGitlabIssue = (name) => change("plan_gitlab_issue", { name })
export const setDone = (todo, done) => change("set_done", { todo, done: done ? 1 : 0 })
