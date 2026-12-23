import { describe, expect, it } from "vitest"
import { freeUntil, isRunningFor, matching, runningTodo, sameAs, shortClock, timerPreset } from "./today.js"

describe("today (#2488)", () => {
	it("shortens the clock to hours and minutes", () => {
		expect(shortClock("00:42:13")).toBe("0:42")
		expect(shortClock("+01:05:12")).toBe("+1:05")
		expect(shortClock("12:00:00")).toBe("12:00")
		expect(shortClock("")).toBe("")
	})

	it("knows the priority the timer runs for: by task, else by goal", () => {
		const session = { state: "running", task: "TASK-1", goal: "Call Ben" }
		expect(isRunningFor({ task: "TASK-1", summary: "x" }, session)).toBe(true)
		expect(isRunningFor({ task: "TASK-2", summary: "Call Ben" }, session)).toBe(false)
		expect(isRunningFor({ task: null, summary: "Call Ben " }, session)).toBe(true)
		expect(isRunningFor({ task: null, summary: "" }, { state: "running", goal: "" })).toBe(false)
		expect(isRunningFor({ summary: "Call Ben" }, { ...session, state: "limit_exceeded" })).toBe(false)
		expect(isRunningFor({ summary: "Call Ben" }, null)).toBe(false)
	})

	it("knows a GitLab issue by the issue itself, not by its title (#2492)", () => {
		const session = { state: "paused", goal: "Fix login", gitlab_issue: "gl-1" }
		expect(isRunningFor({ gitlab_issue: "gl-1", summary: "Fix login (#1)" }, session)).toBe(true)
		expect(isRunningFor({ gitlab_issue: "gl-1" }, session)).toBe(true)
		expect(isRunningFor({ gitlab_issue: "gl-2", summary: "Fix login" }, session)).toBe(false)
		// A row of the dialog has no goal to compare: a timer without an issue is not its timer.
		expect(isRunningFor({ gitlab_issue: "gl-1" }, { state: "running", goal: "" })).toBe(false)
	})

	it("marks the ToDo of the issue the timer is booked on, not one with the same title (#2492)", () => {
		const items = [
			{ todo: "plain", summary: "Fix login" },
			{ todo: "issue", summary: "Fix login (#12)", gitlab_issue: "gl-1" },
		]
		expect(runningTodo(items, { state: "running", goal: "Fix login", gitlab_issue: "gl-1" })).toBe("issue")
		expect(runningTodo(items, { state: "running", goal: "Fix login" })).toBe("plain")
	})

	it("marks one ToDo only, also when several are on the same task", () => {
		const items = [
			{ todo: "a", task: "T1", summary: "Test it", done: true },
			{ todo: "b", task: "T1", summary: "Build it" },
			{ todo: "c", task: "T1", summary: "Write it down" },
		]
		expect(runningTodo(items, { state: "running", task: "T1", goal: "Write it down" })).toBe("c")
		expect(runningTodo(items, { state: "running", task: "T1", goal: "Something else" })).toBe("b")
		expect(runningTodo(items, { state: "running", task: "T2", goal: "x" })).toBe(null)
		expect(runningTodo(items, null)).toBe(null)
	})

	it("fills the start dialog from the priority", () => {
		expect(timerPreset({ summary: "Call Ben", project: "P1", project_name: "One", task: "T1", estimate_minutes: 25 })).toEqual({
			project: "P1",
			project_name: "One",
			task: "T1",
			goal: "Call Ben",
			minutes: 25,
			gitlab_issue: "",
			issue_id: "",
		})
		expect(timerPreset({ summary: "Fix login", gitlab_issue: "gl-1", issue_id: "12" })).toMatchObject({ project: "", goal: "Fix login", gitlab_issue: "gl-1", issue_id: "12" })
		expect(timerPreset({ summary: "Call Ben" }).project).toBe("")
	})

	it("says how long I am free or busy", () => {
		const now = new Date("2026-10-14T10:00:00Z")
		const row = (start, end, all_day = false) => ({ start: `2026-10-14T${start}:00Z`, end: `2026-10-14T${end}:00Z`, all_day })
		expect(freeUntil([row("12:00", "13:00")], now)).toEqual({ kind: "free", until: new Date("2026-10-14T12:00:00Z") })
		expect(freeUntil([row("09:30", "10:30"), row("10:30", "11:00"), row("14:00", "15:00")], now)).toEqual({ kind: "busy", until: new Date("2026-10-14T11:00:00Z") })
		expect(freeUntil([row("00:00", "23:00", true)], now)).toEqual({ kind: "rest", until: null })
	})
})

describe("finding one of my ToDos", () => {
	const todos = [{ summary: "Call Ben about the offer" }, { summary: "Write the offer" }]

	it("matches every word, in any order and case", () => {
		expect(matching(todos, " OFFER ben ")).toEqual([todos[0]])
		expect(matching(todos, "offer")).toEqual(todos)
		expect(matching(todos, "")).toEqual(todos)
		expect(matching(todos, "invoice")).toEqual([])
	})

	it("takes an existing one instead of adding its double", () => {
		expect(sameAs(todos, " write the OFFER ")).toBe(todos[1])
		expect(sameAs(todos, "offer")).toBe(null)
	})
})
