// Today's priorities (#2489), one state for the "Today" menu and the dialog on my own chip: an issue
// put on today there shows up here at once.
import { reactive } from "vue"
import { call } from "frappe-ui"

const API = "phamos.api.ophice_today"

export const today = reactive({ items: [], suggestions: [], closed: false, loaded: false, failed: false })

// Only the newest answer counts: a slow read must not undo a tick.
let asked = 0

async function ask(method, args) {
	const mine = ++asked
	const day = await call(`${API}.${method}`, args)
	if (mine === asked) Object.assign(today, day, { loaded: true, failed: false })
	return day
}

export async function loadToday() {
	try {
		await ask("get_today")
	} catch {
		today.failed = !today.loaded
	}
}

export const addPriority = (description) => ask("add_priority", { description })
export const planToday = (todo) => ask("plan_today", { todo })
export const planGitlabIssue = (name) => ask("plan_gitlab_issue", { name })
export const setDone = (todo, done) => ask("set_done", { todo, done: done ? 1 : 0 })
