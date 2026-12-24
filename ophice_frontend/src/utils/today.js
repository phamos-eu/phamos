// The "Today" menu and the dialog on my own chip (#2488): what they say, without Vue.

/** "00:42:13" as "0:42", "+01:05:12" as "+1:05": the strip and the folded menu have little room. */
export function shortClock(text) {
	const match = /^(\+?)(\d+):(\d{2}):\d{2}$/.exec(text || "")
	return match ? `${match[1]}${Number(match[2])}:${match[3]}` : text || ""
}

/**
 * Whether the timer runs for this priority or GitLab issue: the ToDo it was started from (#2495), or
 * the same GitLab issue (#2492). A timer from an Action Panel knows no ToDo, so else: the same task, or
 * the same goal.
 */
export function isRunningFor(item, session) {
	if (!session || !["running", "paused"].includes(session.state)) return false
	if (item.todo && session.todo) return item.todo === session.todo
	if (item.gitlab_issue && session.gitlab_issue) return item.gitlab_issue === session.gitlab_issue
	if (item.task && session.task) return item.task === session.task
	return Boolean(item.summary) && (session.goal || "").trim() === item.summary.trim()
}

/** The one priority the timer runs for: with several ToDos on the same task, the one with its goal. */
export function runningTodo(items, session) {
	const fitting = items.filter((item) => isRunningFor(item, session))
	// The issue it is booked on says more than a title another ToDo may share (#2492).
	const onIssue = fitting.filter((item) => item.gitlab_issue && item.gitlab_issue === session.gitlab_issue)
	if (onIssue.length) return (onIssue.find((item) => !item.done) || onIssue[0]).todo
	const goal = (session?.goal || "").trim()
	return (fitting.find((item) => item.summary.trim() === goal) || fitting.find((item) => !item.done) || fitting[0])?.todo || null
}

/** What a priority belongs to, as far as its own text does not say it: "Ophice › Draw the map", "Ophice › #12". */
export function belongsTo(item) {
	const work = item.task_subject || (item.issue_id ? `#${item.issue_id}` : "")
	return [item.project_name, work].filter((part) => part && !item.summary.includes(part)).join(" › ")
}

/** My time on a priority today as "1:20"; "" for less than a minute. `running`: what its timer adds. */
export function timeToday(item, running = 0) {
	const minutes = Math.floor((item.seconds_today || 0) / 60) + running
	return minutes ? `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, "0")}` : ""
}

/** The ToDos that contain every word of what is typed; nothing typed: all. */
export function matching(todos, text) {
	const words = (text || "").toLowerCase().split(/\s+/).filter(Boolean)
	return todos.filter((todo) => words.every((word) => todo.summary.toLowerCase().includes(word)))
}

/** What the start dialog is filled in with for a priority or a GitLab issue. */
export function timerPreset(item) {
	return {
		project: item.project || "",
		project_name: item.project_name || "",
		task: item.task || "",
		goal: item.summary || "",
		minutes: item.estimate_minutes || null,
		gitlab_issue: item.gitlab_issue || "",
		issue_id: item.issue_id || "",
		todo: item.todo || "",
	}
}

/**
 * How free I am now, from today's appointments in order (all-day ones and those that do
 * not block the time say nothing about it).
 * @returns {{kind: "free"|"busy"|"rest", until: Date|null}}  rest: nothing more today
 */
export function freeUntil(rows, now = new Date()) {
	const timed = rows.filter((row) => !row.all_day && !row.free).map((row) => ({ start: new Date(row.start), end: new Date(row.end) }))
	let busyUntil = null
	for (const { start, end } of timed) {
		// Back to back or overlapping: busy until the last of them ends.
		if (start <= (busyUntil || now) && end > (busyUntil || now)) busyUntil = end
	}
	if (busyUntil) return { kind: "busy", until: busyUntil }
	const next = timed.find((row) => row.start > now)
	return next ? { kind: "free", until: next.start } : { kind: "rest", until: null }
}
